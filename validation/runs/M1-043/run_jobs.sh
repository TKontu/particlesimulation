#!/bin/bash
# M1-043 runner. Usage: gq run -c gpu.a2000#2:1GB ... -- run_jobs.sh <m1043-budget binary> <out_dir> <end_time_s|full> <threads> <case> ...
# One run at a time on the leased device. Writes <out_dir>/<case>/{track_t*.bin,pair_t*.bin,r.json,log,rc}; a stopped run has rc != 0.
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no lease: CUDA_VISIBLE_DEVICES is unset" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
BIN=$1 OUT=$2 END=$3 THREADS=$4; shift 4
HERE=$(cd "$(dirname "$0")" && pwd)
for c in "$@"; do
  o=$OUT/$c; mkdir -p "$o"
  { echo "start $(date -Is)"; sha256sum "$BIN" "$HERE/cases/$c.json" | sed 's/ .*\// /'; } > "$o/log"
  "$BIN" "$HERE/cases/$c.json" "$o" "$END" "$THREADS" >> "$o/log" 2>&1
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"
done
