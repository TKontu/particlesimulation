#!/usr/bin/env bash
# Run one M1-093 case on a leased GPU: run.sh BIN CASE.json OUT_DIR REVISION [LAST_STEP]
set -euo pipefail
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
exec "$@"
