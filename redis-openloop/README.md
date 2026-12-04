# redis open-loop arm (Platform L)

Status: written 2026-12-04 (revision plan Task 14). The client and the plugin
are tested without hardware (`bash redis-openloop/tests/test_openloop.sh`, a
fake redis server stands in). Nothing here has run on the laptop yet.

## Why this arm exists

The redis matrices are driven by memtier_benchmark. memtier is closed-loop on
each connection: a connection sends its next request only after the previous
reply came back (within a 20 ms budget). If redis stalls, memtier simply sends
fewer requests during the stall, so the slow period is under-counted in the tail
latency. This is called coordinated omission, and it makes p99 and p999 look
better than a real user would have seen.

The pre-registered rule for the revision (Task 9) said: if the two bounds on the
perf wide E4 p99 ratio move it by more than half the effect, run an open-loop
arm and report it as a labelled sensitivity arm. The rule fired on perf wide E4
(Bound 2 moves it by 33.73 points against a half-effect of 26.28 points). This
arm is that run. It covers two cells, perf wide E4 (the cell the rule fired on)
and perf narrow E4 (a control, with almost no effect), at 20000 req/s.

## The open-loop property

`olredis` (`client/olredis.c`) sends on a schedule that is fixed before the
run and does not depend on replies. Request i is due at `t0 + i / rate`, and it
goes to connection `i mod 50`. So every connection sends every `50 / rate`
seconds, and the 50 connections are spread evenly in time.

Latency is measured from the **scheduled** send time to the reply, never from the
moment the request was actually written. So if redis stalls for 200 ms, every
request that was due during the stall is charged the wait it really suffered.
The test suite checks exactly this: a fake server that stops replying for 200 ms
must produce a p99 above 100 ms.

Up to 64 requests may be outstanding per connection. If a send falls due while 64
are already outstanding, it is deferred until a reply frees a slot, counted in
`late_sends`, and still measured from its scheduled time. Nothing is dropped.
In a healthy run `late_sends` is 0.

What is kept the same as memtier: redis, its container and cpuset, the 1,000,000
key preload (done by memtier), the discarded 30 s ramp (done by memtier), the 2 s
idle gap, 50 connections, GET:SET = 10:1, uniform random keys `memtier-<n>`,
32-byte values, the generator CPUs. Only the 120 s measured window is driven by
`olredis`. The key and operation sequence is a pure function of a seed (default
1), recorded in `schema.json` and in each run's `ol.json`.

What differs, on purpose: memtier sends in a burst every 20 ms per connection;
`olredis` sends evenly. The two will not give the same tail. That difference is
the point of the arm.

Output per run, `ol.json`: schema version, rate, connections, duration, count,
achieved rate, p50 / p99 / p999 / max in ms, late sends, errors, seed, window
start and end (monotonic and wall clock). Percentiles are exact order statistics,
nearest rank: `x[ceil(n * p / 100) - 1]` of the n sorted latencies. Replies that
never arrive within the drain (10 s after the window) are reported as `incomplete`, and each is
counted in the percentiles with latency (end of drain minus scheduled time), a lower bound. So p99 and p999 are
conservative in such a run, and the row is flagged by `incomplete` (CSV column `ol_incomplete`). The run is not
fatal. Error replies from redis are: `errors` above 0 makes `olredis` exit 1 and the run fails.

The JSON also has the send lag, `send_lag_p99_ms` and `send_lag_max_ms`: the actual write time minus the scheduled
time of every send (CSV column `ol_send_lag_p99_ms`). It shows whether the client itself kept the schedule. A
deferred send (pipeline cap full) counts its whole deferral as lag. Extra CSV columns: `ol_late_sends`,
`ol_incomplete`, `ol_send_lag_p99_ms`.

A small caveat on timing: `olredis` opens its 50 connections and waits 200 ms
before its first send, so its window is about 0.3 s longer than memtier's
inside the harness's CPU sampling window. The measured latencies cover only the
120 s schedule.

## Files

- `client/olredis.c`, `client/Makefile`: the client (single thread, epoll, nonblocking sockets, timerfd).
- `olredis_parse.py`: `ol.json` to the `wl.env` keys (same names as memtier's, plus `OL_LATE_SENDS`).
- `workload.sh`: sources `redis-memtier/workload.sh`; overrides `wl_measure`, `wl_parse`, `wl_preflight` (adds the client check), `wl_provenance` (adds `OLREDIS_SHA256` and the build stamp), `wl_csv_columns` (adds `ol_late_sends`) and `wl_schema_json`.
- `check.sh`: validation against memtier (below).
- `perf/`: the perf pair. `mech.sh` is the same as the memtier pair's.
- `tests/`: `test_openloop.sh` and a fake RESP server.

Run ids start with `L_redisol_`, so nothing collides with the memtier results.
The ladder is the frozen one in `redis-memtier/pilot.env`; this arm runs only level 4.

## Validation (before the runs)

`sudo bash redis-openloop/check.sh` runs untraced, at 2500 and 20000 req/s, once
with memtier and once with `olredis` (10 s ramp and a 30 s window each, about 10
minutes). It prints rate, p50, p99, p999, late sends, incomplete, send lag and
redis's own counters side by side. It passes at a rate when, for `olredis`:

1. the achieved rate is within 1 % of the target rate (memtier too),
2. redis's own command count is within 0.5 % of rate times window,
3. GET misses are 0,
4. errors are 0 and `incomplete` is 0,
5. `late_sends` is 0,
6. the send-lag p99 is below 0.1 ms (the client really keeps its schedule),
7. `olredis` p50 is at most 1.1 times memtier's p50 (one-sided).

The two-sided differences in p50 and p99 are printed but not judged. A lower p50
for `olredis` is expected: memtier sends each connection's budget in a burst
every 20 ms, so those requests queue behind each other inside redis and memtier's
p50 comes out higher. `olredis` spaces its sends evenly, so its requests rarely
queue. Only a p50 clearly higher than memtier's would be suspicious. If the check
fails, do not run the arm: fix or explain the difference first.

## Commands on the laptop

```
sudo bash install_build.sh                     # builds and installs /usr/local/bin/olredis (skips the rest if present)
sudo bash redis-openloop/check.sh              # the validation above
sudo bash run_workload.sh redis-ol --mech perf --levels 4             # block 1, both scopes
sudo bash run_workload.sh redis-ol --mech perf --levels 4 --block 2   # block 2
```

Block 2 needs block 1's `order.txt`. Results go to `redis-openloop/perf/results`
and `results-block2`. The summary file of `check.sh` is in `logs/`; commit and
push it with the results.

## Tests

`bash redis-openloop/tests/test_openloop.sh` (Linux or WSL, with gcc and
python3; `common/tests/run_tests.sh` runs it). It checks: the client builds with
plain gcc and with the `-std=gnu11 -fpermissive` fallback; the schedule has
exactly rate times duration sends, spread evenly over the connections; the
percentile code on known lists; at a low rate against a fake server with a fixed
5 ms delay the latency is about 5 ms; with a 200 ms server stall the p99 includes
the stall; the pipeline cap defers and counts sends; replies written one byte at a
time; misses; one error reply (errors 1, exit 1); unanswered requests (flagged,
exit 0, lower-bound tail); an over-capacity run (late sends rise, p99 grows); send
lag; the parser; and that the
plugin overrides only what it should.
