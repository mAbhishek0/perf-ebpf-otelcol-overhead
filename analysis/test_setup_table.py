#!/usr/bin/env python3
"""Unit tests for analysis/setup_table.py: python3 -I analysis/test_setup_table.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import setup_table as s  # noqa: E402


class T(unittest.TestCase):
    def test_parse_env(self):
        self.assertEqual(s.parse_env("KERNEL='7.0.0-43-generic'\nX='a b'\n# c\n"),
                         {"KERNEL": "7.0.0-43-generic", "X": "a b"})

    def test_parse_env_trailing_spaces_kept_then_stripped(self):
        self.assertEqual(s.parse_env("M='INTEL SSD   '\n"), {"M": "INTEL SSD"})

    def test_distinct(self):
        d = s.distinct([{"KERNEL": "a"}, {"KERNEL": "a"}, {"KERNEL": "b", "X": "1"}])
        self.assertEqual(d["KERNEL"], {"a": 2, "b": 1})
        self.assertEqual(d["X"], {"1": 1})


if __name__ == "__main__":
    unittest.main()
