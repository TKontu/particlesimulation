#!/bin/bash
# The rest of the small set with the central viscosity form (M1-118, R26/A79, LLM-built, not expert-reviewed): 36 runs in four gq leases of 1 GB, one
# after the other, on GPU 2 or 4. No time is judged, so the card may be shared. Plain shell: it starts no agent. The coordinator calls it. Rules and
# words: RULES.md beside it.
#
#   run_central_set.sh [--dry-run] OUT [FIRST]     OUT: a folder outside the repository that does not exist yet
#   run_central_set.sh [--dry-run] --go-on OUT     after a stop: makes every run of OUT that is not whole, keeps the whole ones, judges again
#
# FIRST: the folder of the first check (default: central_viscosity/run1). Its program is used, nothing is built. --dry-run prints the commands and
# writes nothing.
# Exit: 0 ready for the scheme, 10 not ready, 11 cannot be told (OUT/table.md says why). No word: 5 a run or a lease failed (go on with --go-on), 6 the
# judge failed, 2 wrong call or OUT exists, 4 wrong program, case or start state, 7 no lease, wrong card or OUT in use, 130 or 143 ended from outside.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
PY=(python3 "$(dirname "$SELF")/central_set.py")
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 INSIDE=0 GO_ON=0
[ "${1:-}" = --dry-run ] && { DRY=1; export PYTHONDONTWRITEBYTECODE=1; shift; }
[ "${1:-}" = --inside ] && { INSIDE=1; shift; }         # the part that holds a lease; only this script calls it
[ "${1:-}" = --go-on ] && { GO_ON=1; shift; }
{ [ $# -eq 1 ] || { [ $# -eq 2 ] && [ $GO_ON = 0 ]; }; } && [[ "$1" != -* ]] && [ -n "$1" ] || { sed -n '6,14p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")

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
  do_ "${PY[@]}" runs "$OUT" "$2"                       # refuses without a lease: gq runs the command without one when its broker cannot be reached
  exit $?
fi

FIRST=$(readlink -m "${2:-/work/particlesimulation-data/validation/runs/M1-118/central_viscosity/run1}")
unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
if [ $GO_ON = 0 ]; then
  do_ "${PY[@]}" prepare "$FIRST" "$OUT" || exit $?
  [ $DRY = 0 ] || { echo "# what that command does"; "${PY[@]}" prepare "$FIRST" "$OUT" --dry-run || exit $?; }
fi
BROKE=0
for PART in 1 2 3 4; do
  SAID=$("${PY[@]}" lease $PART) || exit 6
  read -r EST LIMIT NOTE <<< "$SAID"
  LEASE=("$GQ" run -c gpu.a2000:1GB -e "$EST" -n "$NOTE" -- timeout -k 60 "$LIMIT" bash "$SELF" --inside "$OUT" $PART)
  if [ $DRY = 1 ]; then
    echo "# lease $PART; what it runs, with the card gq gives (with --go-on only what is not whole)"
    do_ "${LEASE[@]}"
    "${PY[@]}" runs "$OUT" $PART --dry-run || exit $?
    continue
  fi
  TODO=$("${PY[@]}" left "$OUT" $PART) || exit $?
  [ -n "$TODO" ] || continue
  say "part $PART: $(wc -l <<< "$TODO") runs to make; queueing for 1 GB of an RTX A2000; log: $OUT/card.log"
  do_ "${LEASE[@]}" >> "$OUT/card.log" 2>&1; RC=$?
  case $RC in
    0) say "part $PART has run, its lease is given back" ;;
    4|7) say "STOP: refused with $RC: $(tail -1 "$OUT/card.log")"; exit $RC ;;
    *) say "part $PART ended with $RC: no word; go on with: $SELF --go-on $OUT"; BROKE=1 ;;
  esac
done
[ $DRY = 0 ] || echo "# on the host, after the last lease"
do_ "${PY[@]}" judge "$OUT"; RC=$?
[ $DRY = 0 ] || exit 0
case $RC in
  0|10|11) [ -s "$OUT/result.json" ] || RC=6; [ $BROKE = 0 ] || RC=5 ;;
  2|4|5|7) ;;
  *) RC=6 ;;                                            # the judge crashed or was ended: never the code of a word
esac
say "done with $RC; table: $OUT/table.md"
exit $RC
