#!/usr/bin/env bash
# bpftrace_check.sh — shakedown of one workload's bpftrace pair before its
# matrix. NOT a measurement: no baselines, no bracket, nothing written to
# results/. Called by <workload>/bpftrace/scripts/check.sh:
#   sudo bash nginx-wrk2/bpftrace/scripts/check.sh      (or fio/…, redis-memtier/…)
#
# run_workload.sh --smoke always runs an E1 narrow cell, and bpftrace has no
# narrow scope, so this script replaces the smoke cell. It runs WIDE at the
# lowest (E1) and highest (E4) ladder level (10 s ramp + CHECK_S s load each)
# through the SAME wl_* and mech_* functions the matrix uses, on a configured
# host (boost off, clock pinned; reverted on exit). It answers before a night
# is spent: does bpftrace compile and attach, how long does attach take (compare
# ATTACH_S with the warm-up and with fio's 2.0 s gate), does mech_stats parse
# the real output (events, "Lost N events" on stderr, @n), how long does detach
# take, and how big is the output file before mech_stats deletes it.
#
# Like run_workload.sh it quiesces the host itself (common/quiesce.sh): it stops
# the desktop session, background services and unattended-upgrades, closes noisy
# apps, and restores the services on exit, also on failure. QUIESCE=0 opts out.
#
# Bundles: state/bpftrace-check-<wl>/<ts>/ (gitignored). Summary:
# logs/bpftrace-check_<wl>_<ts>.txt — commit and push it.
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$LAPTOP_ROOT/common/config.env"
source "$LAPTOP_ROOT/common/lib.sh"
WL=${1:?usage: bpftrace_check.sh nginx|fio|redis}
LOG_TAG=bpftrace-check
need_root
case $WL in
  nginx) WL_DIRNAME=nginx-wrk2 ;;
  fio)   WL_DIRNAME=fio ;;
  redis) WL_DIRNAME=redis-memtier ;;
  *) die "unknown workload $WL" ;;
esac
# A transient service in bench.slice, as the matrix runs; the launcher previews
# what quiesce will stop (QUIESCE=0 opts out, then preflight refuses on noise).
bench_detach "bench-bpftrace-check-$WL" "$0" "$@"
for f in crash host power preflight quiesce sample run_one; do source "$LAPTOP_ROOT/common/$f.sh"; done
crash_init
taskset -cp "$OS_CPUS" $$ >/dev/null || die "cannot pin harness to $OS_CPUS"
source "$LAPTOP_ROOT/$WL_DIRNAME/workload.sh"
[[ -n ${LADDER:-} ]] || die "no frozen ladder in $WL_DIRNAME/pilot.env"
source "$LAPTOP_ROOT/$WL_DIRNAME/bpftrace/scripts/mech.sh"

CHECK_S=${CHECK_S:-30}
RAMP_S=10; STEADY_S=$CHECK_S
lo=${LADDER%% *}; lo=${lo%%:*}
hi=${LADDER##* }; hi=${hi%%:*}
ts=$(date +%Y%m%d-%H%M%S)
out="$STATE_DIR/bpftrace-check-$WL/$ts"
sum="$LAPTOP_ROOT/logs/bpftrace-check_${WL}_$ts.txt"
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
  echo "# bpftrace check $WL $ts  kernel $(uname -r)  $(bpftrace --version 2>&1 | head -1)"
  echo "# wide scope only; ${RAMP_S}s ramp + ${CHECK_S}s load per row; not a measurement"
  printf '%-6s %-3s %7s %12s %9s %10s %11s %9s %9s %9s %12s %s\n' \
    scope lvl rate events lost drop_rate lost_stderr lost_gap attach_s detach_s out_bytes notes
} > "$sum"

for lvl in "$lo" "$hi"; do
  rate=$(level_rate "$lvl"); sc=wide
  b="$out/${sc}_E${lvl}"; mkdir -p "$b"; : > "$b/started"
  RUN_BUNDLE=$b RUN_ATTACHED=0 RUN_SAMPLING=0 RUN_ACTIVE=1
  log "=== bpftrace $sc E$lvl ($rate) ==="
  : > "$b/cooldown.env"; kv_put "$b/cooldown.env" TEMP_START_C "$(pkg_temp_c)"
  stage "$sc E$lvl start"; wl_start "$b"
  stage "$sc E$lvl ramp";  wl_ramp "$rate" "$b"
  stage "$sc E$lvl attach"
  mech_attach "$sc" "$b"; RUN_ATTACHED=1
  log "attach took $(kv_get "$b/mech.meta" ATTACH_S) s"
  if declare -F wl_pre_window >/dev/null; then stage "$sc E$lvl pre-window"; wl_pre_window "$rate" "$b"; fi
  stage "$sc E$lvl load"
  sample_start "$b"; RUN_SAMPLING=1
  wl_measure "$rate" "$b"
  sample_stop "$b"; RUN_SAMPLING=0
  stage "$sc E$lvl detach"
  mech_detach "$b"; RUN_ATTACHED=0
  mech_stats "$b"; mech_sanity "$b"
  wl_stop; wl_parse "$b"; touch "$b/DONE"; RUN_ACTIVE=0
  m="$b/mech.stats"; mm="$b/mech.meta"
  printf '%-6s E%-2s %7s %12s %9s %10s %11s %9s %9s %9s %12s %s\n' \
    "$sc" "$lvl" "$rate" "$(kv_get "$m" MECH_EVENTS)" "$(kv_get "$m" MECH_LOST)" "$(kv_get "$m" MECH_DROP_RATE)" \
    "$(kv_get "$mm" BPFTRACE_LOST_STDERR)" "$(kv_get "$mm" BPFTRACE_LOST_GAP)" \
    "$(kv_get "$mm" ATTACH_S)" "$(kv_get "$mm" DETACH_S)" "$(kv_get "$mm" BPFTRACE_OUT_BYTES)" \
    "$(kv_get "$m" MECH_NOTES)" >> "$sum"
  log "$sc E$lvl: events $(kv_get "$m" MECH_EVENTS), lost $(kv_get "$m" MECH_LOST), output $(kv_get "$mm" BPFTRACE_OUT_BYTES) bytes"
done

{
  echo "# events: event lines written; lost = the larger of lost_stderr and lost_gap (the gap contains the stderr losses)"
  echo "# lost_stderr: 'Lost N events' on bpftrace's stderr; lost_gap: max(0, @n - lines)"
  echo "# attach_s: launch to ready marker (compare with the warm-up and fio's 2.0 s gate)"
  echo "# detach_s: SIGTERM to group gone; out_bytes: output file size before it is deleted"
} >> "$sum"
cat "$sum" >&2
