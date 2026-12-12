#!/bin/bash
# M1-047: option off against the start revision. Usage: gq run ... -- run_identity.sh <binary of the start revision> <new binary> <out_dir> <fill case> <dam case>
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no lease: CUDA_VISIBLE_DEVICES is unset" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
OLD=$1 NEW=$2 OUT=$3 FILL=$4 DAM=$5
for v in old new; do
  b=$OLD; [ $v = new ] && b=$NEW
  mkdir -p "$OUT/$v"; cd "$OUT/$v" || exit 2
  "$b" run "$FILL" --fill-pair 0.019 0.027 --out-dir pair > pair.log 2>&1; echo "$v fill pair rc $?"
  for p in f64 f32; do "$b" run "$DAM" --precision $p --out dam_$p.json --csv dam_$p.csv --frames frames_$p > dam_$p.log 2>&1; echo "$v dam $p rc $?"; done
done
