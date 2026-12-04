#!/usr/bin/env python3
"""Test of the DIFFERENCE between two mechanisms' effects, Platform L (item 3 of the revision).

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/mech_diff_stats.py --pair perf,ebpf                  # all three workloads, BH over the family
    python3 -I analysis/mech_diff_stats.py --pair perf,ebpf --workload fio   # one workload (q is per-workload BH only)
    python3 -I analysis/mech_diff_stats.py --pair perf,ebpf --check          # recompute, fail if outputs differ
    python3 -I analysis/mech_diff_stats.py --pair perftrace,ebpf --scopes wide   # later families (new data)

Pure standard library and exact enumeration: nothing is random, so no seed is
needed. The output header records the harness commit, the Python version, the
sha256 of every input file and the theta grid bounds.

Question. Do two mechanisms (A and B) change a metric by different amounts, in
a cell (scope, level, metric)? Each mechanism has its own two-block A-B-A
experiment per cell: two baselines (untraced) A1, A2 and six traced runs B1..B6
per block. The estimate of a mechanism's effect is
    R = mean over the 2 blocks of log(mean(B) / mean(A)),
the statistic of analysis/nginx_stats.py (its "Two-block per-cell test"). The
quantity tested is
    delta = R_A - R_B   (log scale; reported as 100 * (exp(delta) - 1) %).

Why not pool the per-run ratios and shuffle the mechanism labels. The six
traced runs of one bracket share their two baselines, so the ratios are not
independent. In a simulation such a pooled permutation test rejected a true
null in 27 % of trials at a nominal 5 % (docs/plans/2026-12-03-revision-plan.md,
item 3). That test was rejected for this reason.

Method (sup-p randomization test, inverted for the confidence interval).
  Null        delta = delta0, with the effect of mechanism A, theta, unknown
              (a nuisance parameter, one that the test is not about). The
              effect of B is then theta - delta0. Mechanism A's B runs are
              divided by exp(theta) and mechanism B's B runs by
              exp(theta - delta0), which removes the effects under the null.
  Randomization  Inside each bracket the 8 runs are exchangeable under the
              null, so A/B labels are re-dealt in all C(8,2) = 28 ways
              (analysis/nginx_stats.py does the same). Two blocks give
              28^2 = 784 values of a cell's R per mechanism. The two
              mechanisms are independent samples, so the null distribution of
              D* = R_A* - R_B* is every pairwise difference of the two
              784-value lists: 784 x 784 = 614,656 values. They are counted
              with sorted lists and bisect and never materialised.
  Observed    The identity arrangement of the shifted data, which equals
              D_obs - delta0 exactly (D_obs = R_A - R_B). A unit test asserts
              this identity.
  p(theta)    Two-sided, with exactly the convention of
              nginx_stats.strata_perm_p: the fraction of D* with
              |D*| >= |observed| (centred at 0, tolerance 1e-12; p = 1 when
              the observed value is 0). It is NOT centred at the median of
              D*, which is how the sketch in the task brief was written; the
              null already has its location fixed by the shifts, as in
              nginx_stats.
  p           sup over a grid of 21 theta values of p(theta). The grid spans
              the union of the two mechanisms' own 95 % CIs for R (from
              nginx_stats.perm_ci), so it covers every effect size the data
              support. The grid bounds are written to the output.
  CI          Inversion: the set of delta0 with sup-p >= 0.05, found by
              bisection to 1e-6 in log space. The test is valid but
              conservative (a sup over a nuisance parameter), so the CI
              over-covers. When the grid is wide (one mechanism has an
              outlier-driven CI) sup-p can stay >= 0.05 for every delta on one
              side; that side is then unbounded and is written as -100 % or
              inf in the outputs.
  Family      F1 = perf versus eBPF: 3 workloads x 2 scopes x 4 levels x 4
              metrics (workload CPU, p50, p99, p999) = 96 tests, one
              Benjamini-Hochberg correction over all 96 (--workload all, the
              default). F2 = perftrace versus eBPF, wide scope: 3 x 4 x 4 = 48
              tests. F3 = bpftrace versus eBPF, wide scope: 48 tests. BH is
              applied inside a family only. Throughput is a manipulation check
              and is not tested. The collector is in no family.
  Verdict     "no detectable effect" if q >= 0.05; "within floor" if q < 0.05
              but |difference| is below the existing two-block noise floor
              (2 x single-run SD x sqrt((1/6 + 1/2) / 2), from the baseline
              pairs of the two mechanisms of the pair, both blocks, in this
              workload); otherwise "effect". The floor is that of ONE
              mechanism's estimate and is not enlarged for a difference of two.

Chosen after the data were seen, 2026-12-04: the method of item 3 replaced a
pooled test found invalid by simulation (docs/plans/2026-12-04-preregistration.md,
sections 3 and 7). The family counts above were fixed on 2026-12-04, before any
new arm ran.
"""
import argparse
import bisect
import csv
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nginx_stats as ns  # noqa: E402
import outputs as out  # noqa: E402

