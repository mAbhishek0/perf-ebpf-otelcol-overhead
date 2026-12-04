#!/usr/bin/env bash
# ebpfstats_check.sh — shakedown of one workload's ebpfstats pair before its
# matrix. NOT a measurement: no baselines, no bracket, nothing written to
# results/. Called by <workload>/ebpfstats/scripts/check.sh:
#   sudo bash nginx-wrk2/ebpfstats/scripts/check.sh      (or fio/…, redis-memtier/…)
#
# Runs narrow and wide at the lowest (E1) and highest (E4) ladder level (10 s
# ramp + CHECK_S s load each) through the SAME wl_* and mech_* functions the
# matrix uses, including mech_window_open/close, on a configured host
# (boost off, clock pinned, kernel.bpf_stats_enabled=1; all reverted on exit).
# It answers before a night is spent: do the BPF programs show run_time_ns and
# run_cnt, and are they plausible? Per run the summary prints: events, lost,
# bpf_run_time_ns, bpf_run_cnt, the in-kernel cores (= bpf_run_time_ns divided
# by the window length in ns) and bpf_stats_enabled.
#
# Like run_workload.sh it quiesces the host itself (common/quiesce.sh): it stops
# the desktop session, background services and unattended-upgrades, closes noisy
# apps, and restores the services on exit, also on failure. QUIESCE=0 opts out.
#
# Bundles: state/ebpfstats-check-<wl>/<ts>/ (gitignored). Summary:
# logs/ebpfstats-check_<wl>_<ts>.txt — commit and push it.
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$LAPTOP_ROOT/common/config.env"
source "$LAPTOP_ROOT/common/lib.sh"
WL=${1:?usage: ebpfstats_check.sh nginx|fio|redis}
LOG_TAG=ebpfstats-check
need_root
case $WL in
  nginx) WL_DIRNAME=nginx-wrk2 ;;
  fio)   WL_DIRNAME=fio ;;
  redis) WL_DIRNAME=redis-memtier ;;
  *) die "unknown workload $WL" ;;
esac
# A transient service in bench.slice, as the matrix runs; the launcher previews
# what quiesce will stop (QUIESCE=0 opts out, then preflight refuses on noise).
bench_detach "bench-ebpfstats-check-$WL" "$0" "$@"
for f in crash host power preflight quiesce sample run_one; do source "$LAPTOP_ROOT/common/$f.sh"; done
crash_init
taskset -cp "$OS_CPUS" $$ >/dev/null || die "cannot pin harness to $OS_CPUS"
source "$LAPTOP_ROOT/$WL_DIRNAME/workload.sh"
[[ -n ${LADDER:-} ]] || die "no frozen ladder in $WL_DIRNAME/pilot.env"
source "$LAPTOP_ROOT/$WL_DIRNAME/ebpfstats/scripts/mech.sh"   # sets BPF_STATS_ENABLED=1 for host_setup

