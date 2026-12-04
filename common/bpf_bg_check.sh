#!/usr/bin/env bash
# bpf_bg_check.sh — how much BPF the idle host runs on its own (systemd,
# cgroup and network programs, anything else loaded). Run once, before the
# ebpfstats matrices:   sudo bash common/bpf_bg_check.sh
#
# Turns kernel.bpf_stats_enabled on, waits BG_S seconds (default 60) with
# nothing of ours running, reads every loaded BPF program with
# `bpftool prog show --json` (run_time_ns, run_cnt), sums them and lists the
# programs. If the background total is small next to the ebpfstats numbers, the
# in-kernel figures belong to our probes. A program's counters start at 0 when
# stats are switched on, so these numbers cover the BG_S seconds only.
# Writes logs/bpf-bg_<ts>.txt (commit and push it). The sysctl is put back to
# its old value on exit, also on failure.
#
# Like run_workload.sh it quiesces the host first (common/quiesce.sh: desktop
# session, background services and unattended-upgrades stopped, noisy apps
# closed, restored on exit; QUIESCE=0 opts out). That is intended: the idle
# background measured here is then the background the measured runs see, not
# the desktop's. Hence "nothing of ours is running" below still holds.
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$LAPTOP_ROOT/common/config.env"
source "$LAPTOP_ROOT/common/lib.sh"
LOG_TAG=bpf-bg
need_root
# A transient service in bench.slice: quiesce stops gdm, which would kill a desktop terminal.
bench_detach "bench-bpf-bg-check" "$0" "$@"
source "$LAPTOP_ROOT/common/quiesce.sh"
BG_S=${BG_S:-60}
SYSCTL=${BPF_STATS_SYSCTL:-/proc/sys/kernel/bpf_stats_enabled}
command -v bpftool >/dev/null 2>&1 || die "bpftool not found (apt install bpftool, or linux-tools-\$(uname -r))"
command -v python3 >/dev/null 2>&1 || die "python3 not found"
ts=$(date +%Y%m%d-%H%M%S)
out="$LAPTOP_ROOT/logs/bpf-bg_$ts.txt"
mkdir -p "$LAPTOP_ROOT/logs"
prior=$(cat "$SYSCTL")
QUIESCED=0
restore() {
  set +e
  echo "$prior" > "$SYSCTL" 2>/dev/null || warn "could not restore $SYSCTL to $prior"
  (( QUIESCED )) && quiesce_restore
}
trap restore EXIT
trap 'exit 130' INT TERM
if [[ ${QUIESCE:-1} == 1 ]]; then QUIESCED=1; quiesce; fi
echo 1 > "$SYSCTL" || die "cannot enable $SYSCTL"
[[ $(cat "$SYSCTL") == 1 ]] || die "$SYSCTL did not read back 1"
log "bpf_stats_enabled=1; idle host for ${BG_S}s (nothing of ours is running)"
sleep "$BG_S"
json=$(bpftool prog show --json) || die "bpftool prog show failed"
{
  echo "# bpf background check $ts  kernel $(uname -r)  idle window ${BG_S}s  (counters since stats were enabled)"
  printf '%s' "$json" | python3 -c '
import json, sys
progs = json.load(sys.stdin)
t = sum(p.get("run_time_ns", 0) for p in progs)
c = sum(p.get("run_cnt", 0) for p in progs)
print("programs %d  run_cnt_total %d  run_time_ns_total %d" % (len(progs), c, t))
print("%-6s %-22s %-24s %14s %12s" % ("id", "type", "name", "run_time_ns", "run_cnt"))
for p in sorted(progs, key=lambda p: -p.get("run_time_ns", 0)):
    print("%-6s %-22s %-24s %14d %12d" % (p.get("id"), p.get("type"), p.get("name", ""), p.get("run_time_ns", 0), p.get("run_cnt", 0)))
'
} > "$out"
cat "$out" >&2
log "done — $out (sysctl restored to $prior)"
