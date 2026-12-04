#!/usr/bin/env python3
"""olredis_parse.py - one open-loop run's olredis JSON -> the harness's wl.env keys.

Usage: python3 -I olredis_parse.py JSON STEADY_S
Prints KEY='value' lines (the kv format of common/lib.sh), or exits 1 with the
reason on stderr. A missing or malformed field fails the run; nothing is guessed.
Standard library only.

The keys are the same names memtier_parse.py writes, so every downstream column
keeps its meaning (latencies in ms, measured from the SCHEDULED send time):
  THROUGHPUT          achieved_rate: replies received inside the window / duration
  P50_MS P99_MS P999_MS MAX_MS
  ERRORS              error replies from redis (olredis exits 1 on any)
  OL_INCOMPLETE       scheduled requests still unanswered after the drain; each
                      is counted in the percentiles with latency (end of drain -
                      scheduled time), a lower bound, so the tail is conservative
                      and the row is flagged here
  OL_SEND_LAG_P99_MS  p99 of (actual write time - scheduled time) over all sends
  MEMTIER_RUNTIME_MS  duration_s x 1000; must equal STEADY_S x 1000 (name kept
                      for the shared column, see wl_csv_columns)
  MEMTIER_OPS         count: requests answered
plus the extra keys:
  OL_LATE_SENDS       sends deferred because 64 requests were already outstanding

Exit codes: 0 ok, 1 bad data, 2 bad usage.
"""
import json
import sys


def num(doc, key):
    if key not in doc:
        raise ValueError("missing %s" % key)
    v = doc[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("%s is not a number: %r" % (key, v))
    if v != v or v in (float("inf"), float("-inf")) or v < 0:
        raise ValueError("%s is negative or not finite: %r" % (key, v))
    return v


def parse(doc, steady_s):
    if not isinstance(doc, dict) or doc.get("client") != "olredis":
        raise ValueError("not an olredis result")
    if doc.get("schema_version") != 1:
        raise ValueError("unknown schema_version %r" % doc.get("schema_version"))
    if doc.get("latency_origin", "scheduled send time") != "scheduled send time":
        raise ValueError("latency is not measured from the scheduled send time")
    dur = num(doc, "duration_s")
    if dur != steady_s:
        raise ValueError("window %s s, expected STEADY_S=%d s" % (dur, steady_s))
    return [
        ("THROUGHPUT", "%.2f" % num(doc, "achieved_rate")),
        ("P50_MS", "%.6f" % num(doc, "p50_ms")),
        ("P99_MS", "%.6f" % num(doc, "p99_ms")),
        ("P999_MS", "%.6f" % num(doc, "p999_ms")),
        ("MAX_MS", "%.6f" % num(doc, "max_ms")),
        ("ERRORS", "%d" % int(num(doc, "errors"))),
        ("MEMTIER_RUNTIME_MS", "%d" % (dur * 1000)),
        ("MEMTIER_OPS", "%d" % int(num(doc, "count"))),
        ("OL_LATE_SENDS", "%d" % int(num(doc, "late_sends"))),
        ("OL_INCOMPLETE", "%d" % int(num(doc, "incomplete"))),
        ("OL_SEND_LAG_P99_MS", "%.6f" % num(doc, "send_lag_p99_ms")),
    ]


def main(argv):
    if len(argv) != 3:
        sys.stderr.write("usage: olredis_parse.py JSON STEADY_S\n")
        return 2
    try:
        with open(argv[1]) as fh:
            doc = json.load(fh)
        pairs = parse(doc, int(argv[2]))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.stderr.write("olredis_parse: %s: %s\n" % (argv[1], exc))
        return 1
    sys.stdout.write("".join("%s='%s'\n" % kv for kv in pairs))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
