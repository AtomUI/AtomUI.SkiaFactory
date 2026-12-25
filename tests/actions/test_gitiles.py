"""Reproduce Gitiles serving the same source with different tar timestamps."""

import hashlib
import io
import tarfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts import fetch


def archive(mtime, content=b"source", mode=0o644, link="file", name="file"):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz", format=tarfile.PAX_FORMAT) as tar:
        item = tarfile.TarInfo(name)
        item.mode, item.size, item.mtime = mode, len(content), mtime
        tar.addfile(item, io.BytesIO(content))
        symlink = tarfile.TarInfo("symlink")
        symlink.type, symlink.linkname = tarfile.SYMTYPE, link
        tar.addfile(symlink)
    return data.getvalue()


class GitilesTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.original = archive(123.456)
        target = io.BytesIO()
        fetch.canonical_gitiles_tar(io.BytesIO(self.original), target)
        revision = "a" * 40
        self.asset = {
            "url": f"https://skia.googlesource.com/third_party/test/+archive/{revision}.tar.gz",
            "revision": revision,
            "archive_format": "gitiles-tar",
            "sha256": hashlib.sha256(target.getvalue()).hexdigest(),
        }

    def test_different_timestamps_produce_one_verified_archive(self):
        new = archive(999.999)
        self.assertNotEqual(self.original, new)
        first = fetch.obtain(self.asset, self.root, opener=lambda _: io.BytesIO(new))
        self.assertEqual(fetch.obtain(self.asset, self.root, offline=True), first)
        with tarfile.open(first, "r:") as tar:
            self.assertEqual(tar.getmember("file").mtime, 0)
            self.assertEqual(tar.extractfile("file").read(), b"source")
            self.assertEqual(tar.getmember("symlink").linkname, "file")

    def test_changed_content_path_mode_or_link_stops_before_install(self):
        for change in ({"content": b"changed"}, {"name": "renamed"}, {"mode": 0o755}, {"link": "other"}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "digest mismatch"):
                fetch.obtain(self.asset, self.root, opener=lambda _, opts=change: io.BytesIO(archive(123.456, **opts)))
            self.assertFalse(list(self.root.iterdir()))

    def test_revision_mismatch_and_other_archives_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "revision"):
            fetch.obtain({**self.asset, "revision": "b" * 40}, self.root, opener=lambda _: io.BytesIO(self.original))
        raw = {key: item for key, item in self.asset.items() if key != "archive_format"}
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            fetch.obtain(raw, self.root, opener=lambda _: io.BytesIO(self.original))
