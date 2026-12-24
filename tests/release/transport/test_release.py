from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.release import (
    Asset, Attachment, Candidate, LocalReleaseService, choose_approved, publish,
)


class TransportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.assets = tuple(self.write(name, content) for name, content in (
            ("manifest.json", b"manifest"), ("skia.tar.gz", b"archive")))
        self.candidate = Candidate("factory", "m160-8545bf8ac9", "a" * 64, self.assets)
        self.service = LocalReleaseService()

    def write(self, name, content):
        path = self.root / name
        path.write_bytes(content)
        return Asset.from_file(path)

    def permit(self, candidate=None):
        return self.service.authorize(candidate or self.candidate)

    def test_writes_require_scoped_authorization(self):
        for permit in (None, self.permit(replace(self.candidate, repository="another")),
                       LocalReleaseService().authorize(self.candidate)):
            with self.assertRaises(PermissionError):
                publish(self.service, self.candidate, permit)
        self.assertIsNone(self.service.lookup(self.candidate.repository, self.candidate.tag))
        permission = self.permit()
        result = publish(self.service, self.candidate, permission)
        self.assertEqual(result.status, "published")
        self.assertNotIn(str(self.root), repr(result))
        self.assertNotIn(str(self.root), repr(self.service.events))

    def test_resume_only_matching_partial_draft(self):
        permit = self.permit()
        upload = self.service.upload

        def interrupted(candidate, permit, name, stream):
            upload(candidate, permit, name, stream)
            raise ConnectionError("fixture connection lost after write")

        with patch.object(self.service, "upload", side_effect=interrupted):
            with self.assertRaises(ConnectionError):
                publish(self.service, self.candidate, permit)

        draft = self.service.lookup(self.candidate.repository, self.candidate.tag)
        self.assertEqual(draft.status, "draft")
        self.assertEqual(len(draft.assets), 1)
        self.assertEqual(publish(self.service, self.candidate, permit).status, "published")
        self.assertEqual([event for event in self.service.events if event[0] == "upload"],
                         [("upload", self.candidate.tag, "manifest.json"),
                          ("upload", self.candidate.tag, "skia.tar.gz")])

    def test_refuses_wrong_draft_and_modified_bytes(self):
        wrong = replace(self.candidate, commit="b" * 64)
        self.service.create_draft(wrong, self.permit(wrong))
        with self.assertRaisesRegex(ValueError, "different"):
            publish(self.service, self.candidate, self.permit())
        self.assertFalse(any(event[0] == "upload" for event in self.service.events))

        service = LocalReleaseService()
        permit = service.authorize(self.candidate)
        self.assets[1].path.write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "skia.tar.gz"):
            publish(service, self.candidate, permit)
        self.assertIsNone(service.lookup(self.candidate.repository, self.candidate.tag))

    def test_refuses_same_commit_with_different_inventory(self):
        self.service.create_draft(self.candidate, self.permit())
        substitute = replace(self.candidate, assets=(self.assets[0],))
        with self.assertRaisesRegex(ValueError, "different"):
            publish(self.service, substitute, self.permit(substitute))

    def test_reported_remote_attachment_mismatch_stops_resume(self):
        permit = self.permit()
        draft = self.service.create_draft(self.candidate, permit)
        wrong = Attachment(self.assets[0].name, 1, "b" * 64)
        corrupt = replace(draft, assets=(wrong,))
        with patch.object(self.service, "lookup", return_value=corrupt):
            with self.assertRaisesRegex(ValueError, "differ"):
                publish(self.service, self.candidate, permit)
        self.assertFalse(any(event[0] == "upload" for event in self.service.events))

    def test_immutable_release_and_revert_to_approved_version(self):
        permit = self.permit()
        previous = publish(self.service, self.candidate, permit)
        next_candidate = replace(self.candidate, tag=self.candidate.tag + "-r2")
        current = publish(self.service, next_candidate, self.permit(next_candidate))
        with self.assets[0].path.open("rb") as stream, self.assertRaisesRegex(ValueError, "immutable"):
            self.service.upload(self.candidate, permit, self.assets[0].name, stream)
        with self.assertRaisesRegex(ValueError, "occupied"):
            publish(self.service, self.candidate, permit)
        self.service.withdraw(next_candidate, self.permit(next_candidate))
        chosen = choose_approved(self.service, [current, previous])
        self.assertEqual(chosen, previous)
        self.assertEqual(self.service.lookup(current.repository, current.tag).assets, current.assets)
        self.assertEqual(self.service.read_asset(current.repository, current.tag, "skia.tar.gz"),
                         b"archive")
