# mech.sh — ebpfstats plugin for the redis pair. Sourced.
# The eBPF pair's own plugin (same probes, same filters), then the ebpfstats
# additions: kernel.bpf_stats_enabled=1 and the in-kernel run time and run
# count of the BPF programs. See common/mech/ebpfstats.sh.
source "$LAPTOP_ROOT/redis-memtier/ebpf/scripts/mech.sh"
source "$LAPTOP_ROOT/common/mech/ebpfstats.sh"
