#!/usr/bin/env python3
"""Capacity and drop-onset report for the Platform L capacity tests (nginx, fio, redis).

Usage (from the repository root):
    python3 -I analysis/capacity_report.py            # writes analysis/results/nginx_L_capacity.md
    python3 -I analysis/capacity_report.py --check    # recompute, fail if the output differs

Input: nginx-wrk2/<mech>/capacity/nginx_<mech>.csv for mech in perf, ebpf,
written by `run_workload.sh nginx --capacity R1,R2,...` (PLAN.md Step 1).
Pure standard library; nothing is random. The output header records the input
checksums, the harness commit and the Python version.

Why this test exists. wrk2 is open-loop: below saturation the achieved
throughput equals the offered rate, traced or not, so the matrix cannot show
throughput loss, and every matrix level sits below the rate where a tracer
could start losing events. A tracer's throughput cost shows up instead as a
lower ceiling: the highest rate nginx still serves cleanly. This test measures
that ceiling with and without each tracer, and the rate at which the tracer
first loses events.

Design (fixed in the harness before any capacity data existed):
  Cell     one (mechanism, scope, rate): an A-B-A bracket, warm-up(s)
           discarded, untraced A1, CAPACITY_REPS traced B runs, untraced A2,
           one try. A bracket whose A1/A2 drift exceeds the matrix limits is
           kept, with bracket_verdict = drift.
  Arms     untraced = the A runs; traced = the B runs, of the same cell.

Criteria (fixed here before any capacity data existed; same thresholds as
pilot.sh, so pilot and capacity verdicts mean the same thing):
  Reference p99   median p99 of the untraced runs at the lowest rate in that
                  mechanism's CSV.
  Clean           an arm is clean at a rate iff the cell's bracket_verdict is
                  ok AND every run of the arm has errors == 0, achieved
                  throughput >= 99 % of the target rate, and p99 < 10 x the
                  reference p99. A drift bracket makes BOTH arms not clean:
                  the untraced machine state was not stable, so neither arm's
                  numbers can be trusted at that rate.
  Capacity        per arm, the highest tested rate at which the arm is clean
                  and was clean at every lower tested rate. A clean rate above
                  a failure is listed, not counted.
  Capacity interval (redefined 2026-11-14, final review; the rows, the
                  criteria and the clean verdicts are unchanged). The rate grid
                  only brackets the true capacity C of an arm: highest clean
                  rate <= C < first failing rate. If the arm never failed, the
                  interval is open above (C >= the top tested rate).
  Throughput loss lower bound (same date). The true loss is
                  (U - T) / U, with U the untraced and T the traced capacity.
                  U >= the untraced capacity value, and T < the first failing
                  traced rate F. So the loss is at least
                      (untraced capacity - F) / untraced capacity.
                  This replaces the earlier "untraced capacity - traced
                  capacity", which used the traced arm's highest clean rate,
                  itself only a lower end of T, so that value was not a lower
                  bound on the loss (README timeline 90). If the bound is not
                  above zero, no loss is detectable at the grid step F minus
                  the traced capacity; that is reported, never "no loss". If
                  the traced arm never failed, a loss is not detectable up to
                  the top tested rate.
  Plateau         descriptive only, not a capacity and not tested: the lowest
                  and highest throughput that any traced run served at the
                  rates above the traced capacity (the most it served once it
                  could no longer keep up).
  Drop onset      the lowest tested rate at which any traced run has
                  mech_lost > 0. "none up to <top>" if no run lost anything.
  Generator       median loadgen CPU as % of the generator cpuset
                  (gen_cpus). Reported, not judged: on this laptop wrk2
                  plateaus near 94 % from about 50k req/s (pilot-2,
                  2026-11-08), so a ceiling at or above that point may be the
                  generator's, not nginx's.

fio and redis (added 2026-11-13, README timeline 70, before any fio or redis
capacity data existed): `--workload fio|redis` reads <dir>/<mech>/capacity/
<stem>_<mech>.csv and writes analysis/results/<workload>_L_capacity.md. The
criteria above apply unchanged; rates are IOPS for fio. Two differences in
meaning: for fio, the "generator" is fio itself (loadgen_cpu_cores is fio's
own CPU), and the untraced ceiling is the disk's (pilot 2026-11-09: about
41600 IOPS from 50000 offered up); for redis, the generator is memtier on
12,14, and the untraced ceiling is redis's single command thread (pilot
2026-11-11: about 53900 req/s).

December fine grid (added 2026-12-04, pre-registration section 4; `--capacity-tag TAG`
reads <dir>/<mech>/capacity-TAG/ and writes <workload>_L_capacity_TAG.md; without a
tag everything above is unchanged and the November reports are byte-identical):
  Runs per rate  6 traced B runs plus untraced A1 and A2, one try, one block.
  k/6            per rate and per arm, the number of runs that are individually
                 clean (no errors, throughput >= 99 % of the rate, p99 below the
                 limit). A rate is clean only if the bracket is ok and k = all 6
                 traced runs (the rule above, unchanged). Untraced k is reported
                 beside it (2 runs).
  Sensitivity    a labelled extra column and capacity under the looser rule
                 "all but one traced run clean" (k >= n - 1, i.e. at least 5 of 6; bracket still ok).
  Failure onset  the lowest rate with at least one failed traced run (k < 6);
                 a drift bracket is listed separately.
  Wilson         6 of 6 clean has a Wilson 95 % lower bound of 0.61 on the true
                 clean rate; computed in wilson_lower and stated in the header.
  Saturation cell  (redis only; SATURATION_MIN_RATE) a rate at or above the rate
                 at which redis's single command thread is saturated. There the
                 "clean" rule is not applied. Untraced capacity = median achieved
                 throughput of the A runs, traced capacity = median achieved
                 throughput of the B runs, loss = (untraced - traced) / untraced
                 as a value. Saturation rows stay out of the clean grid.
  nginx          untraced capacity stays "at least 50000 req/s, limited by the
                 load generator" (UNTRACED_FLOOR); its loss stays the lower bound
                 (50000 - first failing traced rate) / 50000.
  Loss lower bound with a saturation cell uses the measured untraced capacity as U.

Not applied: pilot.sh's Gate 1 (60 s vs 120 s window). The A1/A2 drift check
is this test's stability criterion.
"""
import argparse
import csv
import hashlib
import os
import platform
import statistics
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MECHS = ("perf", "ebpf")
# workload -> (folder, CSV stem, rate unit). Set by --workload (default nginx,
# which keeps the nginx report byte-identical to the one generated before fio
# and redis were added on 2026-11-13, README timeline 70).
WORKLOADS = {"nginx": ("nginx-wrk2", "nginx", "req/s"), "fio": ("fio", "fio", "IOPS"),
             "redis": ("redis-memtier", "redis", "req/s")}
