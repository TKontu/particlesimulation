#!/bin/bash
# M1-018 live runs: base 5c24579 against head. Run under a gq lease (gpu.3090#1) with CUDA_DEVICE_ORDER=PCI_BUS_ID.
# usage: BASE=<base binary> HEAD=<head binary> bash run_all.sh   (about 20 min)
set -u
cd "$(dirname "$0")/../../.."
O=validation/runs/M1-018; R=$O/records; B=$O/bench
run() { local v=$1 n=$2; shift 2; local bin=$BASE; [ $v = head ] && bin=$HEAD; $bin run "$@" --out $n.json > $n.log 2>&1; echo "$v $n exit $?"; }
for v in base head; do
  run $v $R/${v}_two_gears cases/two_body/two_gears.json
  run $v $R/${v}_couette cases/couette/couette.json
  run $v $R/${v}_gear_sump cases/gear_sump/gear_sump.json
done
run head $R/head_two_gears_pooled cases/two_body/two_gears.json --neighbour-pool 128
run head $R/head_two_gears_near $O/two_gears_near.json
mkdir -p $B/out
for r in 1 2 3; do for c in 61k 1p5m near_1p5m; do for s in off on; do for v in base head; do
  t=0.0008; [ $c = 61k ] && t=0.01
  run $v $B/out/r${r}_${v}_${c}_$s $B/${c}_$s.json --end-time $t --neighbour-pool 128
done; done; done; done
echo ALLDONE
