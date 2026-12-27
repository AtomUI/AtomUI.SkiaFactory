"""Checks for the expanded platform matrix. No runner credentials are required."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import build, package_apple, wasm
from scripts.actions import matrix, platform
from scripts.actions.common import ROOT, read
from scripts.actions.windows_sdk import check_machine
from scripts.targets import load_platforms


class HostedTests(unittest.TestCase):
    def test_all_recipes_and_samples(self):
        catalog = load_platforms()
        for row in matrix.select():
            with self.subTest(rid=row["key"]):
                self.assertEqual(matrix.issues(row, "platform"), [])
                profile = platform.load_profile(row)
                self.assertEqual(profile["skia"]["milestone"], 148)
                self.assertEqual(profile["toolchains"]["profile"], catalog[row["key"]]["toolchain_profile"])
                for item, target in zip(platform.slices(profile), catalog[row["key"]]["targets"], strict=True):
                    self.assertEqual(item["target"], target["id"])
                    with patch.object(build, "host_key", return_value=item["host"]):
                        build.target_settings(item, target)
        for row in matrix.select(kind="cache"):
            self.assertEqual(matrix.issues(row, "cache"), [])

    def test_browser_modes_are_independent(self):
        for row in matrix.select("wasm"):
            profile = platform.load_profile(row)
            mode = wasm.select_profile(profile["sdk"])
            self.assertTrue(profile["features"]["webgl2"])
            self.assertFalse(profile["features"]["graphite"])
            self.assertEqual(set(profile["packs"]), {"node", "sdk", "cache"})
            for flags in (profile["usage"]["compile"], profile["usage"]["link"], profile["target_args"]["extra_cflags"]):
                self.assertIn("-msimd128", flags)
                self.assertNotIn("-pthread", flags)
                self.assertEqual("-sWASM_LEGACY_EXCEPTIONS=0" in flags, mode.exception_mode == "standard")
            with self.assertRaises(ValueError):
                other = "10.0.100" if mode.exception_mode == "standard" else "11.0.100"
                platform.validate_profile(row, dict(profile, sdk=other))

    def test_apple_sample_refers_to_all_frameworks(self):
        template = (ROOT / "tests/consumer/apple/project.pbxproj.in").read_text()
        for key in ("ios", "tvos", "maccatalyst"):
            row, = matrix.select(key)
            profile = platform.load_profile(row)
            self.assertTrue(profile["features"]["metal"])
            libraries = [f"out/Release-{key}/{Path(name).stem}.xcframework" for name in profile["libraries"]]
            text = package_apple.sample_project(template, dict(profile["usage"], libraries=libraries))
            for name in libraries:
                self.assertIn("../../" + name, text)
            self.assertNotIn("@LIBRARIES@", text)
            self.assertEqual(len(set(item["triple"] for item in platform.slices(profile))), len(row["targets"]))
            with self.assertRaises(ValueError):
                platform.validate_profile(row, dict(profile, slices=profile["slices"][:-1]))

    def test_every_apple_slice_gets_its_own_gn_arguments(self):
        batch = matrix.batch("platform", 1)
        for key in ("ios", "tvos", "maccatalyst"):
            row, = matrix.select(key)
            profile = platform.load_profile(row)
            with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), \
                    patch.object(platform, "inventory"), \
                    patch.object(package_apple, "frameworks", return_value=["libskia.xcframework"]):
                root = Path(tmp)
                (root / "samples").mkdir()
                records = {}
                for target in row["targets"]:
                    folder = root / target / "build"
                    folder.mkdir(parents=True)
                    (folder / "args.gn").write_text(f'# {target}')
                    platform.export_gn({"sdk_combinations": [{"path": tmp}]}, root / "src", folder.parent)
                    records[target] = dict(target={"id": target}, build={})
                spec = platform.make_spec(profile, batch, root, root / "src", records)
                paths = {name for name in spec["files"] if name.endswith("args.gn")}
                self.assertEqual(paths, {f"out/Release-{key}/{target}/args.gn" for target in row["targets"]})
                for target in row["targets"]:
                    name = f"out/Release-{key}/{target}/args.gn"
                    self.assertEqual((root / spec["files"][name]["source"]).read_text().strip(), "# " + target)

    def test_catalyst_overlay_is_relocatable_and_real_host_paths_still_fail(self):
        from scripts.actions.hosted import catalyst_roots
        from scripts.contracts import _usage

        dev = Path("/Applications/Xcode.app/Contents/Developer")
        sdk = dev / "Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk"
        headers = sdk / "System/iOSSupport/usr/include"
        args = ["-isystem", build.scrub(str(headers), {"$SDK": dev})]
        record = dict(usage={"compile": [], "link": []},
                      build={"compile": {"test.o": args}, "overrides": {}})
        with self.assertRaisesRegex(ValueError, "unredacted"):
            _usage(record)
        args[1] = build.scrub(str(headers), {"$SDK": dev, **catalyst_roots(sdk)})
        self.assertEqual(args[1], "$CATALYST_HEADERS")
        _usage(record)
        args[1] = "/usr/include"
        with self.assertRaisesRegex(ValueError, "unredacted"):
            _usage(record)

    def test_catalyst_export_uses_only_the_slice_roots(self):
        from scripts.actions.hosted import catalyst_roots
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            (root / "build").mkdir()
            sdk = root / "MacOSX.sdk"
            roots = catalyst_roots(sdk)
            (root / "build/args.gn").write_text(
                f'xcode_sysroot = "{sdk}"\nextra_cflags = ["-isystem", "{roots["$CATALYST_HEADERS"]}"]\n')
            platform.export_gn({"sdk_combinations": [{"path": tmp}], "extra_roots": roots},
                               root / "src", root)
            text = (root / "portable.gn").read_text()
            self.assertIn("$CATALYST_HEADERS", text)
            self.assertNotIn("/usr/include", text)
            self.assertNotIn(tmp, text)

    def test_dawn_and_static_crt(self):
        source = read(ROOT / "manifests/skia.json")
        for row in matrix.select("windows"):
            profile = platform.load_profile(row)
            self.assertEqual(profile["dependencies"]["dawn"]["revision"], source["dawn_commit"])
            self.assertEqual(profile["abi"]["crt"], "/MT")
            self.assertTrue(all(profile["common_args"]["dawn_enable_" + b] for b in ("d3d11", "d3d12")))
            self.assertIn("resources/icudtl.dat", profile["usage"]["resources"])
            profile["dependencies"]["dawn"]["revision"] = "0"*40
            with self.assertRaisesRegex(ValueError, "Dawn"):
                platform.validate_profile(row, profile)

    def test_coff_members_cannot_mix_targets(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "test.lib"
            member = b"obj/" + b" "*44 + b"8         `\n"
            with path.open("wb") as out:
                out.write(b"!<arch>\n" + member + b"\x64\x86" + bytes(6))
            check_machine(path, "x64")
            with path.open("ab") as out:
                out.write(member + b"\x00\x00\xff\xff\x02\x00\x64\xaa")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                check_machine(path, "x64")
