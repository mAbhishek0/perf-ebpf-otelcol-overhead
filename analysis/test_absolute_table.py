#!/usr/bin/env python3
"""Unit tests for analysis/absolute_table.py: python3 -I analysis/test_absolute_table.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import absolute_table as t  # noqa: E402


class T(unittest.TestCase):
    def test_requests_fio_uses_total_ios(self):
        self.assertEqual(t.requests_in_window({"fio_total_ios": "540000", "throughput": "1", "steady_s": "1"}, "fio"), 540000.0)

    def test_requests_other_uses_rate_times_window(self):
        self.assertEqual(t.requests_in_window({"throughput": "5000", "steady_s": "120"}, "nginx"), 600000.0)

    def test_beyond(self):
        self.assertAlmostEqual(t.beyond(600000, 0.999), 600.0)


if __name__ == "__main__":
    unittest.main()
