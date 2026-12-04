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

Method (sup-p randomization test with a Berger-Boos nuisance set, inverted for the CI).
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
  p(theta, delta0)  Two-sided, centred at 0: the fraction of D* with
              |D*| >= |observed| (tolerance 1e-12; 1 when the observed value is
              0), the convention of nginx_stats.strata_perm_p. Centring at 0
              is right because after the (theta, delta0) shifts the null value
              of the statistic is exactly 0, and |observed| is its distance
              from that value. The median of D* is NOT 0 (the null is skewed:
              2 baselines against 6 traced runs), so centring at the median
              would measure distance from the wrong point and could exclude
              the estimate from its own confidence interval.
  Nuisance    Berger & Boos (1994, J. Amer. Statist. Assoc. 89:1012-1016).
              A supremum over all theta is too conservative (a wide union grid
              made some CI sides unbounded, an artifact of that grid).
              Instead the supremum is taken over a confidence set for theta
              and the confidence level is paid back as an addition to p. The
              set is C(delta0) = CI_A(1 - g/2) intersected with
              (CI_B(1 - g/2) + delta0): CI_A and CI_B are each mechanism's own
              per-cell CI by test inversion (the method of nginx_stats.perm_ci,
              at level 1 - g/2); under delta = delta0, theta lies in CI_A and
              theta - delta0 lies in CI_B, so by Bonferroni C(delta0) holds the
              true theta with probability >= 1 - g. Then
                  p(delta0) = min(1, max over a 21-point equally spaced grid
                              on C(delta0) of p(theta, delta0)  +  g),
              and p(delta0) = g if C(delta0) is empty. This test has size at
              most alpha (Berger & Boos 1994), approximately, given the 21-point
              grid and the truncation described below (the grid discretises the
              supremum; a seeded simulation (test_validity_under_null)
              checks the rejection rate). The grid bounds recorded per test
              (theta_lo, theta_hi) are those of C(0), the set used for the
              p-value (delta0 = 0); the CI inversion evaluates other delta0
              with their own C(delta0). They are empty when C(0) is empty.
  g           g = 0.005, not the 0.001 first asked for. With two blocks the
              smallest attainable p of one mechanism's test is 1/784 = 0.00128,
              so a per-mechanism CI at level 1 - g/2 with g/2 = 0.0005 can
              never exclude any theta: it would be the whole line. g/2 must
              exceed 1/784; g = 0.005 gives g/2 = 0.0025, which is above it. One cell
              still has an unbounded per-mechanism CI at that level: nginx
              wide E4 p99 for perf, where one outlier run (256.77 ms) keeps p
              at about 0.05 however far theta is moved. Such a side is cut at
              est +- 8 (log scale) and the row's ci_note says "nuisance set
              truncated"; the Berger-Boos guarantee then holds only for true
              thetas inside the cut. The price
              is that p is never below g. A p of exactly g = 0.005 marks an
              EMPTY nuisance set C(0) (the two mechanisms' 99.75 % CIs cannot
              be reconciled); otherwise p >= g + 1/614656.
  CI          By inversion on delta0: the set of delta0 with p(delta0) >= 0.05.
              Each side is found by first scanning p on 40 equally spaced
              points over est +- 4 (log scale), taking the outermost point
              with p >= 0.05, and bisecting to 1e-6 between it and the next
              point. If p re-enters above 0.05 beyond an earlier crossing, the
              outermost crossing is used and the row is flagged in ci_note
              (nonmonotone). If p is still >= 0.05 at est +- 4 the side lies
              beyond the scan limit (est +- 4, log scale): the CSV field is
              empty, ci_note says "unbounded" (meaning beyond that limit, not
              proven infinite) and the markdown prints "beyond scan limit";
              no number is invented.
  Quantised   If, in every bracket of a cell and for both mechanisms, all A
              runs share one value and all B runs share one value (the metric
              is quantised, e.g. fio p50 in whole microseconds), every
              re-dealing gives the same few values and the CIs collapse to a
              sliver (fio narrow E1 p50: [-2.57514 %, -2.57507 %]). The numbers
              are kept and ci_note says "quantised (all runs of a role tied)".
  Family      F1 = perf versus eBPF: 3 workloads x 2 scopes x 4 levels x 4
              metrics (workload CPU, p50, p99, p999) = 96 tests, one
              Benjamini-Hochberg correction over all 96 (--workload all, the
              default; it writes the F1 file names). F2 = perftrace versus
              eBPF, wide scope: 3 x 4 x 4 = 48 tests. F3 = bpftrace versus
              eBPF, wide scope: 48 tests. BH is applied inside a family only.
              A single-workload run writes files with a _perwl suffix and its
              q is a per-workload BH, not the family. Throughput is a
              manipulation check and is not tested. The collector is in no
              family.
  Verdict     "no detectable effect" if q >= 0.05; "within floor" if q < 0.05
              but |difference| is below the noise floor; otherwise "effect".
              Floor = sqrt(2) x 2 x single-run SD x sqrt((1/6 + 1/2) / 2): the
              existing two-block floor of ONE mechanism's estimate, scaled by
              sqrt(2) because a difference of two independent estimates has
              sqrt(2) times the noise. The single-run SD comes from the
              baseline pairs of the two mechanisms of the pair, both blocks,
              in this workload: 32 pairs (2 mechanisms x 8 cells x 2 blocks),
              not the 48 pairs (three mechanisms) behind the floor table of
              the paper, so these floors differ from the paper's.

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
GAMMA = 0.005   # Berger-Boos level (see docstring: 0.001 cannot give bounded CIs)
SCAN = 4.0     # CI scan range around the estimate (log scale)
SCAN_N = 40    # scan points per side
NUISANCE_TRUNC = 8.0  # a per-mechanism CI side that never falls below alpha is cut at est +- 8 (log scale)
WORKLOAD_ORDER = ["nginx", "fio", "redis"]
FAMILY_NAME = {("perf", "ebpf"): "F1", ("perftrace", "ebpf"): "F2", ("bpftrace", "ebpf"): "F3"}
COLS = ["scope", "level", "metric", "est_A_pct", "est_B_pct", "diff_pct", "ci_lo_pct", "ci_hi_pct",
        "p", "q_bh", "verdict", "theta_lo", "theta_hi", "ci_note"]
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


