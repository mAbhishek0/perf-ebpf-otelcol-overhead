#!/usr/bin/env python3
"""Why is the collector's nginx p99 about 13 % higher at E3 (20000 req/s)? (revision Task 10)

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/collector_e3_check.py            # writes analysis/results/nginx_L_collector_e3.md
    python3 -I analysis/collector_e3_check.py --check    # recompute, fail if the outputs differ

Standard library only; no random numbers. Inputs: the 6 nginx matrix CSVs
(perf, ebpf, collector; results/ and results-block2/). Every test below is EXPLORATORY
(post hoc, run after the effect was seen), reported as Spearman rho with n, with no
p-value claim and no multiple-comparison control.

Output: analysis/results/nginx_L_collector_e3.md = provenance lines (made by analysis/outputs.py;
--check ignores only the harness-commit line), the verdict text (the VERDICT constant below, written
by hand from the tables that follow it), and the generated evidence tables.
"""
import argparse
import csv
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nginx_stats as ns  # noqa: E402
import outputs as out_  # noqa: E402

MECHS = ("collector", "perf", "ebpf")
BLOCKS = (("1", "results"), ("2", "results-block2"))
LEVELS = ("1", "2", "3", "4")
LOW_MODE_MS = 3.0   # exploratory cut between the ~2.8 ms and ~3.3 ms groups seen at E3
COVARIATES = ("freq_min_khz", "freq_max_khz", "pkg_watts_mean", "temp_max_c",
              "irq_workload_delta", "irq_dev_delta", "irq_timer_delta", "irq_ipi_delta",
              "softirq_net_rx_delta", "workload_cpu_cores", "loadgen_cpu_cores", "position")


def spearman(x, y):
    """Spearman rank correlation (average ranks for ties); None if either side is constant."""
    if len(x) < 3 or len(x) != len(y):
        return None
    rx, ry = ns.avg_ranks(list(x)), ns.avg_ranks(list(y))
    mx, my = statistics.mean(rx), statistics.mean(ry)
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / (sxx * syy) ** 0.5


def stratified_rho(rows, cov, key=lambda r: (r["block"], r["scope"])):
    """Spearman rho of p99 against cov after ranking within each stratum (block x scope) and centring the
    ranks per stratum, so that a difference between blocks or scopes cannot create a correlation.
    None if either side is constant. rows must have float-readable cov and p99_ms."""
    groups = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r)
    xs, ys = [], []
    for v in groups.values():
        rx = ns.avg_ranks([float(r[cov]) for r in v])
        ry = ns.avg_ranks([float(r["p99_ms"]) for r in v])
        mx, my = statistics.mean(rx), statistics.mean(ry)
        xs += [a - mx for a in rx]
        ys += [b - my for b in ry]
    sxx, syy = sum(a * a for a in xs), sum(b * b for b in ys)
    if sxx == 0 or syy == 0:
        return None
    return sum(a * b for a, b in zip(xs, ys)) / (sxx * syy) ** 0.5


def cell_summary(rows):
    """rows of one cell (A1, A2, B1..B6) -> dict with A1, A2, A mean, B median, ratio B/A."""
    a = {r["role"]: float(r["p99_ms"]) for r in rows if r["traced"] == "0"}
    b = [float(r["p99_ms"]) for r in rows if r["traced"] == "1"]
    am = statistics.mean(a.values())
    return {"A1": a["A1"], "A2": a["A2"], "A_mean": am, "B_median": statistics.median(b),
            "B_min": min(b), "B_max": max(b), "ratio": statistics.median(b) / am}


def add_position(rows):
    """Adds 'position' = rank of t_start within the cell (0 = first run of the cell)."""
    order = sorted(range(len(rows)), key=lambda i: float(rows[i]["t_start"]))
    for pos, i in enumerate(order):
        rows[i]["position"] = pos
    return rows


def load(root):
    """-> list of row dicts with mech, block, position added; one per run."""
    runs = []
    for m in MECHS:
        for blk, sub in BLOCKS:
            path = os.path.join(root, "nginx-wrk2", m, sub, f"nginx_{m}.csv")
            with open(path, newline="") as f:
                rows = list(csv.DictReader(f))
            cells = {}
            for r in rows:
                r["mech"], r["block"] = m, blk
                cells.setdefault((r["scope"], r["level"]), []).append(r)
            for cell in cells.values():
                assert sorted(r["role"] for r in cell) == ["A1", "A2", "B1", "B2", "B3", "B4", "B5", "B6"]
                add_position(cell)
            runs += rows
    return runs


