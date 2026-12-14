#!/bin/bash
# M1-087 runner (LLM-built). Usage: gq run -c gpu.a2000#4:2GB ... -- on_gpu.sh run_jobs.sh <bin dir> <out dir> <job> [job ...]
# Jobs: run:<case> (the command line), watch:<case> (jet, full length), still:<case>, cost:<case>:<end_time_s> (the command line, shortened).
# Writes <out dir>/<job>/{r.json,log,rc}; a job that has an rc is never repeated. The ring exits 1 (its steady check is not used).
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no card given: start this under a gq lease" >&2; exit 3; }
BIN=$1 OUT=$2 HERE=$(cd "$(dirname "$0")" && pwd)
shift 2
for job in "$@"; do
  IFS=: read -r kind c x <<< "$job"
  o=$OUT/${job//:/_}
  [ -e "$o/rc" ] && { echo "$job was run already"; continue; }
  for d in "$HERE" "$HERE/../M1-080" "$HERE/../M1-052"; do case=$d/cases/$c.json; [ -e "$case" ] && break; done
  mkdir -p "$o"; { echo "start $(date -Is)"; sha256sum "$BIN"/* "$case" | sed 's/ .*\// /'; } > "$o/log"
  case $kind in
    run) "$BIN/particlesimulation" run "$case" --out "$o/r.json" >> "$o/log" 2>&1 ;;
    cost) "$BIN/particlesimulation" run "$case" --end-time "$x" --out "$o/r.json" --csv "$o/p.csv" >> "$o/log" 2>&1 ;;
    watch) "$BIN/m1087-watch" "$case" "$o" full >> "$o/log" 2>&1 ;;
    still) "$BIN/m1087-still" "$case" "$o" >> "$o/log" 2>&1 ;;
  esac
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"; echo "$job rc $(cat "$o/rc")"; tail -2 "$o/log"
done