ROOT = ns.ROOT
OUT_DIR = os.path.join(ROOT, "analysis", "results")
ROLES = ["A1", "A2", "B1", "B2", "B3", "B4", "B5", "B6"]
ALPHA = ns.ALPHA
EPS = 1e-12
GRID_N = 21
CI_TOL = 1e-6
MAX_FAR = 32.0  # beyond est +- 32 in log space a CI side is reported as unbounded
WORKLOAD_ORDER = ["nginx", "fio", "redis"]
FAMILY_NAME = {("perf", "ebpf"): "F1", ("perftrace", "ebpf"): "F2", ("bpftrace", "ebpf"): "F3"}
COLS = ["scope", "level", "metric", "est_A_pct", "est_B_pct", "diff_pct", "ci_lo_pct", "ci_hi_pct",
        "p", "q_bh", "verdict", "theta_lo", "theta_hi"]
bh = ns.bh


# ---------------------------------------------------------------- the statistic

def bracket_dist(A, B, shift):
    """Sorted log(mean B' / mean A') over every re-dealing of the runs of one
    bracket (C(len(A)+len(B), len(A)) = 28 for 2 + 6), B divided by exp(shift)."""
    import itertools
    runs = list(A) + [b / math.exp(shift) for b in B]
    res = []
    for ai in itertools.combinations(range(len(runs)), len(A)):
        a = [runs[i] for i in ai]
        b = [runs[i] for i in range(len(runs)) if i not in ai]
        res.append(math.log(statistics.fmean(b) / statistics.fmean(a)))
    return sorted(res)


def cell_dist(brackets, shift):
    """Sorted block-averaged statistic over the product of the brackets'
    distributions (784 values for two blocks)."""
    import itertools
    dists = [bracket_dist(A, B, shift) for A, B in brackets]
    return sorted(statistics.fmean(c) for c in itertools.product(*dists))


def bracket_obs(A, B, shift):
    """The observed (identity) arrangement of one bracket, B divided by exp(shift)."""
    return math.log(statistics.fmean(b / math.exp(shift) for b in B) / statistics.fmean(A))


def cell_obs(brackets, shift):
    """Observed block-averaged statistic R of a cell (shift 0: the estimate)."""
    return statistics.fmean(bracket_obs(A, B, shift) for A, B in brackets)


def obs_stat(cell_A, cell_B, delta, theta):
    """Observed statistic under (theta, delta): identity arrangement of the shifted
    data, equal to D_obs - delta."""
    return cell_obs(cell_A, theta) - cell_obs(cell_B, theta - delta)


