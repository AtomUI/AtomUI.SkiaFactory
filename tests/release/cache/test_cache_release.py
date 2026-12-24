from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest

from exercise import CacheExercise


class CacheReleaseTests(unittest.TestCase):
    def setUp(self):
        root = os.environ.get("SKIAFACTORY_VCPKG_ROOT")
        if not root:
            self.fail("Set SKIAFACTORY_VCPKG_ROOT to the locked vcpkg installation")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.exercise = CacheExercise(Path(temp.name), Path(root))

    def test_single_variant_release_restores_into_an_empty_tree(self):
        edition = self.exercise.publish(1)
        self.assertIn("-linux-x64-r1", edition.release.tag)
        self.assertTrue(all(not item.name.endswith(".tar.gz") for item in edition.release.assets))
        self.assertEqual(self.exercise.restore(edition, "first"), b"// baseline 1\n")

    def test_requires_approval_and_rolls_back_matching_recipe(self):
        previous = self.exercise.publish(1)
        current = self.exercise.publish(2)
        self.assertEqual(self.exercise.restore(current, "new"), b"// baseline 2\n")
        with self.assertRaisesRegex(ValueError, "approved cache identity"):
            self.exercise.restore(current, "unapproved", approved=False)
        self.exercise.withdraw(current)
        restored = self.exercise.rollback([current, previous])
        self.assertEqual(restored.release.tag, previous.release.tag)
        self.assertEqual(restored.identity["identity"]["recipe_commit"], previous.identity["identity"]["recipe_commit"])
        self.assertEqual(restored.approval, previous.approval)
        with self.assertRaisesRegex(ValueError, "different releases"):
            self.exercise.restore(replace(restored, identity=current.identity), "wrong-recipe")
        self.assertEqual(self.exercise.restore(restored, "rollback"), b"// baseline 1\n")
        self.assertTrue(self.exercise.last_binary_source.endswith(",read"))
        with self.assertRaises(ValueError):
            self.exercise.rollback([current])
