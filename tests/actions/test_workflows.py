import unittest
from pathlib import Path

import yaml

from scripts.actions import matrix
from scripts.targets import load_platforms


class MatrixTests(unittest.TestCase):
    def test_permissions_and_pinning(self):
        import re

        for path in Path(".github").rglob("*.yml"):
            text = path.read_text()
            for action in re.findall(r"uses: (\S+)", text):
                if not action.startswith("./"):
                    self.assertRegex(action, r"@[0-9a-f]{40}$")
            if path.name == "platform.yml":
                doc = yaml.load(text, Loader=yaml.BaseLoader)
                writes = {k for k,v in doc["jobs"].items() if v.get("permissions",{}).get("contents") == "write"}
                self.assertEqual(writes, {"downloads"})
                self.assertEqual(doc["jobs"]["downloads"]["needs"], ["plan","package","index"])
                self.assertIn("default_branch",doc["jobs"]["downloads"]["if"])
            elif path.name == "cache.yml":
                doc = yaml.load(text, Loader=yaml.BaseLoader)
                self.assertEqual(set(doc["jobs"]), {"package"})
                self.assertEqual(doc["jobs"]["package"]["uses"], "./.github/workflows/platform.yml")
            elif path.name != "publish.yml":
                self.assertNotIn("contents: write", text)
            self.assertNotIn("pull_request_target", text)
            self.assertNotIn("run: ${{", text)
        publish = yaml.load(Path(".github/workflows/publish.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(publish["jobs"]["release"]["environment"], "skia-release")
        self.assertEqual(publish["jobs"]["release"]["needs"], "preflight")

    def test_dropdown(self):
        workflows = Path(".github/workflows")
        names = {"platform", "checks", "cache", "patches", "verify", "candidate", "publish", "audit"}
        self.assertEqual({p.stem for p in workflows.glob("*.yml")}, names)
        for name, key, choices in (
            ("platform", "target", ["all", *matrix.GROUPS, *load_platforms()]),
            ("cache", "profile", ["all", *matrix.CACHES]),
        ):
            doc = yaml.load((workflows / f"{name}.yml").read_text(), Loader=yaml.BaseLoader)
            inputs = doc["on"]["workflow_dispatch"]["inputs"]
            self.assertEqual(inputs[key]["options"], choices)
            self.assertEqual(inputs[key]["default"], "all")
            self.assertEqual(inputs["mode"]["default"], "package")
            package = doc["jobs"]["package"]
            if name == "platform":
                self.assertEqual(package["strategy"]["fail-fast"], "false")
            else:
                self.assertEqual(package["uses"], "./.github/workflows/platform.yml")
                self.assertEqual(package["with"]["kind"], "cache")
                self.assertEqual(package["with"]["target"], "${{ inputs.profile }}")

    def test_selection(self):
        catalog = load_platforms()
        rows = matrix.select()
        self.assertEqual(rows, matrix.select("all"))
        self.assertEqual([row["key"] for row in rows], list(catalog))
        self.assertEqual(len({t for r in rows for t in r["targets"]}), 18)
        for row in rows:
            key = row["key"]
            self.assertEqual(matrix.select(key), [row])
            self.assertEqual(row["targets"], [t["id"] for t in catalog[key]["targets"]])
        for group, prefix in zip(matrix.GROUPS, ("linux-", "win-", "osx-", "android-", "browser-")):
            self.assertEqual([r["key"] for r in matrix.select(group)], [k for k in catalog if k.startswith(prefix)])
        for key in ("", "*", "ALL", "windows-x64", "ios-arm64", "all ", "mac"):
            with self.assertRaises(ValueError):
                matrix.select(key)
        for value in ("0", "-2", "01", "2.0", " 1", "foo"):
            with self.assertRaises(ValueError):
                matrix.revision(value)

    def test_linux_machine_type_and_shared_inputs(self):
        from scripts.actions.platform import check_linux_objects, load_profile
        from unittest.mock import patch
        row, = matrix.select("linux-arm64")
        profile=load_profile(row)
        self.assertEqual(profile["sysroot"]["architecture"],"arm64")
        self.assertEqual(profile["target_args"]["target_cpu"],"arm64")
        self.assertNotIn("SK_ENABLE_AVX512_OPTS",profile["usage"]["defines"])
        valid="  Class: ELF64\n  Machine: AArch64\n"
        with patch("subprocess.check_output",return_value=valid):
            check_linux_objects(Path("libskia.a"),"arm64")
        with patch("subprocess.check_output",return_value=valid+"  Class: ELF64\n  Machine: Advanced Micro Devices X86-64\n"):
            with self.assertRaisesRegex(ValueError,"libicu.a"):
                check_linux_objects(Path("libicu.a"),"arm64")

    def test_android_guide_and_toolchain(self):
        from scripts.actions.platform import load_profile,validate_profile
        for row in matrix.select("android"):
            profile=load_profile(row)
            validate_profile(row,profile)
            self.assertNotIn("SK_R32_SHIFT=16",profile["usage"]["defines"])
            self.assertEqual(profile["minimum"],str(profile["target_args"]["ndk_api"]))
            self.assertIn("ANDROID_STL=c++_shared",profile["run_note"])
            with self.assertRaisesRegex(ValueError,"unsafe sample"):
                validate_profile(row,dict(profile,run_note="use /tmp/host/generated"))

