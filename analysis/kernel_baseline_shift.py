#!/usr/bin/env python3
"""Untraced baseline shift between kernel 7.0.0-43 (November) and 7.0.0-44
(perftrace block 1, run 2026-12-04/05). README timeline 100.

For each workload and rate, take the median of the untraced A1/A2 runs in wide
scope, and print the December perftrace median as a percent change against the
November perf block 1 and block 2 medians. Descriptive only, no test.

Reads perftrace data from results-kernel44-20261205/ (the archive) or, before
the archive move, from results/. Stdlib only, deterministic.

    python3 -I analysis/kernel_baseline_shift.py
"""
import csv
import os
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKLOADS = {'nginx-wrk2': 'nginx', 'fio': 'fio', 'redis-memtier': 'redis'}
METRICS = ('workload_cpu_cores', 'p50_ms', 'p99_ms')


def medians(wdir, wl, mech, sub):
    path = os.path.join(ROOT, wdir, mech, sub, f'{wl}_{mech}.csv')
    if not os.path.exists(path):
        return None
    runs = {}
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            if r['traced'] == '0' and r['scope'] == 'wide' and '_A' in r['run_id']:
                runs.setdefault(r['rate_target'], []).append(r)
    return {rate: (len(rs), {m: st.median(float(r[m]) for r in rs) for m in METRICS})
            for rate, rs in runs.items()}


def main():
    print('workload | November block | rate | n Dec | CPU | p50 | p99')
    for wdir, wl in WORKLOADS.items():
        dec = (medians(wdir, wl, 'perftrace', 'results-kernel44-20261205')
               or medians(wdir, wl, 'perftrace', 'results'))
        if not dec:
            continue
        for sub in ('results', 'results-block2'):
            nov = medians(wdir, wl, 'perf', sub)
            for rate in sorted(dec, key=float):
                if rate not in nov:
                    continue
                n, d = dec[rate]
                ch = ' | '.join(f'{100 * (d[m] / nov[rate][1][m] - 1):+.1f} %' for m in METRICS)
                print(f'{wl} | {sub} | {rate} | {n} | {ch}')


if __name__ == '__main__':
    main()