WL = "nginx"
UNIT = "req/s"
OUT = os.path.join(ROOT, "analysis", "results", "nginx_L_capacity.md")
P99_FACTOR = 10.0
THROUGHPUT_FLOOR = 0.99
# December fine grid constants (fixed in the pre-registration, not inferred from data).
# redis serves at most about 53900 req/s untraced (pilot 2026-11-11): its single command
# thread is saturated there. A tested rate at or above this value is a saturation cell.
SATURATION_MIN_RATE = {"redis": 55000}
# nginx's untraced capacity is not found by the grid: wrk2 plateaus near 50000 req/s
# (pilot-2, 2026-11-08), so it stays "at least 50000, limited by the load generator".
UNTRACED_FLOOR = {"nginx": 50000}
WILSON_Z = 1.959963984540054  # two-sided 95 %


def capacity_dirname(tag=None):
    return f"capacity-{tag}" if tag else "capacity"


def csv_path(mech, tag=None):
    d, stem, _ = WORKLOADS[WL]
    return os.path.join(ROOT, d, mech, capacity_dirname(tag), f"{stem}_{mech}.csv")


def out_path(workload, tag=None):
    return os.path.join(ROOT, "analysis", "results", f"{workload}_L_capacity{'_' + tag if tag else ''}.md")


def wilson_lower(k, n):
    """Lower end of the Wilson 95 % interval for a proportion k/n."""
    if n == 0:
        return 0.0
    p, z2 = k / n, WILSON_Z ** 2
    centre = p + z2 / (2 * n)
    half = WILSON_Z * ((p * (1 - p) / n + z2 / (4 * n * n)) ** 0.5)
    return max(0.0, (centre - half) / (1 + z2 / n))


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def sha256(path):
    # CRLF -> LF first, as in nginx_stats.sha256: a Windows checkout (core.autocrlf)
    # and a Linux clone then record the same checksum for the same committed file
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def git_head():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "--short=8", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def n_cpus(spec):
    """'12,14' or '12-15' -> number of CPUs."""
    n = 0
    for part in spec.split(","):
        a, _, b = part.partition("-")
        n += (int(b) - int(a) + 1) if b else 1
    return n


