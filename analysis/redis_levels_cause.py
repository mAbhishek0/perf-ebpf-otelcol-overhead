#!/usr/bin/env python3
"""What sets redis's second latency level? Tests of the memtier rate-limiter burst idea (revision Task 10).

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/redis_levels_cause.py            # writes analysis/results/redis_L_levels_cause.md
    python3 -I analysis/redis_levels_cause.py --check    # recompute, fail if the output differs

Standard library only; no random numbers. Inputs: the 6 redis matrix CSVs (through analysis/redis_levels.py,
which labels each run main or second level from redis's event-loop cycles per second, plan R18), and the
1-thread pacing diagnostics redis-memtier/diag/20261112-185303 (2500 req/s) and 20261112-194555 (5000 req/s):
their report.txt and, per run, sends.txt (kernel tcp_sendmsg timestamps of memtier for 2 s in the middle of
the window, captured with bpftrace). The 2-thread diagnostic report (20261112-174819) is quoted only.

Every test is EXPLORATORY (post hoc, run after the levels were seen); no multiplicity control is applied and
no result below is a confirmed effect. Fisher exact tests are two-sided, summing the probability of every
table at most as likely as the observed one.

What rests on a description and not on a source read: memtier 2.5.2's rate limiter (budget refilled every
20 ms per connection, timer started at connect). This run had no way to read its source; the evidence here is
what the repository's README / plan R6 say, plus the send captures in the diagnostics, which do show bursts.

The output starts with provenance lines (harness commit, Python version, sha256 of every input); --check
ignores only the harness-commit line.
"""
import argparse
import csv
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nginx_stats as ns  # noqa: E402
import outputs as out_  # noqa: E402
import redis_levels as rl  # noqa: E402

DIAG = (("20261112-185303", 2500), ("20261112-194555", 5000))
BURST_GAP_NS = 2_000_000       # a gap above 2 ms between two sends starts a new burst (bursts are about 1-3 ms wide, 20 ms apart)
TIE_COVARIATES = ("freq_max_khz",)   # capped at 2.9 GHz: most runs tie, so a sign test on it is meaningless
PERCENTILE_COVARIATES = ("loadgen_cpu_cores", "workload_cpu_cores", "freq_min_khz", "freq_max_khz",
                         "irq_workload_delta", "irq_dev_delta", "irq_timer_delta", "softirq_net_rx_delta",
                         "gap_s", "memtier_ramp_ops_per_sec", "loop_us_per_cycle", "throughput")


# ---------- statistics ----------

def fisher_two_sided(a, b, c, d):
    """Exact two-sided Fisher p for the table [[a, b], [c, d]]: sum of the probabilities of all tables with the
    same margins that are at most as likely as the observed one (relative tolerance 1e-9)."""
    r1, r2, c1 = a + b, c + d, a + c
    n = r1 + r2

    def prob(x):
        return math.comb(r1, x) * math.comb(r2, c1 - x) / math.comb(n, c1)

    p_obs = prob(a)
    lo, hi = max(0, c1 - r2), min(r1, c1)
    return min(1.0, sum(prob(x) for x in range(lo, hi + 1) if prob(x) <= p_obs * (1 + 1e-9)))


def sign_test_two_sided(k, n):
    """Exact two-sided binomial (p = 0.5) p-value for k successes in n trials."""
    pk = math.comb(n, k)
    return min(1.0, sum(math.comb(n, x) for x in range(n + 1) if math.comb(n, x) <= pk) / 2 ** n)


def newcombe_diff_ci(x1, n1, x2, n2, z=1.959964):
    """Newcombe hybrid-score 95 % CI (method 10, Wilson intervals) for p1 - p2; x = events, n = trials.
    Returns (difference, lower, upper)."""
    def wilson(x, n):
        p = x / n
        d = 1 + z * z / n
        c = (p + z * z / (2 * n)) / d
        h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
        return p, c - h, c + h
    p1, l1, u1 = wilson(x1, n1)
    p2, l2, u2 = wilson(x2, n2)
    return (p1 - p2, p1 - p2 - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2),
            p1 - p2 + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2))


