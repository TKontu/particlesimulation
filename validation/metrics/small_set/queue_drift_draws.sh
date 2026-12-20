#!/bin/bash
# Spread of the rounding drift of the small set (M1-118): splash_4mm eight times from its first saved state, each with the particles in another
# random order in memory, in one gq lease of 1 GB on GPU 2 or 4. No time is judged, so the card may be shared. LLM-built (R26/A64), not
# expert-reviewed. Plain shell: it starts no agent. Called once, by the coordinator.
#
#   queue_drift_draws.sh [--dry-run] OUT [DRIFT]      OUT: a folder outside the repository that does not exist yet
#
# DRIFT: the earlier run of run.py drift whose program, case and start state are used (default: that of the first run). It is only read.
# --dry-run prints the commands and writes nothing. Exit: 0 the spread is told (OUT/table.md), 1 it cannot be told, 2 wrong call or OUT exists,
# 4 wrong program, case or state, 7 wrong card or no lease, otherwise the code of the step that failed (124 or 137: ended after 100 minutes).
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
DRAWS=(python3 "$HERE/drift_draws.py")
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 INSIDE=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
[ "${1:-}" = --inside ] && { INSIDE=1; shift; }         # the part that holds the lease; only this script calls it
[ $# -ge 1 ] && [ $# -le 2 ] && [[ "$1" != -* ]] || { sed -n '6,11p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")
DRIFT=$(readlink -m "${2:-/work/particlesimulation-data/validation/runs/M1-118/first_run/drift}")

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
step() { do_ "$@"; local rc=$?; [ $rc -eq 0 ] || { say "STOP: exit $rc from: $*"; exit $rc; }; }

if [ $INSIDE = 1 ]; then
  step "${DRAWS[@]}" runs "$OUT"                        # refuses without a lease: gq runs the command without one when its broker cannot be reached
  exit 0
fi

unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
LEASE=("$GQ" run -c gpu.a2000:1GB -e 60m -n "M1-118 rounding spread: eight 4 mm splash runs, no time judged, may share the card"
       -- timeout -k 60 100m bash "$SELF" --inside "$OUT")
[ $DRY = 0 ] || echo "# on the host, before the lease"
step "${DRAWS[@]}" prepare "$DRIFT" "$OUT"
if [ $DRY = 1 ]; then
  echo "# what that command does"
  "${DRAWS[@]}" prepare "$DRIFT" "$OUT" --dry-run
  echo "# one lease for the eight runs"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives"
  "${DRAWS[@]}" runs "$OUT" --dry-run
  echo "# on the host, after the lease"
else
  say "queueing for 1 GB of an RTX A2000; log: $OUT/card.log"
  step "${LEASE[@]}" > "$OUT/card.log" 2>&1
  say "the runs are done, the lease is given back"
fi
do_ "${DRAWS[@]}" judge "$OUT"; RC=$?
[ $DRY = 1 ] || say "done, answer $RC; table: $OUT/table.md"
exit $RC
