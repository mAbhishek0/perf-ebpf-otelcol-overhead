#!/usr/bin/env python3
"""Host and tool versions across the paper's provenance files, Platform L.

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/setup_table.py           # writes analysis/results/L_setup.md
    python3 -I analysis/setup_table.py --check   # recompute, fail if the output differs

Provenance files (one KEY='value' per line) are written by common/provenance.sh before each
run_workload invocation. The glob is deliberate and names three folders only:
    <workload>/<mech>/results/provenance/*.env          main matrices, block 1
    <workload>/<mech>/results-block2/provenance/*.env   main matrices, block 2
    <workload>/<mech>/capacity/provenance/*.env         capacity tests
Excluded on purpose: archived folders that are not part of the paper's data, namely
fio/perf/results-smoke-20261110-drift-fail and redis-memtier/{perf,ebpf}/results-2thread-bimodal-20261112
(the .md lists them). The wildcard `results*` would have read them; do not use it.
Gaps: nginx perf and eBPF block 1 (nginx-wrk2/{perf,ebpf}/results) predate provenance files; their
reconstruction is in nginx-wrk2/{perf,ebpf}/results/PROVENANCE.md. nginx's capacity folders do have
provenance files (perf and eBPF; the collector has no nginx capacity test).

Each key is listed with its distinct values and how many files carry each. Keys that differ by
design (BY_DESIGN) are counted, not listed. Any other key with more than one value is marked
VARIES: the paper must state it. Shared plumbing is in analysis/outputs.py.
"""
import argparse
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outputs as out  # noqa: E402

ROOT = out.ROOT
OUT = os.path.join(ROOT, "analysis", "results", "L_setup.md")
BY_DESIGN = ("WRITTEN_AT", "MECHANISM", "HARNESS_COMMIT", "HARNESS_LOCAL_EDITS")
PATTERNS = ("*/*/results/provenance/*.env", "*/*/results-block2/provenance/*.env",
            "*/*/capacity/provenance/*.env")
EXCLUDED = ("fio-perf results-smoke-20261110-drift-fail (archived smoke cell, failed drift)",
            "redis-memtier perf and eBPF results-2thread-bimodal-20261112 (archived 2-thread block 1)")


def parse_env(text):
    res = {}
    for line in text.splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        k, _, v = line.partition("=")
        res[k.strip()] = v.strip().strip("'").strip()
    return res


def distinct(envs):
    d = {}
    for e in envs:
        for k, v in e.items():
            d.setdefault(k, {}).setdefault(v, 0)
            d[k][v] += 1
    return d


def files():
    return sorted({p for pat in PATTERNS for p in glob.glob(os.path.join(ROOT, pat))})


def table_rows(envs):
    """Markdown table rows for a list of parsed provenance files (pure, testable)."""
    n = len(envs)
    d = distinct(envs)
    rows = ["| key | value (files) | note |", "|---|---|---|"]
    for k in sorted(d):
        present = sum(d[k].values())
        notes = []
        if k in BY_DESIGN:
            if len(d[k]) == 1:
                vals = "`%s` (%d)" % next(iter(d[k].items()))
                notes.append("differs by design; one value")
            else:
                vals = f"{len(d[k])} distinct (not listed)"
                notes.append("differs by design")
        else:
            vals = "; ".join(f"`{v}` ({c})" for v, c in sorted(d[k].items()))
            if len(d[k]) > 1:
                notes.append("VARIES")
        if present < n:
            notes.append(f"present in {present} of {n} (absent in {n - present})")
        rows.append(f"| {k} | {vals} | {'; '.join(notes)} |")
    return rows


def render():
    fs = files()
    envs = []
    for p in fs:
        with open(p, encoding="utf-8") as f:
            envs.append(parse_env(f.read()))
    hdr = out.header("setup_table.py", fs, "")  # [commit, python, one line per input]
    md = ["# Setup across the provenance files, Platform L (generated, do not edit)", ""]
    md += ["- " + l for l in hdr[:2]]
    md += [f"- provenance files read: {len(fs)} (folders: results, results-block2, capacity)",
           "- excluded, not part of the paper's data: " + "; ".join(EXCLUDED),
           "- no provenance files: nginx perf and eBPF block 1 (reconstructed in "
           "nginx-wrk2/{perf,ebpf}/results/PROVENANCE.md)"]
    md += ["- " + l for l in hdr[2:]]
    md += [""] + table_rows(envs)
    return "\n".join(md) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    out.write_or_check(OUT, render(), args.check)
    print("check ok" if args.check else f"wrote {OUT}")


if __name__ == "__main__":
    main()
