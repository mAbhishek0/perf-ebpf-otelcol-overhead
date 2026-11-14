#!/usr/bin/env python3
"""Unit tests for analysis/outputs.py: python3 -I analysis/test_outputs.py"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outputs as o  # noqa: E402


class T(unittest.TestCase):
    def test_strip_commit(self):
        t = "# generated at harness commit abc123\n# python 3.14\nx,y\n"
        self.assertEqual(o.strip_commit(t), "# python 3.14\nx,y")

    def test_write_then_check_equal_ignoring_commit(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.csv")
            o.write_or_check(p, "# harness commit aaa\nx\n", check=False)
            o.write_or_check(p, "# harness commit bbb\nx\n", check=True)  # no exit

    def test_check_detects_difference(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.csv")
            o.write_or_check(p, "# harness commit aaa\nx\n", check=False)
            with self.assertRaises(SystemExit) as cm:
                o.write_or_check(p, "# harness commit aaa\ny\n", check=True)
            self.assertNotEqual(cm.exception.code, 0)

    def test_to_csv(self):
        self.assertEqual(o.to_csv([{"a": 1.23456789, "b": "x"}], ["a", "b"]), "a,b\n1.23457,x\n")

    def test_csv_path_and_units(self):
        self.assertEqual(o.csv_path("fio", "perf", 2), "fio/perf/results-block2/fio_perf.csv")
        self.assertEqual(o.WORKLOADS["fio"][2], "IOPS")


if __name__ == "__main__":
    unittest.main()
