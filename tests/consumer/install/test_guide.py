from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[3]


class GuideTests(unittest.TestCase):
    def test_consumer_guide_has_pinned_entry(self):
        text = (ROOT / "docs/consumption.md").read_text(encoding="utf-8")
        self.assertIn("python -m tools.download", text)
        self.assertIn("--manifest-sha256", text)

    def test_three_platform_entry_points_and_rollback(self):
        import hashlib
        import io
        import re
        import shlex
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from tools import download

        guide = (ROOT / "docs/consumption.md").read_text(encoding="utf-8")
        command = next(line for line in guide.splitlines() if line.startswith("python -m tools.download "))
        template = shlex.split(command)[3:]
        with TemporaryDirectory() as temp:
            work = Path(temp)
            base = "https://release.example.test/releases/download"
            old, old_hash, old_files = local_release(work / "old", base, "")
            new, new_hash, new_files = local_release(work / "new", base, "-r2")
            files = {**old_files, **new_files}
            asks = []

            def fetch(url):
                asks.append(url)
                return io.BytesIO(files[url])

            def invoke(manifest, sha, rid, *, offline=False):
                params = dict(zip(["<发行下载基础地址>", "<固定标签>", "<RID>", "<可信清单摘要>",
                                   "<仓库外安装根>"], [base, manifest["tag"], rid, sha, str(work / "empty root")]))
                argv = [params.get(arg, arg) for arg in template]
                if offline:
                    argv.append("--offline")
                def local_install(*args, **kw):
                    return install(*args, fetch=fetch, **kw)

                with patch("sys.argv", ["download", *argv]), patch.object(download, "install", local_install):
                    from contextlib import redirect_stdout
                    output = io.StringIO()
                    with redirect_stdout(output):
                        download.main()
                    return Path(output.getvalue().strip())

            install = download.install
            with self.assertRaises(SystemExit):
                with patch("sys.stderr", io.StringIO()) as errors:
                    invoke(old, "f"*64, "osx-arm64")
            self.assertIn("digest", errors.getvalue())
            with self.assertRaises(SystemExit):
                with patch("sys.stderr", io.StringIO()) as errors:
                    invoke(old, old_hash, "osx-arm32")
            self.assertIn("requested version and RID", errors.getvalue())
            for rid, sample in (("osx-arm64", "CMakeLists.txt"), ("ios", "Demo.xcodeproj/project.pbxproj"),
                                ("browser-wasm-emscripten-6.0.3", "build.sh")):
                original = invoke(old, old_hash, rid)
                entry = original / "examples/minimal" / sample
                self.assertTrue(entry.is_file())
                old_sample = hashlib.sha256(entry.read_bytes()).hexdigest()
                self.assertIn("Expected example", (original / "README.md").read_text())
                newer = invoke(new, new_hash, rid)
                self.assertNotEqual(original, newer)
                calls = len(asks)
                self.assertEqual(invoke(old, old_hash, rid, offline=True), original)
                self.assertEqual(len(asks), calls)
                self.assertEqual(hashlib.sha256(entry.read_bytes()).hexdigest(), old_sample)
                pointer = original.parent.parent / f"current-{rid}"
                self.assertEqual(pointer.read_text().strip(), original.name)
            self.assertTrue(all(re.search(r"/m160-8545bf8ac9(?:-r2)?/", url) for url in asks))


def local_release(root, base, revision):
    from hashlib import sha256
    from io import BytesIO
    import json
    import runpy
    import tarfile
    from scripts.assemble import assemble, output_files
    from scripts.package import readme

    root.mkdir()
    fixture = runpy.run_path(str(ROOT / "tests/release/catalog/test_assemble.py"))["fixture"]
    identity, records = fixture(root)
    tag = identity["tag"]
    identity["tag"] += revision
    for archive in list(root.glob("*.tar.gz")):
        old_sha = sha256(archive.read_bytes()).hexdigest()
        name = archive.name.replace(tag, identity["tag"], 1)
        top = name.removesuffix(".tar.gz")
        with tarfile.open(archive, "r:gz") as tar:
            content = {m.name.split("/", 1)[1]: tar.extractfile(m).read() for m in tar if m.isfile()}
        info = json.loads(content["build-info.json"])
        info["tag"] = identity["tag"]
        raw = json.dumps(info).encode()
        content["build-info.json"] = raw
        content["README.md"] = readme(info, "Expected example exit code 0.").encode()
        if info["rid"] == "ios":
            content["examples/minimal/Demo.xcodeproj/project.pbxproj"] = b"// sample fixture"
        elif info["rid"].startswith("browser-"):
            content["examples/minimal/build.sh"] = b"#!/bin/sh\nexit 0\n"
            content["examples/minimal/index.html"] = b"<title>Fixture</title>"
        else:
            content["examples/minimal/CMakeLists.txt"] = (ROOT / "scripts/templates/CMakeLists.txt.in").read_bytes()
        archive.unlink()
        archive = root / name
        with tarfile.open(archive, "w:gz") as tar:
            for path, data in content.items():
                member = tarfile.TarInfo(f"{top}/{path}")
                member.size = len(data)
                tar.addfile(member, BytesIO(data))
        new_sha = sha256(archive.read_bytes()).hexdigest()
        for row in records:
            if row["archive_sha256"] == old_sha:
                row["archive_sha256"] = new_sha
                row["evidence"]["build_info_sha256"] = sha256(raw).hexdigest()
    manifest = assemble(root, identity, records)
    outputs = output_files(manifest, base)
    prefix = f"{base}/{identity['tag']}/"
    files = {prefix + p.name: p.read_bytes() for p in root.glob("*.tar.gz")}
    files[prefix + "manifest.json"] = outputs["manifest.json"].encode()
    return manifest, sha256(files[prefix + "manifest.json"]).hexdigest(), files