def mech_ci(cell, alpha):
    """One mechanism's own CI for R at level 1 - alpha, by test inversion
    (nginx_stats.perm_ci's method with a variable level). Returns (lo, hi, truncated).
    A side along which p never falls below alpha (an outlier run keeps p above it, found
    for nginx wide E4 p99, perf) is cut at est +- NUISANCE_TRUNC and truncated is True."""
    est = ns.strata_perm_p(cell)[1]
    trunc = []

    def edge(sign):
        far = 3.0
        while ns.strata_perm_p(cell, est + sign * far)[0] >= alpha:
            far *= 2
            if far > 48:
                trunc.append(sign)
                return est + sign * NUISANCE_TRUNC
        out_pt, in_pt = est + sign * far, est
        while abs(out_pt - in_pt) > CI_TOL:
            mid = (out_pt + in_pt) / 2
            if ns.strata_perm_p(cell, mid)[0] < alpha:
                out_pt = mid
            else:
                in_pt = mid
        return (out_pt + in_pt) / 2
    lo, hi = edge(-1), edge(+1)
    return lo, hi, bool(trunc)


def nuisance_ci_ex(cell_A, cell_B, gamma=GAMMA):
    """((CI_A, CI_B), note): the per-mechanism CIs at level 1 - gamma/2 that define C(delta0);
    note says if a side was truncated."""
    la, ha, ta = mech_ci(cell_A, gamma / 2)
    lb, hb, tb = mech_ci(cell_B, gamma / 2)
    note = "; ".join(n for n, t in (("nuisance set truncated (A)", ta), ("nuisance set truncated (B)", tb)) if t)
    return ((la, ha), (lb, hb)), note


def nuisance_ci(cell_A, cell_B, gamma=GAMMA):
    return nuisance_ci_ex(cell_A, cell_B, gamma)[0]


def nuisance_grid(cis, delta, n=GRID_N):
    """n equally spaced theta on C(delta) = CI_A intersect (CI_B + delta); [] if empty."""
    (la, ha), (lb, hb) = cis
    lo, hi = max(la, lb + delta), min(ha, hb + delta)
    if lo > hi:
        return []
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


def bb_p(cell_A, cell_B, delta, cis, gamma=GAMMA):
    """Berger-Boos p of delta: min(1, sup over C(delta) of p + gamma); gamma if C is empty."""
    grid = nuisance_grid(cis, delta)
    if not grid:
        return gamma
    return min(1.0, diff_p(cell_A, cell_B, delta, grid) + gamma)


def _edge(pfun, est, sign, alpha=ALPHA):
    """One CI side by scan then bisection. Returns (value, note); value is +-inf if
    p >= alpha at est +- SCAN, note flags a p that re-enters above alpha."""
    pts = [est + sign * SCAN * i / SCAN_N for i in range(1, SCAN_N + 1)]
    ps = [pfun(x) for x in pts]
    inside = [i for i, v in enumerate(ps) if v >= alpha]
    if inside and max(inside) == SCAN_N - 1:
        return sign * math.inf, "unbounded"
    if inside:
        last = max(inside)
        in_pt, out_pt = pts[last], pts[last + 1]
        note = "nonmonotone" if any(v < alpha for v in ps[:last]) else ""
    else:
        in_pt, out_pt, note = est, pts[0], ""
    while abs(out_pt - in_pt) > CI_TOL:
        mid = (out_pt + in_pt) / 2
        if pfun(mid) < alpha:
            out_pt = mid
        else:
            in_pt = mid
    return (out_pt + in_pt) / 2, note


