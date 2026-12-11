#!/bin/bash
# M1-019 reruns: each listed scheme (validation/runs/M1-019/cases/*_area.json) to 0.5 s, all in parallel on the
# leased device (CUDA_VISIBLE_DEVICES set by gq). Usage: run_batch.sh <binary> <scheme> ...
BIN=$1; shift
cd "$(dirname "$0")/../../.."
R=validation/runs/M1-019
pids=()
for s in "$@"; do
  CUDA_DEVICE_ORDER=PCI_BUS_ID "$BIN" run $R/cases/lobovsky_h300_${s}_area.json --out $R/lobovsky_h300_${s}_area.json \
    > $R/logs/$s.out 2> $R/logs/$s.err &
  pids+=($!)
done
rc=0
for p in "${pids[@]}"; do wait $p || rc=1; done
exit $rc
