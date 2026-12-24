from pathlib import Path
import tempfile
import unittest

from scripts.build import build_identity, capture, scrub, select_sdk, target_settings


class BuildTests(unittest.TestCase):
    def test_abi_change_invalidates_candidate(self):
        profile = {"sdk": "1", "crt": "MD", "exception": True, "backend": "dawn",
                   "sanitizer": "none"}
        identity = build_identity(profile, {}, {})
        for key in profile:
            self.assertNotEqual(identity, build_identity(dict(profile, **{key: "changed"}), {}, {}))

    def test_sdk_selection_uses_qualified_architectures(self):
        profile = {"host": "windows-x64", "target": "windows-arm64", "sdk": "26"}
        selected = dict(profile, files_sha256="a" * 64)
        self.assertEqual(select_sdk(profile, [dict(selected, sdk="25"), selected]), selected)
        with self.assertRaisesRegex(ValueError, "SDK"):
            select_sdk(profile, [dict(selected, target="windows-x64")])

    def test_target_settings_bind_os_and_compiler(self):
        from unittest.mock import patch

        arm = {"os": "windows", "arch": "arm64", "variant": "native"}
        with patch("scripts.build.host_key", return_value="windows-x64"):
            self.assertEqual(target_settings({"host": "windows-x64", "compiler_family": "llvm"}, arm),
                             {"target_os": "win", "target_cpu": "arm64"})
            with self.assertRaisesRegex(ValueError, "LLVM"):
                target_settings({"host": "windows-x64"}, arm)
        with patch("scripts.build.host_key", return_value="linux-x64"):
            with self.assertRaisesRegex(ValueError, "unsupported host"):
                target_settings({"host": "linux-x64", "compiler_family": "llvm"}, arm)

    def test_sensitive_argument_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "sensitive parameter"):
            scrub("-DAPI_TOKEN=fixture-secret", {})
        with self.assertRaisesRegex(ValueError, "absolute path"):
            scrub('"/home/developer/private"', {})

    def test_capture_preserves_flag_order_and_library_difference(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            commands = [
                {"directory": str(root), "output": "obj/a.o", "file": "a.cc",
                 "command": f'clang++ -I"{root}/include" -O0 -O2 -c a.cc -o obj/a.o'},
                {"directory": str(root), "output": "obj/b.o", "file": "b.cc",
                 "command": "clang++ -O0 -O3 -c b.cc -o obj/b.o"},
                {"directory": str(root), "output": "obj/liba.a", "file": "obj/a.o",
                 "command": "llvm-ar rcs obj/liba.a obj/a.o"},
                {"directory": str(root), "output": "obj/libb.a", "file": "obj/b.o",
                 "command": "llvm-ar rcs obj/libb.a obj/b.o"},
            ]
            record = capture(commands, {"$BUILD": root}, ["obj/liba.a", "obj/libb.a"])
            self.assertEqual(record["compile"]["obj/a.o"][2:4], ["-O0", "-O2"])
            self.assertIn("-I$BUILD/include", record["compile"]["obj/a.o"])
            self.assertIn("-O3", record["overrides"]["obj/libb.a"]["compile"]["obj/b.o"])
            self.assertIsNone(record["link"])

    def test_real_gn_static_build(self):
        import os
        import hashlib
        import shutil
        from scripts.build import build
        from scripts.resolve import digest
        from scripts.toolchains import host_key

        pins = os.environ.get("SKIAFACTORY_BUILD_TEST_TOOLS")
        if not pins:
            self.skipTest("pass verified GN, Ninja and LLVM identities to run the real build")
        import json
        tools = json.loads(Path(pins).read_text())
        with tempfile.TemporaryDirectory(prefix="sf-gn-") as temporary:
            root = Path(temporary)
            source = root / "source"
            shutil.copytree(Path(__file__).with_name("fixture"), source)
            profile = {
                "rid": "linux-x64", "target": "linux-x64", "host": host_key(),
                "compiler_family": "llvm", "source_identity": {
                    file.relative_to(source).as_posix(): digest(file)
                    for file in source.rglob("*") if file.is_file()
                },
                "common_args": {"cpu_profile": "generic"},
                "target_args": {
                    "cxx": tools["cxx"]["path"], "ar": tools["ar"]["path"],
                    "cpu_profile": "x64",
                },
                "libraries": ["libone.a", "libtwo.a"],
                "settings": {"optimization": "per-library", "instruction_set": "x64",
                             "pic": False, "lto": False, "sanitizers": []},
            }
            sdk = root / "selected sdk"
            sdk.mkdir()
            (sdk / "SDK.settings").write_text("version=26")
            files = {"SDK.settings": digest(sdk / "SDK.settings")}
            sdk_info = {"host": profile["host"], "target": profile["target"], "sdk": "26",
                        "path": str(sdk), "files": files,
                        "files_sha256": hashlib.sha256(json.dumps(files, separators=(",", ":")).encode()).hexdigest()}
            profile.update(sdk="26", sdk_combinations=[dict(sdk_info, sdk="25"), sdk_info],
                           gn_sdk_arg="selected_sdk")
            result = build(profile, source, root / "output", tools)
            self.assertTrue((root / "output/libone.a").is_file())
            info = result["build"]
            self.assertIsNone(info["link"])
            self.assertIn("-O2", next(iter(info["compile"].values())))
            self.assertIn("-O3", next(iter(info["overrides"]["libtwo.a"]["compile"].values())))
            self.assertIn('"x64"', info["gn"]["cpu_profile"]["current"])
            self.assertEqual(info["gn"]["cpu_profile"]["default"], '"native"')
            self.assertEqual(info["gn"]["target_os"]["current"], '"linux"')
            invalid_os = {**profile, "target_args": dict(profile["target_args"], target_os="win")}
            with self.assertRaisesRegex(ValueError, "GN target_os"):
                build(invalid_os, source, root / "invalid-os", tools)
            android = {**profile, "rid": "android-x64", "target": "android-x64",
                       "compiler_family": "ndk_clang"}
            android["sdk_combinations"] = [dict(sdk_info, target="android-x64")]
            with self.assertRaisesRegex(ValueError, "selected SDK compiler"):
                build(android, source, root / "invalid-ndk", tools)
            self.assertEqual(info["gn"]["selected_sdk"]["current"], '"$SDK"')
            self.assertNotIn(str(root), json.dumps(result))
            (sdk / "SDK.settings").write_text("version=27")
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                build(profile, source, root / "wrong-sdk", tools)
            (sdk / "SDK.settings").write_text("version=26")
            with self.assertRaises(FileExistsError):
                build(profile, source, root / "output", tools)
            broken = {**tools, "cxx": dict(tools["cxx"], sha256="0" * 64)}
            with self.assertRaisesRegex(ValueError, "verified identity"):
                build(profile, source, root / "bad-output", broken)
            overridden = {**profile, "target_args": dict(profile["target_args"], cxx="clang++")}
            with self.assertRaisesRegex(ValueError, "override verified cxx"):
                build(overridden, source, root / "override-output", tools)
            old_helper_digest = profile["source_identity"].pop("gn/rm.py")
            with self.assertRaisesRegex(ValueError, "archive preparation"):
                build(profile, source, root / "unknown-cleanup", tools)
            profile["source_identity"]["gn/rm.py"] = old_helper_digest
            (source / "one.cpp").write_text("changed")
            with self.assertRaisesRegex(ValueError, "source identity mismatch"):
                build(profile, source, root / "changed-output", tools)

    def test_real_skia_gn_default_paths_are_normalized(self):
        from scripts.build import record_gn

        known = [
            {"name": "skia_system_freetype2_include_path", "default": {"value": '"/usr/include/freetype2"'}},
            {"name": "win_sdk", "default": {"value": '"C:/Program Files (x86)/Windows Kits/10"'}},
        ]
        output = record_gn(known, {})
        self.assertEqual(output["skia_system_freetype2_include_path"]["default"], '"$SYSTEM_FREETYPE_INCLUDE"')
        self.assertEqual(output["win_sdk"]["default"], '"$WINDOWS_SDK_DEFAULT"')
        unknown = dict(known[1], name="other_sdk")
        with self.assertRaisesRegex(ValueError, "absolute path"):
            record_gn([unknown], {})
        changed = dict(known[0], current={"value": '"/usr/include/freetype2"'})
        with self.assertRaisesRegex(ValueError, "absolute path"):
            record_gn([changed], {})
