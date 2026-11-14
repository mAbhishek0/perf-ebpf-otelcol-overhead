#!/usr/bin/env python3
"""Pre-registered per-cell Wilcoxon analysis, per block, for nginx, fio and redis.

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/wilcoxon_blocks.py           # writes analysis/results/L_wilcoxon_blocks.{csv,md}
    python3 -I analysis/wilcoxon_blocks.py --check   # recompute, fail if the outputs differ

The test planned before any data (root docs/plan/measurement-analysis.md, sections 3 and 5): per cell,
the exact two-sided Wilcoxon signed-rank test on the 6 differences traced - mean(A1, A2), with
Benjamini-Hochberg over the 96 tests of one workload (3 mechanisms x 2 scopes x 4 levels x 4 metrics;
throughput is a manipulation check, not tested). analysis/nginx_stats.py ran it on nginx block 1
(README timeline 27). This script runs the same functions, unchanged, on each block separately, for
all three workloads (paper design 2026-11-14, section 4 item 5). Blocks are never pooled into one
Wilcoxon test: that would be a new test chosen after the data.

Why nginx and fio are null by construction, and redis is not: with n = 6 the smallest two-sided p is
2/2^6 = 1/32, and BH over 96 tests rejects at that p only if at least 60 tests sit at it. nginx and fio
never reach 60, so nothing can be rejected. redis does: 61 of 96 tests in block 1 and 68 in block 2
sit at the minimum p, and BH rejects all of them. The .md output states, per workload and block, how
many did. The primary per-cell test is the two-block permutation test
(analysis/twoblock_stats.py, README timeline 28); this output goes to the paper's appendix.
Shared output plumbing (paths, header, write/check) is in analysis/outputs.py.
"""
import argparse
import csv
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nginx_stats as ns  # noqa: E402
import outputs as out  # noqa: E402

ROOT = out.ROOT
ROLES = sorted(["A1", "A2", "B1", "B2", "B3", "B4", "B5", "B6"])
ALPHA = 0.05
OUT_CSV = os.path.join(ROOT, "analysis", "results", "L_wilcoxon_blocks.csv")
OUT_MD = os.path.join(ROOT, "analysis", "results", "L_wilcoxon_blocks.md")
COLS = ["workload", "block", "mechanism", "scope", "level", "rate_target", "metric", "n_traced",
        "base_mean", "overhead_pct", "hl_pct", "r_rb", "n_pos", "n_neg", "p", "q_bh"]


def load_cells(wl, block):
    cells = {}
    for mech in out.MECHS:
        with open(os.path.join(ROOT, out.csv_path(wl, mech, block)), newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["role"] in ROLES:
                    cells.setdefault((mech, r["scope"], r["level"].lstrip("E")), []).append(r)
    for k, rs in cells.items():
        if sorted(r["role"] for r in rs) != ROLES:
            raise ValueError(f"{wl} block {block} {k}: roles {sorted(r['role'] for r in rs)}")
    if len(cells) != 24:
        raise ValueError(f"{wl} block {block}: {len(cells)} cells, expected 24")
    return cells


def cell_test(rows, metric):
    a = [float(r[metric]) for r in sorted(rows, key=lambda r: r["role"]) if r["role"].startswith("A")]
    b = [float(r[metric]) for r in sorted(rows, key=lambda r: r["role"]) if r["role"].startswith("B")]
    ma = statistics.mean(a)
    d = [x - ma for x in b]
    p, rrb = ns.wilcoxon_exact(d)
    hl, _, _ = ns.hodges_lehmann(d)
    return {"n_traced": len(b), "base_mean": ma, "overhead_pct": 100 * (statistics.mean(b) / ma - 1),
            "hl_pct": 100 * hl / ma, "r_rb": rrb, "n_pos": sum(x > 0 for x in d),
            "n_neg": sum(x < 0 for x in d), "p": p}


def family(wl, block):
    cells = load_cells(wl, block)
    res = []
    for key in sorted(cells):
        mech, scope, lv = key
        for m in ns.TESTED:
            row = {"workload": wl, "block": block, "mechanism": mech, "scope": scope, "level": "E" + lv,
                   "rate_target": cells[key][0]["rate_target"], "metric": m}
            row.update(cell_test(cells[key], m))
            res.append(row)
    for row, q in zip(res, ns.bh([r["p"] for r in res])):
        row["q_bh"] = q
    return res


def min_p(n):
    """Smallest two-sided exact signed-rank p with n non-zero, untied differences."""
    return 2 / 2 ** n


def min_rejectable_count(m, n, alpha=ALPHA):
    """Fewest tests that must sit at min_p(n) for BH over m tests to reject any of them."""
    return math.ceil(min_p(n) * m / alpha - 1e-9)


def render():
    rows = [r for wl in out.WORKLOADS for b in out.BLOCKS for r in family(wl, b)]
    paths = out.all_inputs()
    csv_text = "\n".join(out.header("wilcoxon_blocks.py", paths, "# ")) + "\n" + out.to_csv(rows, COLS)
    n = rows[0]["n_traced"]
    m = len([r for r in rows if r["workload"] == rows[0]["workload"] and r["block"] == rows[0]["block"]])
    need = min_rejectable_count(m, n)
    md = ["# Pre-registered Wilcoxon test per block, Platform L (generated, do not edit)", ""]
    md += [l + "  " for l in out.header("wilcoxon_blocks.py", paths, "")]
    md += ["", f"Smallest attainable p at n = {n}: {min_p(n):.5f}. BH over {m} tests rejects only if at least "
           f"{need} tests sit at that minimum.", "",
           "| workload | block | tests | min p | tests at min p | rejected (q < 0.05) |", "|---|---|---|---|---|---|"]
    for wl in out.WORKLOADS:
        for b in out.BLOCKS:
            fam = [r for r in rows if r["workload"] == wl and r["block"] == b]
            mp = min(r["p"] for r in fam)
            at = sum(abs(r["p"] - min_p(n)) < 1e-12 for r in fam)
            rej = sum(r["q_bh"] < ALPHA for r in fam)
            md.append(f"| {wl} | {b} | {len(fam)} | {mp:.5f} | {at} | {rej} |")
    md += ["", "Note on the redis rows: these rejections are per-block results, not effect sizes. The "
           "two-block test (with its noise floor, analysis/twoblock_stats.py) stays the primary "
           "per-cell result."]
    return csv_text, "\n".join(md) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    csv_text, md_text = render()
    for path, text in ((OUT_CSV, csv_text), (OUT_MD, md_text)):
        out.write_or_check(path, text, args.check)
    print("check ok" if args.check else f"wrote {OUT_CSV} and {OUT_MD}")


if __name__ == "__main__":
    main()
