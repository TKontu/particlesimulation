#!/bin/bash
# M1-041 runner. Usage: gq run -c gpu.a2000#2:1GB ... -- run_jobs.sh <m1041-dump binary> <out_dir> <state_from_s> <end_time_s|full> <case> ...
# One run at a time on the leased device. Writes <out_dir>/<case>/{p.csv,r.json,frames/,state_t*.bin,log,rc}; a stopped run has rc != 0.
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no lease: CUDA_VISIBLE_DEVICES is unset" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
BIN=$1 OUT=$2 FROM=$3 END=$4; shift 4
HERE=$(cd "$(dirname "$0")" && pwd)
for c in "$@"; do
  o=$OUT/$c; mkdir -p "$o"; a=(); [ "$END" = full ] || a=("$END")
  { echo "start $(date -Is)"; sha256sum "$BIN" "$HERE/cases/$c.json" | sed 's/ .*\// /'; } > "$o/log"
  "$BIN" "$HERE/cases/$c.json" "$o" "$FROM" "${a[@]}" >> "$o/log" 2>&1
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"
done
