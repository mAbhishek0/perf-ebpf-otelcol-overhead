#!/usr/bin/env python3
"""Coordinated-omission bounds for the Platform L redis matrices (revision plan item 9).

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/redis_co_bound.py            # writes analysis/results/redis_L_co_bound.{csv,md}
    python3 -I analysis/redis_co_bound.py --check    # recompute, fail if the outputs differ
    python3 -I analysis/redis_co_bound.py --workers 1   # no process pool (same numbers)

Standard library only. Input: the compressed HdrHistogram in every memtier.json of the 384
runs that analysis/twoblock_stats.py uses for redis (perf, ebpf, collector; results/ and
results-block2/; the accepted try; roles A1, A2, B1..B6), decoded by analysis/hdr.py
(microsecond values). The preregistered definitions are in
docs/plans/2026-12-04-preregistration.md section 5; this is how each was made concrete.

Cells and ratios. A cell is (mechanism, scope, level). Per block, ratio = mean over the 6
B runs of the per-run statistic / mean over the 2 A runs, as in twoblock_stats.py. The pooled
ratio is the geometric mean of the two blocks' ratios (this equals twoblock_stats.py's
exp(estimate); the script checks it for the original p99 against redis_L_twoblock_stats.csv).
Per-run statistics are p99 and p999 of the run's latency distribution, taken with the
HdrHistogram C rule (the highest value equivalent to the slot holding the
round(q * N)-th sample, at least the 1st), the rule memtier itself uses.

Bound 1 (Tene correction). I = 50 / rate_target seconds (the 50 connections divided by the
rate: one request per connection per interval). For each histogram slot with value v > I
(v = the slot's highest equivalent value) and count c, c copies of each synthetic value
v - I, v - 2I, ... are added while the value is >= I. p99 and p999 are then recomputed on
the augmented weighted sample. Nothing is added when no value exceeds I.

Guard. The Totals Time-Serie holds one entry per second; entries 0..119 are the 120 full
seconds, entry 120 is the final partial tick and is ignored. Cumulative shortfall after
second s = rate * (s + 1) - sum of counts of entries 0..s. A run is flagged "behind
schedule" if its largest shortfall exceeds rate / 50 requests (one 20 ms rate-limiter
interval of the schedule, my choice: the preregistration does not fix a tolerance). The
largest shortfall and the lowest per-second count are written out for every cell.

Bound 2 (burst-schedule latency model, not a strict bound: independent draws and no carry-over
between ticks make it non-conservative in the tail, while charging every request to the tick start
makes it pessimistic relative to a smoothly paced open-loop client). n = rate / 2500 requests per tick (1, 2, 4, 8 for E1..E4). For each
run, M = 1,000,000 simulated requests: a burst position j is drawn uniformly from 1..n and the
corrected latency is the sum of j latencies drawn independently from the run's own recorded
distribution (slot values; j = 1 is a plain draw). The order of samples inside a run is not
stored, so the draws are independent. With n = 1 the model is the identity and the original
histogram is used. Each run has its own generator, random.Random(f"{SEED}:{run_id}"), so the
result does not depend on run order or on --workers. SEED = 20261204, recorded in the header. Four more seeds (SEED+1..+4) are run only to give the
Monte Carlo error of the pooled ratio (column bound2_mc_se, the sample SD over the 5 seeds);
the reported Bound 2 values stay on the preregistered seed.

Decision rule. For each cell, the pooled Bound 2 p99 ratio minus the pooled original p99 ratio
(in percentage points, 100 * difference) is compared with half of the cell's estimated p99
effect, |est_pct| / 2, from analysis/results/redis_L_twoblock_stats.csv (metric p99_ms).
If any cell exceeds it, the preregistered consequence is an open-loop arm on a spare night.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import random
import statistics
import sys
from itertools import accumulate
from operator import add

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hdr  # noqa: E402
import outputs as out_  # noqa: E402
import twoblock_stats as tb  # noqa: E402

ROOT = out_.ROOT
SEED = 20261204
# SEEDS[0] is the preregistered seed; the other four only give the Monte Carlo error
SEEDS = tuple(SEED + k for k in range(5))
M_SIM = 1_000_000
CONNECTIONS = 50
BURST_RATE = 2500
TWOBLOCK_CSV = "analysis/results/redis_L_twoblock_stats.csv"
OUT = os.path.join(ROOT, "analysis", "results")
STATS = ("p99", "p999")
Q = {"p99": 99.0, "p999": 99.9}


def pct_rule(total, q):
    """Rank of the q-th percentile in a sample of `total` (HdrHistogram C rule)."""
    return max(int(min(q, 100.0) / 100.0 * total + 0.5), 1)


def weighted_percentiles(pairs):
    """pairs: [(value, count)]; returns {"p99": v, "p999": v} by the same rule."""
    pairs = sorted(pairs)
    total = sum(c for _, c in pairs)
    out = {}
    for name, q in Q.items():
        want, run = pct_rule(total, q), 0
        for v, c in pairs:
            run += c
            if run >= want:
                out[name] = v
                break
    return out


def slot_values(h):
    """[(highest equivalent value in microseconds, count)] of the non-empty slots."""
    return [(h.highest_equivalent(i), c) for i, c in h.items()]


def bound1_pairs(pairs, interval):
    """Tene correction: add v - I, v - 2I, ... (>= I) with the count of each v > I."""
    out = list(pairs)
    for v, c in pairs:
        if v > interval:
            k = 1
            while v - k * interval >= interval:
                out.append((v - k * interval, c))
                k += 1
    return out


def bound2_percentiles(pairs, n, rng, m=M_SIM):
    """Burst model: M requests, j ~ U{1..n}, latency = sum of j draws from the run's own
    recorded distribution. n == 1 is the identity (original percentiles)."""
    if n == 1:
        return weighted_percentiles(pairs)
    vals = [v for v, _ in pairs]
    cum = list(accumulate(c for _, c in pairs))
    js = rng.choices(range(1, n + 1), k=m)
    sums = []
    for j in range(1, n + 1):
        mj = js.count(j)
        if not mj:
            continue
        s = rng.choices(vals, cum_weights=cum, k=mj)
        for _ in range(j - 1):
            s = list(map(add, s, rng.choices(vals, cum_weights=cum, k=mj)))
        sums.extend(s)
    sums.sort()
    return {name: sums[pct_rule(len(sums), q) - 1] for name, q in Q.items()}


def guard(ts, rate, seconds=120):
    """(largest cumulative shortfall in requests, lowest per-second count, flagged)."""
    cum, worst, low = 0, 0, None
    for s in range(seconds):
        c = ts[str(s)]["Count"]
        cum += c
        worst = max(worst, rate * (s + 1) - cum)
        low = c if low is None else min(low, c)
    return worst, low, worst > rate / CONNECTIONS


def analyse_run(task):
    """task = (run_id, path, rate). Returns per-run numbers in milliseconds."""
    run_id, path, rate = task
    with open(path) as f:
        d = json.load(f)
    t = d["ALL STATS"]["Totals"]
    h = hdr.Histogram(t["Percentile Latencies"]["Histogram log format"]["Compressed Histogram"])
    assert h.total == t["Count"], run_id
    pairs = slot_values(h)
    interval = CONNECTIONS / rate * 1e6  # microseconds
    n = round(rate / BURST_RATE)
    o = weighted_percentiles(pairs)
    b1 = weighted_percentiles(bound1_pairs(pairs, interval))
    b2s = [bound2_percentiles(pairs, n, random.Random(f"{sd}:{run_id}")) for sd in SEEDS]
    worst, low, flagged = guard(t["Time-Serie"], rate)
    r = {"run_id": run_id, "n_req": h.total, "shortfall": worst, "lowest_s": low,
         "flagged": flagged}
    for s in STATS:
        r["orig_" + s], r["b1_" + s], r["b2_" + s] = o[s] / 1e3, b1[s] / 1e3, b2s[0][s] / 1e3
        for k, b in enumerate(b2s):
            r[f"b2k{k}_{s}"] = b[s] / 1e3
    return r


def run_path(r):
    return os.path.join(r["_dir"], "raw", r["run_id"], "memtier.json")


def load_effects():
    """{(mech, scope, level): (est_pct, verdict)} for p99_ms from the two-block output."""
    out = {}
    with open(os.path.join(ROOT, TWOBLOCK_CSV), newline="") as f:
        for r in csv.DictReader(l for l in f if not l.startswith("#")):
            if r["metric"] == "p99_ms":
                out[(r["mechanism"], r["scope"], r["level"].lstrip("E"))] = (float(r["est_pct"]), r["verdict"])
    return out


def block_ratio(runs, key):
    a = [x[key] for x in runs if x["role"].startswith("A")]
    b = [x[key] for x in runs if x["role"].startswith("B")]
    return (sum(b) / len(b)) / (sum(a) / len(a))


def compute(cells, per_run, effects):
    """Rows: one per (mechanism, scope, level, block) with block in 1, 2, pooled."""
    rows = []
    for mech in tb.MECHS:
        for sc in tb.SCOPES:
            for lv in tb.LEVELS:
                blocks = {}
                for blk in (1, 2):
                    blocks[blk] = [dict(per_run[r["run_id"]], role=r["role"]) for r in cells[(mech, sc, lv, blk)]]
                rate = float(cells[(mech, sc, lv, 1)][0]["rate_target"])
                n = round(rate / BURST_RATE)
                base = {"mechanism": mech, "scope": sc, "level": "E" + lv, "rate_target": int(rate),
                        "interval_ms": CONNECTIONS / rate * 1e3, "burst_n": n}
                ratios = {}
                for blk in (1, 2):
                    for s in STATS:
                        for v in ("orig", "b1", "b2"):
                            ratios[(blk, s, v)] = block_ratio(blocks[blk], f"{v}_{s}")
                seed_ratios = {(blk, s, k): block_ratio(blocks[blk], f"b2k{k}_{s}")
                               for blk in (1, 2) for s in STATS for k in range(len(SEEDS))}
                for blk in (1, 2, "pooled"):
                    row = dict(base, block=blk)
                    runs = blocks[1] + blocks[2] if blk == "pooled" else blocks[blk]
                    for s in STATS:
                        r = {}
                        for v in ("orig", "b1", "b2"):
                            r[v] = (math.sqrt(ratios[(1, s, v)] * ratios[(2, s, v)]) if blk == "pooled"
                                    else ratios[(blk, s, v)])
                        row.update({f"{s}_orig_ratio": r["orig"], f"{s}_bound1_ratio": r["b1"],
                                    f"{s}_bound2_ratio": r["b2"], f"{s}_bound1_minus_orig": r["b1"] - r["orig"],
                                    f"{s}_bound2_minus_orig": r["b2"] - r["orig"]})
                    for s in STATS:
                        per_seed = [math.sqrt(seed_ratios[(1, s, k)] * seed_ratios[(2, s, k)]) if blk == "pooled"
                                    else seed_ratios[(blk, s, k)] for k in range(len(SEEDS))]
                        row[f"{s}_bound2_mc_se"] = statistics.stdev(per_seed)
                    row["runs"] = len(runs)
                    row["runs_flagged_behind"] = sum(x["flagged"] for x in runs)
                    row["max_shortfall_req"] = max(x["shortfall"] for x in runs)
                    row["max_shortfall_ms"] = row["max_shortfall_req"] / rate * 1e3
                    row["lowest_second_count"] = min(x["lowest_s"] for x in runs)
                    dec = {"twoblock_est_pct": "NA", "orig_matches_twoblock": "NA", "half_effect_pct_pts": "NA",
                           "bound2_change_pct_pts": "NA", "rule_exceeded": "NA", "twoblock_verdict": "NA"}
                    if blk == "pooled":
                        est, verdict = effects[(mech, sc, lv)]
                        change = 100 * row["p99_bound2_minus_orig"]
                        dec = {"twoblock_est_pct": est,
                               "orig_matches_twoblock": "yes" if abs(100 * (row["p99_orig_ratio"] - 1) - est) < 1e-4 else "NO",
                               "half_effect_pct_pts": abs(est) / 2, "bound2_change_pct_pts": change,
                               "rule_exceeded": "yes" if abs(change) > abs(est) / 2 else "no",
                               "twoblock_verdict": verdict}
                    row.update(dec)
                    rows.append(row)
    return rows


COLUMNS = (["mechanism", "scope", "level", "rate_target", "interval_ms", "burst_n", "block"]
           + [f"{s}_{k}" for s in STATS for k in ("orig_ratio", "bound1_ratio", "bound2_ratio",
                                                  "bound1_minus_orig", "bound2_minus_orig", "bound2_mc_se")]
           + ["runs", "runs_flagged_behind", "max_shortfall_req", "max_shortfall_ms", "lowest_second_count",
              "twoblock_est_pct", "orig_matches_twoblock", "half_effect_pct_pts", "bound2_change_pct_pts",
              "rule_exceeded", "twoblock_verdict"])


def input_digest(cells):
    h = hashlib.sha256()
    n = 0
    for k in sorted(cells):
        for r in sorted(cells[k], key=lambda r: r["run_id"]):
            p = run_path(r)
            with open(p, "rb") as f:
                h.update(f"{os.path.relpath(p, ROOT)} {hashlib.sha256(f.read()).hexdigest()}\n".encode())
            n += 1
    return n, h.hexdigest()


def render(cells, rows):
    paths = [os.path.join(ROOT, TWOBLOCK_CSV)] + [os.path.join(ROOT, p) for p in tb.inputs("redis").values()]
    n_files, digest = input_digest(cells)
    head = out_.header("redis_co_bound.py", paths, "")
    head += [f"input {n_files} memtier.json files, sha256 over sorted (path, sha256) lines: {digest}",
             f"bound 2: main seed {SEED}, per-run generator random.Random(\"{SEED}:<run_id>\"), {M_SIM} simulated requests per run; "
             f"mc_se = sample SD of the pooled ratio over seeds {list(SEEDS)} (the standard error of the single-seed main value)",
             "bound 1: I = 50 / rate_target s; guard: flagged if cumulative shortfall > rate / 50 requests"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: (f"{r[k]:.6g}" if isinstance(r[k], float) else r[k]) for k in COLUMNS})
    csv_text = "".join("# " + l + "\n" for l in head) + buf.getvalue()

    f3 = lambda x: f"{x:.4f}"
    pooled = [r for r in rows if r["block"] == "pooled"]
    md = ["# Platform L, redis: coordinated-omission bounds (generated — do not edit by hand)", ""]
    md += [l + "  " for l in head]
    md += ["", "Method and definitions: docstring of `analysis/redis_co_bound.py` and "
           "`docs/plans/2026-12-04-preregistration.md` section 5. Ratios are traced / untraced "
           "(1.0000 = no change), computed per run from memtier's HdrHistogram. "
           "Original = the histogram's own p99 / p999; Bound 1 = Tene correction; Bound 2 = burst model "
           "(identity at E1, where n = 1). Pooled = geometric mean of the two blocks.", ""]
    for s in STATS:
        md += [f"## {s}: pooled over both blocks", "",
               "| mechanism | scope | level | n | original | Bound 1 | Bound 2 | B1 − orig | B2 − orig | Bound 2 MC SE |",
               "|---|---|---|---|---|---|---|---|---|---|"]
        for r in pooled:
            md.append(f"| {r['mechanism']} | {r['scope']} | {r['level']} | {r['burst_n']} | "
                      f"{f3(r[s + '_orig_ratio'])} | {f3(r[s + '_bound1_ratio'])} | {f3(r[s + '_bound2_ratio'])} | "
                      f"{r[s + '_bound1_minus_orig']:+.4f} | {r[s + '_bound2_minus_orig']:+.4f} | {r[s + '_bound2_mc_se']:.4f} |")
        md.append("")
    md += ["## Guard (per-second counts against the schedule)", "",
           "| mechanism | scope | level | runs | flagged behind | max cumulative shortfall (requests) | (ms of schedule) | lowest 1 s count |",
           "|---|---|---|---|---|---|---|---|"]
    for r in pooled:
        md.append(f"| {r['mechanism']} | {r['scope']} | {r['level']} | {r['runs']} | {r['runs_flagged_behind']} | "
                  f"{r['max_shortfall_req']:.0f} | {r['max_shortfall_ms']:.1f} | {r['lowest_second_count']} |")
    exceeded = [r for r in pooled if r["rule_exceeded"] == "yes"]
    md += ["", "## Decision rule (p99, pooled cells)", "",
           "Rule: does Bound 2 change the pooled p99 ratio by more than half of the cell's estimated effect "
           "(`est_pct` of metric p99_ms in `redis_L_twoblock_stats.csv`)? Units: percentage points.", "",
           "| mechanism | scope | level | two-block est % | half | Bound 2 change | exceeded | two-block verdict | original ratio matches two-block |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in pooled:
        md.append(f"| {r['mechanism']} | {r['scope']} | {r['level']} | {r['twoblock_est_pct']:.3f} | "
                  f"{r['half_effect_pct_pts']:.3f} | {r['bound2_change_pct_pts']:+.3f} | {r['rule_exceeded']} | "
                  f"{r['twoblock_verdict']} | {r['orig_matches_twoblock']} |")
    tested = [r for r in exceeded if r["twoblock_verdict"] == "effect"]
    md += ["", f"Rule exceeded in {len(exceeded)} of {len(pooled)} pooled cells ("
           + ", ".join(f"{r['mechanism']} {r['scope']} {r['level']}" for r in exceeded) + ").",
           f"{len(exceeded) - len(tested)} of them have estimated effects near 0 (verdict not \"effect\"), where any change "
           "exceeds half the effect, so the rule is degenerate there. "
           "The cells with a tested effect that exceed it: "
           + (", ".join(f"{r['mechanism']} {r['scope']} {r['level']} (change {r['bound2_change_pct_pts']:+.2f} pp, "
                        f"half-effect {r['half_effect_pct_pts']:.2f} pp, Monte Carlo SE {100 * r['p99_bound2_mc_se']:.2f} pp)"
                        for r in tested) or "none") + ".",
           f"Runs flagged behind schedule: {sum(r['runs_flagged_behind'] for r in rows if r['block'] != 'pooled')} "
           f"of {sum(r['runs'] for r in rows if r['block'] != 'pooled')}.", ""]
    return csv_text, "\n".join(md)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if the committed outputs differ")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    a = ap.parse_args()
    cells = tb.load("redis")
    tasks = sorted((r["run_id"], run_path(r), float(r["rate_target"])) for rows in cells.values() for r in rows)
    if a.workers > 1:
        import multiprocessing
        with multiprocessing.Pool(a.workers) as pool:
            res = pool.map(analyse_run, tasks, chunksize=1)
    else:
        res = [analyse_run(t) for t in tasks]
    per_run = {r["run_id"]: r for r in res}
    # the histogram's own percentiles must equal the CSV's (memtier's Totals p99.00 / p99.90)
    for rows in cells.values():
        for r in rows:
            assert abs(per_run[r["run_id"]]["orig_p99"] - float(r["p99_ms"])) < 5e-4, r["run_id"]
            assert abs(per_run[r["run_id"]]["orig_p999"] - float(r["p999_ms"])) < 5e-4, r["run_id"]
    rows = compute(cells, per_run, load_effects())
    csv_text, md_text = render(cells, rows)
    for name, text in (("redis_L_co_bound.csv", csv_text), ("redis_L_co_bound.md", md_text)):
        out_.write_or_check(os.path.join(OUT, name), text, a.check)
    print("outputs reproduce" if a.check else "wrote analysis/results/redis_L_co_bound.{csv,md}")


if __name__ == "__main__":
    main()
