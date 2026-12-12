#!/bin/bash
# M1-022 live runs: stored and pooled (K = 128) neighbour lists from ONE binary on one device. Run under a gq lease
# (gpu.3090#1) with CUDA_DEVICE_ORDER=PCI_BUS_ID. Full-length runs go one at a time, so timings are not shared.
# usage: BIN=<head binary> BASE=<binary of 252d4ca> bash run_all.sh <out_dir> <stage>...   stages: short bench dam tank repeat scene
# lockstep (LOCKSTEP=<binary built from lockstep.rs>)
set -u
cd "$(dirname "$0")/../../.."
out=$1; shift; mkdir -p "$out"
DAM=cases/dam_break/lobovsky_h300_limiter_delta_shift_pairnn_tc0.json
run() { local bin=$1 n=$2 rc; shift 2; "$bin" run "$@" --out "$out/$n.json" > "$out/$n.log" 2>&1; rc=$?; echo "$n exit $rc" | tee -a "$out/exit_codes.txt"; }
both() { # name case args...: stored then pooled
  local n=$1 c=$2; shift 2
  run "$BIN" "${n}_stored" "$c" "$@"
  run "$BIN" "${n}_pooled" "$c" "$@" --neighbour-pool 128
}
for stage in "$@"; do case $stage in
  short) both couette cases/couette/couette.json; both two_gears cases/two_body/two_gears.json ;;
  bench) # cost of the demand maximum: pooled, base against head, dam break to 0.02 s and the tank to 1.6 s
    for r in 1 2 3; do for v in base head; do
      b=$BIN; [ $v = base ] && b=$BASE
      run "$b" "bench_dam_${v}_r$r" $DAM --end-time 0.02 --neighbour-pool 128 --csv "$out/bench_dam_${v}_r$r.csv"
      run "$b" "bench_tank_${v}_r$r" cases/tank_drain/tank_drain_q55.json --end-time 1.6 --neighbour-pool 128
    done; done ;;
  dam) for l in stored pooled; do
      p=(); [ $l = pooled ] && p=(--neighbour-pool 128)
      run "$BIN" "dam_$l" $DAM --csv "$out/dam_${l}_probes.csv" --frames "$out/dam_${l}_frames" "${p[@]}"
    done ;;
  tank) for l in stored pooled; do
      p=(); [ $l = pooled ] && p=(--neighbour-pool 128)
      run "$BIN" "tank_$l" cases/tank_drain/tank_drain_q55.json --frames "$out/tank_${l}_frames" "${p[@]}"
    done ;;
  repeat) # tank control: is a repeat of the SAME layout identical? (frames: start, 1.5 s, end)
    run "$BIN" tank_stored_r2 cases/tank_drain/tank_drain_q55.json --frames "$out/tank_stored_r2_frames"
    run "$BIN" tank_stored_r3 cases/tank_drain/tank_drain_q55.json --frames "$out/tank_stored_r3_frames"
    run "$BIN" tank_pooled_r2 cases/tank_drain/tank_drain_q55.json --frames "$out/tank_pooled_r2_frames" --neighbour-pool 128 ;;
  scene) both two_gears cases/two_body/two_gears.json ;; # rerun after the scene record got the neighbour_pool block
  lockstep) for m in raw canon; do "$LOCKSTEP" $m > "$out/lockstep_$m.log" 2>&1; echo "lockstep_$m exit $?" | tee -a "$out/exit_codes.txt"; done ;;
esac; done
echo ALLDONE
