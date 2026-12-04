#!/usr/bin/env python3
"""Unit tests for analysis/capacity_report.py: python3 -I analysis/test_capacity_report.py"""
import os
import statistics
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capacity_report as c  # noqa: E402


def row(rate, role, p99=2.0, errors=0, tp=None, lost=0, verdict="ok", scope="wide", gen=1.6):
    traced = "1" if role.startswith("B") else "0"
    return {"run_id": f"x_{rate}_{role}", "rate_target": str(rate), "role": role, "traced": traced,
            "scope": scope, "p99_ms": str(p99), "errors": str(errors),
            "throughput": str(rate if tp is None else tp), "loadgen_cpu_cores": str(gen),
            "gen_cpus": "12,14", "mech_lost": str(lost) if traced == "1" else "NA",
            "mech_drop_rate": "0" if traced == "1" else "NA", "bracket_verdict": verdict}


def cell(rate, b_p99=2.0, a_p99=2.0, lost=0, verdict="ok", b_errors=0):
    return ([row(rate, "A1", a_p99, verdict=verdict), row(rate, "A2", a_p99, verdict=verdict)]
            + [row(rate, f"B{i}", b_p99, errors=b_errors, lost=lost, verdict=verdict) for i in (1, 2, 3)])


def cell6(rate, bad=(), a_tp=None, b_tp=None, b_p99=2.0, verdict="ok"):
    """A December fine-grid cell: A1, A2 and six traced runs; `bad` = B indexes with an error."""
    return ([row(rate, "A1", tp=a_tp, verdict=verdict), row(rate, "A2", tp=a_tp, verdict=verdict)]
            + [row(rate, f"B{i}", b_p99, errors=1 if i in bad else 0,
                   tp=None if b_tp is None else b_tp + i, verdict=verdict) for i in range(1, 7)])


