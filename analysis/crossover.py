#!/usr/bin/env python3
"""Added CPU, cost per event, cost per request, threshold rate and mechanism crossovers, Platform L.

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/crossover.py           # writes analysis/results/L_crossover{.csv,_pairs.csv,.md}
    python3 -I analysis/crossover.py --check   # recompute, fail if the outputs differ

Answers RQ5 of the paper design (docs/plans/2026-11-14-paper-design.md, section 4 item 1). Rules,
fixed here before any output of this script was computed (2026-11-14), except two rules that were
added later, after seeing the first outputs (the fit-withholding rule and the noise rule; see the
post-hoc paragraph at the end of this docstring):
  Added CPU   per cell and block = mean(B workload_cpu_cores) - mean(A workload_cpu_cores)
              + mean(B tracer_cpu_cores), in cores. Generator CPU is not added (for fio the
              generator is the workload). In wide scope, probe time in other tasks is not in
              this sum: a stated limitation.
  Events/s    per traced run = mech_events / window_s; an "event" is mechanism-specific (perf
              sample or record, eBPF probe hit, collector metric point), so cost per event is
              compared within a mechanism only.
  Fits        ordinary least squares over the 8 (level, block) points of one workload x
              mechanism x scope. Against events/s: intercept = fixed cost (cores), slope x 1e9 =
              ns of CPU per event. Against target rate: slope x 1000 = cores per 1000 req/s or
              IOPS. R^2 is always reported. If the x values do not vary (sxx is 0 or negligible), the fit
              is NA: no division. Fit-withholding rule: each fitted quantity is printed only if its own
              fit has R^2 >= 0.9 AND slope > 0, else NA (events fit: fixed cost and ns per event; rate
              fit: cores per 1000 rate). There is no rule on the sign of the intercept.
  Threshold   the lowest tested rate whose two-block workload CPU estimate is >= 5 % with verdict
              "effect" (5 % is the drift limit). "<= r" if that is the lowest level; "not reached
              within the tested range" if none.
  Crossover   per workload and scope, for each mechanism pair, compare the level means (mean of
              the 2 blocks) of added CPU. One higher at every level: "<m> higher at every tested
              rate". A sign change between adjacent levels: linear interpolation in log2(rate),
              reported as "≈ r, between r1 and r2". Never extrapolated. If no sign change can be
              found (for example a NaN), "no sign change". Noise rule: if the largest |difference|
              over the tested levels is below 0.05 cores, the text is "difference within noise
              (< 0.05 cores), not reported" and no crossover rate is given.
Both the fit-withholding rule and the noise rule were chosen AFTER seeing the first outputs of this
script (post hoc, user-approved 2026-11-14). Reasons: the first outputs contained meaningless fits
(for example a fixed cost of -485 cores and 1e12 ns per event for the collector, which is rate-invariant
by design) and rate "crossovers" that were sign flips between two near-zero costs. In this data the R^2
values split cleanly: every withheld fit has R^2 <= 0.60 and every kept fit has R^2 >= 0.97, so the 0.9
cut-off is not on a boundary.
These fits and crossovers describe the measured points. They are not tested effects.
Shared plumbing (workload table, paths, header, write/check) is in analysis/outputs.py.
"""
import argparse
import csv
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outputs as out  # noqa: E402
import summary_table as st  # noqa: E402

ROOT = out.ROOT
NAME = {"perf": "perf", "ebpf": "eBPF", "collector": "collector"}
SCOPES = ("narrow", "wide")
THRESHOLD_PCT = 5.0
RES = os.path.join(ROOT, "analysis", "results")
NA = "NA"
MIN_R2 = 0.9
NOISE_CORES = 0.05
NOTE = ("# note: two post-hoc rules, chosen after seeing the first outputs: a fitted value is NA unless its fit has "
        "R^2 >= 0.9 and slope > 0; a crossover is \"within noise\" if max |difference| < 0.05 cores")
NOISE_TEXT = "difference within noise (< 0.05 cores), not reported"
COLS = ["workload", "mechanism", "scope", "added_cores_lowest", "added_cores_highest", "events_per_s_highest",
        "fixed_cost_cores", "ns_per_event", "r2_events", "cores_per_1000_rate", "r2_rate", "threshold_rate"]
PAIR_COLS = ["workload", "scope", "pair", "result"]


