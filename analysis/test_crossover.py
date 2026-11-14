#!/usr/bin/env python3
"""Unit tests for analysis/crossover.py: python3 -I analysis/test_crossover.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crossover as c  # noqa: E402


class T(unittest.TestCase):
    def test_ols_exact_line(self):
        a, b, r2 = c.ols([1, 2, 3, 4], [3, 5, 7, 9])
        self.assertAlmostEqual(a, 1.0)
        self.assertAlmostEqual(b, 2.0)
        self.assertAlmostEqual(r2, 1.0)

    def test_ols_constant_x_is_na(self):
        self.assertEqual(c.ols([5.0, 5.0, 5.0], [1, 2, 3]), (None, None, None))
        self.assertEqual(c.ols([1e6, 1e6 + 1e-9, 1e6], [1, 2, 3]), (None, None, None))
        self.assertEqual(c.na(None, 1e9), "NA")
        self.assertEqual(c.na(2.0, 1000), 2000.0)

    def test_crossover_none(self):
        self.assertEqual(c.crossover([5000, 10000], [0.2, 0.4], [0.1, 0.3], "perf", "eBPF"),
                         "perf higher at every tested rate")

    def test_crossover_interpolated_log2(self):
        # difference +0.1 at 10000 and -0.1 at 40000 -> midpoint in log2 = 20000
        self.assertEqual(c.crossover([10000, 40000], [0.3, 0.3], [0.2, 0.4], "perf", "eBPF"),
                         "≈ 20000, between 10000 and 40000")

    def test_crossover_zero_difference(self):
        self.assertEqual(c.crossover([1, 2, 4], [0.2, 0.1, 0.3], [0.1, 0.1, 0.2], "a", "b"), "equal at 2")

    def test_crossover_never_empty(self):
        # a NaN difference is neither positive, negative nor zero: no sign change can be found
        nan = float("nan")
        self.assertEqual(c.crossover([1, 2, 4], [0.2, nan, 0.3], [0.1, 0.1, 0.2], "a", "b"), "no sign change")

    def test_keep_fit_rule(self):
        self.assertTrue(c.keep_fit(2.0, 0.97))
        self.assertTrue(c.keep_fit(2.0, 0.9))
        self.assertFalse(c.keep_fit(2.0, 0.60))
        self.assertFalse(c.keep_fit(-2.0, 0.99))
        self.assertFalse(c.keep_fit(None, None))

    def test_crossover_noise_rule(self):
        # flips sign, but the largest difference is 0.02 cores: not reported
        self.assertEqual(c.crossover([1, 2, 4], [0.01, 0.03, 0.01], [0.02, 0.01, 0.02], "a", "b"), c.NOISE_TEXT)
        # same shape at 0.1 cores: reported
        self.assertNotEqual(c.crossover([1, 2, 4], [0.1, 0.3, 0.1], [0.2, 0.1, 0.2], "a", "b"), c.NOISE_TEXT)

    def test_fmt_no_negative_zero(self):
        self.assertEqual(c.fmt(-0.0001, ".3f"), "0.000")
        self.assertEqual(c.fmt(-0.011, ".3f"), "-0.011")
        self.assertEqual(c.fmt("NA", ".3f"), "NA")

    def test_threshold(self):
        rows = [{"mechanism": "perf", "scope": "wide", "metric": "workload_cpu_cores", "rate_target": str(r),
                 "est_pct": str(e), "verdict": v}
                for r, e, v in ((5000, 3.0, "effect"), (10000, 6.0, "no detectable effect"),
                                (20000, 7.0, "effect"), (40000, 9.0, "effect"))]
        self.assertEqual(c.threshold_rate(rows, "perf", "wide"), "20000")
        rows[0]["est_pct"] = "5.0"
        self.assertEqual(c.threshold_rate(rows, "perf", "wide"), "<= 5000")
        for r in rows:
            r["verdict"] = "no detectable effect"
        self.assertEqual(c.threshold_rate(rows, "perf", "wide"), "not reached within the tested range")


if __name__ == "__main__":
    unittest.main()
