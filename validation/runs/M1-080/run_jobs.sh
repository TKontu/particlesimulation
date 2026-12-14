#!/bin/bash
# M1-080 runner (LLM-built). Usage: gq run -c gpu.a2000#2:2GB ... -- on_gpu.sh run_jobs.sh <bin dir> <out dir> <job>
# One job per call, so one lease per run. Jobs: run:<case> (the command line), watch:<case> (M1-052 tool, full length), cost:<case file>:<end_time_s> (the command
# line, shortened). Writes <out dir>/<job>/{r.json,log,rc}; a job that has an rc is never repeated. The ring exits 1 (its steady check is not used).
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no card given: start this under a gq lease" >&2; exit 3; }
BIN=$1 OUT=$2 HERE=$(cd "$(dirname "$0")" && pwd)
IFS=: read -r kind c x <<< "$3"
name=${3//:/_}; name=${name//\//.}; o=$OUT/$name
[ -e "$o/rc" ] && { echo "$name was run already"; exit 4; }
case=$HERE/cases/$c.json; [ -e "$case" ] || case=$HERE/../M1-052/cases/$c.json
mkdir -p "$o"; { echo "start $(date -Is)"; sha256sum "$BIN"/* "$case" | sed 's/ .*\// /'; } > "$o/log"
case $kind in
  run) "$BIN/particlesimulation" run "$case" --out "$o/r.json" >> "$o/log" 2>&1 ;;
  cost) "$BIN/particlesimulation" run "$case" --end-time "$x" --out "$o/r.json" --csv "$o/p.csv" >> "$o/log" 2>&1 ;;
  watch) "$BIN/m1052-watch" "$case" "$o" full >> "$o/log" 2>&1 ;;
esac
echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"; tail -3 "$o/log"
