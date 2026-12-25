import copy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import atomvm_changes as changes
from scripts.actions.common import digest, fingerprint, read


class ChangeTests(unittest.TestCase):
    def setUp(self):
        self.old = read("manifests/atomvm/patches.lock.json")
        self.new = copy.deepcopy(self.old)
        self.decision = {"owner":"reviewer", "origin":"port", "reason":"regression",
                         "reproducer":"fixture-before", "regression":"fixture-after", "upstream":"retained"}

    def test_01_replay_requires_exact_bytes_and_audits(self):
        pair=Path("manifests/atomvm")
        self.assertEqual(changes.inspect(pair,pair,replay=True)["mode"],"replay")
        self.new["patches"]["skia"][14]["sha256"]=fingerprint("changed")
        with self.assertRaisesRegex(ValueError,"replay"):
            changes.compare(self.old,self.new,replay=True)
        self.new["patches"]["skia"].reverse()
        self.new["patches"]["skia"].append(dict(path="new.patch",sha256=fingerprint("new"),order=23))
        diff=changes.compare(self.old,self.new,replay=False)
        with self.assertRaises(ValueError):
            changes.authorize_build(diff,{})
        decisions={name:dict(self.decision) for name in diff["changes"]}
        decisions["new.patch"]["origin"]=""
        with self.assertRaises(ValueError):
            changes.authorize_build(diff,decisions)

    def remove(self, number):
        entry=self.new["patches"]["skia"].pop(number-1)
        path=entry["path"]
        self.new["files"].pop("recipe/"+path)
        for selected in self.new["selections"].values():
            if path in selected:
                selected.remove(path)
        diff=changes.compare(self.old,self.new,replay=False)
        return path,diff

    def test_02_partial_absorption_and_gn_context(self):
        path,diff=self.remove(16)
        decision=dict(self.decision,upstream="absorbed",equivalence=["interface"])
        with self.assertRaisesRegex(ValueError,"recorder"):
            changes.authorize_build(diff,{path:decision})
        decision["equivalence"]=sorted(changes.REFUSAL)
        changes.authorize_build(diff,{path:decision})
        self.new=copy.deepcopy(self.old)
        path,diff=self.remove(2)
        with self.assertRaisesRegex(ValueError,"016"):
            changes.authorize_build(diff,{path:decision})
        decision.update(gn_selection=diff["selection_sha256"],**{"016_context":"reviewed"})
        changes.authorize_build(diff,{path:decision})
        self.new["selections"]["gn"].append(path)
        with self.assertRaisesRegex(ValueError,"stale"):
            changes.compare(self.old,self.new,replay=False)

    def test_03_05_new_candidate_does_not_inherit_approval(self):
        self.new["patches"]["skia"][14]["sha256"]=fingerprint("replacement")
        diff=changes.compare(self.old,self.new,replay=False)
        self.assertEqual(diff["mode"],"recipe")
        decisions={name:dict(self.decision,upstream="conflict") for name in diff["changes"]}
        review=changes.authorize_build(diff,decisions)
        with self.assertRaises(ValueError):
            changes.authorize_adoption(diff,review,{})
        evidence={key:dict(candidate=review["candidate"],builder="producer",reviewer="consumer",
                     executed=1,status="passed",regression=True,consumer=True,old_abi=fingerprint(key),
                     abi=fingerprint(key+"-new"),old_input=fingerprint("old"),input_digest=fingerprint("new"),
                     toolchain="fixture",gn_defaults="fixture",rebuilt=True) for key in diff["profiles"]}
        changes.authorize_adoption(diff,review,evidence)
        row=evidence["linux-x64"]
        row["abi"]=row["old_abi"]
        with self.assertRaisesRegex(ValueError,"linux-x64"):
            changes.authorize_adoption(diff,review,evidence)

    def test_04_actual_consumer_checker(self):
        checker=changes.consumer_checker(Path(os.environ["SF_MIRROR"]),self.old["commit"])
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            before=self.old["skia_source"]["commit"]
            after=fingerprint("upgrade fixture")[:40]
            rows=[]
            for key in changes.UPGRADE:
                log=folder/(key+".log")
                log.write_text("controlled observation "+key)
                rows.append(dict(check=key,revision=after,status="passed",exit_code=0,executed=1,
                                 command=["fixture",key],log_sha256=digest(log)))
            self.assertEqual(len(rows),12)
            changes.verify_upgrade(before,after,rows,folder,checker)
            for invalid in (rows[:-1],rows+rows[:1],[dict(rows[0],revision=before),*rows[1:]],
                            [dict(rows[0],status="failed"),*rows[1:]],[dict(rows[0],log_sha256="0"*64),*rows[1:]]):
                with self.assertRaises(ValueError):
                    changes.verify_upgrade(before,after,invalid,folder,checker)
                with self.assertRaises(ValueError):
                    checker(before,after,invalid)
            log.write_text("replaced")
            with self.assertRaises(ValueError):
                changes.verify_upgrade(before,after,rows,folder,checker)
