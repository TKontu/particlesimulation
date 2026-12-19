#!/bin/bash
# One leg of one Step 3 / Step 4 case of M1-035 at 2 mm (R26/A51, LLM-built). Plain shell: it starts no agent and no second leg.
#
#   step34_launch.sh [--dry-run] CASE look|3|5
#
#   look  0 to 0.30 s, then stop for the planner's look (RUNPLAN.md)
#   3     on to 3.0 s; calling it is the planner's GO after the look
#   5     on to 5.0 s; only for a run verdict.py calls not steady over 1-3 s, or 'noreturn' when 192 mL have not crossed by 3 s
#
# The same line again after a crash goes on from the newest saved state; a finished leg is left alone. --dry-run prints the commands,
# runs nothing and writes nothing. Exit: 0 done, 2 wrong call, 3 the leg before is missing, 4 wrong program or case, 5 the solver stopped
# the run (a result: back to the planner), 6 another launcher has this case, 7 wrong card, otherwise the code of the run.
set -u
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
R26=/work/particlesimulation/.agent-runs/R26
PROGRAM=$R26/M1-035-out/program                      # the program of base_2mm (601d43c), so base and tests share one revision
PROGRAM_SHA=4357995bbd3c6647ab625f5460bb495dbb5cf7472cfbab07005b0e979be849e2
ROOT=$R26/M1-035-step34
GQ=/work/gpuqueue/bin/gq
CASES="level_2mm noreturn_2mm housing_2mm width60_2mm width84_2mm length60_2mm length90_2mm"
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
usage() { sed -n '4,8p' "${BASH_SOURCE[0]}" >&2; echo "CASE: $CASES" >&2; exit 2; }
DRY=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; ROOT=${STEP34_DRY_ROOT:-$ROOT}; }   # another folder for dry runs only, to try the branches
[ $# -eq 2 ] || usage
N=$1 LEG=$2
case " $CASES " in *" $N "*) ;; *) usage ;; esac
case $LEG in
  look) END=0.3 EST=1h30m NOTE="0-0.3 s" ;;
  3)    END=3   EST=25h   NOTE="0.3-3 s" ;;
  5)    END=5   EST=27h   NOTE="3-5 s" ;;
  *) usage ;;
esac
CASE=$ROOT/cases/$N.json REC=$ROOT/$N.json

# Program and case must be the checked ones. A new level case needs its new line in step34_cases_sha256.txt first.
[ "$(sha256sum "$PROGRAM" 2>/dev/null | cut -d' ' -f1)" = $PROGRAM_SHA ] || { say "REFUSED: $PROGRAM is not $PROGRAM_SHA"; exit 4; }
want=$(awk -v f="$N.json" '$2 == f {print $1}' "$HERE/step34_cases_sha256.txt")
[ -n "$want" ] && [ "$(sha256sum "$CASE" 2>/dev/null | cut -d' ' -f1)" = "$want" ] || { say "REFUSED: $CASE is not the case of step34_cases_sha256.txt"; exit 4; }

if [ $DRY = 0 ]; then
  exec 9> "$ROOT/$N.lock"
  flock -n 9 || { say "REFUSED: another launcher has $N"; exit 6; }
fi
do_() { if [ $DRY = 1 ]; then printf 'DRY-RUN: '; printf '%q ' "$@"; echo; else "$@"; fi; }

# End time and stop reason of a record, "0" when there is none.
ended() { [ -s "$1" ] || { echo 0; return; }; python3 -I - "$1" <<'P'
import json, sys
s = json.load(open(sys.argv[1]))["scene"]
print(round(s["end_time_s"], 3), "stopped" if s["circulation"].get("stopped") else "")
P
}
read -r T STOPPED <<< "$(ended "$REC")"
[ -n "${T:-}" ] || { say "REFUSED: $REC cannot be read"; exit 4; }
ge() { awk "BEGIN {exit !($1 >= $2 - 0.001)}"; }
[ -z "${STOPPED:-}" ] || { say "$N: the solver stopped this run at $T s. That is a result: back to the planner, no second try."; exit 5; }

# A copy under another name keeps the record of each leg; verdict.py must not be given both.
keep() { [ -e "$ROOT/$1_$N.json" ] || do_ cp "$REC" "$ROOT/$1_$N.json"; }
if ge "$T" $END; then
  [ $LEG = look ] && [ ! -e "$ROOT/look_$N.json" ] && ! ge "$T" 3 && keep look
  say "$N: the record already ends at $T s, nothing to run"; exit 0
fi
missing() { say "$N: $1"; [ $DRY = 1 ] || exit 3; say "dry run goes on to show the command"; }
newest=$(ls "$ROOT/$N".state_*.bin 2>/dev/null | sort | tail -1)
case $LEG in
  3) ge "$T" 0.3 || missing "no 0.3 s record yet: run the leg 'look' first"; keep look ;;
  5) ge "$T" 3 || missing "no 3 s record yet: run the leg '3' first"; keep to3s
     # The states at 3 s would be rotated out by the next leg. Once only: after a crash the newest state is later than 3 s.
     [ -d "$ROOT/states_3s" ] && ls "$ROOT/states_3s/$N".state_*.bin >/dev/null 2>&1 || { do_ mkdir -p "$ROOT/states_3s"; do_ cp "${newest:-$ROOT/$N.state_<newest>.bin}" "$ROOT/states_3s/"; } ;;
esac
RESUME=()
if [ -n "$newest" ]; then RESUME=(--resume "$newest")
elif [ $LEG != look ]; then missing "no saved state to go on from"; RESUME=(--resume "$ROOT/$N.state_<newest>.bin"); fi

do_ mkdir -p "$ROOT/frames_${LEG}_$N"
say "$N: $NOTE, ${newest:+from $newest, }estimate $EST"
# gq gives one whole A2000. The inner shell refuses every card but 2 and 4: GPU 3 (paused), a 3090, or no lease at all (gq runs the
# command without one when its broker cannot be reached).
CMD=("$GQ" run -c gpu.a2000 -e "$EST" -n "M1-035 Step 3/4 $N $NOTE" --
  bash -c 'case "${CUDA_VISIBLE_DEVICES:-none}" in 2|4) exec "$@" ;; *) echo "REFUSED: card ${CUDA_VISIBLE_DEVICES:-none}"; exit 7 ;; esac' card
  "$PROGRAM" run "$CASE" --out "$REC" --save-every 0.05 --end-time "$END" --frames "$ROOT/frames_${LEG}_$N" "${RESUME[@]}")
if [ $DRY = 1 ]; then do_ "${CMD[@]}"; exit 0; fi
"${CMD[@]}" >> "$ROOT/run_$N.log" 2>&1
rc=$?
read -r T STOPPED <<< "$(ended "$REC")"
say "$N: gq run ended with $rc, the record ends at ${T:-?} s ${STOPPED:-}"
[ -z "${STOPPED:-}" ] || exit 5
ge "${T:-0}" $END || { say "no record of this leg: see $ROOT/run_$N.log"; [ $rc -ne 0 ] && exit $rc; exit 1; }
[ $LEG = look ] && { keep look; say "STOP for the planner's look (RUNPLAN.md): python3 -I validation/runs/M1-084/check.py $ROOT/look_$N.json"; }
exit $rc
