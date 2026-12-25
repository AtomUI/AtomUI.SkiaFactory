"""The selector is tested with controlled observations, never as a device result."""
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import atomvm_verify as probes
from scripts.actions.common import fingerprint


class BehaviorTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tree = Path(temp.name)
        root = self.tree / "triplet"
        for name in ("lib/libskia.a", "debug/lib/libskia.a", "include/skia/include/core/SkCanvas.h",
                     "include/skia/core/SkCanvas.h"):
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(file.name if file.suffix == ".h" else name)
        self.receipt = dict(sha256=fingerprint("manifest"),recipe_commit="1"*40,
                            **probes.bindings(self.tree,{"packages":{"skia:triplet":{"abi":fingerprint("ABI")}}}))
        pixels = {"background":0xff0000ff, "foreground":0xff00ff00}
        self.observations = {
            15: dict(default_capacity=8,product_capacity=12,**{
                name:dict(capacity=cap,keys=[1,2,3],hits_after_reuse=1,evicted=max(3-cap,0))
                for name,cap in (("default",8),("small",2),("product",12))}),
            16: {key:dict(snap="failed",before_id=3,after_id=4,refuse=key!="disabled",inline_compiles=0,
                         reason="kPipelineCompilationRefused" if key in ("miss","compiling") else "allocation")
                 for key in ("miss","compiling","allocation","disabled")},
            17: dict(api=[1,1],vma=True,properties2=True,allocations=1),
            18: dict(held_until_sync_return=True,length=8,retained_length=8,sha256=fingerprint("buffer"),
                     retained_sha256=fingerprint("buffer"),released=True),
            19: {k:dict(queued=0,snap="failed",recovery="success",replayed=0) for k in ("vertex","instance")},
            20: dict(installed_headers_only=True,variants=["kSrcOut"],excluded_count=14,inverse_clip=pixels),
            21: dict(recordings=3,start=42,end=56,submits=1,completion_callbacks=1,disabled_queries=0,
                     failure_callbacks=[None]),
            22: dict(pages_1024=[1024,1024,512],pages_1535=[1024,1024,512],oversized_fallback=True,
                     default_pages=[2048]*3,expected_default=[2048]*3,minimum_pages=[512]*3,
                     expected_minimum=[512]*3,oversized=pixels),
        }
        self.values = dict(status="passed",command=["fixture"],environment="fixture",device="controlled",
                           submitted=True,readback=True,executed=1,exit_status=0,native=True,source="vcpkg",
                           cmake_target="unofficial::skia::skia",recipe_commit=self.receipt["recipe_commit"],
                           manifest_sha256=self.receipt["sha256"],skia_abi=self.receipt["skia_abi"],**pixels)

    def rows(self, key):
        self.receipt["key"]=key
        return [dict(case,**self.values,arch=key.split("-")[1],actual_backend=case["backend"],
                     observations=copy.deepcopy(self.observations[case["patch"]]),
                     **self.receipt["bindings"][case["configuration"]]) for case in probes.cases(key)]

    def test_consumer_header_and_compatibility_copy_must_agree(self):
        binding = self.receipt["bindings"]["Release"]["header"]
        self.assertEqual(binding["path"], "triplet/include/skia/include/core/SkCanvas.h")
        (self.tree / "triplet/include/skia/core/SkCanvas.h").write_text("different")
        with self.assertRaisesRegex(ValueError, "conflicting SkCanvas"):
            probes.bindings(self.tree, {"packages":{"skia:triplet":{"abi":fingerprint("ABI")}}})

    def test_all_72_configured_cases(self):
        for key,total in {"linux-x64":16,"linux-x64-tsan":16,"windows-x64":20,
                          "macos-x64":10,"macos-arm64":10}.items():
            rows=self.rows(key)
            self.assertEqual(len(rows),total)
            observed=probes.check(self.receipt,rows,self.tree)
            self.assertEqual(len(observed),total//2)
            self.assertTrue(all(v==["Debug","Release"] for v in observed.values()))
            with self.assertRaises(ValueError):
                probes.check(self.receipt,rows[:-1])

    def test_case_specific_regressions(self):
        bad={15:("product_capacity",1),16:("allocation",{}),17:("properties2",False),18:("released",False),
             19:("vertex",{}),20:("variants",["kSrc"]),21:("failure_callbacks",[]),22:("pages_1024",[2048]*3)}
        for row in self.rows("linux-x64"):
            key,value=bad[row["patch"]]
            row["observations"][key]=value
            with self.subTest(patch=row["patch"]),self.assertRaisesRegex(ValueError,row["acceptance"]):
                probes.evaluate(row,row,self.receipt,self.tree)

    def test_reject_foreign_or_unexecuted_observations(self):
        rows=self.rows("windows-x64")
        for key,value in (("actual_backend","CPU"),("arch","arm64"),("native",False),("executed",0),
                          ("device",""),("command",[]),("exit_status",1),("status","skipped"),
                          ("manifest_sha256","a"*64),("variant","tsan"),("recipe_commit","a"*40),
                          ("skia_abi","b"*64),("foreground",0),("observations",{}),("source","gn"),
                          ("configuration","Release"),("library",rows[-1]["library"])):
            with self.subTest(key=key),self.assertRaises(ValueError):
                probes.check(self.receipt,[dict(rows[0],**{key:value}),*rows[1:]],self.tree)
        (self.tree/rows[0]["header"]["path"]).write_text("foreign")
        with self.assertRaisesRegex(ValueError,"header"):
            probes.check(self.receipt,rows,self.tree)
