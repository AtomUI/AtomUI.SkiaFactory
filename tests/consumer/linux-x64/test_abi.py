import unittest

from audit_abi import requirements


class AbiTests(unittest.TestCase):
    def test_version_needs_only(self):
        raw = """
Version definition section '.gnu.version_d' contains 1 entry:
  000000: Rev: 1 Flags: none Index: 1 Cnt: 1 Name: GLIBC_2.39
Version needs section '.gnu.version_r' contains 1 entry:
  000000: Version: 1 File: libc.so.6 Cnt: 2
  0x0010:   Name: GLIBC_2.34 Flags: none Version: 3
  0x0020:   Name: GLIBC_2.3 Flags: none Version: 2
"""
        self.assertEqual(requirements(raw), {"GLIBC_2.34", "GLIBC_2.3"})
