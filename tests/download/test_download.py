import unittest

from tools.download import safe_parts


class DownloadTests(unittest.TestCase):
    def test_reject_unsafe_paths(self):
        for path in ("../bad", "/absolute", "bad\\path", "root/C:bad", "root/NUL", "root/trailing."):
            with self.subTest(path=path), self.assertRaises(ValueError):
                safe_parts(path)

    def test_reject_in_tree_root_and_url_credentials_before_writing(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.download import PROJECT, install

        with self.assertRaisesRegex(ValueError, "outside this repository"):
            install("https://fixture.test", "m160-8545bf8ac9", "osx-arm64", "a"*64, PROJECT)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            linked = root / "linked"
            linked.symlink_to(PROJECT, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "outside this repository"):
                install("https://fixture.test", "m160-8545bf8ac9", "osx-arm64", "a"*64, linked)
            for url in ("https://token@fixture.test", "https://fixture.test?access_token=secret"):
                with self.assertRaisesRegex(ValueError, "embedded credentials"):
                    install(url, "m160-8545bf8ac9", "osx-arm64", "a"*64, root / "untouched")
                self.assertFalse((root / "untouched").exists())

    def test_cache_parallel_install_and_offline_rollback(self):
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.download import install

        release = ReleaseFixture()
        sha = release.add()
        next_sha = release.add("-r2")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            args = (release.base, release.tag, release.rid, sha, root)
            with ThreadPoolExecutor(max_workers=2) as pool:
                paths = list(pool.map(lambda _: install(*args, fetch=release.fetch), range(2)))
            self.assertEqual(paths[0], paths[1])
            self.assertIn("macos-arm64", paths[0].name)
            self.assertEqual(len(release.calls), 2)
            self.assertTrue(all("/latest/" not in url for url in release.calls))
            newer = install(release.base, release.tag + "-r2", release.rid, next_sha, root,
                            fetch=release.fetch)
            self.assertNotEqual(newer, paths[0])
            self.assertEqual(install(*args, offline=True), paths[0])
            self.assertEqual((root / f"current-{release.rid}").read_text().strip(), paths[0].name)
            (paths[0] / "include/skia.h").write_text("modified")
            with self.assertRaisesRegex(ValueError, "invalid installed file"):
                install(*args, offline=True)

    def test_failed_install_preserves_current(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.download import install

        fixture = ReleaseFixture()
        sha = fixture.add()
        next_sha = fixture.add("-r2", "../outside")
        third_sha = fixture.add("-r3")
        incomplete_sha = fixture.add("-r4", missing_library=True)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = install(fixture.base, fixture.tag, fixture.rid, sha, root, fetch=fixture.fetch)
            pointer = root / f"current-{fixture.rid}"
            with self.assertRaisesRegex(ValueError, "unsafe archive path"):
                install(fixture.base, fixture.tag + "-r2", fixture.rid, next_sha, root, fetch=fixture.fetch)
            with self.assertRaisesRegex(ValueError, "missing package file.*skia.a"):
                install(fixture.base, fixture.tag + "-r4", fixture.rid, incomplete_sha, root, fetch=fixture.fetch)
            self.assertEqual(pointer.read_text().strip(), original.name)
            for data, error in [(None, "cancelled"), (b"wrong bytes", "digest or size")]:
                url = f"{fixture.base}/{fixture.tag}-r3/skia-{fixture.tag}-r3-macos-arm64.tar.gz"
                fixture.files[url] = data
                with self.assertRaisesRegex((ValueError, OSError), error):
                    install(fixture.base, fixture.tag + "-r3", fixture.rid, third_sha, root, fetch=fixture.fetch)
                self.assertEqual(pointer.read_text().strip(), original.name)
            self.assertEqual(list((root / "installed").iterdir()), [original])


class ReleaseFixture:
    base = "https://fixture.test/releases/download"
    tag = "m160-8545bf8ac9"
    rid = "osx-arm64"

    def __init__(self):
        self.files = {}
        self.calls = []

    def fetch(self, url):
        import io

        self.calls.append(url)
        data = self.files[url]
        if data is None:
            raise OSError("download cancelled")
        return io.BytesIO(data)

    def add(self, suffix="", invalid_path=None, missing_library=False):
        import hashlib
        import io
        import json
        from pathlib import Path
        import runpy
        import tarfile

        from scripts.targets import archive_name, load_platforms

        manifest, packages = runpy.run_path(str(Path(__file__).resolve().parents[1]
                                               / "contracts/package/test_contracts.py"))["fixture"]()
        tag = manifest["tag"] = self.tag + suffix
        catalog = load_platforms()
        for rid, asset in manifest["assets"].items():
            asset["name"] = archive_name(tag, catalog[rid])
        info = json.loads(packages[self.rid])
        info["tag"] = tag
        raw = json.dumps(info).encode()
        asset = manifest["assets"][self.rid]
        top = asset["name"].removesuffix(".tar.gz")
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w:gz") as tar:
            content = {f"{top}/{name}": data for name, data in {
                "build-info.json": raw,
                "include/skia.h": b"void draw_example(void);",
                "README.md": b"Build the minimal consumer",
                "examples/minimal/CMakeLists.txt": b"find_package(SkiaFactory REQUIRED)",
                "licenses/LICENSE": b"Fixture license",
                "lib/cmake/SkiaFactory/SkiaFactoryConfig.cmake": b"add_library(SkiaFactory::skia STATIC IMPORTED)",
                "out/Release-macos-arm64/args.gn": b"is_debug=false",
                "out/Release-macos-arm64/defines.txt": b"",
            }.items()}
            if not missing_library:
                content[f"{top}/lib/skia.a"] = b"!<arch>\n"
            if invalid_path:
                content[invalid_path] = b"unexpected"
            for name, data in content.items():
                member = tarfile.TarInfo(name)
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
        binary = payload.getvalue()
        asset.update(size=len(binary), sha256=hashlib.sha256(binary).hexdigest(),
                     build_info_sha256=hashlib.sha256(raw).hexdigest())
        self.files[f"{self.base}/{tag}/{asset['name']}"] = binary
        raw_manifest = json.dumps(manifest).encode()
        self.files[f"{self.base}/{tag}/manifest.json"] = raw_manifest
        return hashlib.sha256(raw_manifest).hexdigest()


class ArchiveTests(unittest.TestCase):
    def test_duplicate_alias_and_link_are_rejected(self):
        import io
        from pathlib import Path
        import tarfile
        from tempfile import TemporaryDirectory

        from tools.download import inspect_archive

        for names, link in ((["root/first", "root/first"], False),
                            (["root/first", "root/FIRST"], False),
                            (["root/link"], True)):
            with self.subTest(names=names), TemporaryDirectory() as directory:
                root = Path(directory)
                archive = root / "test.tar.gz"
                with tarfile.open(archive, "w:gz") as tar:
                    for name in names:
                        item = tarfile.TarInfo(name)
                        if link:
                            item.type = tarfile.SYMTYPE
                            item.linkname = "../../outside"
                            tar.addfile(item)
                        else:
                            item.size = 1
                            tar.addfile(item, io.BytesIO(b"x"))
                with self.assertRaises(ValueError):
                    inspect_archive(archive, "root", root, extracting=True)
