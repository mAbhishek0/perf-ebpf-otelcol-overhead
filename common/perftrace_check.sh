#!/usr/bin/env bash
# perftrace_check.sh — shakedown of one workload's perftrace pair before its
# matrix. NOT a measurement: no baselines, no bracket, nothing written to
# results/. Called by <workload>/perftrace/scripts/check.sh:
#   sudo bash nginx-wrk2/perftrace/scripts/check.sh      (or fio/…, redis-memtier/…)
#
# run_workload.sh --smoke always runs an E1 narrow cell, and perftrace has no
# narrow scope, so this script replaces the smoke cell. It runs WIDE at the
# lowest (E1) and highest (E4) ladder level (10 s ramp + CHECK_S s load each)
# through the SAME wl_* and mech_* functions the matrix uses, on a configured
# host (boost off, clock pinned; reverted on exit). It answers before a night
# is spent: does perf trace attach and stay up, does mech_stats parse the real
# --summary output (events, LOST, the calls column), and how long does detach
# take. Per run the summary prints: events, lost, drop rate, perftrace_calls
# (total of the summary's calls column) and DETACH_S (seconds from SIGINT to
# exit). Compare perftrace_calls with eBPF's # total for the same cell later.
#
# Like run_workload.sh it quiesces the host itself (common/quiesce.sh): it stops
# the desktop session, background services and unattended-upgrades, closes noisy
# apps, and restores the services on exit, also on failure. QUIESCE=0 opts out.
#
# Bundles: state/perftrace-check-<wl>/<ts>/ (gitignored). Summary:
# logs/perftrace-check_<wl>_<ts>.txt — commit and push it, and keep one real
# perf_trace.out from the bundles as a parser fixture.
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$LAPTOP_ROOT/common/config.env"
source "$LAPTOP_ROOT/common/lib.sh"
WL=${1:?usage: perftrace_check.sh nginx|fio|redis}
LOG_TAG=perftrace-check
need_root
case $WL in
  nginx) WL_DIRNAME=nginx-wrk2 ;;
  fio)   WL_DIRNAME=fio ;;
  redis) WL_DIRNAME=redis-memtier ;;
  *) die "unknown workload $WL" ;;
esac
# A transient service in bench.slice, as the matrix runs; the launcher previews
# what quiesce will stop (QUIESCE=0 opts out, then preflight refuses on noise).
bench_detach "bench-perftrace-check-$WL" "$0" "$@"
for f in crash host power preflight quiesce sample run_one; do source "$LAPTOP_ROOT/common/$f.sh"; done
crash_init
taskset -cp "$OS_CPUS" $$ >/dev/null || die "cannot pin harness to $OS_CPUS"
source "$LAPTOP_ROOT/$WL_DIRNAME/workload.sh"
[[ -n ${LADDER:-} ]] || die "no frozen ladder in $WL_DIRNAME/pilot.env"
source "$LAPTOP_ROOT/$WL_DIRNAME/perftrace/scripts/mech.sh"

CHECK_S=${CHECK_S:-30}
RAMP_S=10; STEADY_S=$CHECK_S
lo=${LADDER%% *}; lo=${lo%%:*}
hi=${LADDER##* }; hi=${hi%%:*}
ts=$(date +%Y%m%d-%H%M%S)
out="$STATE_DIR/perftrace-check-$WL/$ts"
sum="$LAPTOP_ROOT/logs/perftrace-check_${WL}_$ts.txt"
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
  echo "# perftrace check $WL $ts  kernel $(uname -r)  $(perf version 2>&1)"
  echo "# wide scope only; ${RAMP_S}s ramp + ${CHECK_S}s load per row; not a measurement"
  printf '%-6s %-3s %7s %10s %9s %10s %16s %9s %s\n' scope lvl rate events lost drop_rate perftrace_calls detach_s notes
} > "$sum"

for lvl in "$lo" "$hi"; do
  rate=$(level_rate "$lvl"); sc=wide
  b="$out/${sc}_E${lvl}"; mkdir -p "$b"; : > "$b/started"
  RUN_BUNDLE=$b RUN_ATTACHED=0 RUN_SAMPLING=0 RUN_ACTIVE=1
  log "=== perftrace $sc E$lvl ($rate) ==="
  : > "$b/cooldown.env"; kv_put "$b/cooldown.env" TEMP_START_C "$(pkg_temp_c)"
  stage "$sc E$lvl start"; wl_start "$b"
  stage "$sc E$lvl ramp";  wl_ramp "$rate" "$b"
  stage "$sc E$lvl attach"
  mech_attach "$sc" "$b"; RUN_ATTACHED=1
  if declare -F wl_pre_window >/dev/null; then stage "$sc E$lvl pre-window"; wl_pre_window "$rate" "$b"; fi
  stage "$sc E$lvl load"
  sample_start "$b"; RUN_SAMPLING=1
  wl_measure "$rate" "$b"
  sample_stop "$b"; RUN_SAMPLING=0
  stage "$sc E$lvl detach"
  mech_detach "$b"; RUN_ATTACHED=0
  mech_stats "$b"; mech_sanity "$b"
  wl_stop; wl_parse "$b"; touch "$b/DONE"; RUN_ACTIVE=0
  m="$b/mech.stats"
  printf '%-6s E%-2s %7s %10s %9s %10s %16s %9s %s\n' \
    "$sc" "$lvl" "$rate" "$(kv_get "$m" MECH_EVENTS)" "$(kv_get "$m" MECH_LOST)" "$(kv_get "$m" MECH_DROP_RATE)" \
    "$(kv_get "$b/mech.meta" PERFTRACE_CALLS)" "$(kv_get "$b/mech.meta" DETACH_S)" "$(kv_get "$m" MECH_NOTES)" >> "$sum"
  log "$sc E$lvl: events $(kv_get "$m" MECH_EVENTS), lost $(kv_get "$m" MECH_LOST), calls $(kv_get "$b/mech.meta" PERFTRACE_CALLS)"
done

{
  echo "# events: sum of perf trace's per-thread event counts; lost: its LOST n events"
  echo "# perftrace_calls: total of the calls column of the --summary tables; detach_s: SIGINT to exit"
} >> "$sum"
cat "$sum" >&2
