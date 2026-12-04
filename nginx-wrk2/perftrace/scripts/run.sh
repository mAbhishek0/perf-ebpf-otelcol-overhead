#!/usr/bin/env bash
# run.sh — run the nginx x perftrace pair; thin wrapper over run_workload.sh.
# Wide scope only; --smoke is refused (it always runs a narrow cell). Use
# check.sh in this folder for the shakedown instead.
#   sudo bash run.sh [--levels 2,3] [--block 2]
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec bash "$LAPTOP_ROOT/run_workload.sh" nginx --mech perftrace "$@"
