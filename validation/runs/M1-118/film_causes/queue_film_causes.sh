#!/bin/bash
# Do combined options, the spacing or the growth of small waves make the thin film come off (M1-118, step 4)? 123 runs and at most two more, one after
# the other, in one gq lease of 1 GB on GPU 2 or 4. No time is judged, so the card may be shared. RULES.md says how the answers are read.
# LLM-built (R26/A71), not expert-reviewed. Plain shell: it starts no agent. Called by the coordinator.
#
#   queue_film_causes.sh [--dry-run] OUT [PROGRAM]      OUT: a folder outside the repository that does not exist yet
#   queue_film_causes.sh [--dry-run] --go-on OUT        after a stop: makes the runs of OUT that are missing or were cut off, keeps the whole ones
#
# PROGRAM: the release program of series 2 (the default), checked against the run.json beside it. Nothing is built. --dry-run prints the commands and
# writes nothing. Whatever was run is judged, also after a stop.
# Exit: 0 at least one part names a cause (OUT/table.md), 1 none can be told, 2 wrong call or OUT exists, 4 wrong program or case, 7 wrong card, no
# lease or OUT in use, otherwise the code of the step that failed (124 or 137: ended by the time limit of the whole).
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
PY=(python3 "$HERE/film_causes.py")
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 INSIDE=0 GO_ON=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
[ "${1:-}" = --inside ] && { INSIDE=1; shift; }         # the part that holds the lease; only this script calls it
[ "${1:-}" = --go-on ] && { GO_ON=1; shift; }
{ [ $# -eq 1 ] || { [ $# -eq 2 ] && [ $GO_ON = 0 ]; }; } && [[ "$1" != -* ]] || { sed -n '6,14p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")
PROGRAM=$(readlink -m "${2:-/work/particlesimulation-data/validation/runs/M1-118/option_switches/program}")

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

if [ $INSIDE = 1 ]; then
  do_ "${PY[@]}" runs "$OUT"                            # refuses without a lease: gq runs the command without one when its broker cannot be reached
  exit $?
fi

unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
LIMIT=$("${PY[@]}" limit) || exit 4
LEASE=("$GQ" run -c gpu.a2000:1GB -e 5h -n "M1-118 film causes: thin film, combinations, spacing, growth; no time judged, may share the card"
       -- timeout -k 60 "$LIMIT" bash "$SELF" --inside "$OUT")
if [ $GO_ON = 0 ]; then
  do_ "${PY[@]}" prepare "$PROGRAM" "$OUT" || exit $?
  [ $DRY = 0 ] || { echo "# what that command does"; "${PY[@]}" prepare "$PROGRAM" "$OUT" --dry-run || exit $?; }
fi
RAN=0
if [ $DRY = 1 ]; then
  echo "# one lease for all runs"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives; with --go-on only those that are not whole"
  "${PY[@]}" runs "$OUT" --dry-run || exit $?
  echo "# on the host, after the lease"
else
  TODO=$("${PY[@]}" left "$OUT") || exit 2
  if [ -n "$TODO" ]; then
    say "$(wc -l <<< "$TODO") runs to make; queueing for 1 GB of an RTX A2000; log: $OUT/card.log"
    do_ "${LEASE[@]}" >> "$OUT/card.log" 2>&1; RAN=$?
    [ $RAN -eq 0 ] && say "the runs are done, the lease is given back" || say "STOP: exit $RAN from the lease; what was run is judged. Go on with: $SELF --go-on $OUT"
  fi
fi
do_ "${PY[@]}" judge "$OUT"; RC=$?
[ $DRY = 1 ] || say "done, answer $RC; table: $OUT/table.md"
[ $RAN -eq 0 ] || exit $RAN
exit $RC
