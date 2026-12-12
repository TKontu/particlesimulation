#!/bin/bash
# M1-021 runner. Usage: run_jobs.sh <binary> <out_dir> <parallel> <case>[:<tag>] ...
# Runs cases/<case>.json on the leased device (CUDA_VISIBLE_DEVICES set by gq), at most <parallel> at a time.
# Writes <out_dir>/<case>[_<tag>].{csv,json,log,rc}; a run stopped by the speed guard has rc != 0 and no json.
export BIN=$1 OUT=$2; N=$3; shift 3
export HERE=$(cd "$(dirname "$0")" && pwd) CUDA_DEVICE_ORDER=PCI_BUS_ID
mkdir -p "$OUT"
one() {
  c=${1%%:*}; t=${1#"$c"}; o=$OUT/$c${t/:/_}
  { echo "start $(date -Is) CUDA_VISIBLE_DEVICES=$CUDA_VISIBLE_DEVICES"; sha256sum "$BIN"; } > "$o.log"
  "$BIN" run "$HERE/cases/$c.json" --out "$o.json" --csv "$o.csv" >> "$o.log" 2>&1
  echo $? > "$o.rc"; echo "end $(date -Is)" >> "$o.log"
}
export -f one
printf '%s\n' "$@" | xargs -P "$N" -I{} bash -c 'one {}'
