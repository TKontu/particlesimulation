#!/bin/bash
# M1-096 runner (LLM-built).
# Usage: gq run -c gpu.a2000:2GB ... -- ./validation/runs/M1-096/on_gpu.sh ./validation/runs/M1-096/run_jobs.sh <bin_dir> <out_dir> <rev> <job> [job...]
# Jobs:
#   cli:<case>            -> particlesimulation run
#   watch:<case>:<states> -> m1083-watch
#   fall:<case>           -> m1093-fall
set -u
[ -n "${CUDA_VISIBLE_DEVICES:-}" ] || { echo "no card given: start this under a gq lease" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
BIN=$1 OUT=$2 REV=$3 HERE=$(cd "$(dirname "$0")" && pwd)
shift 3
for job in "$@"; do
  IFS=: read -r kind c states <<< "$job"
  name="${kind}_${c}"
  o="$OUT/$name"
  [ -e "$o/rc" ] && { echo "$name was run already"; continue; }
  case_file="$HERE/cases/$c.json"
  [ -e "$case_file" ] || { echo "missing case $case_file" >&2; exit 2; }
  mkdir -p "$o"
  { echo "start $(date -Is)"; sha256sum "$case_file" | sed 's/ .*\// /'; } > "$o/log"
  case "$kind" in
    cli)   "$BIN/particlesimulation" run "$case_file" --out "$o/r.json" >> "$o/log" 2>&1 ;;
    watch) "$BIN/m1083-watch" "$case_file" "$o" "${states:-20}" >> "$o/log" 2>&1 ;;
    fall)  "$BIN/m1093-fall" "$case_file" "$o" "$REV" >> "$o/log" 2>&1 ;;
    *)     echo "unknown kind $kind" >&2; exit 2 ;;
  esac
  rc=$?
  echo "$rc" > "$o/rc"
  echo "end $(date -Is) rc=$rc" >> "$o/log"
  tail -5 "$o/log"
done
exit 0