def run_clean(r, ref_p99):
    return (int(r["errors"]) == 0
            and float(r["throughput"]) >= THROUGHPUT_FLOOR * float(r["rate_target"])
            and float(r["p99_ms"]) < P99_FACTOR * ref_p99)


def analyse(rows, sat_min=None, untraced_floor=None):
    """rows: one mechanism's CSV rows. Returns {scope: result dict}.

    sat_min: rates >= sat_min are saturation cells, kept out of the clean grid and reported
    as values (december grid, redis). untraced_floor: the untraced capacity to use in the
    loss lower bound when the grid does not find it (nginx: 50000). Both None = November
    behaviour."""
    for r in rows:
        if r["role"].startswith("W"):
            raise ValueError(f"warm-up row in CSV: {r['run_id']}")
    all_rows = rows
    if sat_min is not None:
        rows = [r for r in all_rows if int(r["rate_target"]) < sat_min]
    rates = sorted({int(r["rate_target"]) for r in rows})
    lowest = [float(r["p99_ms"]) for r in rows
              if r["traced"] == "0" and int(r["rate_target"]) == rates[0]]
    ref_p99 = statistics.median(lowest)
    out = {}
    for scope in sorted({r["scope"] for r in rows}):
        per_rate = []
        for rate in rates:
            cell = [r for r in rows if r["scope"] == scope and int(r["rate_target"]) == rate]
            if not cell:
                continue
            verdicts = {r["bracket_verdict"] for r in cell}
            if len(verdicts) != 1:
                raise ValueError(f"{scope} {rate}: mixed bracket verdicts {verdicts}")
            stable = verdicts == {"ok"}
            a = [r for r in cell if r["traced"] == "0"]
            b = [r for r in cell if r["traced"] == "1"]
            gen = n_cpus(cell[0]["gen_cpus"])
            k_a = sum(run_clean(r, ref_p99) for r in a)
            k_b = sum(run_clean(r, ref_p99) for r in b)
            per_rate.append({
                "rate": rate, "verdict": verdicts.pop(), "n_a": len(a), "n_b": len(b),
                "k_a": k_a, "k_b": k_b,
                "clean_a": stable and bool(a) and k_a == len(a),
                "clean_b": stable and bool(b) and k_b == len(b),
                "clean_b5": stable and len(b) >= 2 and k_b >= len(b) - 1,  # sensitivity: all but one
                "p99_a": statistics.median(float(r["p99_ms"]) for r in a) if a else None,
                "p99_b": statistics.median(float(r["p99_ms"]) for r in b) if b else None,
                "gen_a": 100 * statistics.median(float(r["loadgen_cpu_cores"]) for r in a) / gen if a else None,
                "gen_b": 100 * statistics.median(float(r["loadgen_cpu_cores"]) for r in b) / gen if b else None,
                "lost_max": max((int(r["mech_lost"]) for r in b), default=0),
                "drop_med": statistics.median(float(r["mech_drop_rate"]) for r in b) if b else None,
            })
        cap_b = capacity(per_rate, "clean_b")
        above = [float(r["throughput"]) for r in rows if r["scope"] == scope and r["traced"] == "1"
                 and (cap_b[0] is None or int(r["rate_target"]) > cap_b[0])]
        sat = []
        if sat_min is not None:
            for rate in sorted({int(r["rate_target"]) for r in all_rows if int(r["rate_target"]) >= sat_min}):
                cell = [r for r in all_rows if r["scope"] == scope and int(r["rate_target"]) == rate]
                if not cell:
                    continue
                verdicts = {r["bracket_verdict"] for r in cell}
                if len(verdicts) != 1:
                    raise ValueError(f"{scope} {rate}: mixed bracket verdicts {verdicts}")
                a = [float(r["throughput"]) for r in cell if r["traced"] == "0"]
                b = [float(r["throughput"]) for r in cell if r["traced"] == "1"]
                u = statistics.median(a) if a else None
                t = statistics.median(b) if b else None
                sat.append({"rate": rate, "verdict": verdicts.pop(), "n_a": len(a), "n_b": len(b),
                            "drifted": cell[0]["bracket_verdict"] != "ok",
                            "untraced": u, "traced": t, "loss": (u - t) / u if a and b else None,
                            "lost_max": max((int(r["mech_lost"]) for r in cell if r["traced"] == "1"), default=0)})
        u_ref = sat[0]["untraced"] if sat else untraced_floor  # None if the saturation cell has no untraced run
        out[scope] = {"ref_p99": ref_p99, "rates": per_rate, "sat": sat, "u_ref": u_ref,
                      "cap_a": capacity(per_rate, "clean_a"), "cap_b": cap_b,
                      "cap_b5": capacity(per_rate, "clean_b5"),
                      "onset_run": next((p["rate"] for p in per_rate if p["k_b"] < p["n_b"]), None),
                      "fail_a": first_fail(per_rate, "clean_a"), "fail_b": first_fail(per_rate, "clean_b"),
                      "plateau_b": (min(above), max(above)) if above and not cap_b[1] else None,
                      "onset": next((p["rate"] for p in per_rate if p["lost_max"] > 0), None)}
    return out


