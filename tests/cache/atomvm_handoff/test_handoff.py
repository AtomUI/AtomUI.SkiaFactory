"""Exercise both metadata formats and the actual pinned consumer restore tool on Actions."""

import os
from pathlib import Path
import runpy
import shutil
import unittest

from scripts import atomvm_handoff as handoff, cache_build
from scripts.actions.common import digest, fingerprint, read, write

def load_fixture():
    return runpy.run_path("tests/cache/atomvm_build/test_product.py")["ProductTests"]


class Exchange(unittest.TestCase):
    def setUp(self):
        self.fix = load_fixture()("test_01_02_root_unchanged_and_drift_rejected_before_spawn")
        self.fix.setUp()
        self.addCleanup(self.fix.doCleanups)
        self.root=self.fix.root
        self.checkout=Path(os.environ["SF_MIRROR"])
        self.commit=read("manifests/atomvm/source.json")["commit"]

    def produce(self, variant):
        model=self.fix.freeze(variant)
        work=self.root/variant
        installed=self.fix.build(variant,model)
        factory=cache_build.seal(installed,work/"cache",work/"factory",model)
        prepared=work/"producer"
        prepared.mkdir()
        (prepared/"vcpkg_installed").symlink_to(installed, target_is_directory=True)
        approved=work/"consumer"
        with self.assertRaises(ValueError):
            handoff.verify_consumer(self.checkout,self.commit,factory)
        handoff.generate(self.checkout,self.commit,factory,prepared,self.fix.project,
                         self.fix.binding.identity,approved)
        record=work/"build-record.json"
        lock=dict(variant=variant,recipe=model["identity"]["recipe_commit"],patch_lock=fingerprint("patches"),
                  dependency_lock=fingerprint(variant),expected_record=digest(record))
        return factory, approved, record, lock

    def test_01_02_consumer_metadata_and_inventory(self):
        factory,approved,record,lock=self.produce("regular")
        receipt=handoff.compare(factory,approved,record,**lock)
        self.assertNotEqual(receipt["factory"],receipt["consumer"])
        with self.assertRaises(ValueError):
            handoff.compare(factory,factory,record,**lock)
        with self.assertRaises(ValueError):
            handoff.compare(factory,approved,record,**dict(lock,variant="tsan"))
        with self.assertRaises(ValueError):
            handoff.compare(factory,approved,record,**dict(lock,expected_record="a"*64))
        for case in ("missing","extra","changed","sbom","metadata","abi"):
            copy=self.root/case
            shutil.copytree(approved,copy)
            for node in [copy,*copy.rglob("*")]:
                node.chmod(0o700 if node.is_dir() else 0o600)
            asset,=copy.glob("*/*.zip")
            if case=="missing":
                asset.unlink()
            elif case=="extra":
                (copy/"extra.zip").write_bytes(b"extra")
            elif case=="changed":
                asset.write_bytes(b"wrong")
            elif case=="sbom":
                (copy/"dependency-sbom.json").write_bytes(b"{}")
            elif case=="abi":
                sbom=read(copy/"dependency-sbom.json")
                sbom["packages"][0]["abi"]="f"*64
                data=read(copy/"cache-manifest.json")
                data["sbom_sha256"]=write(copy/"dependency-sbom.json",sbom)
                write(copy/"cache-manifest.json",data)
            else:
                shutil.copyfile(factory/"cache-manifest.json",copy/"cache-manifest.json")
            if case!="abi":
                with self.assertRaises(ValueError):
                    handoff.verify_consumer(self.checkout,self.commit,copy)
            with self.assertRaises(ValueError):
                handoff.compare(factory,copy,record,**lock)

    def test_03_04_binary_restore_switch_interruption_and_rollback(self):
        from dataclasses import replace
        editions={}
        for variant in ("regular","tsan"):
            factory,approved,record,lock=self.produce(variant)
            editions[variant]=handoff.compare(factory,approved,record,**lock)
        a,b=editions.values()
        self.assertEqual(len(handoff.shared([a,a,b])),2)
        key,=a["packages"]
        with self.assertRaises(ValueError):
            handoff.shared([a,dict(a,packages={key:"c"*64})])
        active=self.root/"active"

        def restore(approval,dest):
            variant=approval["variant"]
            directory=self.root/variant
            handoff.verify_consumer(self.checkout,self.commit,directory/"consumer")
            installed=cache_build.build(self.fix.project,self.fix.tools,dest,self.fix.freeze(variant),
               environment=self.fix.env,restore_cache=directory/"consumer",
               product=replace(self.fix.binding,previous=directory/"build-record.json"))
            self.assertEqual((installed/self.fix.triplet.stem/"include/value.h").read_text(),"#define VALUE 3\n")
            return editions[variant]

        handoff.switch(active,a,fingerprint(a),restore)
        with self.assertRaises(InterruptedError):
            handoff.switch(active,b,fingerprint(b),lambda *_: (_ for _ in ()).throw(InterruptedError()))
        self.assertEqual(read(active/"active.json"),a)
        with self.assertRaises(ValueError):
            handoff.switch(active,dict(b,dependency_lock=a["dependency_lock"]),fingerprint(b),restore)
        handoff.switch(active,b,fingerprint(b),restore)
        self.assertEqual(read(active/"active.json"),b)
        handoff.switch(active,a,fingerprint(a),restore)
        self.assertEqual(read(active/"active.json"),a)
        empty=self.root/"empty"
        empty.mkdir()
        with self.assertRaises(ValueError):
            self.fix.build("no-source-fallback",self.fix.freeze(),restore_cache=empty,
                           product=replace(self.fix.binding,previous=self.root/"regular/build-record.json"))
        self.assertFalse((self.root/"no-source-fallback/installed"/self.fix.triplet.stem/"include/value.h").exists())
