"""Exercise the actual Xcode and Mach-O tools on a hosted Mac."""
from pathlib import Path
import plistlib
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.package_apple import check_plist, frameworks
from scripts.targets import load_platforms


class AppleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        cls.items, cls.records, cls.headers = [], {}, {}
        source = cls.base / "source.c"
        source.write_text("int fixture(void) { return 1; }")
        for t in load_platforms()["ios"]["targets"]:
            key = t["id"]
            folder = cls.base / key / "build"
            folder.mkdir(parents=True)
            arch = "x86_64" if t["arch"] == "x64" else "arm64"
            sim = t["variant"] == "simulator"
            target = arch + "-apple-ios16.0" + ("-simulator" if sim else "")
            compiler = ["xcrun", "--sdk", "iphonesimulator" if sim else "iphoneos", "clang"]
            subprocess.run([*compiler, "-target", target, "-c", source, "-o", folder / "source.o"], check=True)
            for name in ("libskia.a", "libdependency.a"):
                subprocess.run(["xcrun", "libtool", "-static", "-o", folder / name, folder / "source.o"], check=True)
            cls.items.append(dict(rid="ios",target=key,libraries=["libskia.a","libdependency.a"]))
            cls.records[key]={"target": t}
            header = folder / "fixture.h"
            header.write_text("int fixture(void);")
            cls.headers[key] = {"fixture.h":header}

    def pack(self, mutation=None):
        root = self.base / self._testMethodName
        root.mkdir()
        for item in self.items:
            name=item["target"]
            shutil.copytree(self.base / name, root / name)
        headers = {item["target"]:{"fixture.h":root/item["target"]/"build/fixture.h"} for item in self.items}
        if mutation:
            mutation(root)
        return root, frameworks(root, self.items, self.records, "out", lambda name,path:None, headers=headers)

    def test_01_assemble_dependencies_and_architectures(self):
        root, packages=self.pack()
        self.assertEqual(len(packages),2)
        for name in packages:
            plist=plistlib.loads((root/Path(name).name/"Info.plist").read_bytes())
            check_plist(plist,{("ios","device"):{"arm64"},("ios","simulator"):{"arm64","x86_64"}})

    def test_02_wrong_platform_same_cpu(self):
        with self.assertRaisesRegex(ValueError,"Mach-O mismatch"):
            self.pack(lambda r: shutil.copyfile(r/"ios-arm64/build/libskia.a",r/"ios-simulator-arm64/build/libskia.a"))

    def test_02_missing_dependency(self):
        with self.assertRaisesRegex(ValueError,"libdependency.a: simulator/x86_64"):
            self.pack(lambda r: (r/"ios-simulator-x64/build/libdependency.a").unlink())

    def test_02_inconsistent_header(self):
        with self.assertRaisesRegex(ValueError,"ios-simulator-x64 fixture.h"):
            self.pack(lambda r: (r/"ios-simulator-x64/build/fixture.h").write_text("void mismatch();"))
