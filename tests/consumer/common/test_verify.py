import copy
import json
import os
import shlex
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

from scripts import verify

FIXTURE = Path(__file__).with_name("fixture")
def tool(env, default):
    path = shutil.which(os.environ.get(env, default))
    if path is None:
        raise RuntimeError(f"{env} must select the required {default} executable")
    return Path(path)


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cmake = tool("CMAKE", "cmake")
        cls.ninja = tool("NINJA", "ninja")
        cls.clang = tool("CXX", "clang++")
        lock = json.loads((FIXTURE.parents[3] / "manifests/toolchains.json").read_text(encoding="utf-8"))
        for executable, key in ((cls.cmake, "cmake"), (cls.ninja, "ninja"), (cls.clang, "llvm")):
            version = lock["tools"][key]["exact"]
            actual = subprocess.check_output([str(executable), "--version"], text=True)
            if version not in actual:
                raise RuntimeError(f"expected {key} {version}, observed {actual.strip()}")
        cls.tools = verify.Toolchain(cls.cmake, cls.ninja, cls.clang,
                                     tuple(shlex.split(os.environ.get("CXXFLAGS", ""))))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        old = self.root / "original"
        include = old / "include"
        lib = old / "lib"
        config = lib / "cmake" / "SkiaFactory"
        config.mkdir(parents=True)
        include.mkdir()
        shutil.copy(FIXTURE / "fixture_pixels.hpp", include)
        self.sample = old / "examples" / "minimal"
        self.sample.mkdir(parents=True)
        self.package = self.root / "moved package"
        for f in ("CMakeLists.txt", "main.cpp"):
            shutil.copy(FIXTURE / f, self.sample)
        obj = self.root / "pixels.o"
        subprocess.run([str(self.clang), "-stdlib=libc++", "-c", str(FIXTURE / "pixels.cpp"), "-o", str(obj)], check=True)
        subprocess.run([str(self.clang.parent / "llvm-ar"), "rcs", str(lib / "libpixels.a"), str(obj)], check=True)
        old.rename(self.package)
        self.config = self.package / config.relative_to(old) / "SkiaFactoryConfig.cmake"
        self.sample = self.package / self.sample.relative_to(old)
        self.library = self.package / "lib/libpixels.a"
        self.configure()
        (self.package / "build-info.json").write_text("{}", encoding="utf-8")
        self.archive = self.root / "fixture.tar.gz"
        with tarfile.open(self.archive, "w:gz") as archive:
            archive.add(self.package, arcname="fixture")

    def configure(self, location="${prefix}/lib/libpixels.a", macro=True):
        self.config.write_text(
            'get_filename_component(prefix "${CMAKE_CURRENT_LIST_DIR}/../../.." ABSOLUTE)\n'
            'add_library(SkiaFactory::skia STATIC IMPORTED)\n'
            'set_target_properties(SkiaFactory::skia PROPERTIES\n'
            f'  IMPORTED_LOCATION "{location}"\n'
            '  INTERFACE_INCLUDE_DIRECTORIES "${prefix}/include"\n'
            f'  INTERFACE_COMPILE_DEFINITIONS "{"FIXTURE_PUBLIC" if macro else ""}")\n',
            encoding="utf-8",
        )

    def execute(self, expected=(0xff0000ff, 0xff00ff00)):
        key = verify.Identity.from_files("linux-x64", self.archive, self.package / "build-info.json")
        return verify.verify_cpu(self.package, self.root / "build", self.tools, key, expected)

    def test_relocated_package_and_pixel_check(self):
        record = self.execute()
        self.assertEqual(record["results"][0]["status"], "passed", record)
        shutil.rmtree(self.root / "build")
        self.assertEqual(self.execute((0, 0))["results"][0]["status"], "failed")

    def test_missing_library_and_macro(self):
        self.configure(macro=False)
        self.assertEqual(self.execute()["results"][0]["status"], "failed")
        shutil.rmtree(self.root / "build")
        self.configure()
        self.library.unlink()
        self.assertEqual(self.execute()["results"][0]["status"], "failed")

    def test_absolute_old_path_and_global_library(self):
        self.configure(location=str(self.root / "original/lib/libpixels.a"))
        self.assertEqual(self.execute()["results"][0]["status"], "failed")
        shutil.rmtree(self.root / "build")
        global_dir = self.root / "global"
        global_dir.mkdir()
        path = global_dir / self.library.name
        shutil.copy(self.library, path)
        self.configure(location=str(path))
        result = self.execute()["results"][0]
        self.assertEqual(result["status"], "failed")
        self.assertIn("outside", result["reason"])

    def test_wrong_evidence_and_backend(self):
        record = self.execute()
        identity = verify.Identity.from_files("linux-x64", self.archive, self.package / "build-info.json")
        self.assertNotIn(str(self.root), json.dumps(record))
        verify.validate_reuse(record, identity, self.tools.identity())
        for field, value in (("target", "linux-arm64"), ("archive_sha256", "f" * 64),
                             ("build_info_sha256", "e" * 64)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify.validate_reuse(record, verify.Identity(**{**vars(identity), field: value}), self.tools.identity())
        with self.assertRaisesRegex(ValueError, "environment"):
            verify.validate_reuse(record, identity, "different toolchain")
        for count, backend in ((0, "gpu"), (1, "cpu")):
            proof = copy.deepcopy(record["results"][0]["evidence"])
            proof.update(executed=count, actual_backend=backend, submitted=True, device="fixture")
            self.assertNotEqual(verify.observe(identity, "gpu", proof, backend="gpu")["status"], "passed")
        shutil.rmtree(self.root / "build")
        wrong = verify.Identity("linux-arm64", identity.archive_sha256, identity.build_info_sha256)
        result = verify.verify_cpu(self.package, self.root / "build", self.tools, wrong, (0, 0))
        self.assertIn("does not match", result["results"][0]["reason"])
        result = verify.observe(identity, "gpu", None, backend="gpu", skipped_reason="no device")
        self.assertEqual(result["status"], "skipped")