def diff_ci_ex(cell_A, cell_B, alpha=ALPHA, cis=None):
    """(lo, hi, note) of delta = R_A - R_B by inversion of the Berger-Boos p."""
    cis = nuisance_ci(cell_A, cell_B) if cis is None else cis
    est = cell_obs(cell_A, 0.0) - cell_obs(cell_B, 0.0)

    def pf(d):
        return bb_p(cell_A, cell_B, d, cis)
    lo, n1 = _edge(pf, est, -1, alpha)
    hi, n2 = _edge(pf, est, +1, alpha)
    return lo, hi, ";".join(x for x in (n1, n2) if x)


def diff_ci(cell_A, cell_B, alpha=ALPHA, cis=None):
    """95 % CI (lo, hi) of delta = R_A - R_B; +-inf marks an unbounded side."""
    return diff_ci_ex(cell_A, cell_B, alpha, cis)[:2]


def test_cell_pair(cell_A, cell_B):
    """All numbers for one cell and metric: estimates, p (delta = 0), CI, grid bounds."""
    cis, nnote = nuisance_ci_ex(cell_A, cell_B)
    ra, rb = cell_obs(cell_A, 0.0), cell_obs(cell_B, 0.0)
    lo, hi, note = diff_ci_ex(cell_A, cell_B, cis=cis)
    grid = nuisance_grid(cis, 0.0)
    pct = lambda x: None if math.isinf(x) else 100 * math.expm1(x)
    tied = all(len(set(g)) == 1 for c in (cell_A, cell_B) for br in c for g in br)
    if tied:
        note = ";".join(x for x in (note, "quantised (all runs of a role tied)") if x)
    return {"est_A_pct": 100 * math.expm1(ra), "est_B_pct": 100 * math.expm1(rb),
            "diff_pct": 100 * math.expm1(ra - rb), "ci_lo_pct": pct(lo), "ci_hi_pct": pct(hi),
            "p": bb_p(cell_A, cell_B, 0.0, cis),
            "theta_lo": grid[0] if grid else None, "theta_hi": grid[-1] if grid else None,
            "ci_note": ";".join(x for x in (note, nnote) if x)}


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
                 "floor_pct": 100 * 2 * s * math.sqrt((1 / 6 + 1 / 2) / 2) * math.sqrt(2)}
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
    grids = [r for rows in per_wl.values() for r in rows if r["theta_lo"] is not None]
    gb = (f"overall min {min(r['theta_lo'] for r in grids):.6g}, max {max(r['theta_hi'] for r in grids):.6g}"
          if grids else "no non-empty set")
    suffix = "" if family else "_perwl"
    unb = sum(1 for rows in per_wl.values() for r in rows if "unbounded" in r["ci_note"])
    head = out.header(script, paths, "# ") + [
        f"# pair {a} (A) versus {b} (B); delta = R_A - R_B, R = mean over 2 blocks of log(mean traced / mean untraced)",
        f"# scopes {','.join(scopes)}; Berger-Boos nuisance set C(delta0) = CI_A(1-g/2) n (CI_B(1-g/2)+delta0), "
        f"g = {GAMMA}, {GRID_N}-point grid on it; theta_lo, theta_hi (log scale) are the grid of C(0), the set "
        f"of the p-value ({gb})",
        "# sup-p randomization test, two-sided as nginx_stats.strata_perm_p; CI by scan (est +- 4, 40 points) "
        "and bisection to 1e-6; empty CI field + ci_note = unbounded (beyond the scan limit est +- 4, log scale, not proven infinite); diff_pct = 100 * (exp(delta) - 1); "
        f"floor scaled by sqrt(2) for a difference; {unb} test(s) with a CI side beyond the scan limit",
        "# " + q_note]
    files = {}
    for wl, rows in per_wl.items():
        files[os.path.join(OUT_DIR, f"{wl}_L_mechdiff_{a}_{b}{suffix}.csv")] = (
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
        ci = lambda r: (f"[{ns.fmt(r['ci_lo_pct']) if r['ci_lo_pct'] is not None else 'beyond scan limit'}, "
                        f"{ns.fmt(r['ci_hi_pct']) if r['ci_hi_pct'] is not None else 'beyond scan limit'}]")
        md += ["", "## Per cell", "",
               f"| scope | level | metric | {a} % | {b} % | diff % [95 % CI] | p | q | verdict |",
               "|---|---|---|---|---|---|---|---|---|"]
        md += [f"| {r['scope']} | {r['level']} | {r['metric']} | {ns.fmt(r['est_A_pct'])} | "
               f"{ns.fmt(r['est_B_pct'])} | {ns.fmt(r['diff_pct'])} {ci(r)} | {r['p']:.2e} | {r['q_bh']:.2e} | {r['verdict']} |" for r in rows]
        files[os.path.join(OUT_DIR, f"{wl}_L_mechdiff_{a}_{b}{suffix}.md")] = "\n".join(md) + "\n"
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
