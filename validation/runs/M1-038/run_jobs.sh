#!/bin/bash
# M1-038 runner. usage: gq run -c gpu.a2000#2:1GB ... -- run_jobs.sh <leased index> <binary> <out_dir> <end_time_s> <case>:<fill mm> ...
# One run at a time. Writes <out_dir>/<case>_fill<mm>/{r.json,p.csv,frames/,log,rc}. rc 1 is also the failed end check.
[ -n "$CUDA_VISIBLE_DEVICES" ] && [ "$CUDA_VISIBLE_DEVICES" = "$1" ] || { echo "refusing to start: CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}, expected $1" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
BIN=$2 OUT=$3 END=$4; shift 4
HERE=$(cd "$(dirname "$0")" && pwd)
for j in "$@"; do
  c=${j%%:*} f=${j##*:} o=$OUT/${c}_fill$f; mkdir -p "$o"
  { echo "start $(date -Is)"; sha256sum "$BIN" "$HERE/cases/$c.json" | sed 's/ .*\// /'; } > "$o/log"
  "$BIN" run "$HERE/cases/$c.json" --fill-height "0.0$f" --end-time "$END" --out "$o/r.json" --csv "$o/p.csv" --frames "$o/frames" >> "$o/log" 2>&1
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"
done
