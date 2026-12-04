# bpftrace.sh — the bpftrace mechanism plugin, shared by every workload.
# Sourced through a pair's <workload>/bpftrace/scripts/mech.sh (which sets
# BPFTRACE_TARGET_DESC, messages only; there is no narrow scope).
#
# Why it exists: a reviewer noted "eBPF" meant BCC only. This is the second
# eBPF tool: wide scope only, the same tracepoints (raw_syscalls sys_enter /
# sys_exit) and the same CPU filter (WORKLOAD_CPUS) as the BCC wide program.
# Like BCC it sends one record per enter and counts exits; unlike BCC the
# record goes through bpftrace's printf into a file, not a perf-buffer
# callback, so userspace work and output differ by design (a tool comparison).
#
# Contract: mech_preflight, mech_attach SCOPE BUNDLE, mech_detach BUNDLE,
#   mech_stats BUNDLE (writes mech.stats), mech_sanity BUNDLE, plus the
#   optional mech_csv_columns hook (bpftrace_lost_stderr, bpftrace_lost_gap).
#
# Attach: BPFTRACE_PERF_RB_PAGES=<EBPF_PERF_BUFFER_PAGES> setsid taskset -c
#   TRACER_CPUS bpftrace -q -o <bundle>/bpftrace_out.txt <bundle>/bpftrace_wide.bt
#   The script is the template common/mech/bpftrace_wide.bt with the CPU list
#   and the args accessor filled in. Ready = see
#   _bpftrace_ready (marker, bpf fds or first event). ATTACH_S (seconds from launch to ready) goes to mech.meta so
#   it can be compared with the warm-up and fio's 2.0 s gate.
# Detach: SIGTERM to the process group (bpftrace prints its maps and exits),
#   KILL after EBPF_DETACH_TIMEOUT_S; the group must be gone before stats are
#   read (DETACH_S, DETACH_KILLED in mech.meta).
# Output size: one line per traced system call enter can be GBs. mech_stats
#   counts the lines, records the size (BPFTRACE_OUT_BYTES), keeps the first
#   1000 event lines (bpftrace_out.sample.txt) and DELETES the output file.
#   The line count is what is stored.

MECH_NAME="bpftrace"
BPFTRACE_SCRIPT_SRC="$LAPTOP_ROOT/common/mech/bpftrace_wide.bt"
BPFTRACE_EVENT_RE='^[0-9]+ [0-9]+ [0-9]+ [0-9]+$'
BPFTRACE_ARGS_ID=""      # args.id | args->id, set by _bpftrace_detect
BPFTRACE_VERSION=""

# Dry-run compile of a one-line program. With --dry-run the program is only
# compiled; without it (old bpftrace) the program runs and exits at once.
_bpftrace_compiles() {
  local prog=$1
  if bpftrace --help 2>&1 | grep -q -- '--dry-run'; then
    bpftrace --dry-run -e "$prog" >/dev/null 2>&1
  else
    timeout 20 bpftrace -e "$prog" >/dev/null 2>&1
  fi
}

# Sets BPFTRACE_VERSION and BPFTRACE_ARGS_ID (cached); returns 1 if neither
# accessor compiles. Needs root (the harness is root).
_bpftrace_detect() {
  [[ -n $BPFTRACE_ARGS_ID ]] && return 0
  local v id
  command -v bpftrace >/dev/null 2>&1 || return 1
  v=$(bpftrace --version 2>&1 | head -1)
  BPFTRACE_VERSION=${v:-unknown}
  for id in 'args.id' 'args->id'; do
    if _bpftrace_compiles "tracepoint:raw_syscalls:sys_enter { @x[$id] = count(); exit(); }"; then
      BPFTRACE_ARGS_ID=$id; return 0
    fi
  done
  return 1
}

