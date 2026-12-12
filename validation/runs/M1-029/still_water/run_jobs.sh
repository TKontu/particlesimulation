#!/bin/bash
# M1-029 runner. Usage (under a gq lease): run_jobs.sh <binary> <out_dir> <parallel> <case.json> ...
# Writes <out_dir>/<case>.{csv,json,log,rc} and <case>_frames/. Refuses to start without the device set by the lease.
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "CUDA_VISIBLE_DEVICES is unset: no gq lease, not starting" >&2; exit 2; }
export BIN=$1 OUT=$2 CUDA_DEVICE_ORDER=PCI_BUS_ID; N=$3; shift 3
mkdir -p "$OUT"
one() {
  o=$OUT/$(basename "$1" .json)
  { echo "start $(date -Is) CUDA_VISIBLE_DEVICES=$CUDA_VISIBLE_DEVICES"; sha256sum "$BIN" "$1"; } > "$o.log"
  "$BIN" run "$1" --out "$o.json" --csv "$o.csv" --frames "${o}_frames" >> "$o.log" 2>&1
  rc=$?; echo $rc > "$o.rc"; echo "end $(date -Is)" >> "$o.log"; return $rc
}
export -f one
printf '%s\n' "$@" | xargs -P "$N" -I{} bash -c 'one {}'