def capacity(per_rate, key):
    """(capacity or None, top_reached, [clean rates above the first failure])."""
    cap, failed, stray = None, False, []
    for p in per_rate:
        if p[key] and not failed:
            cap = p["rate"]
        elif p[key]:
            stray.append(p["rate"])
        else:
            failed = True
    return cap, (not failed and bool(per_rate)), stray


def first_fail(per_rate, key):
    """The lowest tested rate at which the arm is not clean (the upper end of its capacity
    interval), or None if it is clean at every tested rate."""
    return next((p["rate"] for p in per_rate if not p[key]), None)


def interval_text(cap, fail):
    """An arm's capacity interval: highest clean rate <= C < first failing rate."""
    if fail is None:
        return f">= {cap} (clean at every tested rate)"
    if cap is None:
        return f"< {fail} (not clean at the lowest tested rate)"
    return f"{cap} <= C < {fail}"


def _u(res):
    """The untraced capacity U of the loss: the saturation cell's measured value, else the fixed
    floor (nginx), else the grid's untraced capacity (November behaviour)."""
    if res.get("sat"):
        return res["u_ref"]
    return res.get("u_ref") or res["cap_a"][0]


def loss_bound(res):
    """-> (lower bound on the loss in rate units, the same in % of the untraced capacity,
    grid step at the traced failure), or (None, None, None) when undefined (no untraced
    capacity, or a traced arm that never failed). See the module docstring."""
    ca, cb, fb = _u(res), res["cap_b"][0], res["fail_b"]
    if ca is None or fb is None:
        return None, None, None
    return ca - fb, 100 * (ca - fb) / ca, (fb - cb if cb is not None else None)


def loss_text(res, top):
    ca, fb = _u(res), res["fail_b"]
    if ca is None and res.get("sat"):
        return "NA (no untraced runs in the saturation cell)"
    if ca is None:
        return "undefined: untraced not clean even at the lowest tested rate"
    if fb is None:
        return f"not detectable up to {top} {UNIT} (traced clean at every tested rate; bound, not zero)"
    d, pct, step = loss_bound(res)
    if d < 0:
        return f"no loss detectable at the {step}-{UNIT} grid step (not shown to be zero)"
    if d == 0:
        return (f"> 0 {UNIT} (traced first failed at {fb}, where untraced was clean); "
                "size not resolved by the rate grid")
    return f">= {d:g} {UNIT} (>= {pct:.1f} % of untraced capacity {ca:g}); lower bound, traced first failed at {fb}"


def plateau_text(res):
    if res["plateau_b"] is None:
        return "NA (traced clean at every tested rate)"
    lo, hi = res["plateau_b"]
    return f"{lo:.0f} to {hi:.0f} {UNIT} (descriptive)"


def fmt(x, nd=2):
    return "NA" if x is None else f"{x:.{nd}f}"


def fine_header(results):
    """Header lines of the December fine-grid report (no effect on the November output)."""
    n = max((p["n_b"] for _, by in results for res in by.values() for p in res["rates"]), default=6)
    lines = ["", "December fine grid (pre-registration section 4): one try per cell, "
                 f"{n} traced runs per rate, in separate result directories from the November data.",
             f"- k/{n}: traced runs clean at that rate, per arm. A rate is clean only if all {n} traced runs "
             "are clean and the bracket is ok.",
             f"- {n} of {n} clean has a Wilson 95 % lower bound of {wilson_lower(n, n):.2f} on the true clean rate.",
             f"- Sensitivity (labelled, not the capacity rule): \"at least {n - 1} of {n}\" traced runs clean (all but one).",
             "- Failure onset: the lowest rate with at least one failed traced run."]
    if WL in UNTRACED_FLOOR:
        u = UNTRACED_FLOOR[WL]
        lines.append(f"- Untraced capacity is not found by this grid: it stays at least {u} {UNIT}, limited by the "
                     f"load generator. The throughput loss therefore stays a lower bound, "
                     f"({u} - first failing traced rate) / {u}.")
    if WL in SATURATION_MIN_RATE:
        m = SATURATION_MIN_RATE[WL]
        lines.append(f"- Saturation cell: a rate of {m} {UNIT} or more (the single command thread is saturated). "
                     "The clean rule is not applied there: untraced capacity is the median achieved throughput of the "
                     "untraced runs, traced capacity the median achieved throughput of the traced runs, and the loss is "
                     "(untraced - traced) / untraced, a value (not a bound).")
    return lines


