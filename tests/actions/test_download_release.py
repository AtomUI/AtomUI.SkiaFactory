"""A successful single selection is downloadable without elevating the compiler."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from scripts.actions import download_release as downloads
from scripts.actions.common import digest


class ReleaseSelectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sha = "a"*64
        self.lock_ref = "3/42/"+"b"*64
        self.index_ref = "3/43/"+"c"*64
        self.key = "linux-x64"
        self.archive = self.root / self.key / "skia-m160-8545bf8ac9-linux-x64.tar.gz"
        self.archive.parent.mkdir()
        self.archive.write_bytes(b"exact original package")
        self.item = {"key":self.key,"targets":[self.key],"ref":"3/44/"+"e"*64,"sha256":digest(self.archive)}
        self.inputs = {
            "index":{"producer":self.sha,"lock":self.lock_ref,"packages":[self.item],"missing":[]},
            "lock":{"revision":1,"tag":"m160-8545bf8ac9"},
            "package":dict(self.item,producer=self.sha,lock=self.lock_ref,
                           name=self.archive.name,size=self.archive.stat().st_size),
        }

    def collect(self, selection):
        with patch.object(downloads.artifacts,"fetch",side_effect=lambda _,kind,*args:self.inputs[kind]), \
             patch.object(downloads,"commit",return_value=self.sha), \
             patch.object(downloads.matrix,"batch",return_value=self.inputs["lock"]):
            return downloads.collect(self.root,"platform",selection,self.index_ref,"3")

    def test_single_and_partial(self):
        self.assertEqual(self.collect(self.key),[self.archive])
        for selection in ("linux","all","linux-arm64"):
            with self.assertRaisesRegex(ValueError,"selection mismatch"):
                self.collect(selection)
        self.inputs["index"]["missing"]=["linux-arm64"]
        with self.assertRaisesRegex(ValueError,"incomplete"):
            self.collect(self.key)

    def test_changed_archives_and_cross_run_refs(self):
        self.archive.write_bytes(b"EXACT original package")
        with self.assertRaisesRegex(ValueError,"bad archive"):
            self.collect(self.key)
        self.item["ref"]="44/55/"+"b"*64
        with self.assertRaisesRegex(ValueError,"another run"):
            self.collect(self.key)

    def test_no_writes_on_branch_or_push(self):
        for event, ref in (("workflow_dispatch","refs/heads/feature"),("push","refs/heads/main")):
            with patch.dict(os.environ,GITHUB_EVENT_NAME=event,GITHUB_REF=ref,GITHUB_RUN_ID="3",
                            GITHUB_REPOSITORY="example/project"), \
                 patch.object(downloads.artifacts,"api",return_value={"default_branch":"main"}), \
                 patch.object(downloads.release,"publish") as send:
                with self.assertRaisesRegex(ValueError,"default-branch"):
                    downloads.publish([self.archive],"platform-linux-x64")
                send.assert_not_called()

    def test_draft_visibility_delay_never_repeats_creation(self):
        from scripts.release import Asset, Candidate, Release

        candidate = Candidate("example/project", "build-linux-3",self.sha,(Asset.from_file(self.archive),))
        transport = downloads.channel.GitHub(candidate,"draft")
        visible = Release(*candidate.identity)
        with patch.object(downloads.channel,"gh") as gh, \
             patch.object(downloads.channel.time,"sleep") as sleep, \
             patch.object(transport,"lookup",side_effect=[None,None,visible]) as lookup:
            self.assertEqual(transport.create_draft(candidate,transport.permit),visible)
            self.assertEqual(lookup.call_count,3)
            self.assertEqual(sleep.call_count,2)
            gh.assert_called_once()
