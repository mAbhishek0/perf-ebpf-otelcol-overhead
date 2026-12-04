#!/usr/bin/env python3
"""Unit tests for analysis/collector_e3_check.py: python3 -I analysis/test_collector_e3_check.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collector_e3_check as c  # noqa: E402


def row(role, p99, t=0.0):
    return {"role": role, "traced": "1" if role.startswith("B") else "0", "p99_ms": str(p99), "t_start": str(t)}


class T(unittest.TestCase):
    def test_spearman_perfect_and_inverse(self):
        self.assertAlmostEqual(c.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(c.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)

    def test_spearman_constant_is_none(self):
        self.assertIsNone(c.spearman([1, 1, 1, 1], [1, 2, 3, 4]))

    def test_spearman_ties(self):
        # x has a tie; hand value: ranks x = 1.5,1.5,3,4 ; y = 1,2,3,4
        r = c.spearman([1, 1, 2, 3], [1, 2, 3, 4])
        self.assertAlmostEqual(r, 0.9486832980505138)

    def test_cell_summary(self):
        rows = [row("A1", 2.8), row("A2", 3.0)] + [row(f"B{i}", v) for i, v in enumerate([3, 3, 3, 4, 5, 6], 1)]
        s = c.cell_summary(rows)
        self.assertAlmostEqual(s["A_mean"], 2.9)
        self.assertAlmostEqual(s["B_median"], 3.5)
        self.assertAlmostEqual(s["ratio"], 3.5 / 2.9)

    def test_add_position_orders_by_time(self):
        rows = [row("A1", 1, 30.0), row("B1", 1, 10.0), row("B2", 1, 20.0)]
        c.add_position(rows)
        self.assertEqual([r["position"] for r in rows], [2, 0, 1])

    def test_stratified_rho_ignores_stratum_offsets(self):
        # within each stratum x and p99 are perfectly correlated; the second stratum is shifted by +100
        rows = [{"block": "1", "scope": "a", "x": str(i), "p99_ms": str(i)} for i in range(4)] +                [{"block": "2", "scope": "a", "x": str(100 - i), "p99_ms": str(100 - i)} for i in range(4)]
        self.assertAlmostEqual(c.stratified_rho(rows, "x"), 1.0)
        # same data, but the second stratum's x runs the other way: strata cancel
        rows2 = rows[:4] + [{"block": "2", "scope": "a", "x": str(i), "p99_ms": str(100 - i)} for i in range(4)]
        self.assertAlmostEqual(c.stratified_rho(rows2, "x"), 0.0)

    def test_covariate_na_column(self):
        rows = [dict(row("A1", 1.0), **{k: "NA" for k in c.COVARIATES}),
                dict(row("A2", 2.0), **{k: "NA" for k in c.COVARIATES}),
                dict(row("B1", 3.0), **{k: "NA" for k in c.COVARIATES})]
        res = c.covariate_rhos(rows)
        self.assertIsNone(res["freq_min_khz"][0])


if __name__ == "__main__":
    unittest.main()
