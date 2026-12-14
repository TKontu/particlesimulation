#!/bin/sh
# Runs a command only with a card given by the broker (gq sets CUDA_VISIBLE_DEVICES; without a broker it would start on any card).
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no card given: start this under a gq lease" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
exec "$@"
