import hashlib
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from scripts.package import assemble, inspect_archive


def fixture(root):
    target = dict(id="linux-x64", os="linux", arch="x64", variant="native", minimum="2.39",
                  triple="x86_64-unknown-linux-gnu", toolchain={"compiler": "fixture"})
    prefix = "out/Release-linux-x64"
    build = dict(gn={}, compile={"a.o": ["clang++", "-O2", "-DPUBLIC=1"]},
                 archive=["ar", "rcs", "libskia.a", "a.o"], link=None, overrides={},
                 configuration="Release", optimization="O2", instruction_set="x64",
                 pic=False, lto=False, sanitizers=[])
    info = dict(schema_version=1, tag="m160-8545bf8ac9", sha="8545bf8ac9" + "a" * 30,
                factory_commit="b" * 64, recipe_sha256="c" * 64, repository="google/skia",
                rid="linux-x64", target_name="linux-x64", patches=[], dependencies=[
                    dict(name="fixture", version="1", source="fixture", license="licenses/fixture.txt")],
                targets=[dict(target=target, abi=dict(standard_library="libc++", mode="fixture",
                                                     exceptions=True, rtti=True),
                              features={"cpu": True}, build=build, usage=dict(
                                  includes=["include"], defines=["PUBLIC=1"], compile=[],
                                  libraries=[prefix + "/libskia.a"], frameworks=[], link=[],
                                  resources=[], requires=["fixture SDK"]))])
    files = {
        "include/fixture.hpp": b"#pragma once\n",
        "licenses/skia.txt": b"fixture Skia license\n",
        "licenses/fixture.txt": b"fixture dependency license\n",
        f"{prefix}/args.gn": b"is_debug = false\n",
        f"{prefix}/libskia.a": b"!<arch>\nfixture",
        "examples/minimal/main.cpp": b"int main() { return 0; }\n",
    }
    entries = {}
    for name, content in files.items():
        item = root / name
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(content)
        entries[name] = {"source": name, "sha256": hashlib.sha256(content).hexdigest()}
    return dict(build_info=info, build_records={target["id"]: dict(target=target, build=build)},
                files=entries, run_note="Expected example exit code 0.")


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = fixture(self.root)
        self.output = self.root / "output"
        self.output.mkdir()

    def test_reopens_and_checks_content(self):
        manifest = assemble(self.root, self.data, self.output)
        path = self.output / manifest["name"]
        self.assertEqual(inspect_archive(path), manifest)
        root = path.name.removesuffix(".tar.gz")
        with tarfile.open(path, "r:gz") as tar:
            self.assertEqual({name.split("/")[0] for name in tar.getnames()}, {root})
            self.assertIn(root + "/README.md", tar.getnames())
            self.assertIn(root + "/examples/minimal/CMakeLists.txt", tar.getnames())
            self.assertEqual(tar.extractfile(root + "/out/Release-linux-x64/defines.txt").read(), b"PUBLIC=1\n")
        self.assertEqual(manifest["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        moved = self.output / "wrong.tar.gz"
        path.rename(moved)
        with self.assertRaises(ValueError):
            inspect_archive(moved)

    def test_rejects_bad_inputs(self):
        for change, error in [
            (lambda spec: spec["files"].pop("licenses/fixture.txt"), "license"),
            (lambda spec: spec["files"].pop("examples/minimal/main.cpp"), "sample"),
            (lambda spec: spec["build_info"]["targets"][0]["usage"]["compile"].append("-O3"), "private"),
            (lambda spec: spec["build_info"]["targets"][0]["usage"]["defines"].append("UNKNOWN"), "macro"),
            (lambda spec: spec["build_info"]["targets"][0]["build"].update(optimization="O3"), "build record"),
            (lambda spec: spec["files"].update({"src/whole.cpp": spec["files"]["include/fixture.hpp"]}), "layout"),
            (lambda spec: spec["files"]["include/fixture.hpp"].update(source="../escape"), "path"),
        ]:
            data = json.loads(json.dumps(self.data))
            with self.subTest(error=error):
                change(data)
                with self.assertRaisesRegex(ValueError, error):
                    assemble(self.root, data, self.output)
                self.assertEqual(list(self.output.iterdir()), [])

    def test_real_relocated_cmake_consumer(self):
        import os
        import shutil
        import subprocess
        from scripts.verify import Identity, Toolchain, verify_cpu

        selection = os.environ.get("SKIAFACTORY_PACKAGE_TEST_TOOLS")
        if not selection:
            self.skipTest("provide verified CMake, Ninja, Clang and llvm-ar paths")
        tools = json.loads(Path(selection).read_text())
        extra_flags = tools.get("flags", [])
        compile_flags = [flag for flag in extra_flags if not flag.startswith("-Wl,")]
        portable_flags = [flag if "/" not in flag and "\\" not in flag else flag.split("=", 1)[0] + "=$TOOLCHAIN"
                          for flag in compile_flags]
        fixture_dir = Path(__file__).resolve().parents[2] / "consumer/common/fixture"
        source = self.root / "source"
        shutil.copytree(fixture_dir, source)
        paths = {
            "include/fixture_pixels.hpp": source / "fixture_pixels.hpp",
            "examples/minimal/main.cpp": source / "main.cpp",
        }
        target = self.data["build_info"]["targets"][0]
        usage = target["usage"]
        usage["defines"].append("SHIPPED_BUNDLE")
        (source / "main.cpp").write_text(
            "#ifndef SHIPPED_BUNDLE\n#error missing public definition\n#endif\n"
            + (source / "main.cpp").read_text())
        library = self.root / usage["libraries"][0]
        pixels = source / "pixels.cpp"
        pixels.write_text("extern unsigned background();\n" + pixels.read_text().replace("0xff0000ff", "background()"))
        helper = source / "colors.cpp"
        helper.write_text("unsigned background() { return 0xff0000ff; }\n")
        object_file = self.root / "pixels.o"
        helper_object = self.root / "colors.o"
        helper_name = str(Path(usage["libraries"][0]).with_name("libcolors.a"))
        helper_archive = self.root / helper_name
        subprocess.run([tools["clang"], *compile_flags, "-c", str(helper), "-o", str(helper_object)], check=True)
        subprocess.run([tools["ar"], "rcs", str(helper_archive), str(helper_object)], check=True)
        usage["libraries"].append(helper_name)
        paths[helper_name] = helper_archive
        flags = [tools["clang"], *compile_flags, "-std=c++17", "-O2", "-DFIXTURE_PUBLIC", "-DSHIPPED_BUNDLE",
                 "-c", str(source / "pixels.cpp"), "-o", str(object_file)]
        subprocess.run(flags, check=True)
        library.unlink()
        subprocess.run([tools["ar"], "rcs", str(library), str(object_file)], check=True)
        paths[usage["libraries"][0]] = library
        for name, file in paths.items():
            self.data["files"][name] = {"source": file.relative_to(self.root).as_posix(),
                                        "sha256": hashlib.sha256(file.read_bytes()).hexdigest()}
        usage["defines"] = ["SHIPPED_BUNDLE", "FIXTURE_PUBLIC"]
        target["abi"]["standard_library"] = ("libc++" if "-stdlib=libc++" in compile_flags else "libstdc++")
        target["build"]["archive"] = ["$AR", "rcs", "$BUILD/libskia.a", "$BUILD/pixels.o"]
        target["build"]["overrides"][helper_name] = dict(
            compile={"colors.o": ["$CLANG", *portable_flags, "-c", "$SOURCE/colors.cpp", "-o", "$BUILD/colors.o"]},
            archive=["$AR", "rcs", "$BUILD/libcolors.a", "$BUILD/colors.o"])
        target["build"]["compile"]["a.o"] = ["$CLANG", *portable_flags, "-std=c++17", "-O2", "-DFIXTURE_PUBLIC",
                                             "-DSHIPPED_BUNDLE", "-c", "$SOURCE/pixels.cpp",
                                             "-o", "$BUILD/pixels.o"]
        manifest = assemble(self.root, self.data, self.output)
        destination = self.root / "with spaces"
        destination.mkdir()
        with tarfile.open(self.output / manifest["name"]) as tar:
            tar.extractall(destination, filter="data")
        package = destination / manifest["name"].removesuffix(".tar.gz")
        shutil.rmtree(source)
        recipe = Toolchain(Path(tools["cmake"]), Path(tools["ninja"]), Path(tools["clang"]), tuple(extra_flags))
        identity = Identity("linux-x64", manifest["sha256"], manifest["build_info_sha256"])
        expected = (0xFF0000FF, 0xFF00FF00)
        record = verify_cpu(package, self.root / "consumer", recipe, identity, expected)
        self.assertEqual(record["results"][0]["status"], "passed", record)

    def test_archive_binding_deterministic_and_mismatch_refused(self):
        first = assemble(self.root, self.data, self.output)
        other = self.root / "other"
        self.assertEqual(first, assemble(self.root, self.data, other))
        (self.root / "include/fixture.hpp").write_text("changed")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            assemble(self.root, self.data, self.root / "bad")
        self.assertEqual(list((self.root / "bad").iterdir()), [])

    def test_gn_arguments_are_rechecked_from_archive(self):
        args = "out/Release-linux-x64/args.gn"
        content = b'host = "/home/private/tool"\n'
        (self.root / args).write_bytes(content)
        self.data["files"][args]["sha256"] = hashlib.sha256(content).hexdigest()
        with self.assertRaisesRegex(ValueError, "unredacted GN"):
            assemble(self.root, self.data, self.output)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_empty_required_payload_and_disguised_resources_rejected(self):
        for name in ("include/fixture.hpp", "examples/minimal/main.cpp", "out/Release-linux-x64/libskia.a"):
            data = json.loads(json.dumps(self.data))
            original = (self.root / name).read_bytes()
            (self.root / name).write_bytes(b"")
            data["files"][name]["sha256"] = hashlib.sha256(b"").hexdigest()
            with self.subTest(name=name):
                try:
                    with self.assertRaisesRegex(ValueError, "nonempty|empty"):
                        assemble(self.root, data, self.output)
                finally:
                    (self.root / name).write_bytes(original)
        for name in ("assets/CMakeCache.txt", "assets/extra.cpp", "out/Release-linux-x64/undeclared.a"):
            data = json.loads(json.dumps(self.data))
            data["build_info"]["targets"][0]["usage"]["resources"].append(name)
            data["files"][name] = data["files"]["include/fixture.hpp"]
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "layout|undeclared"):
                    assemble(self.root, data, self.output)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_independent_inspect_rejects_an_archive_with_empty_example(self):
        import io

        item = assemble(self.root, self.data, self.output)
        original = self.output / item["name"]
        changed_dir = self.root / "tampered"
        changed_dir.mkdir()
        changed = changed_dir / original.name
        with tarfile.open(original, "r:gz") as source, tarfile.open(changed, "w:gz") as target:
            for metadata in source:
                stream = source.extractfile(metadata)
                if metadata.name.endswith("/examples/minimal/main.cpp"):
                    metadata.size = 0
                    stream = io.BytesIO()
                target.addfile(metadata, stream)
        with self.assertRaisesRegex(ValueError, "empty platform sample"):
            inspect_archive(changed)
