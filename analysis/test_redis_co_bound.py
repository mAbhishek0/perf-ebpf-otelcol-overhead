#!/usr/bin/env python3
"""Unit tests for analysis/redis_co_bound.py: python3 -I analysis/test_redis_co_bound.py"""
import json
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import redis_co_bound as cb  # noqa: E402

FIX = os.path.join(HERE, "tests", "fixtures", "memtier_perf_narrow_E4_B1.json")


class T(unittest.TestCase):
    def test_percentile_rule(self):
        # 100 samples: p99 is the 99th, p999 rounds 99.9 + 0.5 -> 100th
        p = cb.weighted_percentiles([(1.0, 98), (5.0, 1), (9.0, 1)])
        self.assertEqual(p, {"p99": 5.0, "p999": 9.0})

    def test_bound1_adds_v_minus_kI_down_to_I(self):
        out = cb.bound1_pairs([(1.0, 10), (7.0, 3)], 2.0)
        self.assertEqual(sorted(out), [(1.0, 10), (3.0, 3), (5.0, 3), (7.0, 3)])  # 5, 3; not 1 (< I)
        self.assertEqual(sorted(cb.bound1_pairs([(6.0, 2)], 2.0)), [(2.0, 2), (4.0, 2), (6.0, 2)])  # down to I

    def test_bound1_identity_when_nothing_above_I(self):
        pairs = [(0.5, 5), (1.0, 5)]
        self.assertEqual(cb.bound1_pairs(pairs, 20.0), pairs)

    def test_bound2_identity_for_n1(self):
        pairs = [(1.0, 50), (3.0, 50)]
        self.assertEqual(cb.bound2_percentiles(pairs, 1, random.Random(1)), cb.weighted_percentiles(pairs))

    def test_bound2_constant_distribution(self):
        # every latency 2.0: the corrected latency is 2.0 * j, so the maximum is 2.0 * n
        pairs = [(2.0, 1000)]
        p = cb.bound2_percentiles(pairs, 8, random.Random(7), m=20000)
        self.assertEqual(p["p999"], 16.0)
        self.assertEqual(p["p99"], 16.0)

    def test_bound2_seeded_and_not_below_original(self):
        pairs = [(1.0, 900), (2.0, 90), (9.0, 10)]
        a = cb.bound2_percentiles(pairs, 4, random.Random("x"), m=5000)
        b = cb.bound2_percentiles(pairs, 4, random.Random("x"), m=5000)
        self.assertEqual(a, b)
        o = cb.weighted_percentiles(pairs)
        self.assertGreaterEqual(a["p99"], o["p99"])

    def test_guard(self):
        ts = {str(s): {"Count": 100} for s in range(121)}
        self.assertEqual(cb.guard(ts, 100.0), (0, 100, False))

    def test_guard_flags_large_shortfall(self):
        ts = {str(s): {"Count": 100} for s in range(121)}
        ts["3"]["Count"] = 0
        self.assertTrue(cb.guard(ts, 100.0)[2])

    def test_real_run_original_matches_memtier(self):
        r = cb.analyse_run(("fixture", FIX, 20000.0))
        with open(FIX) as f:
            pl = json.load(f)["ALL STATS"]["Totals"]["Percentile Latencies"]
        self.assertAlmostEqual(r["orig_p99"], pl["p99.00"], delta=5e-4)
        self.assertAlmostEqual(r["orig_p999"], pl["p99.90"], delta=5e-4)
        self.assertGreaterEqual(r["b1_p99"], r["orig_p99"])
        self.assertGreaterEqual(r["b2_p99"], r["orig_p99"])
        self.assertFalse(r["flagged"])
        again = cb.analyse_run(("fixture", FIX, 20000.0))
        self.assertEqual(r, again)  # seeded: identical


if __name__ == "__main__":
    unittest.main()
