# mech.sh — perf plugin for the open-loop redis pair. Sourced.
# Identical to redis-memtier/perf/scripts/mech.sh: all logic is in
# common/mech/perf.sh. Narrow = perf record -F 99 -g -p <redis-server PID>
# (wl_start writes that PID to target_pids); wide = workload CPUs at 999 Hz plus
# perf trace. Only the load generator differs from the memtier pair.
PERF_TARGET_DESC="redis-server PID (all its threads)"
source "$LAPTOP_ROOT/common/mech/perf.sh"
