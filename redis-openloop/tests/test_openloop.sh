#!/usr/bin/env bash
# test_openloop.sh — tests of the open-loop client (olredis) and its parser.
# No root, no redis, no docker: a fake RESP server (fake_resp_server.py) stands in.
#   bash redis-openloop/tests/test_openloop.sh      (run in WSL/Linux with gcc and python3)
# common/tests/run_tests.sh runs it too.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAPTOP_ROOT="$(cd "$HERE/../.." && pwd)"
T=$(mktemp -d)
SRVPID=""
cleanup() { [[ -n $SRVPID ]] && kill "$SRVPID" 2>/dev/null; rm -rf "$T"; }
trap cleanup EXIT
NPASS=0 NFAIL=0
ok()  { NPASS=$((NPASS+1)); }
bad() { NFAIL=$((NFAIL+1)); printf 'FAIL: %s\n' "$*"; }
t_eq() { if [[ "$2" == "$3" ]]; then ok; else bad "$1: expected '$2' got '$3'"; fi; }
PY=""; for c in python3 python; do "$c" -c "import sys" >/dev/null 2>&1 && { PY=$c; break; }; done
[[ -n $PY ]] || { echo "SKIP: no python3"; exit 0; }
command -v gcc >/dev/null 2>&1 || { echo "SKIP: no gcc"; exit 0; }
# jget FILE KEY -> value of a top-level JSON key
jget() { "$PY" -I -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$1" "$2"; }
# lt A B -> exit 0 if A < B (floats)
lt() { awk -v a="$1" -v b="$2" 'BEGIN{exit !(a < b)}'; }
gt() { awk -v a="$1" -v b="$2" 'BEGIN{exit !(a > b)}'; }

# --- the client compiles, with the plain compiler and with the legacy fallback flags ---
OL="$T/olredis"
make -s -C "$LAPTOP_ROOT/redis-openloop/client" olredis CFLAGS="-O2 -Wall -Wextra -Werror" >"$T/make.out" 2>&1 \
  && ok || { bad "plain build: $(cat "$T/make.out")"; echo "FAILED: $NFAIL"; exit 1; }
cp "$LAPTOP_ROOT/redis-openloop/client/olredis" "$OL"; rm -f "$LAPTOP_ROOT/redis-openloop/client/olredis"
gcc -std=gnu11 -fpermissive -O2 -o "$T/olredis_legacy" "$LAPTOP_ROOT/redis-openloop/client/olredis.c" 2>"$T/legacy.err" \
  && ok || bad "legacy build (-std=gnu11 -fpermissive): $(cat "$T/legacy.err")"

# --- schedule: exactly rate x duration sends, 50 connections, even interleave ---
"$OL" --dry-schedule --rate 20000 --duration 120 > "$T/dry.json"
t_eq "sends at 20000 req/s x 120 s" 2400000 "$(jget "$T/dry.json" sends)"
t_eq "per-connection count equal (min)" 48000 "$(jget "$T/dry.json" per_conn_min)"
t_eq "per-connection count equal (max)" 48000 "$(jget "$T/dry.json" per_conn_max)"
awk -v a="$(jget "$T/dry.json" conn_interval_s)" 'BEGIN{exit !(a > 0.0024999 && a < 0.0025001)}' && ok || bad "connection interval is not 50/rate s"
"$OL" --dry-schedule --rate 2500 --duration 7 --connections 50 > "$T/dry2.json"
t_eq "sends at 2500 req/s x 7 s" 17500 "$(jget "$T/dry2.json" sends)"
"$OL" --dry-schedule --rate 1000 --duration 3 --ratio 1:10 --seed 7 > "$T/d_a.json"
"$OL" --dry-schedule --rate 1000 --duration 3 --ratio 1:10 --seed 7 > "$T/d_b.json"
"$OL" --dry-schedule --rate 1000 --duration 3 --ratio 1:10 --seed 8 > "$T/d_c.json"
cmp -s "$T/d_a.json" "$T/d_b.json" && ok || bad "same seed gave different op sequence"
cmp -s "$T/d_a.json" "$T/d_c.json" && bad "different seed gave the same op sequence" || ok
sets=$(jget "$T/d_a.json" sets)
(( sets > 150 && sets < 400 )) && ok || bad "SET share for 1:10 out of range: $sets of 3000"
t_eq "seed recorded" 7 "$(jget "$T/d_a.json" seed)"

# --- percentiles: nearest rank on a known list ---
# 1..1000 (ns): p50 = x[500] = 500, p99 = x[990] = 990, p99.9 = x[999] = 999, max = 1000
out=$(seq 1000 | "$OL" --percentiles-stdin)
t_eq "percentiles of 1..1000" "p50=500 p99=990 p999=999 max=1000 n=1000" "$out"
# 10 values: p50 = ceil(5) = 5th, p99 = ceil(9.9) = 10th
out=$(printf '%s\n' 90 10 80 20 70 30 60 40 50 100 | "$OL" --percentiles-stdin)
t_eq "percentiles of 10 unsorted values" "p50=50 p99=100 p999=100 max=100 n=10" "$out"
out=$(echo 42 | "$OL" --percentiles-stdin)
t_eq "single value" "p50=42 p99=42 p999=42 max=42 n=1" "$out"

# --- against a fake server ---
start_srv() {  # start_srv ARGS...   -> PORT
  rm -f "$T/port"; "$PY" "$HERE/fake_resp_server.py" "$T/port" "$@" >"$T/srv.log" 2>&1 &
  SRVPID=$!
  for _ in $(seq 100); do [[ -s $T/port ]] && break; sleep 0.05; done
  PORT=$(cat "$T/port" 2>/dev/null || true)
  [[ -n $PORT ]] || { bad "fake server did not start: $(cat "$T/srv.log")"; return 1; }
}
stop_srv() { kill "$SRVPID" 2>/dev/null; wait "$SRVPID" 2>/dev/null; SRVPID=""; }

# 5 ms reply delay, low rate: latency about 5 ms, no late sends, every send answered
start_srv --delay-ms 5 && {
  "$OL" --port "$PORT" --rate 200 --duration 3 --connections 10 --json-out "$T/low.json" --drain-s 3; rc=$?
  t_eq "low rate: exit status" 0 "$rc"
  t_eq "low rate: sent" 600 "$(jget "$T/low.json" sent)"
  t_eq "low rate: count" 600 "$(jget "$T/low.json" count)"
  t_eq "low rate: errors" 0 "$(jget "$T/low.json" errors)"
  t_eq "low rate: late_sends" 0 "$(jget "$T/low.json" late_sends)"
  p50=$(jget "$T/low.json" p50_ms)
  { gt "$p50" 4.9 && lt "$p50" 9; } && ok || bad "low rate p50 $p50 ms, expected about 5 ms"
  ach=$(jget "$T/low.json" achieved_rate)
  { gt "$ach" 190 && lt "$ach" 210; } && ok || bad "achieved rate $ach, expected about 200"
  t_eq "window keys present" True "$("$PY" -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(all(k in d for k in ("schema_version","rate","connections","duration_s","count","achieved_rate","p50_ms","p99_ms","p999_ms","max_ms","late_sends","errors","seed","window_start_mono_ns","window_end_mono_ns","window_start_wall_s","window_end_wall_s")))' "$T/low.json")"
  stop_srv
}

# the open-loop property: the server stops replying for 200 ms mid-window; the
# latency of every request SCHEDULED during the stall grows by the stall, so
# the p99 includes it (a closed-loop client would just not have sent them).
start_srv --delay-ms 5 --stall-at 1.0 --stall-for 0.2 && {
  "$OL" --port "$PORT" --rate 500 --duration 3 --connections 10 --json-out "$T/stall.json" --drain-s 3
  t_eq "stall: count" 1500 "$(jget "$T/stall.json" count)"
  p99=$(jget "$T/stall.json" p99_ms); p50=$(jget "$T/stall.json" p50_ms); mx=$(jget "$T/stall.json" max_ms)
  gt "$p99" 100 && ok || bad "stall: p99 $p99 ms does not include the 200 ms stall"
  lt "$p50" 20 && ok || bad "stall: p50 $p50 ms, expected near 5 ms"
  gt "$mx" 150 && ok || bad "stall: max $mx ms, expected near 200 ms"
  stop_srv
}

# pipeline cap: slow server, 1 connection, cap 4 -> sends are deferred and counted
start_srv --delay-ms 300 && {
  "$OL" --port "$PORT" --rate 40 --duration 2 --connections 1 --pipeline-cap 4 --json-out "$T/cap.json" --drain-s 10
  late=$(jget "$T/cap.json" late_sends)
  gt "$late" 0 && ok || bad "cap: no late sends counted with a full pipeline"
  t_eq "cap: nothing dropped (count)" 80 "$(jget "$T/cap.json" count)"
  # a deferred request still has its latency measured from the scheduled time: well above the 300 ms delay
  p99=$(jget "$T/cap.json" p99_ms); gt "$p99" 400 && ok || bad "cap: p99 $p99 ms should exceed the delay (queueing)"
  stop_srv
}

# replies written one byte at a time: the parser must reassemble them
start_srv --delay-ms 5 --byte-at-a-time && {
  "$OL" --port "$PORT" --rate 100 --duration 2 --connections 5 --json-out "$T/byte.json" --drain-s 3; rc=$?
  t_eq "byte-at-a-time: exit status" 0 "$rc"
  t_eq "byte-at-a-time: count" 200 "$(jget "$T/byte.json" count)"
  t_eq "byte-at-a-time: errors" 0 "$(jget "$T/byte.json" errors)"
  p50=$(jget "$T/byte.json" p50_ms); { gt "$p50" 4.9 && lt "$p50" 40; } && ok || bad "byte-at-a-time p50 $p50 ms"
  stop_srv
}

# misses ($-1 for some GETs) are normal replies: counted, not errors
start_srv --delay-ms 5 --miss-every 3 && {
  "$OL" --port "$PORT" --rate 200 --duration 2 --connections 5 --json-out "$T/miss.json" --drain-s 3; rc=$?
  t_eq "misses: exit status" 0 "$rc"
  t_eq "misses: count" 400 "$(jget "$T/miss.json" count)"
  t_eq "misses: errors" 0 "$(jget "$T/miss.json" errors)"
  t_eq "misses: incomplete" 0 "$(jget "$T/miss.json" incomplete)"
  stop_srv
}

# one -ERR reply: errors = 1, every request still answered, and the run FAILS (exit 1) as designed
start_srv --delay-ms 5 --err-at 50 && {
  "$OL" --port "$PORT" --rate 200 --duration 2 --connections 5 --json-out "$T/err.json" --drain-s 3; rc=$?
  t_eq "error reply: exit status 1 (run fails)" 1 "$rc"
  t_eq "error reply: errors" 1 "$(jget "$T/err.json" errors)"
  t_eq "error reply: count" 400 "$(jget "$T/err.json" count)"
  p50=$(jget "$T/err.json" p50_ms); { gt "$p50" 4.9 && lt "$p50" 20; } && ok || bad "error reply p50 $p50 ms"
  stop_srv
}

# unanswered requests: the server answers after 5 s, the drain is 1 s. Not fatal (exit 0);
# every request is flagged `incomplete` and counted in the tail with its lower-bound latency.
start_srv --delay-ms 5000 && {
  "$OL" --port "$PORT" --rate 20 --duration 1 --connections 2 --json-out "$T/inc.json" --drain-s 1; rc=$?
  t_eq "incomplete: exit status 0" 0 "$rc"
  t_eq "incomplete: incomplete" 20 "$(jget "$T/inc.json" incomplete)"
  t_eq "incomplete: count (answered)" 0 "$(jget "$T/inc.json" count)"
  p99=$(jget "$T/inc.json" p99_ms); gt "$p99" 1000 && ok || bad "incomplete: p99 $p99 ms is not the lower bound (end of drain - scheduled)"
  stop_srv
}

# over capacity: the server serves 200 req/s (5 ms each, one at a time); offered 400 req/s.
# The backlog grows through the window: p99 grows with it and the pipeline cap fills.
start_srv --delay-ms 1 --service-ms 5 && {
  "$OL" --port "$PORT" --rate 100 --duration 2 --connections 4 --pipeline-cap 4 --json-out "$T/under.json" --drain-s 5
  "$OL" --port "$PORT" --rate 400 --duration 2 --connections 4 --pipeline-cap 4 --json-out "$T/over.json" --drain-s 8
  t_eq "under capacity: late_sends" 0 "$(jget "$T/under.json" late_sends)"
  gt "$(jget "$T/over.json" late_sends)" 50 && ok || bad "over capacity: late_sends $(jget "$T/over.json" late_sends) did not rise"
  gt "$(jget "$T/over.json" p99_ms)" 500 && ok || bad "over capacity: p99 $(jget "$T/over.json" p99_ms) ms did not grow"
  lt "$(jget "$T/under.json" p99_ms)" 100 && ok || bad "under capacity: p99 $(jget "$T/under.json" p99_ms) ms"
  t_eq "over capacity: nothing dropped" 800 "$(jget "$T/over.json" count)"
  lag=$(jget "$T/over.json" send_lag_max_ms); gt "$lag" 100 && ok || bad "over capacity: send lag max $lag ms should show the deferred sends"
  stop_srv
}
# send lag at a low rate is tiny (the client keeps its schedule)
start_srv --delay-ms 5 && {
  "$OL" --port "$PORT" --rate 200 --duration 2 --connections 10 --json-out "$T/lag.json" --drain-s 2
  lt "$(jget "$T/lag.json" send_lag_p99_ms)" 5 && ok || bad "send lag p99 $(jget "$T/lag.json" send_lag_p99_ms) ms at a low rate"
  stop_srv
}

# --- the parser (olredis_parse.py): olredis JSON -> wl.env keys ---
cat > "$T/ol.json" <<'JSON'
{"schema_version": 1, "client": "olredis", "rate": 20000, "connections": 50, "duration_s": 120, "pipeline_cap": 64,
 "keys": 1000000, "data_size": 32, "ratio_set_get": "1:10", "seed": 1, "sent": 2400000, "count": 2400000,
 "incomplete": 0, "errors": 0, "achieved_rate": 19999.5, "late_sends": 3, "send_lag_p99_ms": 0.05, "send_lag_max_ms": 0.4,
 "p50_ms": 0.123, "p99_ms": 1.5, "p999_ms": 2.25, "max_ms": 9.5,
 "window_start_mono_ns": 1, "window_end_mono_ns": 2, "window_start_wall_s": 1.0, "window_end_wall_s": 2.0}
JSON
"$PY" -I "$LAPTOP_ROOT/redis-openloop/olredis_parse.py" "$T/ol.json" 120 > "$T/parsed.env" 2>"$T/parse.err" && ok || bad "parser rejected a good file: $(cat "$T/parse.err")"
for l in "THROUGHPUT='19999.50'" "P50_MS='0.123000'" "P99_MS='1.500000'" "P999_MS='2.250000'" "MAX_MS='9.500000'" \
         "ERRORS='0'" "MEMTIER_RUNTIME_MS='120000'" "MEMTIER_OPS='2400000'" "OL_LATE_SENDS='3'"; do
  grep -qxF -- "$l" "$T/parsed.env" && ok || bad "parser output lacks $l: $(cat "$T/parsed.env")"
done
# incomplete requests are flagged in OL_INCOMPLETE (not folded into ERRORS)
sed 's/"incomplete": 0/"incomplete": 5/' "$T/ol.json" > "$T/ol_inc.json"
"$PY" -I "$LAPTOP_ROOT/redis-openloop/olredis_parse.py" "$T/ol_inc.json" 120 > "$T/p2.env" 2>/dev/null && grep -qxF "OL_INCOMPLETE='5'" "$T/p2.env" && grep -qxF "ERRORS='0'" "$T/p2.env" && ok || bad "incomplete not reported in OL_INCOMPLETE"
grep -qxF "OL_SEND_LAG_P99_MS='0.050000'" "$T/parsed.env" && ok || bad "send lag p99 not parsed"
sed 's/"p99_ms": 1.5,//' "$T/ol.json" > "$T/ol_bad.json"
"$PY" -I "$LAPTOP_ROOT/redis-openloop/olredis_parse.py" "$T/ol_bad.json" 120 >/dev/null 2>&1 && bad "parser accepted a file without p99_ms" || ok
sed 's/"duration_s": 120/"duration_s": 60/' "$T/ol.json" > "$T/ol_dur.json"
"$PY" -I "$LAPTOP_ROOT/redis-openloop/olredis_parse.py" "$T/ol_dur.json" 120 >/dev/null 2>&1 && bad "parser accepted a wrong duration" || ok

# --- plugin wiring (no hardware): sourced on top of redis-memtier ---
(
  source "$LAPTOP_ROOT/common/config.env"; source "$LAPTOP_ROOT/common/lib.sh"; LOG_TAG=test
  source "$LAPTOP_ROOT/common/collect.sh"; source "$LAPTOP_ROOT/common/provenance.sh"; source "$LAPTOP_ROOT/common/preflight.sh"
  source "$LAPTOP_ROOT/redis-openloop/workload.sh"
  [[ $WL_NAME == redis-ol ]] || { echo "WL_NAME $WL_NAME"; exit 1; }
  [[ $WL_DIR == "$LAPTOP_ROOT/redis-memtier" ]] || { echo "WL_DIR changed: $WL_DIR"; exit 1; }
  [[ $LADDER == *"4:20000"* ]] || { echo "ladder not inherited: $LADDER"; exit 1; }
  declare -F wl_measure wl_parse wl_preflight wl_provenance wl_csv_columns wl_start wl_ramp >/dev/null || exit 1
  wl_csv_columns | grep -qx 'ol_late_sends:OL_LATE_SENDS:count' || { echo "no ol_late_sends column"; exit 1; }
  wl_csv_columns | grep -qx 'ol_incomplete:OL_INCOMPLETE:count' && wl_csv_columns | grep -qx 'ol_send_lag_p99_ms:OL_SEND_LAG_P99_MS:ms' || { echo "new ol columns missing"; exit 1; }
  wl_csv_columns | grep -qx 'gap_s:GAP_S:s' || { echo "memtier columns lost"; exit 1; }
  # wl_measure builds the client command from the memtier knobs
  _ol_args 20000 120 /b/ol.json
  [[ "${OL_ARGS[*]}" == *"--rate 20000"* && "${OL_ARGS[*]}" == *"--duration 120"* && "${OL_ARGS[*]}" == *"--connections 50"* \
     && "${OL_ARGS[*]}" == *"--ratio 1:10"* && "${OL_ARGS[*]}" == *"--data-size 32"* && "${OL_ARGS[*]}" == *"--keys 1000000"* \
     && "${OL_ARGS[*]}" == *"--json-out /b/ol.json"* ]] || { echo "bad args: ${OL_ARGS[*]}"; exit 1; }
) && ok || bad "plugin wiring (see message above)"

printf 'test_openloop: %d passed, %d failed\n' "$NPASS" "$NFAIL"
(( NFAIL == 0 ))