def two_sided_p_pairs(obs, a_sorted, b_sorted):
    """Fraction of the len(a) x len(b) differences x - y with |x - y| >= |obs|
    (tolerance EPS; 1.0 when obs is 0), counted with bisect, nothing materialised.
    Same two-sided convention as nginx_stats.strata_perm_p."""
    t = abs(obs) - EPS
    if t <= 0:
        return 1.0
    n = len(b_sorted)
    hits = 0
    for x in a_sorted:
        hits += bisect.bisect_right(b_sorted, x - t)          # x - y >= t
        hits += n - bisect.bisect_left(b_sorted, x + t)       # x - y <= -t
    return hits / (len(a_sorted) * n)


def p_at(cell_A, cell_B, delta, theta):
    """Two-sided p of delta for one value of the nuisance theta."""
    null_a = cell_dist(cell_A, theta)
    null_b = cell_dist(cell_B, theta - delta)
    return two_sided_p_pairs(obs_stat(cell_A, cell_B, delta, theta), null_a, null_b)


def diff_p(cell_A, cell_B, delta, theta_grid):
    """sup over theta in the grid of the two-sided p of delta."""
    return max(p_at(cell_A, cell_B, delta, th) for th in theta_grid)


def theta_grid(cell_A, cell_B):
    """GRID_N equally spaced points over the union of both mechanisms' own 95 % CIs."""
    loa, hia = ns.perm_ci(cell_A)
    lob, hib = ns.perm_ci(cell_B)
    lo, hi = min(loa, lob), max(hia, hib)
    return [lo + (hi - lo) * i / (GRID_N - 1) for i in range(GRID_N)]


def diff_ci(cell_A, cell_B, alpha=ALPHA, grid=None):
    """95 % CI of delta = R_A - R_B by inversion: the delta with diff_p >= alpha."""
    grid = theta_grid(cell_A, cell_B) if grid is None else grid
    est = cell_obs(cell_A, 0.0) - cell_obs(cell_B, 0.0)

    def p(d):
        return diff_p(cell_A, cell_B, d, grid)

    def edge(sign):
        # sup-p can plateau above alpha for ever (a wide theta grid contains values at which
        # the data cannot tell the effects apart): then that side of the CI is unbounded.
        far = 4.0
        while p(est + sign * far) >= alpha:
            far *= 2
            if far > MAX_FAR:
                return sign * math.inf
        out_pt, in_pt = est + sign * far, est
        while abs(out_pt - in_pt) > CI_TOL:
            mid = (out_pt + in_pt) / 2
            if p(mid) < alpha:
                out_pt = mid
            else:
                in_pt = mid
        return (out_pt + in_pt) / 2

    return edge(-1), edge(+1)


def test_cell_pair(cell_A, cell_B):
    """All numbers for one cell and metric: estimates, p (delta = 0), CI, grid bounds."""
    grid = theta_grid(cell_A, cell_B)
    ra, rb = cell_obs(cell_A, 0.0), cell_obs(cell_B, 0.0)
    lo, hi = diff_ci(cell_A, cell_B, grid=grid)
    return {"est_A_pct": 100 * math.expm1(ra), "est_B_pct": 100 * math.expm1(rb),
            "diff_pct": 100 * math.expm1(ra - rb),
            "ci_lo_pct": 100 * math.expm1(lo), "ci_hi_pct": 100 * math.expm1(hi),
            "p": diff_p(cell_A, cell_B, 0.0, grid), "theta_lo": grid[0], "theta_hi": grid[-1]}


# -------------------------------------------------------------------- the data

def load(wl, mechs, scopes):
    """{(mech, scope, level, block): [rows]} from the committed matrix CSVs of one
    workload, with the bracket checks of nginx_stats.load / twoblock_stats.load."""
    cells = {}
    for mech in mechs:
        for blk in out.BLOCKS:
            with open(os.path.join(ROOT, out.csv_path(wl, mech, blk)), newline="") as f:
                for r in csv.DictReader(f):
                    if r["role"] in ROLES and r["scope"] in scopes:
                        cells.setdefault((mech, r["scope"], r["level"], blk), []).append(r)
    for k, rows in cells.items():
        assert sorted(r["role"] for r in rows) == ROLES, (k, sorted(r["role"] for r in rows))
        assert len({r["try"] for r in rows}) == 1, k
    assert len(cells) == len(mechs) * len(scopes) * len(ns.LEVELS) * len(out.BLOCKS), len(cells)
    return cells


