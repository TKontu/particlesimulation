#!/usr/bin/env bash
set -euo pipefail
if [ -z "${CUDA_VISIBLE_DEVICES:-}" ]; then
  echo "refusing to run on GPU: CUDA_VISIBLE_DEVICES is unset" >&2
  exit 2
fi
export CUDA_DEVICE_ORDER=PCI_BUS_ID
exec "$@"
