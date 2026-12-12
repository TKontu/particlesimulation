#!/bin/bash
# M1-023 live runs, one at a time on one device. Run under a gq lease (gpu.3090#1) with CUDA_DEVICE_ORDER=PCI_BUS_ID.
# usage: BIN=<head binary> BASE=<binary of 937c83d> LOCKSTEP=<binary of ../M1-022/lockstep.rs at the head> bash run_all.sh <out_dir> <stage>...
#   tank: stored twice and pooled once to the flooding stop   nodrain: Couette (no pool), base and head
#   bench: tank to 1.6 s, base and head in turn               lockstep: stored A, stored B and pooled compared after every step
set -u
cd "$(dirname "$0")/../../.."
out=$1; shift; mkdir -p "$out"
TANK=cases/tank_drain/tank_drain_q55.json
run() { local bin=$1 n=$2 rc; shift 2; "$bin" run "$@" --out "$out/$n.json" > "$out/$n.log" 2>&1; rc=$?; echo "$n exit $rc" | tee -a "$out/exit_codes.txt"; }
for stage in "$@"; do case $stage in
  tank) run "$BIN" tank_stored_r1 $TANK --frames "$out/tank_stored_r1_frames"
        run "$BIN" tank_stored_r2 $TANK --frames "$out/tank_stored_r2_frames"
        run "$BIN" tank_pooled $TANK --frames "$out/tank_pooled_frames" --neighbour-pool 128 ;;
  nodrain) run "$BASE" couette_base cases/couette/couette.json; run "$BIN" couette_head cases/couette/couette.json ;;
  bench) for r in 1 2 3; do
        run "$BASE" "bench_tank_base_r$r" $TANK --end-time 1.6
        run "$BIN" "bench_tank_head_r$r" $TANK --end-time 1.6
      done ;;
  lockstep) "$LOCKSTEP" raw > "$out/lockstep_raw.log" 2>&1; echo "lockstep_raw exit $?" | tee -a "$out/exit_codes.txt" ;;
esac; done
echo ALLDONE
