# workload.sh — redis + open-loop client (olredis) workload plugin. Sourced.
#
# Same redis, same container, same preload, same ramp and same CSV columns as
# redis-memtier/workload.sh (sourced below, not copied). Only the measured
# window changes: wl_measure runs olredis instead of memtier, and wl_parse
# reads its JSON. olredis sends on a fixed schedule and measures latency from
# the scheduled send time, so a server stall is not hidden (coordinated
# omission; README.md here). Requested by the pre-registered rule of
# docs/plans/2026-12-03-revision-plan.md (Task 14).
#
# memtier is still needed for the data-set preload (wl_start) and for the
# discarded ramp (wl_ramp), so the memtier checks stay in wl_preflight. Run ids
# start with L_redisol_ (run_workload.sh maps `redis-ol` to this directory).

source "$LAPTOP_ROOT/redis-memtier/workload.sh"
WL_NAME="redis-ol"
OL_DIR="${LAPTOP_ROOT}/redis-openloop"   # WL_DIR stays redis-memtier: pilot.env, redis.env, memtier_parse.py
OLREDIS_BIN=${OLREDIS_BIN:-/usr/local/bin/olredis}
OLREDIS_STAMP=${OLREDIS_STAMP:-/usr/local/share/olredis-build}
: "${OL_SEED:=1}"            # key/op sequence seed (recorded in schema.json and in every JSON)
: "${OL_PIPELINE_CAP:=64}"   # outstanding requests per connection before a send is deferred
: "${OL_DRAIN_S:=10}"        # seconds to wait for replies after the window closes
WL_KNOBS="MEMTIER_THREADS MEMTIER_CLIENTS"

# Keep the memtier versions of the hooks we extend.
eval "$(declare -f wl_preflight | sed '1s/^wl_preflight/_memtier_wl_preflight/')"
eval "$(declare -f wl_provenance | sed '1s/^wl_provenance/_memtier_wl_provenance/')"
eval "$(declare -f wl_csv_columns | sed '1s/^wl_csv_columns/_memtier_wl_csv_columns/')"
eval "$(declare -f wl_schema_json | sed '1s/^wl_schema_json/_memtier_wl_schema_json/')"

# _ol_args RATE SECONDS JSON_FILE -> OL_ARGS: the olredis command line. Same
# 50 connections (threads x clients), SET:GET ratio, key space and value size
# as _memtier_args. Dies on a rate that breaks the shared rate rule (R6).
_ol_args() {
  _redis_per_conn_rate "$1" >/dev/null
  OL_ARGS=(--host 127.0.0.1 --port "$REDIS_PORT" --rate "$1" --duration "$2"
           --connections $(( MEMTIER_THREADS * MEMTIER_CLIENTS ))
           --ratio "$MEMTIER_RATIO" --keys "$REDIS_KEYS" --data-size "$MEMTIER_DATA_SIZE"
           --seed "$OL_SEED" --pipeline-cap "$OL_PIPELINE_CAP" --drain-s "$OL_DRAIN_S"
           --json-out "$3")
}

wl_preflight() {
  _memtier_wl_preflight
  if [[ -x $OLREDIS_BIN ]] && "$OLREDIS_BIN" --dry-schedule --rate 1 --duration 1 >/dev/null 2>&1; then
    pf_ok "olredis: $OLREDIS_BIN ($(sha256sum "$OLREDIS_BIN" | cut -c1-12)…)"
  else
    pf_fail "$OLREDIS_BIN missing or not working (sudo bash install_build.sh)"
  fi
}

# The generator's PID goes to pids.gen as soon as it exists (loadgen_cpu_cores),
# as memtier's wl_measure does. A non-zero exit means redis sent an error reply;
# requests left unanswered after the drain are NOT fatal: they are counted in the
# percentiles as a lower bound and flagged in ol_incomplete.
wl_measure() {
  local rate=$1 b=$2 rc=0
  _ol_args "$rate" "$STEADY_S" "$b/ol.json"
  taskset -c "$GEN_CPUS" "$OLREDIS_BIN" "${OL_ARGS[@]}" > "$b/workload.out" 2>&1 &
  echo $! > "$b/pids.gen"
  wait $! || rc=$?
  rm -f "$b/pids.gen"
  _redis_cli INFO stats > "$b/info_after.txt" || die "redis INFO stats failed after the window"
  (( rc == 0 )) || die "olredis exited $rc (see $b/workload.out)"
}

wl_parse() {
  local b=$1 e="$1/wl.env" gs
  "$REDIS_PYTHON" -I "$OL_DIR/olredis_parse.py" "$b/ol.json" "$STEADY_S" > "$e.partial" 2> "$b/ol_parse.err" \
    || die "cannot parse $b/ol.json: $(cat "$b/ol_parse.err")"
  "$REDIS_PYTHON" -I "$WL_DIR/memtier_parse.py" --ramp "$b/ramp.json" >> "$e.partial" 2> "$b/memtier_parse.err" \
    || die "cannot parse $b/ramp.json: $(cat "$b/memtier_parse.err")"
  # redis's own counts over the window, as redis-memtier/workload.sh wl_parse (R10, R18)
  _redis_info_delta "$b/info_before.txt" "$b/info_after.txt" total_commands_processed
  kv_put "$e.partial" REDIS_CMDS_DELTA "$REPLY"
  _redis_info_delta "$b/info_before.txt" "$b/info_after.txt" keyspace_misses
  kv_put "$e.partial" REDIS_MISSES_DELTA "$REPLY"
  _redis_info_delta "$b/info_before.txt" "$b/info_after.txt" eventloop_cycles
  kv_put "$e.partial" REDIS_LOOP_CYCLES_DELTA "$REPLY"
  _redis_info_delta "$b/info_before.txt" "$b/info_after.txt" eventloop_duration_sum
  kv_put "$e.partial" REDIS_LOOP_US_DELTA "$REPLY"
  gs=$(cat "$b/gap_s" 2>/dev/null || true)
  [[ $gs =~ ^[0-9]+\.[0-9]+$ ]] || die "no gap in $b/gap_s (got '$gs')"
  kv_put "$e.partial" GAP_S "$gs"
  mv "$e.partial" "$e"
}

wl_provenance() {
  local f=$1
  _memtier_wl_provenance "$f"
  kv_put "$f" OLREDIS_SHA256 "$(_prov_cmd sha256sum "$OLREDIS_BIN")"
  kv_put "$f" OLREDIS_BUILD "$(_prov_cmd cat "$OLREDIS_STAMP")"
}

# memtier's columns, then three more:
#   ol_late_sends       sends deferred because the pipeline cap was full
#   ol_incomplete       requests unanswered after the drain (0 in a healthy run)
#   ol_send_lag_p99_ms  p99 of actual write time minus scheduled time
wl_csv_columns() {
  _memtier_wl_csv_columns
  printf '%s\n' 'ol_late_sends:OL_LATE_SENDS:count' 'ol_incomplete:OL_INCOMPLETE:count' \
                'ol_send_lag_p99_ms:OL_SEND_LAG_P99_MS:ms'
}


wl_schema_json() {
  _memtier_wl_schema_json
  printf '  "openloop_client": "olredis", "openloop_seed": %s, "openloop_pipeline_cap": %s, "openloop_drain_s": %s,\n' \
    "$OL_SEED" "$OL_PIPELINE_CAP" "$OL_DRAIN_S"
}
