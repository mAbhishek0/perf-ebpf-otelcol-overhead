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


def csv_path(mech):
    d, stem, _ = WORKLOADS[WL]
    return os.path.join(ROOT, d, mech, "capacity", f"{stem}_{mech}.csv")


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


def analyse(rows):
    """rows: one mechanism's CSV rows. Returns {scope: result dict}."""
    for r in rows:
        if r["role"].startswith("W"):
            raise ValueError(f"warm-up row in CSV: {r['run_id']}")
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
            per_rate.append({
                "rate": rate, "verdict": verdicts.pop(), "n_a": len(a), "n_b": len(b),
                "clean_a": stable and bool(a) and all(run_clean(r, ref_p99) for r in a),
                "clean_b": stable and bool(b) and all(run_clean(r, ref_p99) for r in b),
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
        out[scope] = {"ref_p99": ref_p99, "rates": per_rate,
                      "cap_a": capacity(per_rate, "clean_a"), "cap_b": cap_b,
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


def loss_bound(res):
    """-> (lower bound on the loss in rate units, the same in % of the untraced capacity,
    grid step at the traced failure), or (None, None, None) when undefined (no untraced
    capacity, or a traced arm that never failed). See the module docstring."""
    ca, cb, fb = res["cap_a"][0], res["cap_b"][0], res["fail_b"]
    if ca is None or fb is None:
        return None, None, None
    return ca - fb, 100 * (ca - fb) / ca, (fb - cb if cb is not None else None)


def loss_text(res, top):
    ca, fb = res["cap_a"][0], res["fail_b"]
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
    return f">= {d} {UNIT} (>= {pct:.1f} % of untraced capacity {ca}); lower bound, traced first failed at {fb}"


def plateau_text(res):
    if res["plateau_b"] is None:
        return "NA (traced clean at every tested rate)"
    lo, hi = res["plateau_b"]
    return f"{lo:.0f} to {hi:.0f} {UNIT} (descriptive)"


def fmt(x, nd=2):
    return "NA" if x is None else f"{x:.{nd}f}"


def render(results, inputs):
    lines = [f"# {WL} capacity and drop onset, Platform L", "",
             "Generated by `analysis/capacity_report.py`; do not edit by hand. "
             "Criteria and definitions are in that file's header.", "",
             f"- harness commit: {git_head()}",
             f"- python: {platform.python_version()}"]
    for mech, path in inputs:
        lines.append(f"- input `{os.path.relpath(path, ROOT).replace(os.sep, '/')}` sha256 `{sha256(path)}`")
    for mech, path in [(m, csv_path(m)) for m in MECHS if m not in dict(inputs)]:
        lines.append(f"- {mech}: no capacity CSV yet (`{os.path.relpath(path, ROOT).replace(os.sep, '/')}`)")
    for mech, by_scope in results:
        for scope, res in by_scope.items():
            top = res["rates"][-1]["rate"]
            lines += ["", f"## {mech} {scope}", "",
                      f"Reference p99 (untraced, {res['rates'][0]['rate']} {UNIT}): {res['ref_p99']:.3f} ms; "
                      f"clean limit {P99_FACTOR * res['ref_p99']:.3f} ms.", "",
                      f"| rate ({UNIT}) | bracket | untraced clean | traced clean | p99 untraced (ms) | p99 traced (ms) "
                      "| gen CPU untraced (%) | gen CPU traced (%) | max lost (events) | median drop rate |",
                      "|---|---|---|---|---|---|---|---|---|---|"]
            for p in res["rates"]:
                lines.append(f"| {p['rate']} | {p['verdict']} | {'yes' if p['clean_a'] else 'no'} "
                             f"| {'yes' if p['clean_b'] else 'no'} | {fmt(p['p99_a'], 3)} | {fmt(p['p99_b'], 3)} "
                             f"| {fmt(p['gen_a'], 1)} | {fmt(p['gen_b'], 1)} | {p['lost_max']} "
                             f"| {fmt(p['drop_med'], 6)} |")
            for arm, key in (("untraced", "a"), ("traced", "b")):
                cap, _, stray = res["cap_" + key]
                s = interval_text(cap, res["fail_" + key])
                if stray:
                    s += f"; clean again above a failure at {', '.join(map(str, stray))} (not counted)"
                lines.append(f"- {arm} capacity ({UNIT}): {s}")
            lines.append(f"- throughput loss: {loss_text(res, top)}")
            lines.append(f"- traced throughput served above capacity (plateau): {plateau_text(res)}")
            lines.append(f"- drop onset: {res['onset'] if res['onset'] is not None else f'none up to {top}'} {UNIT}")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--workload", choices=sorted(WORKLOADS), default="nginx")
    args = ap.parse_args()
    global WL, UNIT, OUT
    WL, UNIT = args.workload, WORKLOADS[args.workload][2]
    OUT = os.path.join(ROOT, "analysis", "results", f"{WL}_L_capacity.md")
    inputs = [(m, csv_path(m)) for m in MECHS if os.path.isfile(csv_path(m))]
    if not inputs:
        sys.exit(f"no capacity CSVs yet: run `sudo bash run_workload.sh {WL} --capacity R1,R2,...` first")
    text = render([(m, analyse(load(p))) for m, p in inputs], inputs)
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
