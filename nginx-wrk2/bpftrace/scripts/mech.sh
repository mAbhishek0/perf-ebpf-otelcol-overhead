# mech.sh — bpftrace plugin for the nginx pair. Sourced.
# All logic is in common/mech/bpftrace.sh (shared by every workload): bpftrace
# on raw_syscalls, wide scope only. BPFTRACE_TARGET_DESC is for messages only.
BPFTRACE_TARGET_DESC="nginx worker CPUs"
source "$LAPTOP_ROOT/common/mech/bpftrace.sh"