def cell_table(runs):
    out = []
    for m in MECHS:
        for blk, _ in BLOCKS:
            for sc in ("narrow", "wide"):
                for lv in LEVELS:
                    rows = [r for r in runs if (r["mech"], r["block"], r["scope"], r["level"]) == (m, blk, sc, lv)]
                    s = cell_summary(rows)
                    out.append((m, blk, sc, lv, rows[0]["rate_target"], s))
    return out


def baseline_table(runs):
    """Untraced p99 per level: for each mechanism x block x scope the mean of A1, A2; summarised per level."""
    res = {}
    for lv in LEVELS:
        vals = []
        for m in MECHS:
            for blk, _ in BLOCKS:
                for sc in ("narrow", "wide"):
                    rows = [r for r in runs if (r["mech"], r["block"], r["scope"], r["level"]) == (m, blk, sc, lv)]
                    vals.append(statistics.mean(float(r["p99_ms"]) for r in rows if r["traced"] == "0"))
        res[lv] = vals
    return res


def low_mode_counts(runs, level="3"):
    """(mech, block, traced) -> (runs with p99 < LOW_MODE_MS, runs) at one level."""
    res = {}
    for r in runs:
        if r["level"] != level:
            continue
        k = (r["mech"], r["block"], r["traced"])
        n, lo = res.get(k, (0, 0))
        res[k] = (n + 1, lo + (float(r["p99_ms"]) < LOW_MODE_MS))
    return res


def covariate_rhos(rows, p99_key="p99_ms"):
    """{covariate: (rho or None, n)} of p99 against each covariate over rows."""
    y = [float(r[p99_key]) for r in rows]
    out = {}
    for c in COVARIATES:
        try:
            x = [float(r[c]) for r in rows]
        except ValueError:      # NA column
            out[c] = (None, len(rows))
            continue
        out[c] = (spearman(x, y), len(rows))
    return out


VERDICT = """## Verdict: narrowed to a low untraced baseline at E3 (both untraced runs in block 1; one low untraced run in block 2 wide); the cause of the low baseline is open

Question (reviewer, Task 10): why is the collector's nginx p99 about 13 % higher than its untraced baseline at
E3 (20000 req/s), in both scopes? Earlier State text said "likely low baselines, unresolved". Data: the nginx
collector matrix, both blocks, with the perf and eBPF matrices as comparison. All tests are exploratory (post hoc).

What the tables show:

1. The ratio is made on the untraced side. Collector traced p99 at E3 is almost the same in all four
   block x scope cells (median of B1..B6: 3.23, 3.30, 3.09 and 3.28 ms, table 1). The untraced p99 differs:
   2.82 and 2.86 ms (narrow) and 2.87 and 2.87 ms (wide) in block 1, but 3.21, 3.10 (narrow) and 3.19, 2.72 ms
   (wide) in block 2. Hence the ratios 1.136 and 1.152 in block 1 against 0.981 and 1.110 in block 2.
   All 4 of 4 untraced collector runs at E3 in block 1 are below 3.0 ms; 1 of 4 in block 2 (table 3). In block 2
   the wide rise (1.110) rests on one low untraced run: A2 was 2.72 ms against A1 3.19 ms and a traced median of
   3.28 ms. Block 2 narrow shows no rise at all (ratio 0.981). So block 2 does not replicate a collector effect.
2. The E3 untraced baseline is the least repeatable of the four levels. Over the 12 untraced cells
   (3 mechanisms x 2 blocks x 2 scopes) the E3 baseline ranges from 2.84 to 3.33 ms (max/min 1.174); E1, E2
   and E4 have max/min 1.069, 1.109 and 1.072 (table 2). Within the collector's own matrix the baseline also
   dips below E2 (E3 / E2 = 0.805 to 0.898 in the four cells), although p99 rises with rate at E1, E2 and E4.
   The dip is smaller on the traced side: traced median E3 against E2 is 3.23 against 3.24 ms in block 1 narrow
   and 3.09 against 3.51 ms in block 2 narrow, while the untraced E3 is about 0.8 to 0.9 of E2. In block 1 that
   difference alone makes a ratio above 1.
3. It is not specific to the collector. The perf matrix has the same pattern in block 1 narrow (untraced
   2.88 and 2.84 ms, traced median 3.17 ms, ratio 1.110; 3 of 4 block-1 untraced runs under 3.0 ms). eBPF narrow
   at E3 shows no bump (ratios 0.945 and 0.961), and eBPF wide at E3 (1.403, 1.547) has a real tail effect of its
   own that this note does not address.
4. Not frequency, temperature or position. Every E3 run has freq_verdict "ok" (table 6); the CPU frequency
   range is 2.85 to 2.89 GHz for the collector; temp_max_c is 38 C in all collector E3 runs (no correlation
   can be computed on a constant). Spearman rho of p99 with the run's position in its cell is -0.18 over 32
   runs (table 4) and -0.16 over the 24 traced runs. Frequency rho is 0.13 to 0.29 (table 4).
5. Interrupts and CPU: a pattern, not an explanation. Across 32 collector runs p99 correlates negatively
   with interrupts on the workload CPUs (-0.68), IPIs (-0.70), nginx CPU (-0.68) and package power (-0.58)
   (table 4), but these are pooled over blocks and track the block difference. Ranked within each block x scope
   group (table 5), the interrupt relation remains (-0.61 for the collector at E3) but it is equally strong at
   E1 (-0.72) and E2 (-0.56), and for perf and eBPF traced runs at E1 to E3. So it is not specific to E3 and does
   not by itself explain E3. The nginx-CPU relation flips sign at E3 only (collector -0.61, eBPF traced -0.49,
   perf traced -0.29; positive at E1), which is a lead (more busy time, lower tail?) that these data cannot
   test. Softirq net-rx, timer and device interrupts show |rho| below 0.11 (table 4).

What this does not show: why block 1's E3 baselines were low. Both A1 and A2 (separated by about 17 minutes of
traced runs) were low in all four block-1 collector cells, so it is a condition of that stretch of the session
and not one odd run, but no recorded covariate identifies the condition. Hypotheses not tested here: a wrk2
rate-calibration effect at 20000 req/s, a scheduler or idle-state effect on the workload CPUs.

Consequence for the paper: the collector's E3 p99 "effect" (block 1 +13 to +15 %, two-block test +12 % wide only,
the block-2 part resting on one low untraced run)
should be reported as a baseline anomaly at E3 that the traced side does not share, not as a collector cost.
The tail result for the collector stays "no tail effect", with the E3 p99 bump listed as an unexplained
baseline-dependent deviation. Nothing here changes any number in the tables.
"""


