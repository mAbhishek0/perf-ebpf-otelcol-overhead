#!/usr/bin/env bash
# check.sh — validation of the open-loop client against memtier, before the
# open-loop arm is run. NOT a measurement: no tracer, no bracket, nothing
# written to results/.
#   sudo bash redis-openloop/check.sh
#
# At the lowest and highest ladder rate (2500 and 20000 req/s; level 1 and 4)
# there is one UNTRACED run with memtier and one with olredis, each through the
# same wl_start / wl_ramp / wl_pre_window of the matrix (10 s ramp + CHECK_S s
# window, CHECK_S default 30), on a configured, quiesced host (as
# common/perftrace_check.sh: desktop stopped, services restored on exit).
# It prints achieved rate, p50, p99 and late_sends side by side and a verdict.
#
# PASS per rate when, for olredis against the target rate and against memtier:
#   - achieved rate is within 1 % of the target rate (memtier too),
#   - p50 is within 10 % of memtier's p50,
#   - late_sends is 0.
# p99 is shown, not judged: the two generators are expected to differ in the
# tail (that difference is the reason for the arm). Exit status 1 on any FAIL.
#
# Bundles: state/redis-ol-check/<ts>/ (gitignored). Summary:
# logs/redis-ol-check_<ts>.txt — commit and push it.
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$LAPTOP_ROOT/common/config.env"
source "$LAPTOP_ROOT/common/lib.sh"
LOG_TAG=redis-ol-check
need_root
bench_detach "bench-redis-ol-check" "$0" "$@"
for f in crash host power preflight quiesce sample run_one; do source "$LAPTOP_ROOT/common/$f.sh"; done
crash_init
taskset -cp "$OS_CPUS" $$ >/dev/null || die "cannot pin harness to $OS_CPUS"

# Keep memtier's measure and parse under their own names, then load the
# open-loop plugin (which sources the memtier one again and overrides them).
source "$LAPTOP_ROOT/redis-memtier/workload.sh"
eval "$(declare -f wl_measure | sed '1s/^wl_measure/mt_measure/')"
eval "$(declare -f wl_parse   | sed '1s/^wl_parse/mt_parse/')"
source "$LAPTOP_ROOT/redis-openloop/workload.sh"
eval "$(declare -f wl_measure | sed '1s/^wl_measure/ol_measure/')"
eval "$(declare -f wl_parse   | sed '1s/^wl_parse/ol_parse/')"
[[ -n ${LADDER:-} ]] || die "no frozen ladder in redis-memtier/pilot.env"

CHECK_S=${CHECK_S:-30}
RAMP_S=10; STEADY_S=$CHECK_S
ts=$(date +%Y%m%d-%H%M%S)
out="$STATE_DIR/redis-ol-check/$ts"
sum="$LAPTOP_ROOT/logs/redis-ol-check_$ts.txt"
mkdir -p "$out" "$LAPTOP_ROOT/logs"

QUIESCED=0
trap 'rc=$?; set +e; (( QUIESCED )) && quiesce_restore' EXIT   # replaced by on_exit below once the host is touched
if [[ ${QUIESCE:-1} == 1 ]]; then QUIESCED=1; quiesce; fi
preflight_common
wl_preflight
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
  (( rc == 0 )) && log "PASS — summary in $sum" || log "exit status $rc (FAIL or error) — host reverted, services restored; see $sum and $out"
  exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT TERM
host_setup; HOST_SET=1

# one_run GEN LEVEL -> a bundle with an untraced window driven by GEN (mt|ol)
one_run() {
  local gen=$1 lvl=$2 rate b
  rate=$(level_rate "$lvl")
  b="$out/${gen}_E${lvl}"; mkdir -p "$b"; : > "$b/started"
  RUN_BUNDLE=$b RUN_ATTACHED=0 RUN_SAMPLING=0 RUN_ACTIVE=1
  log "=== $gen E$lvl ($rate req/s, untraced) ==="
  stage "$gen E$lvl start"; wl_start "$b"
  stage "$gen E$lvl ramp";  wl_ramp "$rate" "$b"
  stage "$gen E$lvl pre-window"; wl_pre_window "$rate" "$b"
  stage "$gen E$lvl load"
  "${gen}_measure" "$rate" "$b"
  wl_stop
  "${gen}_parse" "$b"; touch "$b/DONE"; RUN_ACTIVE=0
}

# within_pct A B PCT -> true if |A-B| <= PCT % of B
within_pct() { awk -v a="$1" -v b="$2" -v p="$3" 'BEGIN{ d=a-b; if (d<0) d=-d; exit !(b>0 && d <= p/100*b) }'; }

{
  echo "# redis open-loop check $ts  kernel $(uname -r)  $(cat "$OLREDIS_STAMP" 2>/dev/null | tr '\n' ' ')"
  echo "# untraced; ${RAMP_S}s ramp (memtier) + ${CHECK_S}s window per row; not a measurement"
  printf '%-4s %-9s %-4s %9s %11s %9s %9s %9s %10s\n' gen level rate target achieved p50_ms p99_ms p999_ms late_sends
} > "$sum"

FAILS=0
for lvl in 1 4; do
  for gen in mt ol; do one_run "$gen" "$lvl"; done
  rate=$(level_rate "$lvl")
  for gen in mt ol; do
    e="$out/${gen}_E${lvl}/wl.env"
    printf '%-4s E%-8s %-4s %9s %11s %9s %9s %9s %10s\n' "$gen" "$lvl" "" "$rate" "$(kv_get "$e" THROUGHPUT)" \
      "$(kv_get "$e" P50_MS)" "$(kv_get "$e" P99_MS)" "$(kv_get "$e" P999_MS)" "$(kv_has "$e" OL_LATE_SENDS && kv_get "$e" OL_LATE_SENDS || echo -)" >> "$sum"
  done
  mt="$out/mt_E${lvl}/wl.env"; ol="$out/ol_E${lvl}/wl.env"
  v=PASS; why=""
  within_pct "$(kv_get "$mt" THROUGHPUT)" "$rate" 1 || { v=FAIL; why+=" memtier-rate-off-by-more-than-1%"; }
  within_pct "$(kv_get "$ol" THROUGHPUT)" "$rate" 1 || { v=FAIL; why+=" olredis-rate-off-by-more-than-1%"; }
  within_pct "$(kv_get "$ol" P50_MS)" "$(kv_get "$mt" P50_MS)" 10 || { v=FAIL; why+=" p50-differs-by-more-than-10%"; }
  [[ "$(kv_get "$ol" OL_LATE_SENDS)" == 0 ]] || { v=FAIL; why+=" late_sends-not-0"; }
  [[ "$(kv_get "$ol" ERRORS)" == 0 ]] || { v=FAIL; why+=" olredis-errors-or-unanswered"; }
  echo "# E$lvl ($rate req/s): $v$why" >> "$sum"
  [[ $v == PASS ]] || FAILS=$((FAILS + 1))
done
{
  echo "# criteria: both generators within 1 % of the target rate, olredis p50 within 10 % of memtier's, late_sends 0, no errors"
  echo "# p99 and p999 are shown, not judged: the tail is where the two generators are expected to differ"
} >> "$sum"
cat "$sum" >&2
(( FAILS == 0 )) || exit 1
