# lib.sh — shared helpers. Sourced, never executed. Callers run under
# `set -euo pipefail`, so every helper here is written to be safe under it.

# One locale for every script and child (perf, python, awk, sort), whatever the
# desktop's region settings are: number formats, digit grouping and date/time
# words never depend on the user's Formats choice (it changed to India on
# 2026-11-08). C.UTF-8 keeps UTF-8 text intact. The caller's settings are kept
# for the provenance record.
HOST_LOCALE_ORIG="LANG=${LANG:-} LC_ALL=${LC_ALL:-} LC_TIME=${LC_TIME:-} LC_NUMERIC=${LC_NUMERIC:-}"
export LC_ALL=C.UTF-8

log()  { printf '%s [%s|%s] %s\n' "$(date +%H:%M:%S)" "${LOG_TAG:-bench}" "${STAGE:--}" "$*" >&2; }
warn() { log "WARN: $*"; }
die()  {
  log "FAIL: $*"
  printf '%s die stage=%s: %s (in %s)\n' "$(date +%T)" "${STAGE:-?}" "$*" "${FUNCNAME[1]:-main}" \
    >> "${CRASH_ERRFILE:-/dev/null}" 2>/dev/null || true
  exit 1
}
# stage NAME — where the script is; carried by every log line, kept in state/stage.
stage() {
  STAGE="$*"
  echo "$(date +%T) $STAGE" > "${STATE_DIR:-/tmp}/stage" 2>/dev/null || true
}
need_root() { [[ $EUID -eq 0 ]] || die "run as root: sudo bash $0"; }

# cap VAR cmd...  — capture stdout+stderr into VAR, ignoring the exit status.
# Never pipe a command into `grep -q` under pipefail: a non-zero exit (wrk2's
# usage, SIGPIPE) fails the pipeline even when the text matched.
cap() { local __v=$1; shift; printf -v "$__v" '%s' "$("$@" 2>&1 || true)"; }

# kv_put FILE KEY VALUE / kv_get FILE KEY  — KEY='value' files, single-quoted
# so sourcing never expands them. kv_get fails on a missing key: a missing key
# is a defect, never zero.
kv_put() { local v="${3//\'/}"; printf "%s='%s'\n" "$2" "$v" >> "$1"; }
kv_get() {
  local line
  line="$(grep -m1 "^$2=" "$1" 2>/dev/null)" || die "missing key $2 in $1"
  line="${line#*=}"; line="${line#\'}"; printf '%s' "${line%\'}"
}
kv_has() { grep -q "^$2=" "$1" 2>/dev/null; }

# wait_for TIMEOUT_S DESCRIPTION cmd...  — bounded poll, 0.2 s steps.
wait_for() {
  local t=$1 what=$2; shift 2
  local end=$(( $(date +%s) + t ))
  until "$@" >/dev/null 2>&1; do
    (( $(date +%s) < end )) || return 1
    sleep 0.2
  done
}

# sysw PATH VALUE  — write a sysfs/procfs value and read it back.
sysw() {
  echo "$2" > "$1" 2>/dev/null || return 1
  [[ "$(tr -d ' \n' < "$1")" == "$(tr -d ' \n' <<<"$2")" ]]
}

# Arithmetic on decimals (bash has none).
calc() { awk "BEGIN{ printf \"%.6f\", $* }"; }
pct_diff() { awk -v a="$1" -v b="$2" 'BEGIN{ m=(a+b)/2; if (m==0) {print 0; exit} d=a-b; if (d<0) d=-d; printf "%.4f", 100*d/m }'; }
# cpu_drift_limit A1 A2 FLOOR_CORES PCT -> the CPU drift limit in percent:
# max(PCT, FLOOR_CORES as a percent of mean(A1, A2)), the same mean pct_diff
# uses. So a cell passes if A1 and A2 differ by at most PCT percent OR by at
# most FLOOR_CORES cores. FLOOR_CORES=0 gives the plain PCT (nginx).
cpu_drift_limit() { awk -v a="$1" -v b="$2" -v f="$3" -v p="$4" 'BEGIN{ m=(a+b)/2; l=(m>0) ? 100*f/m : 0; printf "%.4f", (l>p ? l : p) }'; }
# rel_spread v1 v2 ...  — (max - min) / mean x 100; 0 when the mean is 0.
rel_spread() { printf '%s\n' "$@" | awk 'NR==1{mn=mx=$1} {s+=$1; if($1<mn)mn=$1; if($1>mx)mx=$1} END{m=s/NR; printf "%.4f", (m ? 100*(mx-mn)/m : 0)}'; }
# rel_spread_trimmed v1 v2 ...  — drop the lowest and highest value (when there
# are at least 5), then (max - min) / median x 100. One stalled run (smoke
# 2026-11-01: B2 p99 449 ms among ~3 ms) must not set the drift limit.
rel_spread_trimmed() {
  printf '%s\n' "$@" | sort -g | awk '{v[NR]=$1} END{
    lo=1; hi=NR; if (NR>=5) { lo=2; hi=NR-1 }
    n=hi-lo+1; m=(n%2) ? v[lo+(n-1)/2] : (v[lo+n/2-1]+v[lo+n/2])/2
    printf "%.4f", (m ? 100*(v[hi]-v[lo])/m : 0) }'
}

