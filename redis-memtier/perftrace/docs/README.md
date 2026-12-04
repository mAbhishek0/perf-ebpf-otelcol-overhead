# redis x perftrace (Platform L)

Status: written and unit-tested. Not yet run on hardware.

## Purpose

A reviewer pointed out that "perf wide" does more work than "eBPF wide". Perf wide samples the workload CPUs at 999 Hz with call graphs (`perf record`) and also traces every system call (`perf trace`). eBPF wide traces system calls only. So the two are not an equal-information comparison.

`perftrace` is the fix: `perf trace` alone, with no `perf record`. It is the same `perf trace` command that perf wide uses (`perf trace --summary -m 512 -C 0,2,4,6`, pinned to the tracer CPUs 8 and 10), so its cost can be compared with eBPF wide on equal terms. Workload: redis-server, driven by memtier at a fixed request rate.

## Scope

Wide only. There is no narrow scope, and the mechanism stops with an error if asked for one. `run_workload.sh --mech perftrace` defaults to wide, and refuses `--smoke` (a smoke cell always runs narrow), `--scopes narrow`, and running together with other mechanisms.

It is not identical to eBPF wide. `perf trace` pairs each system call's enter and exit in user space. The eBPF probe sends enter records and counts exits.

## Coverage check

Each run records `perftrace_calls` (a count): the total of the `calls` column of `perf trace --summary`, added over all threads and system calls. Compare it with eBPF's total number of calls for the same cell. A ratio well below 1 means `perf trace` lost calls (see also `MECH_LOST`).

## How to run (on the laptop, as root, from the repository root)

1. `git pull`
2. Shakedown, instead of `--smoke` (wide scope at E1 and E4, about 5 minutes): `sudo bash redis-memtier/perftrace/scripts/check.sh`. Its summary is `logs/perftrace-check_redis_<time>.txt`; it prints events, lost, drop rate, `perftrace_calls` and `DETACH_S` (seconds for `perf trace` to stop) per run. The check stops the desktop session and background services by itself and restores them at the end (run it from a text console or ssh; the desktop goes away while it runs).
3. Block 1: `sudo bash run_workload.sh redis --mech perftrace`
4. Block 2 (another night): `sudo bash run_workload.sh redis --mech perftrace --block 2`

Results go to `redis-memtier/perftrace/results/` (block 1) and `results-block2/` (block 2), in the same layout as the other pairs. Each block has 32 rows (4 levels x 1 scope x 8 rows per cell, as the other pairs have per scope).
