#!/bin/bash
# M1-014 step 3 measurements. Run under a gq lease with BIN_DIR as in ../bench.sh (variants base, final_stored and
# final_pooled; final_pooled = final_stored plus --neighbour-pool 128). usage: run_all.sh <out_dir>
cd "$(dirname "$0")/../../../.."
S=validation/runs/M1-014/step3; out=$1; mkdir -p $out/above_cap
run() { local v=$1 c=$2 t=$3; shift 3; $BIN_DIR/$v/particlesimulation run $S/$c.json --end-time $t --out $out/above_cap/${v}_$c.json --csv $out/above_cap/${v}_$c.csv "$@" > $out/above_cap/${v}_$c.log 2>&1; echo "$v $c exit $?"; }
run base dam_target_3p6m 0.005          # refused: ListTooLarge
run final_pooled dam_target_3p6m 0.005
run final_pooled dam_target_10m 0.00136
bash validation/runs/M1-014/bench.sh $out/final_vs_base 2 base final_stored final_pooled
echo ALLDONE
