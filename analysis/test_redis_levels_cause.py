#!/usr/bin/env python3
"""Unit tests for analysis/redis_levels_cause.py: python3 -I analysis/test_redis_levels_cause.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import redis_levels_cause as c  # noqa: E402


class T(unittest.TestCase):
    def test_fisher_known_value(self):
        # classic tea-tasting table [[3,1],[1,3]]: two-sided p = 34/70
        self.assertAlmostEqual(c.fisher_two_sided(3, 1, 1, 3), 34 / 70)

    def test_fisher_extreme_and_symmetric(self):
        self.assertAlmostEqual(c.fisher_two_sided(5, 0, 0, 5), 2 / 252)
        self.assertAlmostEqual(c.fisher_two_sided(2, 8, 7, 3), c.fisher_two_sided(7, 3, 2, 8))

    def test_fisher_all_equal_is_one(self):
        self.assertAlmostEqual(c.fisher_two_sided(5, 5, 5, 5), 1.0)

    def test_newcombe_ci(self):
        # known value 56/70 - 48/80, checked against the closed-form Wilson bounds computed separately: 0.0524 to 0.3339
        d, lo, hi = c.newcombe_diff_ci(56, 70, 48, 80)
        self.assertAlmostEqual(d, 0.2)
        self.assertAlmostEqual(lo, 0.0524, places=3)
        self.assertAlmostEqual(hi, 0.3339, places=3)

    def test_percentile(self):
        v = [10, 20, 30, 40]
        self.assertAlmostEqual(c.percentile_in_group(v, 0), 0.125)
        self.assertAlmostEqual(c.percentile_in_group(v, 3), 0.875)

    def test_burst_stats(self):
        # 4 bursts of 3 sends, 10 us apart, bursts 20 ms apart
        ts = [b * 20_000_000 + k * 10_000 for b in range(4) for k in range(3)]
        s = c.burst_stats(ts)
        self.assertEqual(s["bursts"], 4)
        self.assertEqual(s["size"], 3)
        self.assertAlmostEqual(s["width_us"], 20.0)
        self.assertAlmostEqual(s["spacing_us"], 10.0)
        self.assertAlmostEqual(s["iv_mean_ms"], 20.0)
        self.assertAlmostEqual(s["iv_sd_ms"], 0.0)

    def test_parse_and_label_report(self):
        text = ("variant rep p50 p99 p999 thr loops_s req_loop gen_c | sends thr offset r1 r2 r_all\n"
                "t1 1 1.2 2.6 4.6 2500.3 200 12.5 0.09 | 4950 1 - 0.98 - 0.98\n"
                "t1 2 1.3 2.9 4.7 2500.3 176 14.2 0.09 | 4950 1 - 0.98 - 0.98\n"
                "t1 3 1.2 2.7 4.6 2500.3 199 12.6 0.09 | 4950 1 - 0.98 - 0.98\n")
        rows = c.label_diag(c.parse_report(text))
        self.assertEqual([r["level"] for r in rows], ["main", "second", "main"])
        self.assertEqual(rows[1]["loops_s"], 176.0)


if __name__ == "__main__":
    unittest.main()
