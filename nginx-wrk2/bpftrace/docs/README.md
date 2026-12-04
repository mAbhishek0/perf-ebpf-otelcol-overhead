# nginx x bpftrace (Platform L)

Status: written and unit-tested. Not yet run on hardware.

## Purpose

A reviewer pointed out that "eBPF" in this study meant one tool only, BCC. `bpftrace` is the second eBPF tool. It does the same job as the BCC wide program: it traces every system call enter on the workload CPUs and counts the exits. The tracepoints (`raw_syscalls:sys_enter` and `sys_exit`) and the CPU filter (the workload CPUs 0, 2, 4, 6) are the same. Workload: nginx, 4 workers, driven by wrk2 at a fixed rate.

## Version on the laptop

`bpftrace v0.25.0` (user report, 2026-12-04). `bpftool v7.7.0` with libbpf v1.7. In this version the tracepoint argument is written `args.id`. The harness does not assume that: preflight runs a dry-run compile and chooses `args.id` (bpftrace 0.21 and newer) or `args->id` (older). If neither compiles, preflight fails with a clear message. The version string and the chosen form are stored in each run's `mech.meta` (`BPFTRACE_VERSION`, `BPFTRACE_ARGS_ID`) and the version also goes into the provenance file (new runs only, no backfill).

## Scope

Wide only. There is no narrow scope, and the mechanism stops with an error if asked for one. `run_workload.sh --mech bpftrace` defaults to wide, and refuses `--smoke` (a smoke cell always runs narrow), `--scopes narrow`, and running together with other mechanisms.

## How it works

- The program is the template `common/mech/bpftrace_wide.bt`. At attach time the CPU list and the `args` form are filled in and the result is saved in the run bundle as `bpftrace_wide.bt`.
- Attach command: `BPFTRACE_PERF_RB_PAGES=512 setsid taskset -c 8,10 bpftrace -q -o <bundle>/bpftrace_out.txt <bundle>/bpftrace_wide.bt`. The 512 pages are the same value as the BCC buffer, but `BPFTRACE_PERF_RB_PAGES` may have no effect if bpftrace 0.25 uses the BPF ring buffer for output. The effective buffer is to be confirmed from the first check run.
- Ready signal: the `BEGIN` line in the output file, or the first event line, or the process holding at least two `anon_inode:bpf-prog` file descriptors (the marker may sit in an output buffer). The signal that fired is stored as `BPFTRACE_READY_BY`. `ATTACH_S` (seconds from launch to ready) is stored in `mech.meta`.
- Detach: SIGTERM to the whole process group. bpftrace prints its maps and exits. If it is still running after `EBPF_DETACH_TIMEOUT_S` (60 s) it is killed and `DETACH_KILLED` is recorded. The harness waits until the process group is gone before it reads the output. `DETACH_S` is the time this took.

## What is stored

- `MECH_EVENTS`: the number of event lines in the output file.
- `BPFTRACE_LOST_STDERR`: the sum of the `Lost N events` messages on bpftrace's stderr.
- `BPFTRACE_LOST_GAP`: `@n` (the in-kernel count of enters, printed at exit) minus the number of lines, never below 0.
- `MECH_LOST` is the larger of the two (the same max rule as the BCC plugin): the gap already contains the events counted on stderr, and also events still in flight when bpftrace is stopped, so it is an upper bound, the larger of two signals. The two parts are kept apart and exported as the CSV columns `bpftrace_lost_stderr` and `bpftrace_lost_gap`.
- `BPFTRACE_OUT_BYTES`: the size of the output file.

## The output file is deleted

Every traced enter is one line. At 40000 requests per second for 120 s this can be gigabytes. So `mech_stats` counts the lines first, stores the count and the file size, keeps the first 1000 event lines as `bpftrace_out.sample.txt`, and then deletes `bpftrace_out.txt`. The line count is what is stored. The raw output cannot be recomputed later.

## How to run (on the laptop, as root, from the repository root)

The check script quiesces the host by itself, as the matrix does: it stops the desktop session and background services (including `unattended-upgrades`), closes noisy apps, and restores the services at the end, also on failure. `QUIESCE=0` opts out.

1. `git pull`
2. Shakedown, instead of `--smoke` (wide scope at E1 and E4, about 5 minutes): `sudo bash nginx-wrk2/bpftrace/scripts/check.sh`. Its summary is `logs/bpftrace-check_nginx_<time>.txt`. It prints events, lost (and its two parts), drop rate, `ATTACH_S`, `DETACH_S` and the output size per run. Compare `ATTACH_S` with the warm-up and, for fio, with the 2.0 s gate.
3. Block 1: `sudo bash run_workload.sh nginx --mech bpftrace`
4. Block 2 (another night): `sudo bash run_workload.sh nginx --mech bpftrace --block 2`

Results go to `nginx-wrk2/bpftrace/results/` (block 1) and `results-block2/` (block 2), in the same layout as the other pairs. Each block has 32 rows.

## Next

The comparison with BCC is the F3 family: `python3 -I analysis/mech_diff_stats.py --pair bpftrace,ebpf --scopes wide`. The loss can then be compared with the one reported by Machado et al., with a note on the differences.
