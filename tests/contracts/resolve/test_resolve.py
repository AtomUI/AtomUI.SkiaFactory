import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from scripts.resolve import resolve_ref, unique_fields, verify_archive


class SourceTests(unittest.TestCase):
    def test_aliases_resolve_once(self):
        commit = "a" * 40
        refs = {"refs/heads/chrome/m160": commit, "refs/tags/demo": commit}
        for ref in ("160", "chrome/m160", "demo", commit):
            self.assertEqual(resolve_ref(ref, refs), commit)
        refs["refs/heads/demo"] = "b" * 40
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            resolve_ref("demo", refs)

    def test_duplicate_lock_fields_fail(self):
        with self.assertRaisesRegex(ValueError, "duplicate JSON field"):
            json.loads('{"recipe":{"sha":"a","sha":"b"}}', object_pairs_hook=unique_fields)

    def test_archive_digest_milestone_and_dawn(self):
        commit = "a" * 40
        dawn = "b" * 40
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.tar.gz"
            with tarfile.open(path, "w:gz") as archive:
                for name, data in {
                    "include/core/SkMilestone.h": b"#define SK_MILESTONE 160\n",
                    "DEPS": f'"third_party/externals/dawn": "https://dawn.googlesource.com/dawn.git@{dawn}",'.encode(),
                }.items():
                    member = tarfile.TarInfo(f"skia-{commit}/{name}")
                    member.size = len(data)
                    archive.addfile(member, io.BytesIO(data))
            lock = {"commit": commit, "milestone": 160, "archive_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "dawn_commit": dawn}
            verify_archive(path, lock)
            with self.assertRaisesRegex(ValueError, "Dawn"):
                verify_archive(path, {k: v for k, v in lock.items() if k != "dawn_commit"})
            for field, value, diagnostic in [
                ("archive_sha256", "c" * 64, "digest"),
                ("milestone", 161, "milestone"),
                ("dawn_commit", "c" * 40, "Dawn"),
                ("dawn_commit", None, "Dawn"),
            ]:
                with self.assertRaisesRegex(ValueError, diagnostic):
                    verify_archive(path, dict(lock, **{field: value}))

    def test_freeze_validates_local_inputs_and_binds_patch_order(self):
        from unittest.mock import patch
        from scripts.resolve import freeze, recipe_digest

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = ["recipe.json", "first.patch", "second.patch"]
            for name in paths:
                (root / name).write_text(name)
            expected = [hashlib.sha256((root / name).read_bytes()).hexdigest() for name in paths]
            lock = {
                "repository": "https://github.com/google/skia.git", "schema_version": 1,
                "commit": "a" * 40, "milestone": 160, "recipe": paths[0],
                "purpose": "development_reference", "dawn_commit": "d" * 40,
                "recipe_file_sha256": expected[0],
                "archive_url": "https://codeload.github.com/google/skia/tar.gz/" + "a" * 40,
                "patches": [{"path": name, "sha256": fingerprint}
                            for name, fingerprint in zip(paths[1:], expected[1:])],
            }
            lock["recipe_sha256"] = recipe_digest(lock)
            with patch("scripts.resolve.verify_archive"):
                inputs = (root / "archive", root, "b" * 64)
                original = freeze(lock, *inputs)
                self.assertEqual(freeze(original, *inputs), original)
                for missing in ("builder_commit", "resolver_sha256"):
                    truncated = {key: value for key, value in original.items() if key != missing}
                    with self.assertRaisesRegex(ValueError, "frozen"):
                        freeze(truncated, *inputs)
                with self.assertRaises(ValueError):
                    freeze(dict(lock, schema_version=True), *inputs)
                with self.assertRaisesRegex(ValueError, "frozen"):
                    freeze({k: v for k, v in lock.items() if k != "purpose"}, *inputs)
                for bad in (dict(lock, patches=lock["patches"][::-1]),
                            dict(lock, archive_url="https://example.test/archive"),
                            dict(original, builder_commit="c" * 64),
                            dict(original, resolver_sha256="c" * 64)):
                    with self.assertRaises(ValueError):
                        freeze(bad, *inputs)
                with self.assertRaisesRegex(ValueError, "milestone"):
                    freeze(lock, *inputs, {"refs/heads/chrome/m161": "a" * 40}, "161")
                with self.assertRaisesRegex(ValueError, "frozen commit"):
                    freeze(lock, *inputs, {"refs/heads/chrome/m160": "c" * 40}, "160")
                with self.assertRaisesRegex(ValueError, "builder commit"):
                    freeze(lock, *inputs[:2], "")
                (root / paths[1]).write_text("changed patch")
                with self.assertRaisesRegex(ValueError, "patch digest"):
                    freeze(lock, *inputs)
