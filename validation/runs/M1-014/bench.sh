#!/bin/bash
# M1-014 before/after benchmark: same cases, same device, variants interleaved per case and repeated.
# Binaries: $BIN_DIR/<variant>/particlesimulation. usage: bench.sh <out_dir> <repeats> <variant>...
# Run under a gq lease (CUDA_VISIBLE_DEVICES set by gq, CUDA_DEVICE_ORDER=PCI_BUS_ID).
set -u
out=$1; reps=$2; shift 2
cd "$(dirname "$0")/../../.."
run() { # variant rep name args...
  local v=$1 r=$2 n=$3; shift 3; local o=$out/r$r/$v; mkdir -p $o
  local csv=(--csv $o/$n.csv); [ "$n" = hydro ] && csv=()  # the hydrostatic case writes no CSV
  $BIN_DIR/$v/particlesimulation run "$@" --out $o/$n.json "${csv[@]}" > $o/$n.log 2>&1; echo "r$r $v $n exit $?"
}
for r in $(seq 1 $reps); do for v in "$@"; do
  run $v $r gear19_f32 cases/gear_sump/gear_sump_collector.json --fill-height 0.019 --end-time 0.12 --precision f32 --guard-interval 50
  run $v $r gear19_f64 cases/gear_sump/gear_sump_collector.json --fill-height 0.019 --end-time 0.12 --precision f64 --guard-interval 1
  run $v $r dam_adami cases/dam_break/lobovsky_h300_limiter_delta_shift_adami.json --end-time 0.1
  run $v $r hydro cases/hydrostatic/tank_h40.json --end-time 0.3
  run $v $r target validation/runs/M1-014/dam_target_1m.json --end-time 0.005
done; done
