#!/usr/bin/env python3
"""Untraced absolute values and requests per window behind each percentile, Platform L.

Usage (from the repository root; WSL or Linux):
    python3 -I analysis/absolute_table.py           # writes analysis/results/L_absolute.{csv,md}
    python3 -I analysis/absolute_table.py --check   # recompute, fail if the outputs differ

Rules (paper design 2026-11-14, section 4 items 2-3): untraced values are the mean of a cell's 4
A runs (2 per block). Requests per window = fio_total_ios for fio, else throughput x steady_s;
median over the A runs. Samples beyond a percentile = requests x (1 - quantile), so a reader sees
how many requests each p99 and p999 rests on (Hoefler and Belli's rule on percentiles).
Shared plumbing (workload table, paths, header, write/check) is in analysis/outputs.py.
"""
import argparse
import csv
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outputs as out  # noqa: E402

SCOPES = ("narrow", "wide")
NAME = {"perf": "perf", "ebpf": "eBPF", "collector": "collector"}
RES = os.path.join(out.ROOT, "analysis", "results")
OUT_CSV = os.path.join(RES, "L_absolute.csv")
OUT_MD = os.path.join(RES, "L_absolute.md")
COLS = ["workload", "mechanism", "scope", "level", "rate_target", "untraced_cpu_cores", "untraced_p50_ms",
        "untraced_p99_ms", "untraced_p999_ms", "requests_per_window", "samples_beyond_p99",
        "samples_beyond_p999"]


def requests_in_window(row, wl):
    if wl == "fio":
        return float(row["fio_total_ios"])
    return float(row["throughput"]) * float(row["steady_s"])


def beyond(requests, quantile):
    return requests * (1 - quantile)


def compute():
    res = []
    for wl in out.WORKLOADS:
        for mech in out.MECHS:
            rows = []
            for b in out.BLOCKS:
                with open(os.path.join(out.ROOT, out.csv_path(wl, mech, b)), newline="", encoding="utf-8") as f:
                    rows += [r for r in csv.DictReader(f) if r["traced"] == "0" and r["role"].startswith("A")]
            for scope in SCOPES:
                for lv in sorted({r["level"].lstrip("E") for r in rows}):
                    a = [r for r in rows if r["scope"] == scope and r["level"].lstrip("E") == lv]
                    if len(a) != 4:
                        raise ValueError(f"{wl} {mech} {scope} E{lv}: {len(a)} untraced runs, expected 4")
                    req = statistics.median(requests_in_window(r, wl) for r in a)

                    def m(k):
                        return statistics.mean(float(r[k]) for r in a)
                    res.append({"workload": wl, "mechanism": mech, "scope": scope, "level": "E" + lv,
                                "rate_target": int(float(a[0]["rate_target"])),
                                "untraced_cpu_cores": m("workload_cpu_cores"), "untraced_p50_ms": m("p50_ms"),
                                "untraced_p99_ms": m("p99_ms"), "untraced_p999_ms": m("p999_ms"),
                                "requests_per_window": req, "samples_beyond_p99": beyond(req, 0.99),
                                "samples_beyond_p999": beyond(req, 0.999)})
    return res


def render():
    rows = compute()
    hdr = lambda p: out.header("absolute_table.py", out.all_inputs(), p)
    csv_text = "\n".join(hdr("# ")) + "\n" + out.to_csv(rows, COLS)
    md = ["# Untraced absolute values and requests per window, Platform L (generated, do not edit)", ""]
    md += [l + "  " for l in hdr("")]
    md += ["", "| workload | mechanism | scope | level | rate | CPU (cores) | p50 (ms) | p99 (ms) | p999 (ms) "
           "| requests per window | beyond p99 | beyond p999 |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['workload']} | {NAME[r['mechanism']]} | {r['scope']} | {r['level']} | {r['rate_target']} "
                  f"| {r['untraced_cpu_cores']:.3f} | {r['untraced_p50_ms']:.3f} | {r['untraced_p99_ms']:.3f} "
                  f"| {r['untraced_p999_ms']:.3f} | {r['requests_per_window']:.0f} | {r['samples_beyond_p99']:.0f} "
                  f"| {r['samples_beyond_p999']:.0f} |")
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