CHECK_S=${CHECK_S:-30}
RAMP_S=10; STEADY_S=$CHECK_S
lo=${LADDER%% *}; lo=${lo%%:*}
hi=${LADDER##* }; hi=${hi%%:*}
ts=$(date +%Y%m%d-%H%M%S)
out="$STATE_DIR/ebpfstats-check-$WL/$ts"
sum="$LAPTOP_ROOT/logs/ebpfstats-check_${WL}_$ts.txt"
mkdir -p "$out" "$LAPTOP_ROOT/logs"

# Quiesce exactly as run_workload.sh does (common/quiesce.sh): stop the desktop
# session and background services, close noisy apps; restored on every exit.
QUIESCED=0
trap 'rc=$?; set +e; (( QUIESCED )) && quiesce_restore' EXIT   # replaced by on_exit below once the host is touched
if [[ ${QUIESCE:-1} == 1 ]]; then QUIESCED=1; quiesce; fi
preflight_common
wl_preflight
mech_preflight
preflight_finish

HOST_SET=0
on_exit() {
  local rc=$?
  set +e
  trap - ERR
  (( rc != 0 )) && crash_report "$rc"
  run_abort_cleanup
  (( HOST_SET )) && host_revert
  (( QUIESCED )) && quiesce_restore
  give_back
  (( rc == 0 )) && log "done — summary in $sum" || log "FAILED (status $rc) — host reverted, services restored; see the log above and $out"
  exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT TERM
host_setup; HOST_SET=1

{
  echo "# ebpfstats check $WL $ts  kernel $(uname -r)"
  echo "# narrow and wide; ${RAMP_S}s ramp + ${CHECK_S}s load per row; not a measurement"
  printf '%-6s %-3s %7s %10s %9s %16s %14s %12s %6s %s\n' scope lvl rate events lost bpf_run_time_ns bpf_run_cnt inkernel_cores stats notes
} > "$sum"

for lvl in "$lo" "$hi"; do
  for sc in narrow wide; do
    rate=$(level_rate "$lvl")
    b="$out/${sc}_E${lvl}"; mkdir -p "$b"; : > "$b/started"
    RUN_BUNDLE=$b RUN_ATTACHED=0 RUN_SAMPLING=0 RUN_WINDOW=0 RUN_ACTIVE=1
    log "=== ebpfstats $sc E$lvl ($rate) ==="
    : > "$b/cooldown.env"; kv_put "$b/cooldown.env" TEMP_START_C "$(pkg_temp_c)"
    stage "$sc E$lvl start"; wl_start "$b"
    stage "$sc E$lvl ramp";  wl_ramp "$rate" "$b"
    stage "$sc E$lvl attach"
    mech_attach "$sc" "$b"; RUN_ATTACHED=1
    if declare -F wl_pre_window >/dev/null; then stage "$sc E$lvl pre-window"; wl_pre_window "$rate" "$b"; fi
    stage "$sc E$lvl load"
    mech_window_open "$b"; RUN_WINDOW=1
    sample_start "$b"; RUN_SAMPLING=1
    t0=$(date +%s.%N)
    wl_measure "$rate" "$b"
    t1=$(date +%s.%N)
    sample_stop "$b"; RUN_SAMPLING=0
    RUN_WINDOW=0; mech_window_close "$b"
    stage "$sc E$lvl detach"
    mech_detach "$b"; RUN_ATTACHED=0
    mech_stats "$b"; mech_sanity "$b"
    wl_stop; wl_parse "$b"; touch "$b/DONE"; RUN_ACTIVE=0
    m="$b/mech.stats"; mm="$b/mech.meta"
    printf '%-6s E%-2s %7s %10s %9s %16s %14s %12s %6s %s\n' \
      "$sc" "$lvl" "$rate" "$(kv_get "$m" MECH_EVENTS)" "$(kv_get "$m" MECH_LOST)" \
      "$(kv_get "$mm" BPF_RUN_TIME_NS)" "$(kv_get "$mm" BPF_RUN_CNT)" \
      "$(awk -v n="$(kv_get "$mm" BPF_RUN_TIME_NS)" -v a="$t0" -v z="$t1" 'BEGIN{ w=(z-a)*1e9; printf "%.4f", (w>0 ? n/w : 0) }')" \
      "$(kv_get "$mm" BPF_STATS_ENABLED)" "$(kv_get "$m" MECH_NOTES)" >> "$sum"
    log "$sc E$lvl: events $(kv_get "$m" MECH_EVENTS), lost $(kv_get "$m" MECH_LOST), bpf run_time_ns $(kv_get "$mm" BPF_RUN_TIME_NS)"
  done
done

{
  echo "# events/lost: records delivered/dropped; bpf_run_time_ns, bpf_run_cnt: summed over the tracer's BPF programs, window open to close"
  echo "# inkernel_cores: bpf_run_time_ns / (wl_measure wall time in ns); stats: bpf_stats_enabled read back at window open"
  echo "# in-kernel probe time only; not an unbiased overhead estimate (see nginx-wrk2/ebpfstats/docs/README.md)"
} >> "$sum"
cat "$sum" >&2
