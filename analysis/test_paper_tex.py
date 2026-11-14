#!/usr/bin/env python3
"""Unit tests for analysis/paper_tex.py: python3 -I analysis/test_paper_tex.py"""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paper_tex as p  # noqa: E402


class T(unittest.TestCase):
    def test_macro_name_letters_only(self):
        self.assertEqual(p.macro_name("redis", "perf", "wide", "cap", "loss", "pct"), "redisPerfWideCapLossPct")
        self.assertEqual(p.macro_name("nginx", "E4", "p99"), "nginxEFourPNinetyNine")

    def test_tex_escape(self):
        self.assertEqual(p.tex_escape("+3.0…+67.6 (3/4) 5 % >= 50000"), r"+3.0--+67.6 (3/4) 5\,\% $\geq$ 50000")
        self.assertEqual(p.tex_escape("-5.3…+2.0"), r"$-$5.3--+2.0")
        self.assertEqual(p.tex_escape("-5.3…-2.0"), r"$-$5.3--$-$2.0")
        # an unsigned 0.0 as the upper end keeps its en-dash and gets no minus sign
        self.assertEqual(p.tex_escape("-3.9…0.0 (2/4)"), r"$-$3.9--0.0 (2/4)")
        self.assertEqual(p.tex_escape("-0.4…0.0"), r"$-$0.4--0.0")

    def test_numbers_have_sources_and_unique_names(self):
        ns = p.numbers()
        names = [n for n, _, _ in ns]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(src for _, _, src in ns))
        self.assertTrue(all(re.fullmatch(r"[A-Za-z]+", n) for n in names), "macro names must be letters only")

    def test_capacity_bounds(self):
        # 2026-11-14 final review: loss lower bound = (untraced capacity - first failing traced rate) /
        # untraced capacity; the traced capacity is an interval [highest clean rate, first failing rate)
        v = {n: val for n, val, _ in p.numbers()}
        self.assertEqual(v["redisPerfCapLossMinPct"], r"$\geq$50")    # (50000 - 25000) / 50000
        self.assertEqual(v["redisEbpfCapLossMinPct"], r"$\geq$20")    # (50000 - 40000) / 50000
        self.assertEqual(v["nginxPerfCapLossMinPct"], r"$\geq$6")     # (50000 - 47000) / 50000
        self.assertEqual(v["nginxEbpfCapLossMinPct"], r"$\geq$6")
        self.assertEqual(v["redisPerfCapUntracedRange"], r"$\geq$50000")
        self.assertEqual(v["redisPerfCapTracedRange"], "$[20000, 25000)$")
        self.assertEqual((v["redisPerfCapTracedLo"], v["redisPerfCapTracedFirstFail"]), ("20000", "25000"))
        # rounded outward, so every run lies inside: runs served 22811.73-23731.03 and 30600.69-30824.78 req/s
        self.assertEqual((v["redisPerfCapPlateauLo"], v["redisPerfCapPlateauHi"]), ("22800", "23800"))
        self.assertEqual((v["redisEbpfCapPlateauLo"], v["redisEbpfCapPlateauHi"]), ("30600", "30900"))
        self.assertEqual(p.round_out(22811.73, 23731.03), ("22800", "23800"))
        self.assertEqual(p.round_out(30600.0, 30800.0), ("30600", "30800"))  # exact hundreds stay
        self.assertIn(r"\shortstack[l]{Traced throughput\\above capacity}", p.table_capacity())
        # fio: both arms fail at 42000, so no loss is detectable at the grid step; never "0"
        self.assertEqual(v["fioPerfCapLossMinPct"], "NA")
        self.assertEqual(v["fioPerfCapGridStep"], "2000")
        self.assertEqual(v["fioPerfCapUntracedRange"], "$[40000, 42000)$")
        self.assertIn("no loss detectable at the 2000-IOPS grid step", v["fioPerfCapLossMinText"])
        for old in ("redisPerfCapLossPct", "redisPerfCapTraced", "redisPerfCapUntraced", "fioPerfCapLossText"):
            self.assertNotIn(old, v)  # old names are gone, so a stale \NUM stops the build

    def test_effect_min_max_only_over_effect_levels_and_na_kept(self):
        v = {n: val for n, val, _ in p.numbers()}
        num = re.compile(r"0|[+]\d+|\$-\$\d+")
        for n, val in v.items():
            if re.search(r"Effect(Min|Max)$", n):
                self.assertTrue(val == "NA" or num.fullmatch(val), (n, val))
                # NA exactly when the count of effect levels is zero
                cnt = v[n.replace("Min", "Count").replace("Max", "Count")]
                self.assertEqual(val == "NA", cnt == "0", n)
        self.assertEqual(v["nginxPerfNarrowCpuEffectCount"], "0")  # perf narrow: nothing detected
        self.assertEqual(v["nginxPerfNarrowCpuEffectMin"], "NA")

    def test_crossover_na_stays_na(self):
        v = {n: val for n, val, _ in p.numbers()}
        self.assertEqual(v["nginxPerfNarrowCrossNs"], "NA")
        self.assertEqual(v["nginxCollectorWideCrossFixed"], "NA")
        self.assertEqual(v["crossoverReported"], "0")

    def test_wilcoxon_text_is_per_workload(self):
        v = {n: val for n, val, _ in p.numbers()}
        self.assertTrue(v["nginxBlockOneWilcoxonReading"].startswith("null by construction"))
        self.assertTrue(v["fioBlockTwoWilcoxonReading"].startswith("null by construction"))
        self.assertTrue(v["redisBlockOneWilcoxonReading"].startswith("BH rejects 61"))
        self.assertEqual(v["redisBlockTwoWilcoxonRejected"], "68")

    def test_threats_section_values(self):
        v = {n: val for n, val, _ in p.numbers()}
        # redis_L_levels.md: "Runs analysed: 384 ... On the second level: 12"; README timeline 66
        self.assertEqual((v["redisLevelRuns"], v["redisLevelSecond"]), ("384", "12"))
        self.assertEqual((v["redisLevelSecondUntraced"], v["redisLevelSecondCollector"]), ("2", "9"))
        # L_drift_summary.md: 160 tries ran, 16 failed drift (README timeline 69)
        self.assertEqual((v["driftTriesRun"], v["driftTriesFailed"]), ("160", "16"))

    def test_results_section_values(self):
        v = {n: val for n, val, _ in p.numbers()}
        # levels with an effect, and the sign change of redis eBPF narrow p999 (L_summary.md note)
        self.assertEqual(v["redisEbpfNarrowPNineNineNineEffectNegLevels"], "E4")
        self.assertEqual(v["nginxPerfNarrowCpuEffectLevels"], "none")
        # tracer CPU and drop rate match L_summary.md Table 1 (tracer CPU rounded to 3 decimals here, 4 there)
        self.assertEqual((v["nginxPerfWideTracerLo"], v["nginxPerfWideTracerHi"]), ("0.197", "0.917"))
        self.assertEqual(v["fioEbpfWideDropMaxPct"], "0.0120")
        self.assertEqual(v["nginxPerfWideDropMaxPct"], "0")
        # cells that lost any event (mech_lost > 0): fio eBPF wide at every level, redis eBPF wide at E3
        self.assertEqual(v["fioEbpfWideDropLevels"], "E1, E2, E3, E4")
        self.assertEqual(v["redisEbpfWideDropLevels"], "E3")
        self.assertEqual((v["dropCellCount"], v["dropGroupCount"]), ("5", "2"))
        # untraced absolute values (L_absolute.csv) and added cores (L_crossover.csv)
        self.assertEqual(v["redisPerfWideUntracedCpuHi"], "0.431")
        self.assertEqual(v["fioPerfWideAddedHi"], "0.867")
        # nginx perf wide E4: with and without the transient run (nginx_L_twoblock_stats.md Sensitivity)
        self.assertEqual(v["nginxPerfWideEFourPNinetyNineWith"], "+216.9")
        self.assertEqual(v["nginxPerfWideEFourPNinetyNineSens"], "+6.7")
        self.assertEqual(v["nginxEbpfCapCleanAbove"], "50000")
        self.assertEqual(v["nginxPerfCapCleanAbove"], "none")
        # crossover macros use the table's formats, with a TeX minus sign
        self.assertEqual(v["nginxPerfWideCrossPerOneZeroZeroZero"], "0.0500")
        self.assertEqual(v["fioPerfWideCrossFixed"], "$-$0.035")
        # events per I/O fall with the rate for fio perf wide (the reason its fixed cost is negative)
        self.assertEqual((v["fioPerfWideEventsPerUnitLo"], v["fioPerfWideEventsPerUnitHi"]), ("6.95", "4.20"))

    def test_setup_table_rows(self):
        self.assertEqual(p.short_sha("sha256:" + "ab" * 32), "ab" * 6)
        self.assertEqual(p.short_sha("cd" * 32 + "  /usr/local/bin/wrk2"), "cd" * 6)
        self.assertEqual(p.short_sha("7.0.0-43-generic"), "7.0.0-43-generic")
        self.assertEqual(p.tt_escape("# A_B 50%"), r"\# A\_B 50\%")
        envs = [{"OS": "U", "KERNEL": "k1"}, {"OS": "U", "KERNEL": "k2", "FIO_VERSION": "fio-3.41"}]
        rows = p.table_setup_rows(envs)
        os_row = next(r for r in rows if r.startswith("Operating system"))
        self.assertEqual(os_row, r"Operating system & \texttt{OS} & \texttt{U} & 2 of 2 \\")
        k_row = next(r for r in rows if r.startswith("Kernel"))
        self.assertIn(r"\texttt{k1} (1); \texttt{k2} (1)", k_row)  # a varying key lists every value
        self.assertIn(r"fio-3.41} & 1 of 2", next(r for r in rows if r.startswith("fio &")))
        self.assertIn("not recorded & 0 of 2", next(r for r in rows if r.startswith("BIOS")))
        self.assertEqual(sum(r == r"\midrule" for r in rows), 4)  # five groups

    def test_setup_table_real_values(self):
        t = p.table_setup()
        self.assertIn(r"Kernel & \texttt{KERNEL} & \texttt{7.0.0-43-generic} & 23 of 23 \\", t)
        self.assertIn(r"\texttt{f6daac2445b0} & 23 of 23", t)  # nginx image id, cut to 12 digits
        # no listed key has more than one distinct value among the files that carry it (L_setup.md)
        envs = []
        for path in p.setup_files():
            with open(path, encoding="utf-8") as f:
                envs.append(p.sut.parse_env(f.read()))
        d = p.sut.distinct(envs)
        for _, _, key in p.SETUP_KEYS:
            self.assertEqual(len(d.get(key, {})), 1, key)

    def test_headers_and_check_ignores_only_commit_line(self):
        outs = p.outputs()
        for name, text in outs.items():
            lines = text.splitlines()
            self.assertIn("harness commit", lines[0], name)
            self.assertTrue(lines[0].startswith("% generated by analysis/paper_tex.py"), name)
            self.assertTrue(lines[1].startswith("% python "), name)
            inputs = [l for l in lines if l.startswith("% input ")]
            self.assertTrue(inputs and all(re.search(r"sha256 [0-9a-f]{64}$", l) for l in inputs), name)
        with tempfile.TemporaryDirectory() as d:
            p.run(False, d)
            p.run(True, d)  # fresh files pass the check
            f = os.path.join(d, "table_wilcoxon.tex")
            with open(f, encoding="utf-8") as fh:
                text = fh.read()
            with open(f, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(re.sub(r"at harness commit \S+", "at harness commit deadbeef", text))
            p.run(True, d)  # a different commit hash alone is accepted
            with open(f, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text.replace("tests", "TESTS", 1) if "tests" in text else text + "x")
            with self.assertRaises(SystemExit):
                p.run(True, d)


if __name__ == "__main__":
    unittest.main()