# net_snap — TCP counters as "Group:Name value" lines (from /proc/net/snmp and
# /proc/net/netstat, which alternate a header line and a value line).
net_snap() {
  awk 'FNR%2==1 { n=split($0,h); next } { for (i=2;i<=NF;i++) print h[1] h[i], $i }' /proc/net/snmp /proc/net/netstat
}
# net_delta BEFORE AFTER KEY  — after - before for one counter (0 if absent).
net_delta() {
  awk -v k="$3" 'FNR==NR { if ($1==k) a=$2; next } $1==k { b=$2 } END { printf "%d", b-a }' "$1" "$2"
}

gt() { awk -v a="$1" -v b="$2" 'BEGIN{ exit !(a>b) }'; }

# run_prefix  — "L" for block 1 (the original matrices keep their ids), "L_b2"
# for block 2, … (PLAN.md: every cell runs as 2 independent A-B-A blocks);
# "L_cap" for the capacity / drop-onset test (run_workload.sh --capacity), and
# "L_cap<TAG>" with --capacity-tag TAG (no collision with the untagged runs).
run_prefix() {
  if (( ${CAPACITY:-0} )); then printf '%s_cap%s' "$PLATFORM" "${CAPACITY_TAG:-}"
  elif (( ${BLOCK:-1} == 1 )); then printf '%s' "$PLATFORM"
  else printf '%s_b%s' "$PLATFORM" "$BLOCK"; fi
}