class Dec(unittest.TestCase):
    """The December grid: k/6 per rate, failure onset, sensitivity column, saturation cells."""

    def test_five_of_six_is_not_clean_but_sensitivity_clean(self):
        r = c.analyse(cell6(20000) + cell6(22500, bad={4}) + cell6(25000))["wide"]
        p = r["rates"][1]
        self.assertEqual((p["k_b"], p["n_b"]), (5, 6))
        self.assertFalse(p["clean_b"])
        self.assertTrue(p["clean_b5"])
        self.assertEqual(r["fail_b"], 22500)
        self.assertEqual(r["onset_run"], 22500)  # lowest rate with a failed traced run
        self.assertEqual(r["cap_b"], (20000, False, [25000]))
        self.assertEqual(r["cap_b5"], (25000, True, []))

    def test_four_of_six_fails_sensitivity_too(self):
        r = c.analyse(cell6(20000) + cell6(22500, bad={1, 2}))["wide"]
        self.assertFalse(r["rates"][1]["clean_b5"])
        self.assertEqual(r["cap_b5"][0], 20000)

    def test_untraced_k_reported(self):
        p = c.analyse(cell6(20000))["wide"]["rates"][0]
        self.assertEqual((p["k_a"], p["n_a"]), (2, 2))

    def test_drift_bracket_not_clean_in_either_rule(self):
        r = c.analyse(cell6(20000) + cell6(22500, verdict="drift"))["wide"]
        p = r["rates"][1]
        self.assertFalse(p["clean_b"] or p["clean_b5"])
        self.assertEqual(r["cap_b5"][0], 20000)

    def test_saturation_cell_is_a_value_not_a_bound(self):
        rows = cell6(20000) + cell6(25000, bad={1}) + cell6(55000, a_tp=53900, b_tp=22900)
        r = c.analyse(rows, sat_min=55000)["wide"]
        self.assertEqual([p["rate"] for p in r["rates"]], [20000, 25000])  # not in the clean grid
        s = r["sat"][0]
        self.assertEqual(s["rate"], 55000)
        self.assertEqual(s["untraced"], 53900)
        self.assertEqual(s["traced"], statistics.median(22900 + i for i in range(1, 7)))
        self.assertAlmostEqual(s["loss"], (53900 - s["traced"]) / 53900)
        self.assertEqual(r["u_ref"], 53900)
        # the loss lower bound from the grid now rests on the measured untraced capacity
        self.assertEqual(c.loss_bound(r)[0], 53900 - 25000)
        self.assertEqual(r["cap_b"], (20000, False, []))

    def test_saturation_off_by_default(self):
        r = c.analyse(cell6(20000) + cell6(55000, a_tp=53900, b_tp=22900))["wide"]
        self.assertEqual(r["sat"], [])
        self.assertEqual(len(r["rates"]), 2)

    def test_nginx_untraced_floor_keeps_loss_a_lower_bound(self):
        r = c.analyse(cell6(44000) + cell6(47000, b_p99=25.0), untraced_floor=50000)["wide"]
        self.assertEqual(r["u_ref"], 50000)
        self.assertEqual(c.loss_bound(r), (3000, 6.0, 3000))
        self.assertIn(">= 3000 req/s (>= 6.0 % of untraced capacity 50000)", c.loss_text(r, 47000))

    def test_wilson_lower_bound(self):
        self.assertEqual(f"{c.wilson_lower(6, 6):.2f}", "0.61")
        self.assertAlmostEqual(c.wilson_lower(0, 6), 0.0)

    def test_render_fine(self):
        import tempfile
        rows = cell6(20000) + cell6(22500, bad={4}) + cell6(55000, a_tp=53900, b_tp=22900)
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("x\n")
        try:
            text = c.render([("perf", c.analyse(rows, sat_min=55000))], [("perf", f.name)], fine=True)
        finally:
            os.unlink(f.name)
        self.assertIn("k/6", text)
        self.assertIn("5/6", text)
        self.assertIn("at least 5 of 6", text)
        self.assertIn("saturation cell", text)
        self.assertIn("Wilson 95 % lower bound of 0.61", text)
        self.assertIn("failure onset: 22500", text)

    def _render(self, rows):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("x\n")
        try:
            return c.render([("perf", c.analyse(rows, sat_min=55000))], [("perf", f.name)], fine=True)
        finally:
            os.unlink(f.name)

    def test_headline_loss_first_and_grid_relabelled(self):
        text = self._render(cell6(20000) + cell6(25000, bad={1}) + cell6(55000, a_tp=53900, b_tp=22900))
        lines = text.splitlines()
        i = next(n for n, l in enumerate(lines) if l.startswith("- headline loss (saturation cell, value)"))
        self.assertIn("req/s: 57.5 %", lines[i])
        self.assertTrue(all(not l.startswith("- ") for l in lines[i - 1:i]) or lines[i - 1].startswith("|"))
        self.assertIn("- grid lower bound (traced first failed at 25000, relative to the saturation-cell "
                      "untraced capacity): ", text)
        self.assertNotIn("- throughput loss:", text)

    def test_drifted_saturation_cell_flagged_value_kept(self):
        rows = cell6(20000) + cell6(55000, a_tp=53900, b_tp=22900, verdict="drift")
        r = c.analyse(rows, sat_min=55000)["wide"]
        self.assertEqual(r["sat"][0]["untraced"], 53900)
        self.assertTrue(r["sat"][0]["drifted"])
        self.assertIn("bracket drifted: value reported, A-B-A stability not shown", self._render(rows))

    def test_saturation_cell_missing_arm_prints_na(self):
        rows = cell6(20000) + [x for x in cell6(55000, a_tp=53900, b_tp=22900) if x["traced"] == "1"]
        r = c.analyse(rows, sat_min=55000)["wide"]
        self.assertIsNone(r["sat"][0]["loss"])
        text = self._render(rows)
        self.assertIn("headline loss (saturation cell, value) at 55000 req/s: NA (no untraced runs", text)
        rows2 = cell6(20000) + [x for x in cell6(55000, a_tp=53900, b_tp=22900) if x["traced"] == "0"]
        self.assertIn("NA (no traced runs", self._render(rows2))

    def test_saturation_cell_mixed_verdicts_rejected(self):
        rows = cell6(20000) + cell6(55000, a_tp=53900, b_tp=22900)
        rows[-1]["bracket_verdict"] = "drift"
        with self.assertRaises(ValueError):
            c.analyse(rows, sat_min=55000)

    def test_sensitivity_is_all_but_one_for_any_n(self):
        def cell4(rate, bad):
            return ([row(rate, "A1"), row(rate, "A2")]
                    + [row(rate, f"B{i}", errors=1 if i in bad else 0) for i in range(1, 5)])
        r = c.analyse(cell4(20000, {1}) + cell4(22500, {1, 2}))["wide"]
        self.assertTrue(r["rates"][0]["clean_b5"])   # 3 of 4: all but one
        self.assertFalse(r["rates"][1]["clean_b5"])  # 2 of 4
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("x\n")
        try:
            text = c.render([("perf", {"wide": r})], [("perf", f.name)], fine=True)
        finally:
            os.unlink(f.name)
        self.assertIn("at least 3 of 4", text)
        self.assertNotIn("at least 5 of 6", text)

    def test_tag_paths(self):
        self.assertTrue(c.csv_path("perf", "dec").endswith("/perf/capacity-dec/nginx_perf.csv"))
        self.assertTrue(c.csv_path("perf").endswith("/perf/capacity/nginx_perf.csv"))
        self.assertTrue(c.out_path("redis", "dec").endswith("redis_L_capacity_dec.md"))
        self.assertTrue(c.out_path("redis").endswith("redis_L_capacity.md"))


