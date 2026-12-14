#!/bin/bash
# M1-092 runner (LLM-built). Usage: gq run -c gpu.a2000#4:2GB ... -- on_gpu.sh run_jobs.sh <bin dir> <out dir> <job> [job ...]
# Jobs: watch:<case> (jet, full length, tool of M1-087/make_tools.py), run:<case> (the command line; the ring exits 1, its steady check is not used).
# Writes <out dir>/<case>/{r.json,log,rc,...}; a job that has an rc is never repeated.
[ -n "$CUDA_VISIBLE_DEVICES" ] || { echo "no card given: start this under a gq lease" >&2; exit 3; }
BIN=$1 OUT=$2 HERE=$(cd "$(dirname "$0")" && pwd)
shift 2
for job in "$@"; do
  c=${job#*:}; o=$OUT/$c; case=$HERE/cases/$c.json
  [ -e "$o/rc" ] && { echo "$job was run already"; continue; }
  mkdir -p "$o"; { echo "start $(date -Is)"; sha256sum "$BIN"/* "$case" | sed 's/ .*\// /'; } > "$o/log"
  case $job in
    watch:*) "$BIN/m1087-watch" "$case" "$o" full >> "$o/log" 2>&1 ;;
    run:*) "$BIN/particlesimulation" run "$case" --out "$o/r.json" >> "$o/log" 2>&1 ;;
  esac
  echo $? > "$o/rc"; echo "end $(date -Is)" >> "$o/log"; echo "$job rc $(cat "$o/rc")"; tail -2 "$o/log"
done
