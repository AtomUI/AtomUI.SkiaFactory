"""Read-only integration against the investigation snapshot, not production approval."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import atomvm_patches as facts
from scripts.atomvm_sync import ROOT, SOURCE, LOCK_FILE
from scripts.workspace import workspace, prepare_source


class BaselineTests(unittest.TestCase):
    def test_01_to_05_originals_and_clean_gn_trees(self):
        keys = ("PAT01_MIRROR", "PAT01_REGISTRY", "PAT01_ARCHIVE")
        if not all(os.environ.get(key) for key in keys):
            self.skipTest("requires read-only product and registry Git objects and Skia archive")
        vm, registry, archive = (Path(os.environ[k]).resolve() for k in keys)
        baseline = "8dfc15d4d67e82e9b4f435c1add83020ba485cbb"
        with tempfile.TemporaryDirectory(prefix="pat01-baseline-") as temp:
            root = Path(temp)
            output = root / "candidate"
            cmd = [sys.executable, "-B", "-m", "scripts.atomvm_sync", "--cache", root / "cache"]
            report = json.loads(subprocess.check_output(
                [*cmd, "--update", "--repository", SOURCE, "--commit", baseline,
                 "--mirror", vm, "--registry-mirror", registry, "--skia-archive", archive,
                 "--output", output], cwd=ROOT))
            verify = json.loads(subprocess.check_output(
                [*cmd, "--check", "--input", output], cwd=ROOT))
            self.assertEqual(report["lock_sha256"], verify["lock_sha256"])
            lock = facts.read(output / LOCK_FILE)
            snapshot = Path(report["snapshot"])
            self.assertEqual(lock["commit"], baseline)
            self.assertEqual(lock["skia_source"]["commit"], "e7c90ecca9444fe09598f1630ab7cee2c0ee027a")
            self.assertEqual(lock["skia_source"]["dawn_commit"], "d641a1d08b2048314c6e245b66614f6deb4aacc7")
            self.assertEqual(lock["registry"]["baseline"], "9eec002df1cd109f8f104cd966a763daf9751489")
            self.assertEqual(lock["skia_source"]["milestone"], 148)
            self.assertEqual(len(lock["profiles"]), 5)
            self.assertTrue(all(item["matches"] for item in lock["audit_locks"].values()))
            self.assertEqual(len({item["abi"] for item in lock["audit_locks"].values()}), 2)
            for key in facts.LOCKS:
                stored = facts.read(snapshot / "recipe" / key)
                self.assertEqual(len(stored["packages"]), 27)
                skia, = [p for p in stored["packages"] if p["name"] == "skia"]
                self.assertEqual([p["sha256"] for p in skia["patches"]],
                                 [p["sha256"] for p in lock["patches"]["skia"]])
            self.assertEqual({key: len(items) for key, items in lock["patches"].items()},
                             {"icu": 10, "dawn": 5, "skia": 22, facts.COMPAT: 1})
            dawn = (snapshot / "recipe" / facts.PORTS / "dawn/portfile.cmake").read_text()
            start = dawn.rindex("z_vcpkg_from_github_to_path(", 0, dawn.index("patches/800-"))
            end = dawn.index("\n)", start) + 2
            for begin, close in (("if(FALSE)", "endif()"), ("function(unused)", "endfunction()")):
                guarded = dawn[:start] + begin + "\n" + dawn[start:end] + "\n" + close + dawn[end:]
                with self.subTest(guard=begin), self.assertRaisesRegex(ValueError, "dawn"):
                    facts.github_port(guarded, "dawn")
            chosen = lock["selections"]
            self.assertEqual([Path(p).name[:3] for p in chosen["product"]],
                             [f"{i:03}" for i in range(1, 23)])
            for item in lock["patches"]["skia"][:14]:
                original = snapshot / "registry/ports/skia" / Path(item["path"]).name
                self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), item["sha256"])
            self.assertEqual(chosen["gn"], chosen["product"][1:2] + chosen["product"][14:])
            self.assertEqual(chosen["gm_dm"], chosen["gn"] + [lock["patches"][facts.COMPAT][0]["path"]])
            for tools in (False, True):
                with workspace(root, "linux-x64", "Release", "gn") as work:
                    tree = prepare_source(snapshot / facts.ARCHIVE, facts.gn_lock(lock, tools=tools),
                                          snapshot / "recipe", work)
                    options = (tree / "include/gpu/graphite/ContextOptions.h").read_text()
                    self.assertIn("fGraphicsPipelineCacheCapacity", options)
                    self.assertIn("fRefuseInlinePipelineCompilation", options)
                    self.assertIn("fFinishedTimingProc", (tree / "include/gpu/graphite/GraphiteTypes.h").read_text())
                    self.assertEqual("#include <vector>" in (tree / "gm/analytic_gradients.cpp").read_text(), tools)
