"""Tests for static port inspection. Never evaluate CMake in the importer."""
import unittest

from scripts.atomvm_patches import github_port


class StaticPortTests(unittest.TestCase):
    def test_only_literal_patch_order(self):
        port = """vcpkg_from_github(
            OUT_SOURCE_PATH SOURCE_PATH
            REPO google/skia REF %s SHA512 %s
            PATCHES
            patches/002-graphite.patch # patches/not-active.patch
            patches/016-graphite-refuse-inline-compile.patch
        )""" % ("1" * 40, "2" * 128)
        args, files = github_port(port, "skia")
        self.assertEqual(args["REPO"], "google/skia")
        self.assertEqual(files, ["patches/002-graphite.patch",
                                 "patches/016-graphite-refuse-inline-compile.patch"])
        for invalid in ("../outside.patch", "patches/../bad.patch", "${EXTRA_PATCHES}",
                        "patches/002-graphite.patch", "patches/a.patch\nif(FOO)"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                github_port(port.replace(files[1], invalid), "skia")
        for invalid in ("if(TRUE)\n" + port + "\nendif()", port + "\n" + port,
                        port.replace("REF", "REF unknown REF")):
            with self.assertRaises(ValueError):
                github_port(invalid, "skia")