def sat_headline(sc):
    """The headline loss of a saturation cell: a value, with NA and drift stated, never a crash."""
    head = f"- headline loss (saturation cell, value) at {sc['rate']} {UNIT}: "
    if sc["loss"] is None:
        miss = "untraced" if not sc["n_a"] else "traced"
        return head + f"NA (no {miss} runs in the cell)"
    s = head + f"{100 * sc['loss']:.1f} %"
    if sc["drifted"]:
        s += "; bracket drifted: value reported, A-B-A stability not shown"
    return s


def render(results, inputs, fine=False, tag=None):
    title = f"# {WL} capacity and drop onset, Platform L" + (f" (fine grid, tag `{tag}`)" if fine and tag else "")
    lines = [title, "",
             "Generated by `analysis/capacity_report.py`; do not edit by hand. "
             "Criteria and definitions are in that file's header.", "",
             f"- harness commit: {git_head()}",
             f"- python: {platform.python_version()}"]
    for mech, path in inputs:
        lines.append(f"- input `{os.path.relpath(path, ROOT).replace(os.sep, '/')}` sha256 `{sha256(path)}`")
    for mech, path in [(m, csv_path(m, tag)) for m in MECHS if m not in dict(inputs)]:
        lines.append(f"- {mech}: no capacity CSV yet (`{os.path.relpath(path, ROOT).replace(os.sep, '/')}`)")
    if fine:
        lines += fine_header(results)
    for mech, by_scope in results:
        for scope, res in by_scope.items():
            top = res["rates"][-1]["rate"]
            lines += ["", f"## {mech} {scope}", "",
                      f"Reference p99 (untraced, {res['rates'][0]['rate']} {UNIT}): {res['ref_p99']:.3f} ms; "
                      f"clean limit {P99_FACTOR * res['ref_p99']:.3f} ms.", ""]
            if fine:
                n = max(p["n_b"] for p in res["rates"])
                lines += [f"| rate ({UNIT}) | bracket | traced clean k/{n} | traced clean | "
                          f"traced clean, at least {n - 1} of {n} (sensitivity) | untraced clean k/{res['rates'][0]['n_a']} "
                          "| untraced clean | p99 untraced (ms) | p99 traced (ms) "
                          "| gen CPU untraced (%) | gen CPU traced (%) | max lost (events) | median drop rate |",
                          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
                for p in res["rates"]:
                    lines.append(f"| {p['rate']} | {p['verdict']} | {p['k_b']}/{p['n_b']} "
                                 f"| {'yes' if p['clean_b'] else 'no'} | {'yes' if p['clean_b5'] else 'no'} "
                                 f"| {p['k_a']}/{p['n_a']} | {'yes' if p['clean_a'] else 'no'} "
                                 f"| {fmt(p['p99_a'], 3)} | {fmt(p['p99_b'], 3)} "
                                 f"| {fmt(p['gen_a'], 1)} | {fmt(p['gen_b'], 1)} | {p['lost_max']} "
                                 f"| {fmt(p['drop_med'], 6)} |")
            else:
                lines += [f"| rate ({UNIT}) | bracket | untraced clean | traced clean | p99 untraced (ms) | p99 traced (ms) "
                          "| gen CPU untraced (%) | gen CPU traced (%) | max lost (events) | median drop rate |",
                          "|---|---|---|---|---|---|---|---|---|---|"]
                for p in res["rates"]:
                    lines.append(f"| {p['rate']} | {p['verdict']} | {'yes' if p['clean_a'] else 'no'} "
                                 f"| {'yes' if p['clean_b'] else 'no'} | {fmt(p['p99_a'], 3)} | {fmt(p['p99_b'], 3)} "
                                 f"| {fmt(p['gen_a'], 1)} | {fmt(p['gen_b'], 1)} | {p['lost_max']} "
                                 f"| {fmt(p['drop_med'], 6)} |")
            if fine:
                for sc in res["sat"]:
                    lines.append(sat_headline(sc))
            for arm, key in (("untraced", "a"), ("traced", "b")):
                if fine and key == "a" and res["u_ref"]:
                    continue  # the grid does not find the untraced capacity; the line below states the one used
                cap, _, stray = res["cap_" + key]
                s = interval_text(cap, res["fail_" + key])
                if stray:
                    s += f"; clean again above a failure at {', '.join(map(str, stray))} (not counted)"
                lines.append(f"- {arm} capacity ({UNIT}): {s}")
            if fine:
                cap5, _, stray5 = res["cap_b5"]
                n_ = max(p["n_b"] for p in res["rates"])
                lines.append(f"- traced capacity, at least {n_ - 1} of {n_} clean (sensitivity, not the rule): "
                             f"{interval_text(cap5, next((p['rate'] for p in res['rates'] if not p['clean_b5']), None))}")
                onset = res["onset_run"]
                lines.append(f"- failure onset: {onset if onset is not None else f'none up to {top}'} {UNIT} "
                             "(lowest rate with at least one failed traced run)")
                drift = [p["rate"] for p in res["rates"] if p["verdict"] != "ok"]
                if drift:
                    lines.append(f"- drift brackets (both arms not clean): {', '.join(map(str, drift))} {UNIT}")
                if res["sat"]:
                    lines.append(f"- untraced capacity: {fmt(res['u_ref'], 0)} {UNIT} "
                                 "(saturation cell, median achieved throughput)")
                elif res["u_ref"]:
                    lines.append(f"- untraced capacity: at least {res['u_ref']} {UNIT} "
                                 "(fixed, generator-limited; not re-tested in this grid)")
            if fine and res["sat"]:
                lines.append(f"- grid lower bound (traced first failed at {res['fail_b']}, relative to the "
                             f"saturation-cell untraced capacity): {loss_text(res, top)}")
            else:
                lines.append(f"- throughput loss: {loss_text(res, top)}")
            lines.append(f"- traced throughput served above capacity (plateau): {plateau_text(res)}")
            lines.append(f"- drop onset: {res['onset'] if res['onset'] is not None else f'none up to {top}'} {UNIT}")
            if res["sat"]:
                lines += ["", f"Saturation cell(s), {mech} {scope} (value, not a bound; the clean rule is not applied):", "",
                          f"| rate ({UNIT}) | cell | bracket | untraced runs | traced runs | untraced capacity ({UNIT}, median achieved) "
                          f"| traced capacity ({UNIT}, median achieved) | loss (%) | max lost (events) |",
                          "|---|---|---|---|---|---|---|---|---|"]
                for sc in res["sat"]:
                    lines.append(f"| {sc['rate']} | saturation cell | {sc['verdict']} | {sc['n_a']} | {sc['n_b']} "
                                 f"| {fmt(sc['untraced'], 0)} | {fmt(sc['traced'], 0)} "
                                 f"| {fmt(None if sc['loss'] is None else 100 * sc['loss'], 1)} | {sc['lost_max']} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--workload", choices=sorted(WORKLOADS), default="nginx")
    ap.add_argument("--capacity-tag", default=None,
                    help="read <mech>/capacity-TAG/ (the december fine grid); default: the November data")
    args = ap.parse_args()
    global WL, UNIT, OUT
    WL, UNIT = args.workload, WORKLOADS[args.workload][2]
    tag = args.capacity_tag
    OUT = out_path(WL, tag)
    inputs = [(m, csv_path(m, tag)) for m in MECHS if os.path.isfile(csv_path(m, tag))]
    if not inputs:
        sys.exit(f"no capacity CSVs yet: run `sudo bash run_workload.sh {WL} --capacity R1,R2,..."
                 f"{' --capacity-tag ' + tag if tag else ''}` first")
    kw = {"sat_min": SATURATION_MIN_RATE.get(WL), "untraced_floor": UNTRACED_FLOOR.get(WL)} if tag else {}
    text = render([(m, analyse(load(p), **kw)) for m, p in inputs], inputs, fine=bool(tag), tag=tag)
    if args.check:
        with open(OUT, encoding="utf-8") as f:
            # the commit line legitimately changes after committing the output
            strip = lambda t: "\n".join(l for l in t.splitlines() if "harness commit" not in l)
            if strip(f.read()) != strip(text):
                sys.exit(f"{OUT} differs from a fresh computation")
        print("check ok")
        return
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
