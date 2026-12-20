#!/bin/bash
# Which single option of the locked scheme moves still water, drops the thin film and raises the pressure at the plate (M1-118, steps 3 and 4): 25
# runs, one after the other, in one gq lease of 1 GB on GPU 2 or 4. No time is judged, so the card may be shared. RULES.md says how the answers are
# read. LLM-built (R26/A69), not expert-reviewed. Plain shell: it starts no agent. Called by the coordinator.
#
#   queue_option_switches.sh [--dry-run] OUT [PROGRAM TOOL]      OUT: a folder outside the repository that does not exist yet
#   queue_option_switches.sh [--dry-run] --go-on OUT             after a stop: makes the runs of OUT that are missing or were cut off, keeps the whole ones
#
# PROGRAM, TOOL: the release program and the tool of still_water/watch, both built from one commit without local changes. Without them both are built
# from this checkout, before the lease. --dry-run prints the commands and writes nothing. Whatever was run is judged, also after a stop.
# Exit: 0 every part has an answer (OUT/table.md), 1 a part cannot be told, 2 wrong call or OUT exists, 4 wrong program or case, 7 wrong card, no
# lease or OUT in use, otherwise the code of the step that failed (124 or 137: ended by the time limit of the whole).
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
ROOT=$(readlink -f "$HERE/../../../..")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
PY=(python3 "$HERE/option_switches.py")
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 INSIDE=0 GO_ON=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
[ "${1:-}" = --inside ] && { INSIDE=1; shift; }         # the part that holds the lease; only this script calls it
[ "${1:-}" = --go-on ] && { GO_ON=1; shift; }
{ [ $# -eq 1 ] || { [ $# -eq 3 ] && [ $GO_ON = 0 ]; }; } && [[ "$1" != -* ]] || { sed -n '6,14p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")
PROGRAM=${2:+$(readlink -m "$2")}
TOOL=${3:+$(readlink -m "$3")}

# Whatever ends this script also ends what it started: the lease must not outlive it.
KID=
stop() { trap - EXIT; [ -z "$KID" ] || { kill "$KID" 2>/dev/null; wait "$KID" 2>/dev/null; }; }
trap stop EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
# In the background, so that a signal to this script is acted on at once.
do_() {
  if [ $DRY = 1 ]; then printf '%q ' "$@"; echo; return 0; fi
  "$@" & KID=$!
  wait "$KID"; local rc=$?
  KID=
  return $rc
}
step() { do_ "$@"; local rc=$?; [ $rc -eq 0 ] || { say "STOP: exit $rc from: $*" >&2; exit $rc; }; }

if [ $INSIDE = 1 ]; then
  step "${PY[@]}" runs "$OUT"                           # refuses without a lease: gq runs the command without one when its broker cannot be reached
  exit 0
fi

unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
LIMIT=$("${PY[@]}" limit) || exit 4
LEASE=("$GQ" run -c gpu.a2000:1GB -e 3h30m -n "M1-118 option switches: film, jet, still water; no time judged, may share the card"
       -- timeout -k 60 "$LIMIT" bash "$SELF" --inside "$OUT")
TODO=all
if [ $GO_ON = 1 ]; then
  [ -f "$OUT/run.json" ] || { say "REFUSED: $OUT holds no series to go on with" >&2; exit 2; }
  TODO=$("${PY[@]}" left "$OUT") || exit 2
  say "still to run: ${TODO:-none}"
else
  [ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over (--go-on goes on with it)" >&2; exit 2; }
  [ $DRY = 0 ] || echo "# on the host, before the lease"
  if [ -z "$PROGRAM" ]; then
    [ $DRY = 1 ] || [ -z "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ] || { say "REFUSED: $ROOT has uncommitted changes" >&2; exit 4; }
    BUILD=("$GQ" run -c cpu:4 -e 10m -n "M1-118 option switches: release build" -- cargo build --release --locked -j 4 --manifest-path)
    step "${BUILD[@]}" "$ROOT/Cargo.toml" --target-dir "$ROOT/target"
    step "${BUILD[@]}" "$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml" --target-dir "$ROOT/target/still_water"
    PROGRAM=$ROOT/target/release/particlesimulation TOOL=$ROOT/target/still_water/release/m1118-still-water
  fi
  step "${PY[@]}" prepare "$PROGRAM" "$TOOL" "$OUT"
  if [ $DRY = 1 ]; then
    echo "# what that command does"
    "${PY[@]}" prepare "$PROGRAM" "$TOOL" "$OUT" --dry-run
  fi
fi
RAN=0
if [ $DRY = 1 ]; then
  echo "# one lease for all runs"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives; with --go-on only those that are not whole"
  "${PY[@]}" runs "$OUT" --dry-run
  echo "# on the host, after the lease"
elif [ -n "$TODO" ]; then
  say "queueing for 1 GB of an RTX A2000; log: $OUT/card.log"
  do_ "${LEASE[@]}" >> "$OUT/card.log" 2>&1; RAN=$?
  [ $RAN -eq 0 ] && say "the runs are done, the lease is given back" || say "STOP: exit $RAN from the lease; what was run is judged. Go on with: $SELF --go-on $OUT"
fi
do_ "${PY[@]}" judge "$OUT"; RC=$?
[ $DRY = 1 ] || say "done, answer $RC; table: $OUT/table.md"
[ $RAN -eq 0 ] || exit $RAN
exit $RC
