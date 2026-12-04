# mech.sh — perftrace plugin for the redis pair. Sourced.
# All logic is in common/mech/perftrace.sh (shared by every workload): perf
# trace alone, wide scope only. It has no narrow scope, so the target PIDs
# are not used; PERF_TARGET_DESC is kept for messages only.
PERF_TARGET_DESC="redis-server PID (all its threads)"
source "$LAPTOP_ROOT/common/mech/perftrace.sh"
