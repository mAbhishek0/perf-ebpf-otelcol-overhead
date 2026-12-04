# ebpfstats.sh — the ebpfstats mechanism: the eBPF (BCC) mechanism run with
# kernel.bpf_stats_enabled=1, reading each BPF program's run_time_ns and
# run_cnt over the measured window. Sourced AFTER the pair's ebpf mech.sh
# (<workload>/ebpfstats/scripts/mech.sh does both), so it inherits the
# probes, filters, attach, detach, stats and sanity unchanged and only adds:
#   MECH_NAME=ebpfstats, BPF_STATS_ENABLED=1 (host.sh writes the sysctl and
#   restores the prior value on revert), the three CSV columns, and the two
#   window hooks.
#
# What it measures: the CPU time the kernel charges to our BPF programs while
# they run (in-kernel probe time). It is NOT an unbiased overhead estimate:
# the kernel charges stats only when a BPF program runs, untraced runs attach
# none of ours, and turning the stats on adds a small cost of its own to every
# probe run. Compare ebpfstats traced CPU with ebpf traced CPU for that cost.
#
# Hooks (run_one.sh calls them right before sample_start / after sample_stop):
#   mech_window_open B   every run: write the sysctl value READ BACK from
#                        /proc (BPF_STATS_ENABLED, 0 or 1) into mech.meta.
#                        Traced run (B/pids.tracer exists): sum run_time_ns and
#                        run_cnt from /proc/<tracer>/fdinfo/<fd> over every fd
#                        whose link is anon_inode:bpf-prog, each program once
#                        (by prog_id), and keep the totals as BPF_OPEN_*.
#   mech_window_close B  traced run: sum again; mech.meta gets the deltas
#                        BPF_RUN_TIME_NS and BPF_RUN_CNT. Untraced: nothing.
# A traced run whose tracer, programs or stats flag is missing dies: never
# a silent zero. Taking deltas at window open and close removes attach time,
# the start gate and the ramp.
# PROC_ROOT and BPF_STATS_SYSCTL exist so the tests can point at a stub tree.

declare -F mech_attach >/dev/null \
  || die "ebpfstats.sh must be sourced after the pair's ebpf mech.sh (mech_attach is not defined)"
MECH_NAME="ebpfstats"
BPF_STATS_ENABLED=1
: "${PROC_ROOT:=/proc}"
: "${BPF_STATS_SYSCTL:=/proc/sys/kernel/bpf_stats_enabled}"

mech_csv_columns() {
  echo 'bpf_run_time_ns:BPF_RUN_TIME_NS:ns'
  echo 'bpf_run_cnt:BPF_RUN_CNT:count'
  echo 'bpf_stats_enabled:BPF_STATS_ENABLED:flag'
}

# _bpf_prog_sums PID — prints "run_time_ns run_cnt" summed over the distinct
# BPF programs the process holds an fd for (a prog_id seen twice, through a
# duplicated fd, counts once). Dies if the process or its programs are not
# there, or an fdinfo lacks the counters.
_bpf_prog_sums() {
  local pid=$1 d="$PROC_ROOT/$1" fd files=() sums
  [[ -d $d/fd && -d $d/fdinfo ]] || die "ebpfstats: no $d/fd (tracer $pid gone?)"
  for fd in "$d"/fd/*; do
    [[ $(readlink "$fd" 2>/dev/null) == anon_inode:bpf-prog ]] || continue
    [[ -r $d/fdinfo/${fd##*/} ]] || die "ebpfstats: cannot read $d/fdinfo/${fd##*/}"
    files+=("$d/fdinfo/${fd##*/}")
  done
  (( ${#files[@]} > 0 )) || die "ebpfstats: tracer $pid holds no anon_inode:bpf-prog fds"
  sums=$(awk '
    function flush() {
      if (t == "" || c == "") { bad = 1; return }
      if (id != "" && (id in done)) return
      if (id != "") done[id] = 1
      T += t; C += c
    }
    FNR == 1 { if (NR > 1) flush(); id = ""; t = ""; c = "" }
    $1 == "prog_id:" { id = $2 }
    $1 == "run_time_ns:" { t = $2 }
    $1 == "run_cnt:" { c = $2 }
    END { flush(); if (bad) print "BAD"; else printf "%.0f %.0f\n", T, C }' "${files[@]}") \
    || die "ebpfstats: cannot read the fdinfo of tracer $pid"
  [[ $sums != BAD ]] || die "ebpfstats: an fdinfo of tracer $pid lacks run_time_ns/run_cnt (bpf_stats_enabled=0 or an old kernel)"
  echo "$sums"
}

mech_window_open() {
  local b=$1 flag pid t c
  flag=$(tr -d '[:space:]' < "$BPF_STATS_SYSCTL" 2>/dev/null) || die "ebpfstats: cannot read $BPF_STATS_SYSCTL"
  [[ $flag == 0 || $flag == 1 ]] || die "ebpfstats: $BPF_STATS_SYSCTL holds '$flag'"
  kv_put "$b/mech.meta" BPF_STATS_ENABLED "$flag"
  [[ -f $b/pids.tracer ]] || return 0        # untraced run: nothing else
  [[ $flag == 1 ]] || die "ebpfstats: traced run but bpf_stats_enabled=0 — run_time_ns would read 0"
  pid=$(head -1 "$b/pids.tracer")
  [[ $pid =~ ^[0-9]+$ ]] || die "ebpfstats: no tracer pid in $b/pids.tracer"
  read -r t c < <(_bpf_prog_sums "$pid")
  [[ -n $c ]] || die "ebpfstats: no BPF totals for tracer $pid"
  kv_put "$b/mech.meta" BPF_OPEN_RUN_TIME_NS "$t"
  kv_put "$b/mech.meta" BPF_OPEN_RUN_CNT "$c"
}

mech_window_close() {
  local b=$1 pid t c t0 c0
  [[ -f $b/pids.tracer ]] || return 0
  kv_has "$b/mech.meta" BPF_OPEN_RUN_TIME_NS || die "ebpfstats: window close without a window open in $b"
  pid=$(head -1 "$b/pids.tracer")
  read -r t c < <(_bpf_prog_sums "$pid")
  [[ -n $c ]] || die "ebpfstats: no BPF totals for tracer $pid"
  t0=$(kv_get "$b/mech.meta" BPF_OPEN_RUN_TIME_NS); c0=$(kv_get "$b/mech.meta" BPF_OPEN_RUN_CNT)
  (( t >= t0 && c >= c0 )) || die "ebpfstats: BPF counters went down in the window ($t0 -> $t ns, $c0 -> $c runs): a program was reloaded"
  kv_put "$b/mech.meta" BPF_RUN_TIME_NS "$(( t - t0 ))"
  kv_put "$b/mech.meta" BPF_RUN_CNT "$(( c - c0 ))"
}
