# redis x ebpfstats (Platform L)

Status: written and unit-tested. Not yet run on hardware.

## Purpose

A reviewer pointed out that the eBPF cost we report leaves out the time the kernel spends inside our BPF programs. The tracer-CPU column counts only the Python process that reads events. The BPF programs themselves run in the context of the workload's own threads, so their time lands on the workload CPUs, where it was never measured on its own.

`ebpfstats` measures exactly that. It is the existing eBPF mechanism (same probes, same filters, same tracer) run with `kernel.bpf_stats_enabled=1`. With that switch on, the kernel counts, for every BPF program, the total time it ran (`run_time_ns`) and how many times it ran (`run_cnt`). The harness reads these two numbers from the tracer's open file descriptors (`/proc/<tracer pid>/fdinfo/<fd>`, every fd that points at `anon_inode:bpf-prog`) when the measured window opens and again when it closes, and keeps the difference. Attach time, the start gate and the ramp are therefore not counted. Workload: redis-server, driven by memtier at a fixed request rate.

## Scopes

Both scopes, as for eBPF:
- narrow: a uprobe on redis's `call()` function (one event per executed command), in-kernel filter on the redis-server process.
- wide: system-call tracepoints (`raw_syscalls` enter and exit) on the workload CPUs.

`--smoke` is allowed (it is the narrow E1 cell) and so is `--block 2`. The mechanism must run alone: the sysctl is host-wide, so `run_workload.sh` refuses `--mech ebpfstats` together with any other mechanism.

## What the numbers mean

Each row has three extra columns:
- `bpf_run_time_ns` (ns): time spent inside the BPF programs during the window, summed over all of them. Divide by the window length in nanoseconds to get "in-kernel cores", the average number of CPU cores the probes used.
- `bpf_run_cnt` (count): how many times the programs ran in the window.
- `bpf_stats_enabled` (0 or 1): the sysctl value read back from the kernel at window open. It is 1 on every row of this mechanism, baselines included.

On untraced baseline runs (A rows) the first two columns are NA, because no BPF program of ours is attached.

## What the numbers do not mean

This is a measure of in-kernel probe time. It is not an unbiased overhead estimate:
- The kernel charges the stats only when a BPF program runs, and untraced runs attach none of ours, so there is nothing to subtract on the baseline side.
- Turning the stats on has a small cost of its own at every probe run, so ebpfstats traced runs can cost slightly more than plain eBPF runs. The size of that disturbance is the ratio of ebpfstats traced CPU to eBPF traced CPU for the same cell. Do not report ebpfstats latency or CPU overhead as the eBPF overhead; use the eBPF matrices for that.
- The time is the kernel's own clock for the program body. It does not include cache and scheduling effects on the workload around the probe.
- Other BPF programs on the host (systemd, cgroup hooks) are not in these sums, because only the tracer's own file descriptors are read. `common/bpf_bg_check.sh` measures what they do on an idle host.

If the tracer, its BPF programs or the stats flag is missing during a traced run, the run stops with an error. It never writes zeros.

## How to run (on the laptop, as root, from the repository root)

1. `git pull`
2. Background check, once (about 70 seconds, idle host; needs `bpftool`): `sudo bash common/bpf_bg_check.sh`. It writes `logs/bpf-bg_<time>.txt`. It stops the desktop session and background services by itself first, so the idle background matches the measured runs, and restores them at the end.
3. Shakedown (narrow and wide at E1 and E4, a few minutes): `sudo bash redis-memtier/ebpfstats/scripts/check.sh`. Its summary is `logs/ebpfstats-check_redis_<time>.txt`; per run it prints events, lost, `bpf_run_time_ns`, `bpf_run_cnt`, in-kernel cores and `bpf_stats_enabled`. Check that the numbers are not zero and that the in-kernel cores are plausible. The check stops the desktop session and background services by itself and restores them at the end.
4. Block 1: `sudo bash run_workload.sh redis --mech ebpfstats`
5. Block 2 (another night): `sudo bash run_workload.sh redis --mech ebpfstats --block 2`

Results go to `redis-memtier/ebpfstats/results/` (block 1) and `results-block2/` (block 2), in the same layout as the other pairs. Commit and push the logs and results after each night.