def percentile_in_group(values, i):
    """Mid-rank percentile (0..1) of values[i] within values (ties share the average rank)."""
    return (ns.avg_ranks(values)[i] - 0.5) / len(values)


def burst_stats(ts_ns):
    """Burst structure of one send capture: sorted timestamps in ns -> dict with burst count, median burst size
    and width (first to last send, us), median spacing between sends inside a burst (us), and the mean and
    population SD of the burst-start-to-burst-start interval (ms). The first and last burst of a capture are
    dropped from size, width and spacing (they can be cut by the capture window)."""
    ts = sorted(ts_ns)
    bursts, cur = [], [ts[0]]
    for a, b in zip(ts, ts[1:]):
        if b - a > BURST_GAP_NS:
            bursts.append(cur)
            cur = [b]
        else:
            cur.append(b)
    bursts.append(cur)
    full = bursts[1:-1] if len(bursts) > 2 else bursts
    starts = [b[0] for b in bursts]
    iv = [(y - x) / 1e6 for x, y in zip(starts, starts[1:])]
    return {"bursts": len(bursts),
            "size": statistics.median(len(b) for b in full),
            "width_us": statistics.median((b[-1] - b[0]) / 1e3 for b in full),
            "spacing_us": statistics.median((y - x) / 1e3 for b in full for x, y in zip(b, b[1:])),
            "iv_mean_ms": statistics.mean(iv) if iv else float("nan"),
            "iv_sd_ms": statistics.pstdev(iv) if iv else float("nan")}


def parse_report(text):
    """report.txt of diag_redis_pacing.sh -> list of dicts (variant, rep, p99_ms, loops_s) for table rows."""
    rows = []
    for line in text.splitlines():
        f = line.split()
        if len(f) >= 9 and f[0] in ("t1", "base") and f[1].isdigit():
            rows.append({"variant": f[0], "rep": int(f[1]), "p99_ms": float(f[3]), "loops_s": float(f[6]),
                         "gen_c": float(f[8]), "offset_ms": f[12] if len(f) > 12 else "-"})
    return rows


def label_diag(rows, threshold=0.94):
    """Adds level: second if loops_s < threshold x median loops_s of the same variant (same rule as redis_levels.py)."""
    med = statistics.median(r["loops_s"] for r in rows)
    return [dict(r, level="second" if r["loops_s"] < threshold * med else "main") for r in rows]


# ---------- data ----------

def matrix(root):
    """-> (classified rows with raw fields merged)."""
    raw = rl.load(root)
    by = {(r["block"], r["run_id"]): r for r in raw}
    out = []
    for c in rl.classify(raw):
        r = dict(by[(c["block"], c["run_id"])])
        r.update(c)
        r["loop_us_per_cycle"] = float(r["redis_loop_us_delta"]) / float(r["redis_loop_cycles_delta"])
        r["rate"] = int(r["rate_target"])
        out.append(r)
    return out


def diag_inputs(root):
    paths = []
    for d, _ in DIAG:
        base = os.path.join(root, "redis-memtier", "diag", d)
        paths.append(os.path.join(base, "report.txt"))
        paths += [os.path.join(base, "raw", f"t1_r{i}", "sends.txt") for i in range(1, 17)]
    return paths


def read_sends(path):
    with open(path) as f:
        return [int(l.split()[0]) for l in f if l.strip() and l[0].isdigit()]


def f2(x, nd=2):
    return f"{x:.{nd}f}"


# ---------- report ----------

