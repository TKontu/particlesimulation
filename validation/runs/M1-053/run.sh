#!/bin/bash
# run.sh BINARY RAW_DIR CASE... : drains of cases/ with frames, checks/cases/ without. Refuses to start without a leased device.
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "CUDA_VISIBLE_DEVICES is unset: no lease, refusing to start" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
bin=$1 raw=$2 here=$(dirname "$0"); shift 2; rc=0
for c in "$@"; do
  if [ -e "$here/cases/$c.json" ]; then args=("$here/cases/$c.json" --frames "$raw/frames_$c"); else args=("$here/checks/cases/$c.json"); fi
  "$bin" run "${args[@]}" --out "$raw/$c.json" > "$raw/$c.log" 2>&1; e=$?
  echo "$c exit $e"; [ $e = 0 ] || rc=1
done
exit $rc
