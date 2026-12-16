#!/bin/sh
# Runs a GPU command only under a gq lease (refuses if CUDA_VISIBLE_DEVICES is unset).
set -eu
[ -n "${CUDA_VISIBLE_DEVICES:-}" ] || { echo "no card given: start this under a gq lease" >&2; exit 3; }
export PATH="/usr/local/cuda/bin:$PATH"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
exec "$@"