VERDICT = """## Verdict: open. The burst-shape idea is not supported; the cause of the second level is not identified

Question (reviewer, Task 10): is the second latency level in the redis runs (12 of 384 runs, labelled by
`analysis/redis_levels.py`) caused by the burst timing of memtier's rate limiter? Source status: memtier 2.5.2's
source was NOT read in this run (no web access). What is said below about its rate limiter (budget refilled every
20 ms per connection) rests on plan R6 and the redis-memtier README, and the send captures below are the
repository's own measurements.

What the data show (all tests exploratory, post hoc):

1. The level is a difference in redis's batching, not in throughput. Second-level runs have 0.880 to 0.932 of
   the event-loop cycles per second of comparable runs (section 3), at the same throughput. In the 2500 req/s
   diagnostic that is 176 against 199 cycles/s (median, 3 against 13 runs), i.e. about 3.5 against 4.0 cycles per
   20 ms tick. Section 1 pools different cells, so it isolates the gap only for untraced runs at 10000 req/s
   (594 against 541 cycles/s, 22 against 2 runs); section 3 compares each run with its own cell. Redis CPU is lower
   on the second level (0 of 12 runs above their group's median, nominal sign-test p = 0.0005, section 4; this is
   what fewer cycles would give, so it is a consequence and not a cause).
2. The latency cost is small and mostly at low rates. The 7 second-level runs at 2500 and 5000 req/s, plus
   one at 10000 req/s (collector narrow E3, block 1), have p99 6 to 9 % above their cell's main-level runs (ratios
   1.059 to 1.092); the other 4 runs, all at 10000 req/s in block 2, have 1 to 2 % (1.007 to 1.021; section 3).
3. Memtier's bursts match the README's arithmetic, and their shape does not separate the levels. The 2 s send
   captures show 50 sends per burst at 2500 req/s and 100 at 5000, bursts 20.00 ms apart at 2500 (19.6 ms
   mean start-to-start interval at 5000, where a burst is about 2.6 ms wide and can be split by my 2 ms rule), the same
   burst width (1064 against 1070 us at 2500; 2597 against 2595 us at 5000), the same spacing between sends
   (19.5 against 19.6 us; 18.6 against 18.6 us) and the same memtier CPU on both levels (section 5). With only 5
   second-level runs in total (3 at 2500, 2 at 5000) a small difference could be missed, but there is no sign of
   one. So a burst-shape explanation is not supported in the 1-thread setup. (In the earlier 2-thread diagnostic
   the level did track the offset between the two threads' bursts, 2 fast runs against 6; that setup was dropped
   by plan R17.)
4. No detectable difference with tracing, with low power. 2 of 96 untraced runs (2.1 %) and 10 of 288 traced
   runs (3.5 %) are on the second level (Fisher exact p = 0.74; traced minus untraced +1.4 percentage points,
   95 % CI -4.0 to +4.6 by the Newcombe hybrid score, section 2; 12 events in all). Not the block (6 and 6 of 192), not the
   scope (7 narrow, 5 wide), and no position in the cell stands out (section 2; 1 to 3 of 48 for every role).
   This sits in tension with the collector lead in item 5 (9 of the 12, exploratory, 5 looks): tracing as a
   whole shows no difference, yet one mechanism holds most of the events, so the data cannot say either way.
5. Two patterns that are unexplained leads, not findings. The collector matrix holds 9 of the 12 (9 of 128 runs
   against 3 of 256 for perf and eBPF; nominal Fisher p = 0.0034, one of 5 tests looked at, so about 0.017 if
   Bonferroni-corrected over those 5). The collector's redis receiver sends INFO commands to redis during the
   window; but the second level is no more frequent under the 1 s wide scrape than under the 15 s narrow one
   (4 and 5 of the collector's 9), and untraced collector runs are 1 of 32. No second-level run occurs at
   20000 req/s (0 of 96 against 12 of 288 at the lower rates; nominal p = 0.043, not significant after correction
   for 5 tests). And the second-level runs have lower memtier CPU and throughput than their group (2 of 12 above
   the median, nominal sign-test p = 0.039 each; one of 12 covariates looked at, so this is about what chance gives).

What would test the remaining ideas, none of which this data can: (a) record the phase between memtier's burst
start and redis's own periodic work (serverCron runs every 100 ms, which is 5 bursts at 20 ms); (b) read memtier
2.5.2's timer code to check whether the burst phase is fixed from connection time; (c) pin the collector's redis
connection (INFO) off, to see if the collector excess goes away. Until then the paper should say: the second
level is a redis-side batching difference seen in 3.1 % of runs, it is not explained, no difference in how
often it occurs was detected with tracing (low power), and it costs about 6 to 9 % in p99 at rates up to 5000 req/s.
"""


