"""Regression checks for the two explicitly selected x64 cache toolchains."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import cache_catalog
from scripts.actions import cache_toolchains as tc
from scripts.actions.common import ROOT, read


class ToolchainTests(unittest.TestCase):
    def setUp(self):
        self.settings = read(ROOT / "profiles/cache/windows-x64.json")
        self.env = dict(VSCMD_VER="18.13.0", VCTOOLSVERSION="14.52.37025",
                        VSCMD_ARG_HOST_ARCH="x64", VSCMD_ARG_TGT_ARCH="x64",
                        WINDOWSSDKVERSION="10.0.26100.0\\", WINDOWSSDKVERBINPATH="test")

    def test_wrong_arch_or_different_sdk_series(self):
        for field in ("VSCMD_ARG_HOST_ARCH", "VSCMD_ARG_TGT_ARCH"):
            with self.assertRaises(ValueError):
                tc.windows_inputs(self.settings, dict(self.env, **{field: "arm64"}), "10.0.26100.1")
        with self.assertRaises(ValueError):
            tc.windows_inputs(self.settings, self.env, "10.0.22621.1234")

    def test_isolated_windows_projection(self):
        profile = self.settings["profile_id"]
        data = {"profiles": {profile: {"vs": "18.9.3", "sdk": "10.0.26100.9169", "toolset": "v145"}}}
        pins = ('set(ATOMVM_MSVC_TOOLSET_VERSION "14.51.36231")\n'
                'set(ATOMVM_WINDOWS_SDK_VERSION "10.0.26100.0")\n'
                'set(ATOMVM_WINDOWS_FLOATING_POINT "/clang:-ffp-contract=off")\n')
        with TemporaryDirectory() as tmp, patch.dict(os.environ, self.env), \
                patch.object(tc.subprocess, "check_output", return_value="10.0.26100.1234"):
            root = Path(tmp)
            consumer, snapshot = root / "consumer", root / "snapshot"
            for base in (consumer, snapshot):
                for path, text in ((tc.MANIFEST, json.dumps(data)), (tc.PINS, pins)):
                    file = base / path
                    file.parent.mkdir(parents=True)
                    file.write_text(text)
            selected, actual = tc.windows_recipe(consumer, snapshot, root, self.settings)
            self.assertEqual(actual["vs"], self.env["VSCMD_VER"])
            self.assertEqual(read(selected / tc.MANIFEST)["profiles"][profile]["sdk"], "10.0.26100.1234")
            self.assertEqual((selected / tc.PINS).read_text(), pins.replace("14.51.36231", "14.52.37025"))
            for base in (consumer, snapshot):
                self.assertEqual(read(base / tc.MANIFEST), data)
                self.assertEqual((base / tc.PINS).read_text(), pins)
            (snapshot / tc.PINS).write_text("changed")
            with self.assertRaisesRegex(ValueError, "snapshot"):
                tc.windows_recipe(consumer, snapshot, root, self.settings)

    def test_toolchain_metadata_rejects_other_architecture_and_paths(self):
        info = dict(compiler="Apple clang version 21.0.0 (clang-2100.1.1)", arch="x86_64",
                    xcode="26.6", minimum="14.0", sdk="26.5", compiler_sha256="0"*64)
        cache_catalog.validate_toolchain("macos-x64", info)
        for extra in (dict(arch="arm64"), dict(compiler="/Users/build/clang"), dict(path="/tmp/llvm")):
            with self.assertRaises(ValueError):
                cache_catalog.validate_toolchain("macos-x64", dict(info, **extra))
