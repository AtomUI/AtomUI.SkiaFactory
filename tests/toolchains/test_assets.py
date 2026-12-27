import hashlib
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.fetch import obtain
from scripts.workspace import workspace
from scripts.toolchains import prepare_tool


class AssetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.calls = []

    def asset(self, data):
        return {"url": "https://example.test/tool.zip", "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest()}

    def open_data(self, data):
        def open_url(url):
            self.calls.append(url)
            return io.BytesIO(data)
        return open_url

    def test_cold_warm_offline_and_corruption(self):
        asset = self.asset(b"verified")
        with self.assertRaisesRegex(ValueError, "offline"):
            obtain(asset, self.root, offline=True, opener=self.open_data(b"verified"))
        self.assertEqual(self.calls, [])
        with self.assertRaisesRegex(ValueError, "digest"):
            obtain(asset, self.root, opener=self.open_data(b"tampered"))
        self.assertEqual(list(self.root.iterdir()), [])
        result = obtain(asset, self.root, opener=self.open_data(b"verified"))
        self.assertEqual(obtain(asset, self.root, offline=True), result)
        self.assertEqual(result.read_bytes(), b"verified")
        self.assertEqual(len(self.calls), 2)

    def test_transient_status_preserves_frozen_identity(self):
        from unittest.mock import Mock, patch
        from urllib.error import HTTPError

        asset = self.asset(b"verified")
        transient = HTTPError(asset["url"], 503, "unavailable", {}, io.BytesIO())
        opener = Mock(side_effect=[transient, io.BytesIO(b"tampered"), io.BytesIO(b"verified")])
        with patch("scripts.fetch.time.sleep") as delay, self.assertRaisesRegex(ValueError, "digest mismatch"):
            obtain(asset, self.root, opener=opener)
        self.assertEqual([args.args[0] for args in opener.call_args_list], [asset["url"]] * 2)
        delay.assert_called_once_with(2)
        self.assertFalse(list(self.root.iterdir()))

    def test_retry_same_pinned_url_on_transient_dns_failure(self):
        import socket
        from unittest.mock import Mock, patch
        from urllib.error import URLError

        asset = self.asset(b"verified")
        dns = URLError(socket.gaierror("unavailable"))
        opener = Mock(side_effect=[dns, io.BytesIO(b"verified")])
        with patch("scripts.fetch.time.sleep"):
            self.assertEqual(obtain(asset, self.root, opener=opener).read_bytes(), b"verified")
        self.assertEqual([call.args[0] for call in opener.call_args_list], [asset["url"]] * 2)
        with patch("scripts.fetch.time.sleep"), self.assertRaises(URLError):
            fail = Mock(side_effect=dns)
            obtain(self.asset(b"absent"), self.root, opener=fail)
        self.assertEqual(fail.call_count, 4)

    def test_isolated_workspaces_cleanup(self):
        with workspace(self.root, "linux-x64", "Release", "normal") as first:
            with workspace(self.root, "linux-x64", "Release", "normal") as second:
                self.assertNotEqual(first, second)
                (second / "alive").touch()
            self.assertFalse(second.exists())
            self.assertTrue(first.exists())

    def test_preinstalled_cache_and_selected_download(self):
        program = b"#!/bin/sh\necho 1.13.2\n"
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            z.writestr("ninja", program)
        payload = stream.getvalue()
        manifest = {"tools": {"ninja": {"exact": "1.13.2", "binaries": {
            "linux-x64": self.asset(payload),
            "linux-arm64": self.asset(b"other"),
        }}}}
        preinstalled = self.root / "ninja"
        preinstalled.write_bytes(program)
        preinstalled.chmod(0o700)
        cache = self.root / "cache"
        with workspace(self.root, "linux-x64", "Release", "normal") as work:
            result = prepare_tool(manifest, "ninja", cache, work, preinstalled=preinstalled,
                                  host="linux-x64", offline=True)
            self.assertEqual(result["source"], "preinstalled")
        self.assertEqual(self.calls, [])
        preinstalled.write_text("#!/bin/sh\necho 0.0.0\n")
        for expected in ("download", "cache"):
            with workspace(self.root, "linux-x64", "Release", "normal") as work:
                result = prepare_tool(manifest, "ninja", cache, work, preinstalled=preinstalled,
                                      host="linux-x64", opener=self.open_data(payload))
                self.assertEqual(result["source"], expected)
        self.assertEqual(len(self.calls), 1)

    def test_cmake_completion_script_is_not_a_second_binary(self):
        from unittest.mock import patch
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as bundle:
            bundle.writestr("CMake/bin/cmake", "compiler")
            bundle.writestr("CMake/share/bash-completion/completions/cmake", "completion")
        asset = self.asset(data.getvalue())
        policy = {"tools": {"cmake": {"exact": "4.4.5", "binaries": {"linux-x64": asset}}}}
        with patch("scripts.toolchains.shutil.which", return_value=None), \
             patch("scripts.toolchains.inspect_tool", side_effect=lambda path, *args: {"path": str(path)}):
            found = prepare_tool(policy, "cmake", self.root/"cache", self.root,
                                 host="linux-x64", opener=self.open_data(data.getvalue()))
        self.assertEqual(Path(found["path"]).read_text(), "compiler")

    def test_two_writers_publish_same_verified_asset(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        data = b"same bytes"
        asset = self.asset(data)
        started = Barrier(2)

        def opener(url):
            started.wait(timeout=5)
            return io.BytesIO(data)

        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(obtain, asset, self.root, opener=opener) for _ in range(2)]
            paths = [future.result() for future in futures]
        self.assertEqual(paths[0], paths[1])
        self.assertEqual(list(self.root.iterdir()), paths[:1])
        self.assertEqual(paths[0].read_bytes(), data)

    def test_source_patches_applied_in_order_and_failure_is_isolated(self):
        import tarfile

        from scripts.fetch import obtain_skia
        from scripts.resolve import digest, recipe_digest
        from scripts.workspace import prepare_source

        commit = "a" * 40
        dawn = "b" * 40
        original = self.root / "skia.tar.gz"
        with tarfile.open(original, "w:gz") as package:
            files = {
                "include/core/SkMilestone.h": b"#define SK_MILESTONE 160\n",
                "DEPS": f'"third_party/externals/dawn": "https://dawn.googlesource.com/dawn.git@{dawn}",'.encode(),
                "value.txt": b"one\n",
            }
            for name, data in files.items():
                member = tarfile.TarInfo(f"skia-{commit}/{name}")
                member.size = len(data)
                package.addfile(member, io.BytesIO(data))

        patches = []
        for sequence, old, new in ((1, "one", "two"), (2, "two", "three")):
            patch = self.root / f"{sequence}.patch"
            patch.write_text(f"--- a/value.txt\n+++ b/value.txt\n@@ -1 +1 @@\n-{old}\n+{new}\n")
            patches.append({"path": patch.name, "sha256": digest(patch)})
        recipe = self.root / "recipe.json"
        recipe.write_text("{}")
        lock = {
            "commit": commit, "dawn_commit": dawn, "milestone": 160,
            "archive_sha256": digest(original), "archive_url": "https://example.test/source",
            "recipe": "recipe.json", "recipe_file_sha256": digest(recipe),
            "patches": patches,
        }
        lock["recipe_sha256"] = recipe_digest(lock)
        cache = self.root / "cache"
        archive = obtain_skia(lock, cache, opener=self.open_data(original.read_bytes()))
        with workspace(self.root, "linux-x64", "Release", "normal") as work:
            tree = prepare_source(archive, lock, self.root, work)
            self.assertEqual((tree / "value.txt").read_text(), "three\n")
        reversed_lock = dict(lock, patches=patches[::-1])
        reversed_lock["recipe_sha256"] = recipe_digest(reversed_lock)
        with self.assertRaisesRegex(ValueError, "patch application"):
            with workspace(self.root, "linux-x64", "Release", "normal") as work:
                prepare_source(archive, reversed_lock, self.root, work)
        self.assertFalse(work.exists())
        self.assertEqual(obtain_skia(lock, cache, offline=True), archive)
        self.assertEqual(digest(archive), lock["archive_sha256"])
        recipe.write_text('{"changed":true}')
        with workspace(self.root, "linux-x64", "Release", "normal") as work:
            with self.assertRaisesRegex(ValueError, "recipe file digest"):
                prepare_source(archive, lock, self.root, work)
            invalid = dict(lock, recipe=str(recipe), recipe_file_sha256=digest(recipe))
            invalid["recipe_sha256"] = recipe_digest(invalid)
            with self.assertRaisesRegex(ValueError, "recipe path"):
                prepare_source(archive, invalid, self.root, work)

    def test_interruption_preserves_existing_asset(self):
        cached = obtain(self.asset(b"available"), self.root, opener=self.open_data(b"available"))

        class Interrupted(io.BytesIO):
            def read(self, size=-1):
                if self.tell():
                    raise ConnectionError("interrupted transfer")
                return super().read(1)

        asset = self.asset(b"new content")
        with self.assertRaises(ConnectionError):
            obtain(asset, self.root, opener=lambda url: Interrupted(b"new content"))
        self.assertEqual(list(self.root.iterdir()), [cached])
        self.assertEqual(cached.read_bytes(), b"available")
        obtain(asset, self.root, opener=self.open_data(b"new content"))

    def test_llvm_without_resources_is_rejected(self):
        root = self.root / "llvm"
        binary_dir = root / "bin"
        binary_dir.mkdir(parents=True)
        compiler = binary_dir / "clang"
        compiler.write_text(f'#!/bin/sh\ncase "$1" in\n--version) echo "clang version 23.1.5";;\n'
                            f'-print-resource-dir) echo "{root / "resource"}";;\nesac\n')
        compiler.chmod(0o700)
        for component in ("clang++", "llvm-ar", "ld.lld"):
            binary = binary_dir / component
            binary.write_bytes(compiler.read_bytes())
            binary.chmod(0o700)
        manifest = {"tools": {"llvm": {"exact": "23.1.5"}}}
        with self.assertRaisesRegex(ValueError, "resource headers"):
            prepare_tool(manifest, "llvm", self.root / "cache", self.root,
                         preinstalled=compiler, host="linux-x64", offline=True)
        resource = root / "resource/include"
        resource.mkdir(parents=True)
        (resource / "stddef.h").touch()
        headers = root / "include/c++/v1"
        headers.mkdir(parents=True)
        (headers / "vector").touch()
        with self.assertRaisesRegex(ValueError, "runtime libraries"):
            prepare_tool(manifest, "llvm", self.root / "cache", self.root,
                         preinstalled=compiler, host="linux-x64", offline=True)
        (binary_dir / "ld.lld").write_text("#!/bin/sh\necho 'LLD 21.0.0'\n")
        with self.assertRaisesRegex(ValueError, "ld.lld.*version mismatch"):
            prepare_tool(manifest, "llvm", self.root / "cache", self.root,
                         preinstalled=compiler, host="linux-x64", offline=True)

    def test_zip_escape_is_rejected_before_extraction(self):
        from scripts.toolchains import extract_asset

        archive = self.root / "bad.zip"
        destination = self.root / "install"
        destination.mkdir()
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("../escaped", "bad")
        with self.assertRaisesRegex(ValueError, "zip path"):
            extract_asset(archive, archive.name, destination, "ninja")
        self.assertFalse((self.root / "escaped").exists())

    def test_fixed_override_and_inside_workspace_fail(self):
        from scripts.fetch import REPOSITORY

        manifest = {"tools": {"ninja": {"exact": "1.13.2"}}}
        with self.assertRaisesRegex(ValueError, "conflicts with fixed field"):
            prepare_tool(manifest, "ninja", self.root / "cache", self.root,
                         override={"exact": "0.0.0"}, opener=self.open_data(b""))
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            obtain(self.asset(b"test"), REPOSITORY / "cache", opener=self.open_data(b"test"))
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            prepare_tool(manifest, "ninja", self.root / "cache", REPOSITORY)
        self.assertEqual(self.calls, [])

    def test_duplicate_zip_paths_rejected(self):
        from scripts.toolchains import extract_asset

        path = self.root / "duplicate.zip"
        with zipfile.ZipFile(path, "w") as package:
            package.writestr("bin/ninja", "one")
            package.writestr("bin/./ninja", "two")
        destination = self.root / "install"
        destination.mkdir()
        with self.assertRaisesRegex(ValueError, "invalid zip path"):
            extract_asset(path, path.name, destination, "ninja")
        self.assertEqual(list(destination.iterdir()), [])

    def test_llvm_extraction_is_selective_and_checks_free_space(self):
        import shutil
        import subprocess
        import tarfile
        from unittest.mock import patch

        from scripts.toolchains import extract_asset

        if not shutil.which("zstd"):
            self.skipTest("zstd is needed for this archive format")
        source = self.root / "fixture.tar"
        archive = source.with_suffix(".tar.zst")
        with tarfile.open(source, "w") as package:
            files = ["LICENSE.TXT", "bin/clang-23", "bin/clang-format",
                     "include/x86_64-unknown-linux-gnu/c++/v1/__config_site",
                     "lib/clang/23/include/stddef.h", "lib/llvm.so"]
            for path in files:
                member = tarfile.TarInfo(f"LLVM/{path}")
                member.size = 1
                package.addfile(member, io.BytesIO(b"x"))
            alias = tarfile.TarInfo("LLVM/bin/clang")
            alias.type = tarfile.SYMTYPE
            alias.linkname = "clang-23"
            package.addfile(alias)
        # A streaming input keeps the 1 GiB window used by the official LLVM archive
        # even though this fixture has only a few bytes of content.
        subprocess.run(["zstd", "-q", "--long=30", "-o", str(archive)],
                       input=source.read_bytes(), check=True)
        destination = self.root / "install"
        destination.mkdir()
        extract_asset(archive, archive.name, destination, "clang")
        self.assertEqual((destination / "LLVM/bin/clang").read_bytes(), b"x")
        self.assertTrue((destination / "LLVM/LICENSE.TXT").is_file())
        self.assertTrue((destination / "LLVM/lib/clang/23/include/stddef.h").is_file())
        self.assertTrue((destination / "LLVM/include/x86_64-unknown-linux-gnu/c++/v1/__config_site").is_file())
        self.assertFalse((destination / "LLVM/bin/clang-format").exists())
        short = self.root / "too-small"
        short.mkdir()
        with patch("scripts.toolchains.shutil.disk_usage", return_value=shutil._ntuple_diskusage(1, 1, 0)):
            with self.assertRaisesRegex(ValueError, "insufficient disk space"):
                extract_asset(archive, archive.name, short, "clang")

    def test_gn_uses_locked_binary_and_reported_revision_prefix(self):
        from scripts.resolve import digest

        executable = self.root / "gn"
        executable.write_text("#!/bin/sh\necho '2175 (b2afae122eeb)'\n")
        executable.chmod(0o700)
        manifest = {"tools": {"gn": {"source": "skia_revision"}}}
        spec = {"exact": "2175", "revision": "b2afae122eeb6ce09c52d63f67dc53fc517dbdc8",
                "sha256": digest(executable)}
        args = (manifest, "gn", self.root / "cache", self.root)
        result = prepare_tool(*args, preinstalled=executable, override=spec, offline=True)
        self.assertEqual(result["version"], "2175")
        with self.assertRaisesRegex(ValueError, "GN revision"):
            prepare_tool(*args, preinstalled=executable, override=dict(spec, revision="a" * 40), offline=True)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            prepare_tool(*args, preinstalled=executable, override=dict(spec, sha256="a" * 64), offline=True)
