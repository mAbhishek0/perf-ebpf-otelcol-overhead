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
# It prints rate, latencies, late sends, send lag and redis counters side by side, and a verdict.
#
# PASS per rate when, for olredis (memtier is judged on the rate only):
#   - achieved rate is within 1 % of the target rate (both generators),
#   - redis's own command count (REDIS_CMDS_DELTA) is within 0.5 % of rate x window,
#   - GET misses are 0, errors are 0, incomplete is 0, late_sends is 0,
#   - send-lag p99 (actual write time minus scheduled time) is below 0.1 ms,
#   - olredis p50 is at most 1.1 x memtier's p50 (one-sided).
# p50 and p99 differences, both ways, are printed but not judged: memtier sends in
# 20 ms bursts per connection, so its requests queue behind each other in redis
# and its p50 is expected higher than olredis's, which spaces sends evenly.
# Exit status 1 on any FAIL.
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
  printf '%-3s %-3s %7s %10s %8s %8s %8s %7s %6s %9s %9s %7s\n' gen lvl target achieved p50_ms p99_ms p999_ms late incompl lag_p99 redis_cmds misses
} > "$sum"

# col FILE KEY -> the value, or - if the run type has no such key
col() { if kv_has "$1" "$2"; then kv_get "$1" "$2"; else echo -; fi; }

FAILS=0
for lvl in 1 4; do
  for gen in mt ol; do one_run "$gen" "$lvl"; done
  rate=$(level_rate "$lvl")
  for gen in mt ol; do
    e="$out/${gen}_E${lvl}/wl.env"
    printf '%-3s E%-2s %7s %10s %8s %8s %8s %7s %6s %9s %9s %7s\n' "$gen" "$lvl" "$rate" "$(kv_get "$e" THROUGHPUT)" \
      "$(kv_get "$e" P50_MS)" "$(kv_get "$e" P99_MS)" "$(kv_get "$e" P999_MS)" "$(col "$e" OL_LATE_SENDS)" \
      "$(col "$e" OL_INCOMPLETE)" "$(col "$e" OL_SEND_LAG_P99_MS)" "$(kv_get "$e" REDIS_CMDS_DELTA)" "$(kv_get "$e" REDIS_MISSES_DELTA)" >> "$sum"
  done
  mt="$out/mt_E${lvl}/wl.env"; ol="$out/ol_E${lvl}/wl.env"
  v=PASS; why=""
  within_pct "$(kv_get "$mt" THROUGHPUT)" "$rate" 1 || { v=FAIL; why+=" memtier-rate-off-by-more-than-1%"; }
  within_pct "$(kv_get "$ol" THROUGHPUT)" "$rate" 1 || { v=FAIL; why+=" olredis-rate-off-by-more-than-1%"; }
  within_pct "$(kv_get "$ol" REDIS_CMDS_DELTA)" "$(( rate * CHECK_S ))" 0.5 || { v=FAIL; why+=" redis-commands-not-within-0.5%-of-rate-x-window"; }
  [[ "$(kv_get "$ol" REDIS_MISSES_DELTA)" == 0 ]] || { v=FAIL; why+=" GET-misses-not-0"; }
  [[ "$(kv_get "$ol" ERRORS)" == 0 ]] || { v=FAIL; why+=" errors-not-0"; }
  [[ "$(kv_get "$ol" OL_INCOMPLETE)" == 0 ]] || { v=FAIL; why+=" incomplete-not-0"; }
  [[ "$(kv_get "$ol" OL_LATE_SENDS)" == 0 ]] || { v=FAIL; why+=" late_sends-not-0"; }
  awk -v x="$(kv_get "$ol" OL_SEND_LAG_P99_MS)" 'BEGIN{exit !(x < 0.1)}' || { v=FAIL; why+=" send-lag-p99-not-below-0.1ms"; }
  awk -v o="$(kv_get "$ol" P50_MS)" -v m="$(kv_get "$mt" P50_MS)" 'BEGIN{exit !(o <= 1.1 * m)}' || { v=FAIL; why+=" olredis-p50-above-1.1x-memtier-p50"; }
  echo "# E$lvl ($rate req/s): $v$why" >> "$sum"
  # printed, not judged: two-sided differences, olredis relative to memtier
  awk -v lv="$lvl" -v o50="$(kv_get "$ol" P50_MS)" -v m50="$(kv_get "$mt" P50_MS)" -v o99="$(kv_get "$ol" P99_MS)" -v m99="$(kv_get "$mt" P99_MS)" \
    'BEGIN{ printf "# E%s difference olredis vs memtier (not judged): p50 %+.1f %%, p99 %+.1f %%\n", lv, 100*(o50-m50)/m50, 100*(o99-m99)/m99 }' >> "$sum"
  [[ $v == PASS ]] || FAILS=$((FAILS + 1))
done
{
  echo "# criteria (olredis; memtier only for the rate): achieved rate within 1 % of target; redis commands within 0.5 % of rate x window;"
  echo "#   GET misses 0; errors 0; incomplete 0; late_sends 0; send-lag p99 < 0.1 ms; olredis p50 <= 1.1 x memtier p50 (one-sided)"
  echo "# p50 and p99 differences are printed, not judged. memtier sends in 20 ms bursts, so its p50 is expected HIGHER than olredis's"
} >> "$sum"
cat "$sum" >&2
(( FAILS == 0 )) || exit 1
