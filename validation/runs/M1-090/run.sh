#!/bin/bash
# run.sh WATCH_BINARY CASE FROM_STATE OUT_DIR SETTING LAST_STEP PAIR_INTERVAL DEVICE_HOURS   One run from a saved state, under a gq lease on an RTX A2000. LLM-built.
set -eu
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
mkdir -p "$4"
"$1" run "$2" "$4" 376c090804eced58fe73b1c286484df024eabedd 1.0 200 "$3" "$8" "$5" "$6" "$7" 2>&1 | tee "$4/log"
[ "${PIPESTATUS[0]}" = 0 ]
