#!/bin/bash
# Runs the given cases one after another: run.sh BINARY CASES_DIR RAW_DIR GROUP/NAME ...   Only under a gq lease.
set -u
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
bin=$1 cases=$2 raw=$3; shift 3
for c in "$@"; do
  mkdir -p "$raw/${c%/*}"
  frames=(); [[ $c == splash/* ]] && frames=(--frames "$raw/$c")
  t0=$(date +%s.%N)
  "$bin" run "$cases/$c.json" --out "$raw/$c.json" "${frames[@]}" > "$raw/$c.log" 2>&1
  echo "$c exit $? wall_s $(echo "$(date +%s.%N) - $t0" | bc)" | tee -a "$raw/runs.log"
done
