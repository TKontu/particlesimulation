#!/bin/bash
# M1-024 live runs: default (no layout named) against the stored list (--neighbour-pool 0), one binary, one device, one
# run at a time. Run under a gq lease (gpu.a2000#4:4GB), which sets CUDA_VISIBLE_DEVICES; refuses to start without it.
# usage: BIN=<head binary> [BASE=<binary of 2eeca5e>] bash run_all.sh <out_dir> <stage>...
#   full : Couette, two gears (f64), gear sump f32, dam break and tank q55 to their ends    adami: dam break, Adami walls
#   cover: start of every other bundled case on the default (initial demand and the first steps)
#   flood: 512 neighbours, stays on the stored list    base: base binary without a layout, against the same head runs
set -u
[ -n "${CUDA_VISIBLE_DEVICES:-}" ] || { echo "CUDA_VISIBLE_DEVICES is unset: run under a gq lease" >&2; exit 2; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
cd "$(dirname "$0")/../../.."
out=$1; shift; mkdir -p "$out"
D=cases/dam_break; TC0=$D/lobovsky_h300_limiter_delta_shift_pairnn_tc0.json; ADAMI=$D/lobovsky_h300_limiter_delta_shift_adami_nn_tc0.json
Q55=cases/tank_drain/tank_drain_q55.json; GEAR=cases/gear_sump/gear_sump_collector.json
run() { local bin=$1 n=$2 rc; shift 2; "$bin" run "$@" --out "$out/$n.json" > "$out/$n.log" 2>&1; rc=$?; echo "$n exit $rc" | tee -a "$out/exit_codes.txt"; }
both() { # kind name case args...; kind csv: probe history or capture curve, frames: start/mid/end frames, all: both, none
  local kind=$1 n=$2 c=$3 l x p; shift 3
  for l in stored default; do
    x=(); p=(); [ $l = stored ] && p=(--neighbour-pool 0)
    case $kind in csv|all) x+=(--csv "$out/${n}_$l.csv") ;; esac
    case $kind in frames|all) x+=(--frames "$out/${n}_${l}_frames") ;; esac
    run "$BIN" "${n}_$l" "$c" "$@" "${x[@]}" "${p[@]}"
  done
}
for stage in "$@"; do case $stage in
  full) both none couette cases/couette/couette.json
        both none two_gears cases/two_body/two_gears.json
        both none hydrostatic cases/hydrostatic/tank_h40.json
        both all gear19_f32 $GEAR --fill-height 0.019 --precision f32 --guard-interval 50
        both all dam $TC0
        both frames tank $Q55 ;;
  adami) both all dam_adami $ADAMI --end-time 0.4 ;; # this scheme stops on the speed guard at 0.45 s (M1-017)
  flood) both frames flood cases/tank_drain/tank_drain_flood.json ;;
  cover) for c in $D/*.json; do n=$(basename $c .json); run "$BIN" "cover_$n" $c --end-time 0.02 --csv "$out/cover_$n.csv"; done
         for c in cases/gear_sump/*.json; do for f in 0.019 0.027; do n=$(basename $c .json)_${f#0.0}; run "$BIN" "cover_$n" $c --fill-height $f --end-time 0.005 --csv "$out/cover_$n.csv"; done; done
         for q in q70 q85; do run "$BIN" "cover_tank_drain_$q" cases/tank_drain/tank_drain_$q.json; done ;;
  base) run "$BASE" couette_base cases/couette/couette.json
        run "$BASE" two_gears_base cases/two_body/two_gears.json
        run "$BASE" tank_base $Q55 --frames "$out/tank_base_frames" ;;
esac; done
echo ALLDONE
