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

    def test_table_rows(self):
        envs = [{"K": "a", "H": "x", "W": "1", "ONLY": "q", "L": "0"},
                {"K": "b", "H": "x", "W": "2", "L": "0"},
                {"K": "a", "H": "x", "W": "3", "L": "0"}]
        old = s.BY_DESIGN
        s.BY_DESIGN = ("W", "L")
        try:
            rows = "\n".join(s.table_rows(envs))
        finally:
            s.BY_DESIGN = old
        self.assertIn("| K | `a` (2); `b` (1) | VARIES |", rows)
        self.assertIn("| H | `x` (3) |  |", rows)
        self.assertIn("| W | 3 distinct (not listed) | differs by design |", rows)
        self.assertIn("| L | `0` (3) | differs by design; one value |", rows)
        self.assertIn("| ONLY | `q` (1) | present in 1 of 3 (absent in 2) |", rows)


if __name__ == "__main__":
    unittest.main()