def render(root):
    rows = matrix(root)
    n_all, second = len(rows), [r for r in rows if r["level"] == "second"]
    inputs = [p for _, p in rl.input_paths(root)]
    hdr = out_.header("redis_levels_cause.py", inputs + diag_inputs(root) + [os.path.join(root, "analysis", "redis_levels.py")], "")
    L = ["# Redis second latency level: tests of its cause (Platform L, generated, do not edit by hand)", ""]
    L += [h + "  " for h in hdr]
    L += ["", "Generated by `analysis/redis_levels_cause.py`. All tests are exploratory (post hoc). The level label comes from "
          "`analysis/redis_levels.py` (cycles per second below 0.94 of the comparable runs). "
          "A run on the second level is one whose redis event loop ran fewer cycles per second for the same throughput.", ""]
    L += [VERDICT, ""]

    # 1. batching arithmetic
    L += ["## 1. Requests per event-loop cycle, by rate and level", "",
          "throughput / (event-loop cycles per second), median over the runs in the row. One memtier burst is "
          "rate/50 requests per connection-tick x 50 connections = rate/50 requests every 20 ms, so a tick holds "
          "`rate / 50` requests (50 at 2500 req/s, 100 at 5000, 200 at 10000, 400 at 20000). 'cycles per tick' = "
          "cycles per second / 50.", "",
          "| rate (req/s) | traced | level | runs | cycles/s | cycles per 20 ms tick | requests per cycle | us per cycle |",
          "|---|---|---|---|---|---|---|---|"]
    for rate in sorted({r["rate"] for r in rows}):
        for traced in ("0", "1"):
            for lv in ("main", "second"):
                g = [r for r in rows if r["rate"] == rate and r["traced"] == traced and r["level"] == lv]
                if not g:
                    continue
                cps = statistics.median(float(r["cycles_per_s"]) for r in g)
                rpc = statistics.median(float(r["throughput"]) / float(r["cycles_per_s"]) for r in g)
                upc = statistics.median(r["loop_us_per_cycle"] for r in g)
                L.append(f"| {rate} | {'traced' if traced == '1' else 'untraced'} | {lv} | {len(g)} | {f2(cps, 1)} | "
                         f"{f2(cps / 50)} | {f2(rpc, 1)} | {f2(upc, 1)} |")

    # 2. frequency tables
    L += ["", f"## 2. How often is a run on the second level ({len(second)} of {n_all} runs, warm-ups excluded)", ""]

    def tab(title, keyf, keys, col):
        L.append(f"**{title}**")
        L.append("")
        L.append(f"| {col} | second / runs |")
        L.append("|---|---|")
        for k in keys:
            g = [r for r in rows if keyf(r) == k]
            L.append(f"| {k} | {sum(r['level'] == 'second' for r in g)} / {len(g)} |")
        L.append("")

    tab("By mechanism", lambda r: r["mechanism"], ("perf", "ebpf", "collector"), "mechanism")
    tab("By scope", lambda r: r["scope"], ("narrow", "wide"), "scope")
    tab("By rate (req/s)", lambda r: r["rate"], sorted({r["rate"] for r in rows}), "rate (req/s)")
    tab("By traced", lambda r: "traced" if r["traced"] == "1" else "untraced", ("untraced", "traced"), "condition")
    tab("By block", lambda r: r["block"], ("1", "2"), "block")
    tab("By role (position within the cell: A1, B1..B6, A2)", lambda r: r["role"],
        ("A1", "B1", "B2", "B3", "B4", "B5", "B6", "A2"), "role")

    def fisher(label, sel):
        a = sum(1 for r in rows if sel(r) and r["level"] == "second")
        b = sum(1 for r in rows if sel(r) and r["level"] == "main")
        c = sum(1 for r in rows if not sel(r) and r["level"] == "second")
        d = sum(1 for r in rows if not sel(r) and r["level"] == "main")
        return f"| {label} | {a} / {a + b} | {c} / {c + d} | {fisher_two_sided(a, b, c, d):.4f} |"

    L += ["**Exploratory Fisher exact tests** (two-sided; 5 looks, no correction; a p-value here only says how "
          "unusual the split is under equal frequency, not that an effect exists)", "",
          "| split | second / runs (first group) | second / runs (rest) | p |", "|---|---|---|---|",
          fisher("traced vs untraced", lambda r: r["traced"] == "1"),
          fisher("collector vs perf+eBPF", lambda r: r["mechanism"] == "collector"),
          fisher("20000 req/s vs lower rates", lambda r: r["rate"] == 20000),
          fisher("block 1 vs block 2", lambda r: r["block"] == "1"),
          fisher("wide vs narrow", lambda r: r["scope"] == "wide"), ""]
    xt = sum(1 for r in rows if r["traced"] == "1" and r["level"] == "second")
    nt = sum(1 for r in rows if r["traced"] == "1")
    xu = sum(1 for r in rows if r["traced"] == "0" and r["level"] == "second")
    nu = sum(1 for r in rows if r["traced"] == "0")
    d, lo, hi = newcombe_diff_ci(xt, nt, xu, nu)
    L += [f"Traced minus untraced share of second-level runs: {100 * d:.1f} percentage points, 95 % CI "
          f"{100 * lo:.1f} to {100 * hi:.1f} (Newcombe hybrid score, Wilson intervals; {xt}/{nt} traced, {xu}/{nu} untraced). "
          "With 12 events the interval is wide: it does not exclude a difference of a few percentage points either way.", ""]

    # 3. the second-level runs
    L += ["## 3. The second-level runs", "",
          "p99 ratio = the run's p99 / median p99 of its cell's other runs of the same kind (untraced: A runs of the cell; "
          "traced: B runs of the cell). cycles ratio is from `analysis/results/redis_L_levels.csv`.", "",
          "| block | run | rate | cycles ratio | p99 (ms) | p99 ratio |", "|---|---|---|---|---|---|"]
    for r in sorted(second, key=lambda r: (r["block"], r["mechanism"], r["scope"], r["rate"], r["role"])):
        peers = [float(x["p99_ms"]) for x in rows if (x["block"], x["mechanism"], x["scope"], x["rate"], x["traced"]) ==
                 (r["block"], r["mechanism"], r["scope"], r["rate"], r["traced"]) and x["level"] == "main"]
        med = statistics.median(peers) if peers else float("nan")
        L.append(f"| {r['block']} | {r['run_id']} | {r['rate']} | {r['ratio']} | {r['p99_ms']} | {f2(float(r['p99_ms']) / med, 3)} |")

    # 4. covariates
    L += ["", "## 4. Do the second-level runs stand out on any recorded covariate?", "",
          "For each second-level run, the mid-rank percentile (0 = lowest, 1 = highest, 0.5 = middle) of the covariate among "
          "the runs of its own group (same block and rate; traced runs also same mechanism and scope; untraced runs pooled over "
          "mechanisms and scopes). Row = mean percentile over the second-level runs and how many of them are above 0.5. "
          f"With {len(second)} runs and no association the mean would be about 0.5. {len(PERCENTILE_COVARIATES)} covariates were looked at, "
          "so with no correction a nominal p near 0.04 is expected for about one of them by chance. loop_us_per_cycle is "
          "event-loop time divided by cycles, so it restates 'fewer cycles' and is not an independent check. workload_cpu_cores "
          "is redis's own CPU (cgroup of the redis container). freq_max_khz is capped at 2.9 GHz and most runs tie, so 0 above 0.5 "
          "there is a ties artifact and its p-value is not given; it is not a frequency effect.", "",
          "| covariate | mean percentile | runs above 0.5 | nominal two-sided sign-test p |", "|---|---|---|---|"]
    groups = {}
    for i, r in enumerate(rows):
        key = (r["block"], r["rate"], r["traced"]) + ((r["mechanism"], r["scope"]) if r["traced"] == "1" else ())
        groups.setdefault(key, []).append(i)
    for cov in PERCENTILE_COVARIATES:
        ps = []
        for i, r in enumerate(rows):
            if r["level"] != "second":
                continue
            key = (r["block"], r["rate"], r["traced"]) + ((r["mechanism"], r["scope"]) if r["traced"] == "1" else ())
            idx = groups[key]
            try:
                vals = [float(rows[j][cov]) for j in idx]
            except ValueError:
                ps = None
                break
            ps.append(percentile_in_group(vals, idx.index(i)))
        if ps is None:
            L.append(f"| {cov} | NA | NA | NA |")
        else:
            k = sum(p > 0.5 for p in ps)
            pv = "n/a (ties)" if cov in TIE_COVARIATES else f"{sign_test_two_sided(k, len(ps)):.4f}"
            L.append(f"| {cov} | {f2(statistics.mean(ps))} | {k} / {len(ps)} | {pv} |")

    # 5. diag send captures
    L += ["", "## 5. Memtier's send bursts in the 1-thread diagnostics (untraced, 16 runs per rate, 2 s capture each)", "",
          "Level here uses the same rule as the matrix (loops/s below 0.94 of the median of the 16). A burst = sends separated "
          "by less than 2 ms. size = sends per burst; width = first to last send of a burst; spacing = gap between "
          "consecutive sends inside a burst; start interval = burst start to next burst start. Medians per group of runs, "
          "except the start-interval SD which is the median of per-run SDs.", "",
          "| rate (req/s) | level | runs | sends per burst | burst width (us) | spacing (us) | start interval mean (ms) | start interval SD (ms) | cycles/s | memtier CPU (cores) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    per_run = []
    for d, rate in DIAG:
        base = os.path.join(root, "redis-memtier", "diag", d)
        with open(os.path.join(base, "report.txt")) as f:
            rep = label_diag([r for r in parse_report(f.read()) if r["variant"] == "t1"])
        for r in rep:
            b = burst_stats(read_sends(os.path.join(base, "raw", f"t1_r{r['rep']}", "sends.txt")))
            per_run.append(dict(r, rate=rate, **b))
    for d, rate in DIAG:
        for lv in ("main", "second"):
            g = [r for r in per_run if r["rate"] == rate and r["level"] == lv]
            if not g:
                continue
            med = lambda k: statistics.median(x[k] for x in g)  # noqa: E731
            L.append(f"| {rate} | {lv} | {len(g)} | {f2(med('size'), 0)} | {f2(med('width_us'), 0)} | {f2(med('spacing_us'), 1)} | "
                     f"{f2(med('iv_mean_ms'))} | {f2(med('iv_sd_ms'))} | {f2(med('loops_s'), 0)} | {f2(med('gen_c'), 4)} |")
    L += ["", "Per-run values (the start-interval SD ranges over runs and is not tied to the level):", "",
          "| rate | rep | level | cycles/s | p99 (ms) | sends per burst | width (us) | spacing (us) | start interval SD (ms) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in per_run:
        L.append(f"| {r['rate']} | {r['rep']} | {r['level']} | {f2(r['loops_s'], 0)} | {f2(r['p99_ms'], 3)} | "
                 f"{f2(r['size'], 0)} | {f2(r['width_us'], 0)} | {f2(r['spacing_us'], 1)} | {f2(r['iv_sd_ms'])} |")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--check", action="store_true", help="fail if the committed output differs")
    a = ap.parse_args(argv)
    text = render(a.root)
    path = os.path.join(a.root, "analysis", "results", "redis_L_levels_cause.md")
    out_.write_or_check(path, text, a.check)
    print("check ok" if a.check else f"wrote {path}")


if __name__ == "__main__":
    main()
