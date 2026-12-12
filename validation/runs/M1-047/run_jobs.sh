#!/bin/bash
# M1-047 runner. Usage: gq run -c gpu.a2000#2:1GB ... -- run_jobs.sh <jet|dam> <binary> <out_dir> <end_time_s|full> <case> ...
# jet: m1047-budget with 4 threads; dam: m1041-dump. One run at a time on the leased device. Writes <out_dir>/<case>/{...,r.json,log,rc}; a stopped run has rc != 0.
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no lease: CUDA_VISIBLE_DEVICES is unset" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
KIND=$1 BIN=$2 OUT=$3 END=$4; shift 4
HERE=$(cd "$(dirname "$0")" && pwd)
for c in "$@"; do
  o=$OUT/$c; case=$HERE/$KIND/cases/$c.json; mkdir -p "$o"
  { echo "start $(date -Is)"; sha256sum "$BIN" "$case" | sed 's/ .*\// /'; } > "$o/log"
  if [ "$KIND" = jet ]; then "$BIN" "$case" "$o" "$END" 4 >> "$o/log" 2>&1
  elif [ "$END" = full ]; then "$BIN" "$case" "$o" 0 >> "$o/log" 2>&1
  else "$BIN" "$case" "$o" 0 "$END" >> "$o/log" 2>&1; fi
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"
done
