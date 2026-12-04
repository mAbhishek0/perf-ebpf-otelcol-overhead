#!/usr/bin/env bash
# run.sh — run the redis x ebpfstats pair; thin wrapper over run_workload.sh.
# Both scopes; --smoke is allowed (E1 narrow); it must run alone (the sysctl
# is host-wide, so run_workload.sh refuses it mixed with other mechanisms).
#   sudo bash run.sh [--smoke] [--levels 2,3] [--scopes wide] [--block 2]
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec bash "$LAPTOP_ROOT/run_workload.sh" redis --mech ebpfstats "$@"
