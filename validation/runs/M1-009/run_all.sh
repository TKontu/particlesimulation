#!/bin/bash
# M1-009 full runs, one at a time on one device, under a gq lease. usage: bash run_all.sh <out_dir>
set -u
cd "$(dirname "$0")/../../.."
out=$1; mkdir -p "$out"
for m in 1 2 3; do for sp in dp1 dp075; do for f in 19 27; do
  n=${sp}_fill${f}_m$m; e=(6.131858 6.131864 6.131870); fr=(); [ $m = 1 ] && fr=(--frames "$out/frames_$n")
  target/release/particlesimulation run cases/gear_sump/gear_sump_long_$sp.json --fill-height 0.0$f --end-time ${e[$((m-1))]} \
    --out "$out/$n.json" --csv "$out/$n.csv" "${fr[@]}" > "$out/$n.log" 2>&1
  echo "$n exit $?" | tee -a "$out/exit_codes.txt"
done; done; done
echo ALLDONE