def fmt(x, nd=2):
    return "NA" if x is None else f"{x:.{nd}f}"


def render(root):
    runs = load(root)
    inputs = [os.path.join(root, "nginx-wrk2", m, sub, f"nginx_{m}.csv") for m in MECHS for _, sub in BLOCKS]
    hdr = out_.header("collector_e3_check.py", inputs, "")
    L = ["# Collector nginx p99 at E3: evidence tables (generated, do not edit by hand)", ""]
    L += [h + "  " for h in hdr]
    L += ["", VERDICT, "", "# Evidence tables", "", "All numbers are p99 latency in ms from the nginx CSVs. Levels E1..E4 are 5000, 10000, 20000 and "
          "40000 req/s. ratio = median(B1..B6) / mean(A1, A2) of one cell. Everything below is a description of "
          "existing data; the correlations are exploratory (post hoc, no p-values, no multiplicity control).", ""]
    # table 1
    L += ["## 1. Every cell: untraced and traced p99 (ms)", "",
          "| mechanism | block | scope | level | rate (req/s) | A1 | A2 | B median | B min-max | ratio |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for m, blk, sc, lv, rate, s in cell_table(runs):
        L.append(f"| {m} | {blk} | {sc} | E{lv} | {rate} | {s['A1']:.2f} | {s['A2']:.2f} | {s['B_median']:.2f} | "
                 f"{s['B_min']:.2f}-{s['B_max']:.2f} | {s['ratio']:.3f} |")
    # table 2
    base = baseline_table(runs)
    L += ["", "## 2. Untraced baselines by level (mean of A1, A2 per cell; 12 cells per level: 3 mechanisms x 2 blocks x 2 scopes)", "",
          "| level | min (ms) | median (ms) | max (ms) | max/min |", "|---|---|---|---|---|"]
    for lv in LEVELS:
        v = base[lv]
        L.append(f"| E{lv} | {min(v):.2f} | {statistics.median(v):.2f} | {max(v):.2f} | {max(v) / min(v):.3f} |")
    # table 2b collector baselines per cell
    L += ["", "Collector only, mean of A1, A2 (ms):", "",
          "| block | scope | E1 | E2 | E3 | E4 | E3 / E2 |", "|---|---|---|---|---|---|---|"]
    for blk, _ in BLOCKS:
        for sc in ("narrow", "wide"):
            b = {}
            for lv in LEVELS:
                rows = [r for r in runs if (r["mech"], r["block"], r["scope"], r["level"]) == ("collector", blk, sc, lv)]
                b[lv] = statistics.mean(float(r["p99_ms"]) for r in rows if r["traced"] == "0")
            L.append(f"| {blk} | {sc} | {b['1']:.2f} | {b['2']:.2f} | {b['3']:.2f} | {b['4']:.2f} | {b['3'] / b['2']:.3f} |")
    # table 3
    L += ["", f"## 3. Runs at E3 with p99 below {LOW_MODE_MS} ms (exploratory cut), both scopes pooled", "",
          "| mechanism | block | untraced (low/all) | traced (low/all) |", "|---|---|---|---|"]
    lm = low_mode_counts(runs)
    for m in MECHS:
        for blk, _ in BLOCKS:
            u, t = lm[(m, blk, "0")], lm[(m, blk, "1")]
            L.append(f"| {m} | {blk} | {u[1]}/{u[0]} | {t[1]}/{t[0]} |")
    # table 4: covariates
    e3c = [r for r in runs if r["mech"] == "collector" and r["level"] == "3"]
    L += ["", "## 4. Collector at E3: Spearman rho of p99 against each covariate (exploratory)", "",
          "Rows pooled over both blocks and both scopes. 'position' is the run's order within its cell "
          "(0 = A1, 7 = A2). The traced-only column drops the 8 untraced runs, because a traced-versus-untraced "
          "difference would otherwise show up as a correlation with whatever differs between them.", "",
          "| covariate | rho, all 32 runs | rho, 24 traced runs |", "|---|---|---|"]
    ra = covariate_rhos(e3c)
    rb = covariate_rhos([r for r in e3c if r["traced"] == "1"])
    for c in COVARIATES:
        L.append(f"| {c} | {fmt(ra[c][0])} (n={ra[c][1]}) | {fmt(rb[c][0])} (n={rb[c][1]}) |")
    L += ["", "Reference for the size of rho: with n = 24, |rho| above about 0.40 would be nominally unusual for "
          "one test, but 12 covariates were looked at, so a few such values are expected by chance.", ""]
    # table 5: stratified rho by mechanism and level
    L += ["## 5. Within-session correlation of p99 with two covariates, by mechanism and level (exploratory)", "",
          "Spearman rho after ranking within each block x scope group (n = 8 runs, or 6 traced runs, per group), "
          "so a difference between blocks cannot create the correlation. 'all' = 32 runs per cell of "
          "mechanism x level, 'traced' = 24. workload_cpu_cores is the CPU used by nginx; irq_workload_delta is "
          "the interrupt count on the workload CPUs.", "",
          "| covariate | mechanism | runs | E1 | E2 | E3 | E4 |", "|---|---|---|---|---|---|---|"]
    for cov in ("workload_cpu_cores", "irq_workload_delta"):
        for m in MECHS:
            for label, sel in (("all", lambda r: True), ("traced", lambda r: r["traced"] == "1")):
                vals = [fmt(stratified_rho([r for r in runs if r["mech"] == m and r["level"] == lv and sel(r)], cov))
                        for lv in LEVELS]
                L.append(f"| {cov} | {m} | {label} | " + " | ".join(vals) + " |")
    # table 6: verdict columns
    L += ["", "## 6. Frequency verdicts, CPU-frequency range and temperature at E3, all runs of the three mechanisms", "",
          "| mechanism | block | freq_verdict values | freq_min_khz range | temp_max_c range |", "|---|---|---|---|---|"]
    for m in MECHS:
        for blk, _ in BLOCKS:
            rs = [r for r in runs if r["mech"] == m and r["block"] == blk and r["level"] == "3"]
            vs = sorted({r["freq_verdict"] for r in rs})
            fm = [float(r["freq_min_khz"]) for r in rs]
            tm = [float(r["temp_max_c"]) for r in rs]
            L.append(f"| {m} | {blk} | {', '.join(vs)} | {min(fm):.0f}-{max(fm):.0f} | {min(tm):.0f}-{max(tm):.0f} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--check", action="store_true", help="fail if the committed output differs")
    a = ap.parse_args(argv)
    path = os.path.join(a.root, "analysis", "results", "nginx_L_collector_e3.md")
    out_.write_or_check(path, render(a.root), a.check)
    print("check ok" if a.check else f"wrote {path}")


if __name__ == "__main__":
    main()