# capacity_levels RATES  — "40000,44000" -> "R40000,R44000," (literal-rate
# levels, see level_rate); dies on anything but positive integers, or repeats.
capacity_levels() {
  [[ $1 =~ ^[1-9][0-9]*(,[1-9][0-9]*)*$ ]] || die "bad --capacity '$1' (comma list of rates in req/s)"
  local r out="" seen=","
  for r in ${1//,/ }; do
    [[ $seen == *",$r,"* ]] && die "--capacity lists $r twice"
    seen+="$r,"; out+="R$r,"
  done
  printf '%s' "$out"
}

# capacity_setup REPS TAG  — the capacity options of run_workload.sh. REPS ""
# keeps CAPACITY_REPS from config.env; TAG "" keeps the November layout
# (<mech>/capacity, run ids L_cap_…). With TAG: <mech>/capacity-TAG, L_capTAG_….
# Sets CAPACITY_REPS, CAPACITY_TAG, CAPACITY_SUBDIR, MEASURED_REPS and MAX_TRIES
# (one try per cell: a drift failure is kept as a result, not retried).
capacity_setup() {
  local reps=${1:-} tag=${2:-}
  if [[ -n $reps ]]; then
    [[ $reps =~ ^[1-9][0-9]*$ ]] || die "bad --capacity-reps '$reps' (positive integer)"
    CAPACITY_REPS=$reps
  fi
  [[ -z $tag || $tag =~ ^[A-Za-z0-9]+$ ]] || die "bad --capacity-tag '$tag' (letters and digits only)"
  CAPACITY_TAG=$tag
  CAPACITY_SUBDIR=capacity${tag:+-$tag}
  MEASURED_REPS=$CAPACITY_REPS MAX_TRIES=1
}

# block_order ORDER_TXT LEVELS  — block 1's last recorded level order, reversed,
# keeping only LEVELS (comma list); one level per line. Used for blocks >= 2.
block_order() {
  local keep=",$2," l
  sed -n 's/.* levels: \(.*\) scopes:.*/\1/p' "$1" | tail -n 1 | tr ' ' '\n' | grep -v '^$' | tac \
    | while read -r l; do [[ $keep == *",$l,"* ]] && printf '%s\n' "$l"; done
  return 0
}

# run_id WL MECH SCOPE LEVEL TRY ROLE  — deterministic, so a rerun collides
# instead of duplicating rows.
run_id() { printf '%s_%s_%s_%s_E%s_try%s_%s' "$(run_prefix)" "$1" "$2" "$3" "$4" "$5" "$6"; }

# level_rate LEVEL  — ladder lookup from the frozen pilot file; "R<n>" is a
# literal rate (pilot only).
level_rate() {
  if [[ "$1" == R* ]]; then printf '%s' "${1#R}"; return; fi
  local pair
  for pair in ${LADDER:?no LADDER — run pilot.sh first}; do
    [[ "${pair%%:*}" == "$1" ]] && { printf '%s' "${pair#*:}"; return; }
  done
  die "level $1 not in LADDER='$LADDER'"
}

# seeded_shuffle SEED item...  — reproducible order; printed one per line.
seeded_shuffle() {
  local seed=$1; shift
  printf '%s\n' "$@" | awk -v s="$seed" 'BEGIN{srand(s)} {printf "%.12f\t%s\n", rand(), $0}' | sort -n | cut -f2
}

# cgroup_usec CGROUP_DIR  — usage_usec from cpu.stat.
cgroup_usec() { awk '$1=="usage_usec"{print $2}' "$1/cpu.stat"; }

# bench_detach UNIT script args...  — re-run the entry script as a transient
# systemd service in BENCH_SLICE. Two reasons: (1) it must live outside the
# slices host.sh restricts to OS_CPUS, or taskset onto workload/tracer CPUs is
# refused; (2) quiesce stops gdm, which would kill a script started from a
# desktop terminal. The launcher follows the log until the service exits; if
# the launcher dies with the desktop, the run continues.
# The launcher exits with the service's own result, so `a.sh && b.sh` stops
# on a failure (before 2026-12-04 it always exited 0). systemd runs
# ExecStopPost after the main process ends and gives it SERVICE_RESULT and
# EXIT_STATUS; it writes them to $BENCH_RC_DIR/<unit>.rc ("$$" is systemd's
# escape for a literal "$"). A wrapper process inside the unit would not do:
# KillMode=mixed would signal the wrapper, not the script, on a stop.
bench_detach() {
  local unit=$1; shift
  [[ ${BENCH_DETACHED:-0} == 1 ]] && return 0
  local logf="$LAPTOP_ROOT/logs/${unit}_$(date +%Y%m%d-%H%M%S).log"
  local rcdir="${BENCH_RC_DIR:-/run}" rcf pid result status i
  rcf="$rcdir/$unit.rc"
  mkdir -p "$LAPTOP_ROOT/logs"
  rm -f "$rcf"
  if [[ ${QUIESCE:-1} == 1 ]]; then
    source "$LAPTOP_ROOT/common/quiesce.sh"; quiesce_preview
    log "starting in 10 s — Ctrl+C to cancel"; sleep 10
  fi
  systemd-run --unit="$unit" --slice="$BENCH_SLICE" --collect --quiet \
    -E BENCH_DETACHED=1 -E PATH="$PATH" -E QUIESCE="${QUIESCE:-1}" -E ALLOW_GUI="${ALLOW_GUI:-0}" \
    -E BENCH_TRACE="${BENCH_TRACE:-0}" -E BENCH_LOG="$logf" -E BENCH_UNIT="$unit" -E SUDO_USER="${SUDO_USER:-}" \
    -p KillMode=mixed -p TimeoutStopSec=300 \
    -p "ExecStopPost=/bin/sh -c 'echo \$\$SERVICE_RESULT \$\$EXIT_STATUS > $rcf'" \
    -p WorkingDirectory="$PWD" -p StandardOutput="append:$logf" -p StandardError="append:$logf" \
    bash "$@" || die "could not start unit $unit (already running? systemctl status $unit)"
  log "running as unit $unit — log: $logf"
  log "stop: sudo systemctl stop $unit    after a crash: sudo bash $LAPTOP_ROOT/revert.sh"
  sleep 1
  pid=$(systemctl show -p MainPID --value "$unit" 2>/dev/null || echo 0)
  if [[ ${pid:-0} == 0 ]]; then
    # the service already ended within the 1 s wait: show its log once
    # (tail -F --pid=0 would follow the log forever)
    cat "$logf" 2>/dev/null || true
  else
    tail -n +1 -F "$logf" --pid="$pid" 2>/dev/null || true
  fi
  # ExecStopPost runs just after the main process ends; give it time to write
  # (a file test cannot go inside (( )): there "-s" is minus a variable "s")
  i=0
  while [[ ! -s $rcf ]] && (( i < ${BENCH_RC_WAIT_S:-30} * 2 )); do sleep 0.5; i=$((i + 1)); done
  if [[ ! -s $rcf ]]; then
    log "FAIL: no result from unit $unit ($rcf missing); read $logf"
    exit 1
  fi
  read -r result status < "$rcf"
  rm -f "$rcf"
  [[ $result == success ]] && exit 0
  log "unit $unit ended: $result, status ${status:-?}"
  [[ $result == exit-code && ${status:-} =~ ^[0-9]+$ && $status != 0 ]] && exit "$status"
  exit 1
}

# pkg_temp_c — CPU die temperature, integer °C. AMD exposes it as hwmon
# k10temp (Tctl); ACPI thermal zones are board sensors that lag the die, so
# they are only the fallback (hottest zone).
# give_back — the harness runs as root; hand everything it wrote in the repo
# back to the invoking user, so git (run as that user) can move and pull it.
give_back() {
  [[ -n ${SUDO_USER:-} && $SUDO_USER != root ]] || return 0
  chown -R "$SUDO_USER:" "$LAPTOP_ROOT" 2>/dev/null || warn "could not chown $LAPTOP_ROOT to $SUDO_USER"
}

pkg_temp_c() {
  local h t m=0 z
  for h in /sys/class/hwmon/hwmon*; do
    if [[ "$(cat "$h/name" 2>/dev/null)" == k10temp && -r $h/temp1_input ]]; then
      echo $(( $(cat "$h/temp1_input") / 1000 )); return
    fi
  done
  for z in /sys/class/thermal/thermal_zone*/temp; do
    t=$(cat "$z" 2>/dev/null || echo 0); (( t > m )) && m=$t
  done
  echo $(( m / 1000 ))
}

# perftrace_policy MECHS SMOKE SCOPES — what run_workload.sh allows for the
# perftrace mechanism (perf trace alone, wide only). Other mechanisms pass.
# --smoke always runs an E1 narrow cell, so it cannot work here; the
# shakedown for perftrace is <workload>/perftrace/scripts/check.sh instead.
perftrace_policy() {
  local mechs=$1 smoke=$2 scopes=$3
  [[ ,$mechs, == *,perftrace,* ]] || return 0
  [[ $mechs == perftrace ]] || die "perftrace must be run on its own (--mech perftrace), not with other mechanisms"
  (( ! smoke )) || die "perftrace has no smoke cell (--smoke runs E1 narrow); run <workload>/perftrace/scripts/check.sh instead"
  [[ $scopes == wide ]] || die "perftrace is wide only (--scopes wide); got '$scopes'"
}

# bpftrace_policy MECHS SMOKE SCOPES — what run_workload.sh allows for the
# bpftrace mechanism (second eBPF tool, wide only). Other mechanisms pass.
# Same rules as perftrace: --smoke runs an E1 narrow cell, so the shakedown is
# <workload>/bpftrace/scripts/check.sh instead.
bpftrace_policy() {
  local mechs=$1 smoke=$2 scopes=$3
  [[ ,$mechs, == *,bpftrace,* ]] || return 0
  [[ $mechs == bpftrace ]] || die "bpftrace must be run on its own (--mech bpftrace), not with other mechanisms"
  (( ! smoke )) || die "bpftrace has no smoke cell (--smoke runs E1 narrow); run <workload>/bpftrace/scripts/check.sh instead"
  [[ $scopes == wide ]] || die "bpftrace is wide only (--scopes wide); got '$scopes'"
}

# ebpfstats_policy MECHS SMOKE SCOPES — what run_workload.sh allows for the
# ebpfstats mechanism (eBPF with kernel.bpf_stats_enabled=1). Both scopes,
# --smoke and --block 2 are fine; it must run alone, because the sysctl is
# host-wide and would otherwise charge stats to the other mechanisms' runs.
ebpfstats_policy() {  # 4th argument: CAPACITY (0 or 1)
  local mechs=$1
  [[ ,$mechs, == *,ebpfstats,* ]] || return 0
  [[ $mechs == ebpfstats ]] || die "ebpfstats must be run on its own (--mech ebpfstats): kernel.bpf_stats_enabled is host-wide and would charge the other mechanisms"
  (( ${4:-0} )) && die "--capacity: the capacity test is defined for perf and ebpf only (ebpfstats is not a capacity mechanism)"
  return 0
}
