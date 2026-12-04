#!/usr/bin/env bash
# check.sh — shakedown of the nginx x perftrace pair. Not a measurement.
# See common/perftrace_check.sh for what it does and where the summary goes.
#   sudo bash nginx-wrk2/perftrace/scripts/check.sh
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec bash "$LAPTOP_ROOT/common/perftrace_check.sh" nginx "$@"
