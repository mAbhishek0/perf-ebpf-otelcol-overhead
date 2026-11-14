#!/usr/bin/env python3
"""Unit tests for analysis/wilcoxon_blocks.py: python3 -I analysis/test_wilcoxon_blocks.py"""
import csv
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wilcoxon_blocks as w  # noqa: E402


def rows(a, b, metric="m"):
    out = [{"role": r, metric: str(v)} for r, v in zip(("A1", "A2"), a)]
    return out + [{"role": f"B{i + 1}", metric: str(v)} for i, v in enumerate(b)]


class T(unittest.TestCase):
    def test_min_p(self):
        self.assertAlmostEqual(w.min_p(6), 1 / 32)

    def test_bh_needs_60_of_96(self):
        # BH rejects the k-th smallest p if p <= k/m * alpha: 1/32 <= k * 0.05 / 96 -> k >= 60
        self.assertEqual(w.min_rejectable_count(96, 6), 60)

    def test_cell_all_up(self):
        r = w.cell_test(rows([10, 10], [11, 12, 13, 14, 15, 16]), "m")
        self.assertAlmostEqual(r["p"], 1 / 32)
        self.assertEqual((r["n_pos"], r["n_neg"]), (6, 0))
        self.assertAlmostEqual(r["overhead_pct"], 35.0)

    def test_nginx_block1_matches_committed(self):
        # (committed CSV holds 6 significant digits, so compare to 6 places)
        # block 1 of nginx must reproduce analysis/results/nginx_L_cell_stats.csv exactly
        path = os.path.join(w.ROOT, "analysis", "results", "nginx_L_cell_stats.csv")
        with open(path, encoding="utf-8") as f:
            ref = {(r["mechanism"], r["scope"], r["level"], r["metric"]): r
                   for r in csv.DictReader(l for l in f if not l.startswith("#"))}
        got = w.family("nginx", 1)
        self.assertEqual(len(got), 96)
        for g in got:
            r = ref[(g["mechanism"], g["scope"], g["level"], g["metric"])]
            self.assertAlmostEqual(g["p"], float(r["p"]), places=6)
            self.assertAlmostEqual(g["q_bh"], float(r["q_bh"]), places=6)


if __name__ == "__main__":
    unittest.main()
