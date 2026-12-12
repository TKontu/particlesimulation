#!/bin/bash
# run.sh BINARY RAW_DIR CASE... : run cases under a gq lease (RULES.md). Refuses to start without a leased device.
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "CUDA_VISIBLE_DEVICES is unset: no lease, refusing to start" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
bin=$1 raw=$2 here=$(dirname "$0"); shift 2; rc=0
for c in "$@"; do
  "$bin" run "$here/cases/$c.json" --out "$raw/$c.json" --frames "$raw/frames_$c" > "$raw/$c.log" 2>&1; e=$?
  echo "$c exit $e"; [ $e = 0 ] || rc=1
done
exit $rc
