# redis x bpftrace (Platform L)

Status: written and unit-tested. Not yet run on hardware.

Same mechanism as the nginx pair, shared code in `common/mech/bpftrace.sh`: bpftrace on `raw_syscalls`, wide scope only, same tracepoints and CPU filter as BCC wide. See [the nginx README](../../../nginx-wrk2/bpftrace/docs/README.md) for the purpose, the version on the laptop (`bpftrace v0.25.0`), the loss columns and the fact that the output file is deleted after counting.

How to run (laptop, root, repository root). The check script stops the desktop session and background services (including `unattended-upgrades`) by itself, as the matrix does, and restores them at the end.

1. `sudo bash redis-memtier/bpftrace/scripts/check.sh` (wide E1 and E4; instead of `--smoke`). Compare `ATTACH_S` with the warm-up.
2. `sudo bash run_workload.sh redis --mech bpftrace`, then `--block 2` on another night.