def ols(xs, ys):
    """(intercept, slope, r2); (None, None, None) if the x values do not vary."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 1e-18 * n * max(mx * mx, 1e-300):
        return None, None, None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    b = sxy / sxx
    return my - b * mx, b, (1.0 if syy == 0 else (sxy * sxy) / (sxx * syy))


def cell_points(wl, mech, scope):
    pts = []
    for block in out.BLOCKS:
        with open(os.path.join(ROOT, out.csv_path(wl, mech, block)), newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["scope"] == scope and r["role"][0] in "AB"]
        for lv in sorted({r["level"].lstrip("E") for r in rows}):
            cell = [r for r in rows if r["level"].lstrip("E") == lv]
            a = [float(r["workload_cpu_cores"]) for r in cell if r["traced"] == "0"]
            b = [r for r in cell if r["traced"] == "1"]
            if len(a) != 2 or len(b) != 6:
                raise ValueError(f"{wl} {mech} {scope} block {block} level {lv}: {len(a)} A, {len(b)} B")
            pts.append({"level": "E" + lv, "block": block, "rate": int(float(cell[0]["rate_target"])),
                        "events_per_s": statistics.mean(float(r["mech_events"]) / float(r["window_s"]) for r in b),
                        "added_cores": statistics.mean(float(r["workload_cpu_cores"]) for r in b)
                        - statistics.mean(a) + statistics.mean(float(r["tracer_cpu_cores"]) for r in b)})
    return pts


def threshold_rate(twoblock_rows, mech, scope, pct=THRESHOLD_PCT):
    sel = sorted((r for r in twoblock_rows if r["mechanism"] == mech and r["scope"] == scope
                  and r["metric"] == "workload_cpu_cores"), key=lambda r: float(r["rate_target"]))
    lowest = int(float(sel[0]["rate_target"]))
    for r in sel:
        if float(r["est_pct"]) >= pct and r["verdict"] == "effect":
            rate = int(float(r["rate_target"]))
            return f"<= {rate}" if rate == lowest else str(rate)
    return "not reached within the tested range"


def keep_fit(slope, r2):
    """Fit-withholding rule: keep a fitted quantity only if R^2 >= 0.9 and slope > 0."""
    return slope is not None and r2 >= MIN_R2 and slope > 0


def crossover(levels, a_vals, b_vals, name_a, name_b):
    d = [x - y for x, y in zip(a_vals, b_vals)]
    if max((abs(x) for x in d if x == x), default=0.0) < NOISE_CORES:
        return NOISE_TEXT
    if all(x > 0 for x in d):
        return f"{name_a} higher at every tested rate"
    if all(x < 0 for x in d):
        return f"{name_b} higher at every tested rate"
    found = []
    for i in range(len(d) - 1):
        if d[i] == 0:
            found.append(f"equal at {levels[i]}")
        elif d[i] * d[i + 1] < 0:
            l1, l2 = math.log2(levels[i]), math.log2(levels[i + 1])
            r = 2 ** (l1 + (l2 - l1) * d[i] / (d[i] - d[i + 1]))
            found.append(f"≈ {round(r, -2):.0f}, between {levels[i]} and {levels[i + 1]}")
    if d[-1] == 0:
        found.append(f"equal at {levels[-1]}")
    return "; ".join(found) if found else "no sign change"


def na(v, scale=1.0):
    return NA if v is None else v * scale


def compute():
    per, pairs = [], []
    for wl in out.WORKLOADS:
        tb_rows, _ = st.read_twoblock(os.path.join(RES, f"{wl}_L_twoblock_stats.csv"))
        for scope in SCOPES:
            means, rates = {}, None
            for mech in out.MECHS:
                pts = cell_points(wl, mech, scope)
                a_e, b_e, r2_e = ols([p["events_per_s"] for p in pts], [p["added_cores"] for p in pts])
                _, b_r, r2_r = ols([p["rate"] for p in pts], [p["added_cores"] for p in pts])
                mech_rates = sorted({p["rate"] for p in pts})
                if rates is None:
                    rates = mech_rates
                assert mech_rates == rates, f"{wl} {scope} {mech}: ladder {mech_rates} != {rates}"
                ok_e, ok_r = keep_fit(b_e, r2_e), keep_fit(b_r, r2_r)
                means[mech] = [statistics.mean(p["added_cores"] for p in pts if p["rate"] == r) for r in rates]
                per.append({"workload": wl, "mechanism": mech, "scope": scope,
                            "added_cores_lowest": means[mech][0], "added_cores_highest": means[mech][-1],
                            "events_per_s_highest": statistics.mean(p["events_per_s"] for p in pts if p["rate"] == rates[-1]),
                            "fixed_cost_cores": na(a_e if ok_e else None), "ns_per_event": na(b_e if ok_e else None, 1e9),
                            "r2_events": na(r2_e), "cores_per_1000_rate": na(b_r if ok_r else None, 1000),
                            "r2_rate": na(r2_r),
                            "threshold_rate": threshold_rate(tb_rows, mech, scope)})
            for a, b in (("perf", "ebpf"), ("perf", "collector"), ("ebpf", "collector")):
                pairs.append({"workload": wl, "scope": scope, "pair": f"{NAME[a]} vs {NAME[b]}",
                              "result": crossover(rates, means[a], means[b], NAME[a], NAME[b])})
    return per, pairs


def inputs():
    return out.all_inputs() + [os.path.join(RES, f"{wl}_L_twoblock_stats.csv") for wl in out.WORKLOADS]


def fmt(v, spec):
    """Format a number; a value that rounds to zero prints without a minus sign."""
    if isinstance(v, str):
        return v
    t = format(v, spec)
    return t.lstrip("-") if float(t) == 0 else t


def to_md(per, pairs):
    md = ["# Cost per event, cost per rate and crossovers, Platform L (generated, do not edit)", ""]
    md += [l + "  " for l in out.header("crossover.py", inputs(), "")]
    md += ["", "Rules: see the docstring of `analysis/crossover.py`. Added CPU = extra workload CPU + tracer CPU, cores. "
           "Fits and crossovers describe the measured points; they are not tested effects. A fitted value is shown only if its own fit has R² ≥ 0.9 and slope > 0, "
           "otherwise NA; R² is always shown. These two rules (and the crossover noise rule below) were chosen after "
           "seeing the first outputs. Here the R² values split cleanly: withheld fits have R² ≤ 0.60, kept fits ≥ 0.97. "
           "The collector is rate-invariant by design, so its fits are withheld; read its added cores instead.", "",
           "| workload | mechanism | scope | added cores (lowest → highest level) | fixed cost (cores) "
           "| ns per event (R²) | cores per 1000 rate (R²) | 5 % threshold rate |", "|---|---|---|---|---|---|---|---|"]
    for r in per:
        md.append(f"| {r['workload']} | {NAME[r['mechanism']]} | {r['scope']} | {fmt(r['added_cores_lowest'], '.3f')} → "
                  f"{fmt(r['added_cores_highest'], '.3f')} | {fmt(r['fixed_cost_cores'], '.3f')} | {fmt(r['ns_per_event'], '.0f')} "
                  f"({fmt(r['r2_events'], '.2f')}) | {fmt(r['cores_per_1000_rate'], '.4f')} ({fmt(r['r2_rate'], '.2f')}) "
                  f"| {r['threshold_rate']} |")
    md += ["", "| workload | scope | pair | crossover in added CPU |", "|---|---|---|---|"]
    md += [f"| {p['workload']} | {p['scope']} | {p['pair']} | {p['result']} |" for p in pairs]
    md += ["", "Noise rule: if the largest difference in added CPU between the two mechanisms over the tested levels is "
           "below 0.05 cores, no crossover rate is reported. There is then no crossover within the tested range that "
           "can be told apart from noise. This rule was chosen after seeing the first outputs."]
    return "\n".join(md) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    per, pairs = compute()
    hdr = "\n".join(out.header("crossover.py", inputs(), "# ")) + "\n" + NOTE + "\n"
    outs = {os.path.join(RES, "L_crossover.csv"): hdr + out.to_csv(per, COLS),
            os.path.join(RES, "L_crossover_pairs.csv"): hdr + out.to_csv(pairs, PAIR_COLS),
            os.path.join(RES, "L_crossover.md"): to_md(per, pairs)}
    for path, text in outs.items():
        out.write_or_check(path, text, args.check)
    print("check ok" if args.check else "wrote " + ", ".join(outs))


if __name__ == "__main__":
    main()