class T(unittest.TestCase):
    def test_n_cpus(self):
        self.assertEqual(c.n_cpus("12,14"), 2)
        self.assertEqual(c.n_cpus("0-3,8"), 5)

    def test_traced_ceiling_lower(self):
        rows = cell(40000) + cell(44000) + cell(47000, b_p99=25.0) + cell(50000, b_p99=30.0)
        r = c.analyse(rows)["wide"]
        self.assertEqual(r["cap_a"], (50000, True, []))
        self.assertEqual(r["cap_b"], (44000, False, []))
        # bound = untraced capacity - first failing traced rate (47000), not - traced capacity (44000)
        self.assertEqual(r["fail_b"], 47000)
        self.assertIsNone(r["fail_a"])
        self.assertEqual(c.loss_bound(r), (3000, 6.0, 3000))
        self.assertIn(">= 3000 req/s (>= 6.0 % of untraced capacity 50000)", c.loss_text(r, 50000))
        self.assertEqual(c.interval_text(*r["cap_b"][:1], r["fail_b"]), "44000 <= C < 47000")
        self.assertEqual(c.interval_text(r["cap_a"][0], r["fail_a"]), ">= 50000 (clean at every tested rate)")

    def test_both_clean_is_bound_not_zero(self):
        r = c.analyse(cell(40000) + cell(50000))["wide"]
        self.assertIn("not detectable up to 50000", c.loss_text(r, 50000))
        self.assertEqual(c.loss_bound(r), (None, None, None))
        self.assertIsNone(r["plateau_b"])

    def test_exact_loss_when_untraced_fails(self):
        rows = cell(40000) + cell(44000, b_errors=1) + cell(47000, a_p99=25.0, b_p99=25.0)
        r = c.analyse(rows)["wide"]
        self.assertEqual(r["cap_a"], (44000, False, []))
        self.assertEqual(r["fail_b"], 44000)  # traced failed where untraced was clean: loss > 0, size unresolved
        self.assertTrue(c.loss_text(r, 47000).startswith("> 0 req/s"))

    def test_same_ceiling_is_not_detectable_not_zero(self):
        # fio's case: both arms clean up to 40000 and failing at 42000
        rows = cell(36000) + cell(40000) + cell(42000, a_p99=25.0, b_p99=25.0)
        r = c.analyse(rows)["wide"]
        self.assertEqual((r["fail_a"], r["fail_b"]), (42000, 42000))
        self.assertEqual(c.loss_bound(r), (-2000, -5.0, 2000))
        text = c.loss_text(r, 42000)
        self.assertEqual(text, "no loss detectable at the 2000-req/s grid step (not shown to be zero)")
        self.assertEqual(c.interval_text(r["cap_a"][0], r["fail_a"]), "40000 <= C < 42000")

    def test_plateau_is_traced_throughput_above_capacity(self):
        rows = (cell(20000) + cell(25000, b_p99=25.0) + cell(30000, b_p99=25.0))
        for r_ in rows:
            if r_["traced"] == "1" and r_["rate_target"] != "20000":
                r_["throughput"] = str(23000 + int(r_["role"][1]) * 100)
        r = c.analyse(rows)["wide"]
        self.assertEqual(r["plateau_b"], (23100.0, 23300.0))
        self.assertEqual(c.plateau_text(r), "23100 to 23300 req/s (descriptive)")

    def test_drift_makes_both_arms_unclean(self):
        r = c.analyse(cell(40000) + cell(44000, verdict="drift"))["wide"]
        p = r["rates"][1]
        self.assertFalse(p["clean_a"] or p["clean_b"])

    def test_stray_clean_above_failure_not_counted(self):
        r = c.analyse(cell(40000) + cell(44000, b_p99=25.0) + cell(47000))["wide"]
        self.assertEqual(r["cap_b"], (40000, False, [47000]))

    def test_throughput_floor(self):
        rows = cell(40000)
        rows[2]["throughput"] = str(0.98 * 40000)
        self.assertIsNone(c.analyse(rows)["wide"]["cap_b"][0])

    def test_drop_onset(self):
        r = c.analyse(cell(40000) + cell(44000, lost=5) + cell(47000, lost=9))["wide"]
        self.assertEqual(r["onset"], 44000)
        self.assertIsNone(c.analyse(cell(40000))["wide"]["onset"])

    def test_reference_is_lowest_rate_untraced(self):
        r = c.analyse(cell(44000, a_p99=3.0) + cell(40000, a_p99=1.0))["wide"]
        self.assertEqual(r["ref_p99"], 1.0)

    def test_mixed_verdicts_rejected(self):
        rows = cell(40000)
        rows[0]["bracket_verdict"] = "drift"
        with self.assertRaises(ValueError):
            c.analyse(rows)

    def test_render_smoke(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("x\n")
        try:
            text = c.render([("perf", c.analyse(cell(40000) + cell(44000)))], [("perf", f.name)])
        finally:
            os.unlink(f.name)
        self.assertIn("## perf wide", text)
        self.assertIn("- drop onset: none up to 44000 req/s", text)
        self.assertIn("ebpf: no capacity CSV yet", text)


if __name__ == "__main__":
    unittest.main()