def ab(rows, metric):
    rs = sorted(rows, key=lambda r: r["role"])
    return ([float(r[metric]) for r in rs if r["role"].startswith("A")],
            [float(r[metric]) for r in rs if r["role"].startswith("B")])


def noise_floor(cells):
    """Per metric, the existing two-block floor from these cells' baseline pairs."""
    fl = {}
    for m in ns.TESTED:
        rel = []
        for rows in cells.values():
            a = {r["role"]: float(r[m]) for r in rows if r["role"] in ("A1", "A2")}
            rel.append((a["A2"] - a["A1"]) / ((a["A1"] + a["A2"]) / 2))
        s = math.sqrt(sum(x * x for x in rel) / len(rel) / 2)
        fl[m] = {"n_pairs": len(rel), "sd_run_pct": 100 * s,
                 "floor_pct": 100 * 2 * s * math.sqrt((1 / 6 + 1 / 2) / 2)}
    return fl


def compute_workload(wl, pair, scopes):
    """Rows (one per scope x level x tested metric, p and CI done, q not yet) and the floor."""
    a_mech, b_mech = pair
    cells = load(wl, pair, scopes)
    floor = noise_floor(cells)
    rows = []
    for sc in scopes:
        for lv in ns.LEVELS:
            for m in ns.TESTED:
                ca = [ab(cells[(a_mech, sc, lv, blk)], m) for blk in out.BLOCKS]
                cb = [ab(cells[(b_mech, sc, lv, blk)], m) for blk in out.BLOCKS]
                r = {"scope": sc, "level": "E" + lv, "metric": m}
                r.update(test_cell_pair(ca, cb))
                r["floor_pct"] = floor[m]["floor_pct"]
                rows.append(r)
    return rows, floor


def apply_bh(rows):
    for r, q in zip(rows, bh([r["p"] for r in rows])):
        r["q_bh"] = q
        r["verdict"] = ("no detectable effect" if q >= ALPHA else
                        "within floor" if abs(r["diff_pct"]) < r["floor_pct"] else "effect")


# ------------------------------------------------------------------ the output

def emit(files, check):
    """Write each {path: text}, or with check fail if any differs (commit line ignored)."""
    for path, text in files.items():
        out.write_or_check(path, text, check)


