#!/bin/bash
# M1-009 remaining runs after DEPARTURES.md item 1, under a gq lease. usage: bash run_rest.sh <out_dir>
set -u
cd "$(dirname "$0")/../../.."
out=$1
go() { local n=dp$1_fill$2_m$3 sp=dp$1 f=$2; shift 3
  target/release/particlesimulation run cases/gear_sump/gear_sump_long_$sp.json --fill-height 0.0$f "$@" --out "$out/$n.json" --csv "$out/$n.csv" > "$out/$n.log" 2>&1
  echo "$n exit $?" | tee -a "$out/exit_codes.txt"; }
go 1 19 2 --end-time 6.131864
go 1 27 2 --end-time 6.131864
go 075 27 1 --end-time 6.131858 --frames "$out/frames_dp075_fill27_m1"
echo ALLDONE
