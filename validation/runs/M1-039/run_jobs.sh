#!/bin/bash
# M1-039 runner (copy of M1-030 run_jobs.sh; the case directory is this one). Usage: gq run -c gpu.a2000#2:1GB ... -- run_jobs.sh <binary> <out_dir> <end_time_s|full> <case> ...
# One run at a time on the leased device. Writes <out_dir>/<case>/{p.csv,r.json,frames/,log,rc}; a run stopped by the speed guard has rc != 0.
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no lease: CUDA_VISIBLE_DEVICES is unset" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
BIN=$1 OUT=$2 END=$3; shift 3
HERE=$(cd "$(dirname "$0")" && pwd)
for c in "$@"; do
  o=$OUT/$c; mkdir -p "$o"; a=(); [ "$END" = full ] || a=(--end-time "$END")
  { echo "start $(date -Is)"; sha256sum "$BIN" "$HERE/cases/$c.json" | sed 's/ .*\// /'; } > "$o/log"
  "$BIN" run "$HERE/cases/$c.json" "${a[@]}" --out "$o/r.json" --csv "$o/p.csv" --frames "$o/frames" >> "$o/log" 2>&1
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"
done
