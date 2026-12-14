#!/bin/bash
# run_small.sh BINARY CASES_DIR RAW_DIR GROUP/NAME ...   The small checks one after another, only under a gq lease. Frames for the disk at rest (the depth of oil in the walls is read from them).
set -u
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
bin=$1 cases=$2 raw=$3; shift 3
for c in "$@"; do
  mkdir -p "$raw/${c%/*}"
  frames=(); [[ $c == rest/* ]] && frames=(--frames "$raw/$c")
  "$bin" run "$cases/$c.json" --out "$raw/$c.json" "${frames[@]}" > "$raw/$c.log" 2>&1
  echo "$c exit $?" | tee -a "$raw/runs.log"
done
