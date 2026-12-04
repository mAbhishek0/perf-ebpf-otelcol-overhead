# perftrace.sh — the perftrace mechanism plugin, shared by every workload.
# Sourced through a pair's <workload>/perftrace/scripts/mech.sh, which first
# sets PERF_TARGET_DESC (messages only; perftrace has no narrow scope).
#
# Wide only. Same command as perf wide's trace part (perf.sh:42-43) without
# perf record. Not identical to eBPF wide: perf trace pairs enter and exit in
# user space; eBPF sends enter records and counts exits. Coverage check:
# perftrace_calls vs eBPF's # total.
#
# Why it exists: perf wide does more work than eBPF wide (999 Hz call-graph
# sampling plus perf trace, against system calls only). perftrace is the
# equal-information comparison: perf trace alone.
#
# Not sourced from perf.sh on purpose: perf.sh's mech_stats dies without
# perf.data, which this mechanism never writes. The trace parts are copied.
#
# Contract: mech_preflight, mech_attach SCOPE BUNDLE, mech_detach BUNDLE,
#   mech_stats BUNDLE (writes mech.stats), mech_sanity BUNDLE, plus the
#   optional mech_csv_columns hook (column perftrace_calls, read from mech.meta).
# perf trace runs on TRACER_CPUS over WORKLOAD_CPUS (never -a) and is stopped
# with SIGINT so its summary is written. It is lossy at high rates by design;
# its loss is recorded, not hidden.

MECH_NAME="perftrace"

mech_preflight() {
  local v
  cap v perf version
  [[ $v == *"$PERF_VERSION_EXPECTED"* ]] && pf_ok "$v" || pf_fail "perf is '$v', pinned $PERF_VERSION_EXPECTED"
}

mech_attach() {
  local scope=$1 b=$2
  [[ $scope == wide ]] || die "perftrace is wide only (asked for scope '$scope')"
  : > "$b/pids.tracer"
  taskset -c "$TRACER_CPUS" perf trace --summary -m "$PERF_TRACE_MMAP_PAGES" \
    -C "$WORKLOAD_CPUS" -o "$b/perf_trace.out" > "$b/perf_trace.log" 2>&1 &
  echo $! >> "$b/pids.tracer"
  # perf trace has no ready signal: require it alive and its output file created.
  wait_for 10 attach _perftrace_ready "$b" || die "perf trace did not attach (see $b/perf_trace.log)"
  sleep 1
  kv_put "$b/mech.meta" PERF_CMD_SCOPE "$scope"
}
_perftrace_ready() {
  local p
  [[ -f "$1/perf_trace.out" ]] || return 1
  while read -r p; do kill -0 "$p" 2>/dev/null || return 1; done < "$1/pids.tracer"
}

mech_detach() {
  local b=$1 p end
  [[ -f "$b/pids.tracer" ]] || return 0
  while read -r p; do kill -INT "$p" 2>/dev/null || true; done < "$b/pids.tracer"
  end=$(( $(date +%s) + PERF_DETACH_TIMEOUT_S ))
  while read -r p; do
    while kill -0 "$p" 2>/dev/null; do
      if (( $(date +%s) >= end )); then
        warn "perf trace $p still draining after ${PERF_DETACH_TIMEOUT_S}s — killing"
        kill -KILL "$p" 2>/dev/null || true
        kv_put "$b/mech.meta" DETACH_KILLED "$p"
        break
      fi
      sleep 0.5
    done
  done < "$b/pids.tracer"
  kv_put "$b/mech.meta" DETACH_S "$(( $(date +%s) - end + PERF_DETACH_TIMEOUT_S ))"
  rm -f "$b/pids.tracer"
}

# Loss accounting, the same definition as every mechanism (see perf.sh):
#   MECH_EVENTS    = perf trace events (sum of the per-thread "(tid), N events")
#   MECH_LOST      = perf trace "LOST n events"
#   MECH_DROP_RATE = MECH_LOST / (MECH_EVENTS + MECH_LOST)
# The perf record fields stay in mech.stats as 0 so the columns match perf's.
# PERFTRACE_CALLS (mech.meta) = total of the "calls" column of the --summary
# tables, summed over threads and system calls: the coverage figure to set
# against eBPF's total.
mech_stats() {
  local b=$1 tev tlost calls notes="" s
  s="$b/mech.stats"
  [[ -f "$b/perf_trace.out" ]] || die "no $b/perf_trace.out"
  tev=$(_perftrace_events < "$b/perf_trace.out")
  (( tev > 0 )) || die "no per-thread event counts in $b/perf_trace.out — unparseable"
  calls=$(_perftrace_calls < "$b/perf_trace.out")
  (( calls > 0 )) || die "no syscall rows in the summary table of $b/perf_trace.out — unparseable"
  tlost=$(cat "$b"/perf_trace.out "$b"/perf_trace.log 2>/dev/null \
          | awk '{ while (match($0, /LOST [0-9]+ events/)) { split(substr($0, RSTART, RLENGTH), w, " "); s += w[2]; $0 = substr($0, RSTART + RLENGTH) } }
                  END { print s + 0 }')
  (( tlost > 0 )) && notes+="perf_trace_lost=$tlost;"
  kv_has "$b/mech.meta" DETACH_KILLED && notes+="detach_killed;"
  kv_put "$b/mech.meta" PERFTRACE_CALLS "$calls"
  : > "$s"
  kv_put "$s" MECH_EVENTS "$tev"
  kv_put "$s" MECH_LOST "$tlost"
  kv_put "$s" MECH_DROP_RATE "$(awk -v l="$tlost" -v e="$tev" 'BEGIN{ t=l+e; printf "%.6f", (t ? l/t : 0) }')"
  kv_put "$s" MECH_REC_SAMPLES 0
  kv_put "$s" MECH_REC_LOST 0
  kv_put "$s" MECH_REC_LOSS_RECORDS 0
  kv_put "$s" MECH_TRACE_EVENTS "$tev"
  kv_put "$s" MECH_TRACE_LOST "$tlost"
  kv_put "$s" MECH_NOTES "${notes:-none}"
  kv_put "$s" MECH_EXIT ok
}

# stdin: perf trace --summary. Sums the per-thread "comm (tid), N events, x%"
# headers; comm may contain spaces, so match from the "(tid)," onwards.
_perftrace_events() {
  awk '{ if (match($0, /\([0-9]+\), [0-9]+ events,/)) { t=substr($0, RSTART, RLENGTH); sub(/^.*\), /, "", t); sub(/ events,$/, "", t); s+=t } }
       END { print s + 0 }'
}

# stdin: perf trace --summary. Sums the "calls" column (field 2) of the table
# rows: name, calls, errors, total, min, avg, max, stddev. A row is a line of
# at least 8 fields whose 2nd and 3rd are integers, which excludes the column
# header, the unit line, the dashes line and the per-thread headers.
_perftrace_calls() {
  awk 'NF >= 8 && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ { s += $2 } END { print s + 0 }'
}

mech_csv_columns() { echo 'perftrace_calls:PERFTRACE_CALLS:count'; }

mech_sanity() {
  local n; n=$(kv_get "$1/mech.stats" MECH_EVENTS)
  (( n > 0 )) || die "perf trace recorded 0 events while ${WL_NAME:-the workload} ran — tracer saw nothing"
}
