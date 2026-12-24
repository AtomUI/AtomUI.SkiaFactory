import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from scripts import targets


class PlatformContractTests(unittest.TestCase):
    def setUp(self):
        self.platforms = targets.load_platforms()

    def test_matrix_matches_delivery_and_architecture(self):
        lines = Path("docs/developments/v1/deliverables.md").read_text(encoding="utf-8").splitlines()
        plan = {
            rid: (name, re.findall(r"`([^`]+)` \[PKG-", checks))
            for line in lines if (match := re.fullmatch(
                r"\| `([^`]+)` \| `([^`]+)` \| \[PKG-[^|]+\| (.+) \|", line))
            for rid, name, checks in [match.groups()]
        }
        actual = {rid: (p["target_name"], [t["id"] for t in p["targets"]])
                  for rid, p in self.platforms.items()}
        self.assertEqual(actual, plan)
        section = Path("docs/architecture.md").read_text(encoding="utf-8").split("## 3. 平台矩阵")[1].split("### 3.1")[0]
        expected = {rid: (name, int(count)) for rid, name, count in re.findall(
            r"^\| `([^`]+)` \| `([^`]+)` \| [^|]+ \| (\d+) \|", section, re.M)}
        self.assertEqual({rid: (name, len(ids)) for rid, (name, ids) in actual.items()}, expected)
        self.assertEqual(len(actual), 13)
        self.assertEqual(sum(len(t) for _, t in actual.values()), 18)

    def test_invalid_targets_are_identified(self):
        package = self.platforms["tvos"]
        targets.validate_targets(package, ["tvos-arm64", "tvos-simulator-arm64", "tvos-simulator-x64"])
        with self.assertRaisesRegex(ValueError, "tvos-simulator-x64"):
            targets.validate_targets(package, ["tvos-arm64", "tvos-simulator-arm64", "tvos-simulator-arm64"])
        with self.assertRaisesRegex(ValueError, "wrong"):
            targets.validate_targets(package, ["tvos-arm64", "tvos-simulator-arm64", "wrong"])
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "platforms.json"
            manifest.write_text('{"schema_version":1,"platforms":{"ios":{},"ios":{}}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ios"):
                targets.load_platforms(manifest)

    def test_invalid_profiles_and_apple_variant(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            manifest = path / "platforms.json"
            toolchains = path / "toolchains.json"
            original = Path("manifests/toolchains.json").read_text(encoding="utf-8")
            profile_doc = json.loads(original)
            profile_doc["platform_packages"]["profiles"]["linux"]["rids"].append("win-x64")
            toolchains.write_text(json.dumps(profile_doc), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "win-x64"):
                targets.load_platforms(toolchains_path=toolchains)
            toolchains.write_text(original, encoding="utf-8")
            for rid, field, value, message in [
                ("win-x64", "toolchain_profile", "linux", "win-x64"),
                ("ios", "variant", "simulator", "ios-arm64"),
            ]:
                with self.subTest(rid=rid, field=field):
                    packages = targets.load_platforms()
                    item = packages[rid] if field == "toolchain_profile" else packages[rid]["targets"][0]
                    item[field] = value
                    manifest.write_text(json.dumps({"schema_version": 1, "platforms": packages}),
                                        encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, message):
                        targets.load_platforms(manifest, toolchains)

    def test_read_only_directory_contract(self):
        script = Path("scripts/targets.py").resolve()
        manifests = Path("manifests")
        before = {p.name: p.read_bytes() for p in manifests.iterdir() if p.is_file()}
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(script), "--tag", "m160-8545bf8ac9"],
                cwd=directory, env={}, check=True, capture_output=True, encoding="utf-8",
            )
            archives = json.loads(result.stdout)
            self.assertEqual(set(archives), set(self.platforms))
            self.assertNotIn("linux-x64-tsan", archives)
            self.assertEqual(list(Path(directory).iterdir()), [])
        self.assertEqual({p.name: p.read_bytes() for p in manifests.iterdir() if p.is_file()}, before)

    def test_archive_naming(self):
        for tag in ("m160-8545bf8ac9", "m160-8545bf8ac9-r2", "m160-8545bf8ac9-r10"):
            names = {targets.archive_name(tag, p) for p in self.platforms.values()}
            self.assertEqual(len(names), 13)
            self.assertIn(f"skia-{tag}-windows-x64.tar.gz", names)
            self.assertIn(f"skia-{tag}-macos-arm64.tar.gz", names)
            self.assertIn(f"skia-{tag}-wasm-emscripten-6.0.3.tar.gz", names)
            self.assertIn(f"skia-{tag}-tvos.tar.gz", names)
        package = self.platforms["win-x64"]
        base = "m160-8545bf8ac9"
        for suffix in ("-atomui.1", "-r1", "-r02", "-r0", "-r-4"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                targets.archive_name(base + suffix, package)
        for name in ("skia-" + base + "-win-x64.tar.gz", "skia-" + base + "-windows-x64.tar.gz.tmp",
                     "Skia-" + base + "-windows-x64.tar.gz"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                targets.validate_archive_name(base, package, name)
