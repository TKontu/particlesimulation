#!/bin/bash
# run.sh WATCH_BINARY CASES_DIR RAW_DIR REVISION NAME[:END_TIME_S:STATES] ...   One after another, only under a gq lease.
set -u
: "${CUDA_VISIBLE_DEVICES:?no lease: CUDA_VISIBLE_DEVICES is unset}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID
bin=$1 cases=$2 raw=$3 rev=$4; shift 4
for c in "$@"; do
  IFS=: read -r name more <<< "$c"
  mkdir -p "$raw/$name"
  "$bin" run "$cases/$name.json" "$raw/$name" "$rev" ${more//:/ } > "$raw/$name/log" 2>&1
  echo "$c exit $?" | tee -a "$raw/runs.log"
done