def render(pair, scopes, per_wl, floors, family):
    """{path: text}. per_wl = {workload: rows}; family True when BH ran over all of them."""
    a, b = pair
    fam_id = FAMILY_NAME.get(pair, "-".join(pair))
    n_all = sum(len(r) for r in per_wl.values())
    paths = [os.path.join(ROOT, out.csv_path(wl, mech, blk))
             for wl in per_wl for blk in out.BLOCKS for mech in pair]
    script = "mech_diff_stats.py"
    q_note = (f"q_bh: Benjamini-Hochberg over the whole family {fam_id}, {n_all} tests "
              f"({', '.join(per_wl)})" if family else
              "q_bh: per-workload BH (not the family): this run holds one workload only, "
              f"{n_all} tests; the family q needs --workload all")
    grids = [r for rows in per_wl.values() for r in rows]
    head = out.header(script, paths, "# ") + [
        f"# pair {a} (A) versus {b} (B); delta = R_A - R_B, R = mean over 2 blocks of log(mean traced / mean untraced)",
        f"# scopes {','.join(scopes)}; theta grid {GRID_N} points over the union of both mechanisms' own 95 % CIs "
        f"(log scale; bounds in columns theta_lo, theta_hi; overall min {min(r['theta_lo'] for r in grids):.6g}, "
        f"max {max(r['theta_hi'] for r in grids):.6g})",
        "# sup-p randomization test, two-sided as nginx_stats.strata_perm_p; CI by inversion to 1e-6; "
        "diff_pct = 100 * (exp(delta) - 1)",
        "# " + q_note]
    files = {}
    for wl, rows in per_wl.items():
        files[os.path.join(OUT_DIR, f"{wl}_L_mechdiff_{a}_{b}.csv")] = (
            "\n".join(head) + "\n" + out.to_csv(rows, COLS))
        md = [f"# Platform L, {wl}: {a} versus {b}, difference of effects (generated — do not edit by hand)", ""]
        md += [h.lstrip("# ") + "  " for h in head]
        md += ["", "Method: see the docstring of `analysis/mech_diff_stats.py`. diff % = exp(R_A − R_B) − 1; "
               "est A and est B are each mechanism's own two-block estimate. "
               "\"effect\" needs q < 0.05 and |diff| ≥ the floor.", "",
               "## Noise floor (baseline pairs of the two mechanisms, both blocks)", "",
               "| metric | pairs | single-run SD % | floor % |", "|---|---|---|---|"]
        md += [f"| {m} | {floors[wl][m]['n_pairs']} | {floors[wl][m]['sd_run_pct']:.2f} | "
               f"{floors[wl][m]['floor_pct']:.2f} |" for m in ns.TESTED]
        md += ["", "## Per cell", "",
               f"| scope | level | metric | {a} % | {b} % | diff % [95 % CI] | p | q | verdict |",
               "|---|---|---|---|---|---|---|---|---|"]
        md += [f"| {r['scope']} | {r['level']} | {r['metric']} | {ns.fmt(r['est_A_pct'])} | "
               f"{ns.fmt(r['est_B_pct'])} | {ns.fmt(r['diff_pct'])} [{ns.fmt(r['ci_lo_pct'])}, "
               f"{ns.fmt(r['ci_hi_pct'])}] | {r['p']:.2e} | {r['q_bh']:.2e} | {r['verdict']} |" for r in rows]
        files[os.path.join(OUT_DIR, f"{wl}_L_mechdiff_{a}_{b}.md")] = "\n".join(md) + "\n"
    if family:
        fam_rows = [dict(r, workload=wl) for wl, rows in per_wl.items() for r in rows]
        files[os.path.join(OUT_DIR, f"L_mechdiff_{a}_{b}_family.csv")] = (
            "\n".join(head) + "\n" + out.to_csv(fam_rows, ["workload"] + COLS))
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workload", default="all", choices=["all"] + WORKLOAD_ORDER)
    ap.add_argument("--pair", required=True, help="A,B e.g. perf,ebpf")
    ap.add_argument("--scopes", default="narrow,wide")
    ap.add_argument("--check", action="store_true", help="fail if committed outputs differ")
    args = ap.parse_args()
    pair = tuple(args.pair.split(","))
    assert len(pair) == 2 and pair[0] != pair[1], args.pair
    scopes = args.scopes.split(",")
    wls = WORKLOAD_ORDER if args.workload == "all" else [args.workload]
    per_wl, floors = {}, {}
    for wl in wls:
        per_wl[wl], floors[wl] = compute_workload(wl, pair, scopes)
    family = args.workload == "all"
    if family:
        apply_bh([r for wl in wls for r in per_wl[wl]])
    else:
        apply_bh(per_wl[wls[0]])
    files = render(pair, scopes, per_wl, floors, family)
    if not args.check:
        os.makedirs(OUT_DIR, exist_ok=True)
    emit(files, args.check)
    print("check ok" if args.check else "wrote " + ", ".join(os.path.relpath(p, ROOT) for p in files))


if __name__ == "__main__":
    main()
