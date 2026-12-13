#!/bin/bash
# M1-055 runner (M1-052 run_jobs.sh; old cases are read from there). Usage: gq run -c gpu.a2000#2:1GB ... -- run_jobs.sh <leased index> <bin dir> <out_dir> <job> ...
# Jobs: jet:<case>:<end_time_s|full> and gear:<case>:<fill mm>:<end_time_s>. One run at a time. Writes <out_dir>/<job with _>/{...,log,rc}.
# A stopped run has rc != 0 and is not repeated; a finished one (rc exists) is skipped. For the gear rc 1 is also the failed end check.
[ -n "$CUDA_VISIBLE_DEVICES" ] && [ "$CUDA_VISIBLE_DEVICES" = "$1" ] || { echo "refusing to start: CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}, expected $1" >&2; exit 3; }
export CUDA_DEVICE_ORDER=PCI_BUS_ID
BIN=$2 OUT=$3; shift 3
HERE=$(cd "$(dirname "$0")" && pwd)
for j in "$@"; do
  IFS=: read -r kind c x y <<< "$j"; o=$OUT/${j//:/_}; case=$HERE/cases/$c.json; [ -e "$case" ] || case=$HERE/../M1-052/cases/$c.json
  [ -e "$o/rc" ] && continue
  mkdir -p "$o"; { echo "start $(date -Is)"; sha256sum "$BIN"/* "$case" | sed 's/ .*\// /'; } > "$o/log"
  if [ "$kind" = jet ]; then "$BIN/m1052-watch" "$case" "$o" "$x" >> "$o/log" 2>&1
  else "$BIN/particlesimulation" run "$case" --fill-height "0.0$x" --end-time "$y" --out "$o/r.json" --csv "$o/p.csv" --frames "$o/frames" >> "$o/log" 2>&1; fi
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"
done
