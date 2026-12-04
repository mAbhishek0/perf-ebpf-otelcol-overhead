#!/usr/bin/env bash
# check.sh — shakedown of the nginx x ebpfstats pair. Not a measurement.
# See common/ebpfstats_check.sh for what it does and where the summary goes.
#   sudo bash nginx-wrk2/ebpfstats/scripts/check.sh
set -euo pipefail
LAPTOP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec bash "$LAPTOP_ROOT/common/ebpfstats_check.sh" nginx "$@"
