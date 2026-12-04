#!/usr/bin/env bash
# run.sh — run the open-loop redis x perf pair; thin wrapper over run_workload.sh.
# The plan runs level 4 (20000 req/s), both scopes, two blocks:
#   sudo bash run.sh --levels 4              # block 1
#   sudo bash run.sh --levels 4 --block 2    # block 2
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec bash "$LAPTOP_ROOT/run_workload.sh" redis-ol --mech perf "$@"