# "0,2,4-5" -> "cpu == 0 || cpu == 2 || cpu == 4 || cpu == 5"
_bpftrace_cpu_pred() {
  local list=$1 part lo hi i out=""
  local IFS=,
  for part in $list; do
    if [[ $part == *-* ]]; then lo=${part%-*}; hi=${part#*-}; else lo=$part; hi=$part; fi
    [[ $lo =~ ^[0-9]+$ && $hi =~ ^[0-9]+$ ]] || die "bad CPU list '$list'"
    for (( i = lo; i <= hi; i++ )); do out+="${out:+ || }cpu == $i"; done
  done
  [[ -n $out ]] || die "empty CPU list for the bpftrace filter"
  printf '%s' "$out"
}

mech_preflight() {
  command -v bpftrace >/dev/null 2>&1 || { pf_fail "bpftrace not installed"; return 0; }
  if _bpftrace_detect; then
    pf_ok "bpftrace: $BPFTRACE_VERSION, program accessor $BPFTRACE_ARGS_ID (dry-run compile)"
  else
    pf_fail "bpftrace ($(bpftrace --version 2>&1 | head -1)) compiles neither args.id nor args->id for raw_syscalls:sys_enter (run as root? tracefs mounted?)"
  fi
  if [[ -d /sys/kernel/tracing/events/raw_syscalls/sys_enter || -d /sys/kernel/debug/tracing/events/raw_syscalls/sys_enter ]]; then
    pf_ok "tracepoint raw_syscalls"
  else pf_fail "tracepoint raw_syscalls not found (tracefs mounted?)"; fi
  [[ -f $BPFTRACE_SCRIPT_SRC ]] && pf_ok "script template present" || pf_fail "$BPFTRACE_SCRIPT_SRC missing"
}

mech_attach() {
  local scope=$1 b=$2 pred t0 p
  [[ $scope == wide ]] || die "bpftrace is wide only (asked for scope '$scope')"
  _bpftrace_detect || die "bpftrace: no working program accessor (run mech_preflight)"
  pred=$(_bpftrace_cpu_pred "$WORKLOAD_CPUS")
  sed -e "s#__CPU_PRED__#$pred#g" -e "s#__ARGS_ID__#$BPFTRACE_ARGS_ID#g" \
    "$BPFTRACE_SCRIPT_SRC" > "$b/bpftrace_wide.bt"
  rm -f "$b/bpftrace_out.txt"
  : > "$b/pids.tracer"
  t0=$(date +%s.%N)
  BPFTRACE_PERF_RB_PAGES="$EBPF_PERF_BUFFER_PAGES" setsid taskset -c "$TRACER_CPUS" \
    bpftrace -q -o "$b/bpftrace_out.txt" "$b/bpftrace_wide.bt" \
    > "$b/bpftrace.log" 2> "$b/bpftrace.err" &
  p=$!
  echo "$p" >> "$b/pids.tracer"
  wait_for "$EBPF_ATTACH_TIMEOUT_S" attach _bpftrace_ready_or_dead "$b" || true
  kill -0 "$p" 2>/dev/null || die "bpftrace exited before attaching (see $b/bpftrace.err)"
  _bpftrace_ready "$b" || die "bpftrace did not attach within ${EBPF_ATTACH_TIMEOUT_S}s (see $b/bpftrace.err)"
  kv_put "$b/mech.meta" ATTACH_S "$(awk -v a="$t0" -v b="$(date +%s.%N)" 'BEGIN{ printf "%.2f", b - a }')"
  kv_put "$b/mech.meta" BPFTRACE_READY_BY "$BPFTRACE_READY_BY"
  kv_put "$b/mech.meta" BPFTRACE_SCOPE "$scope"
  kv_put "$b/mech.meta" BPFTRACE_VERSION "$BPFTRACE_VERSION"
  kv_put "$b/mech.meta" BPFTRACE_ARGS_ID "$BPFTRACE_ARGS_ID"
}
# Ready when (a) the BEGIN marker is in the output file, or (b) the first event
# line is in it, or (c) the process is alive and holds >= 2 anon_inode:bpf-prog
# fds (sys_enter and sys_exit are loaded; the marker may still sit in an output
# buffer). The signal that fired is stored by mech_attach as BPFTRACE_READY_BY.
# BPFTRACE_PROC_ROOT exists for the tests.
_bpftrace_ready() {
  local b=$1 p n f
  if grep -q '^BPFTRACE_READY$' "$b/bpftrace_out.txt" 2>/dev/null; then BPFTRACE_READY_BY=marker; return 0; fi
  if grep -qE "$BPFTRACE_EVENT_RE" "$b/bpftrace_out.txt" 2>/dev/null; then BPFTRACE_READY_BY=event; return 0; fi
  p=$(head -1 "$b/pids.tracer" 2>/dev/null)
  if [[ -n $p ]] && kill -0 "$p" 2>/dev/null; then
    n=0
    for f in "${BPFTRACE_PROC_ROOT:-/proc}/$p/fd/"*; do
      [[ $(readlink "$f" 2>/dev/null) == anon_inode:bpf-prog ]] && n=$((n + 1))
    done
    if (( n >= 2 )); then BPFTRACE_READY_BY=bpf-fds; return 0; fi
  fi
  return 1
}
_bpftrace_ready_or_dead() {
  _bpftrace_ready "$1" || ! kill -0 "$(head -1 "$1/pids.tracer")" 2>/dev/null
}

# True while any member of process group $1 lives.
_bpftrace_alive() { kill -0 -- "-$1" 2>/dev/null; }

mech_detach() {
  local b=$1 p end t0 i
  [[ -f "$b/pids.tracer" ]] || return 0
  p=$(head -1 "$b/pids.tracer")
  t0=$(date +%s.%N)
  kill -TERM -- "-$p" 2>/dev/null || true
  end=$(( $(date +%s) + EBPF_DETACH_TIMEOUT_S ))
  while _bpftrace_alive "$p"; do
    if (( $(date +%s) >= end )); then
      warn "bpftrace group $p still running after ${EBPF_DETACH_TIMEOUT_S}s — killing"
      kill -KILL -- "-$p" 2>/dev/null || true
      kv_put "$b/mech.meta" DETACH_KILLED "$p"
      for (( i = 0; i < 25; i++ )); do _bpftrace_alive "$p" || break; sleep 0.2; done
      break
    fi
    sleep 0.2
  done
  wait "$p" 2>/dev/null || true   # reap, so a zombie never looks alive
  _bpftrace_alive "$p" && die "bpftrace group $p survived SIGKILL; refusing to count its output"
  kv_put "$b/mech.meta" DETACH_S "$(awk -v a="$t0" -v b="$(date +%s.%N)" 'BEGIN{ printf "%.2f", b - a }')"
  rm -f "$b/pids.tracer"
}

# Loss accounting (same MECH_* names as every mechanism):
#   MECH_EVENTS    = event lines in the output file (4 integers: ns pid cpu id)
#   BPFTRACE_LOST_STDERR = sum of "Lost N events" in bpftrace's stderr
#   BPFTRACE_LOST_GAP    = max(0, @n - lines), @n = the in-kernel enter count
#                          printed at exit
#   MECH_LOST      = max(BPFTRACE_LOST_STDERR, BPFTRACE_LOST_GAP), like the
#                    eBPF plugin's max rule: the gap already contains the
#                    stderr losses (and events in flight at SIGTERM), so a sum
#                    would count them twice. Both parts stay in mech.meta.
#   MECH_DROP_RATE = MECH_LOST / (MECH_EVENTS + MECH_LOST)
# The output file is deleted here, after the count (see the header).
mech_stats() {
  local b=$1 ev n lse gap lost bytes notes=""
  local s="$b/mech.stats" out="$b/bpftrace_out.txt"
  [[ -f $out ]] || die "no $out (already counted? it is deleted by mech_stats)"
  bytes=$(stat -c %s "$out")
  ev=$(awk -v re="$BPFTRACE_EVENT_RE" -v smp="$b/bpftrace_out.sample.txt" \
        'BEGIN{ printf "" > smp } $0 ~ re { k++; if (k <= 1000) print > smp } END{ print k + 0 }' "$out")
  n=$(grep -E '^@n: [0-9]+$' "$out" | tail -n 1 | sed 's/^@n: //' || true)
  if [[ -z $n ]]; then
    (( ev == 0 )) || die "no '@n:' map dump in $out although $ev events were written — bpftrace did not stop cleanly (see $b/bpftrace.err)"
    n=0
  fi
  lse=$(awk '{ while (match($0, /Lost [0-9]+ events/)) { split(substr($0, RSTART, RLENGTH), w, " "); s += w[2]; $0 = substr($0, RSTART + RLENGTH) } }
             END { print s + 0 }' "$b/bpftrace.err" 2>/dev/null || echo 0)
  lse=${lse:-0}
  gap=$(( n > ev ? n - ev : 0 ))
  lost=$(( lse > gap ? lse : gap ))
  (( lost > 0 )) && notes+="bpftrace_lost=$lost;"
  kv_has "$b/mech.meta" DETACH_KILLED && notes+="detach_killed;"
  kv_put "$b/mech.meta" BPFTRACE_LOST_STDERR "$lse"
  kv_put "$b/mech.meta" BPFTRACE_LOST_GAP "$gap"
  kv_put "$b/mech.meta" BPFTRACE_N "$n"
  kv_put "$b/mech.meta" BPFTRACE_OUT_BYTES "$bytes"
  : > "$s"
  kv_put "$s" MECH_EVENTS "$ev"
  kv_put "$s" MECH_LOST "$lost"
  kv_put "$s" MECH_DROP_RATE "$(awk -v l="$lost" -v e="$ev" 'BEGIN{ t=l+e; printf "%.6f", (t ? l/t : 0) }')"
  kv_put "$s" MECH_NOTES "${notes:-none}"
  kv_put "$s" MECH_EXIT ok
  rm -f "$out"   # only now: the count is stored
}

mech_csv_columns() {
  echo 'bpftrace_lost_stderr:BPFTRACE_LOST_STDERR:count'
  echo 'bpftrace_lost_gap:BPFTRACE_LOST_GAP:count'
}

mech_sanity() {
  local n; n=$(kv_get "$1/mech.stats" MECH_EVENTS)
  (( n > 0 )) || die "bpftrace recorded 0 events while ${WL_NAME:-the workload} ran — tracer saw nothing"
}
