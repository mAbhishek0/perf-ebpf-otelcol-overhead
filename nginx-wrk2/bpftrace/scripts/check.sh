#!/usr/bin/env bash
# check.sh — shakedown of the nginx x bpftrace pair. Not a measurement.
# See common/bpftrace_check.sh for what it does and where the summary goes.
#   sudo bash nginx-wrk2/bpftrace/scripts/check.sh
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec bash "$LAPTOP_ROOT/common/bpftrace_check.sh" nginx "$@"
