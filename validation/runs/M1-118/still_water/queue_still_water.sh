#!/bin/bash
# Which option of the locked scheme keeps the still water of tank_h40 in motion (M1-118, step 3): twelve runs, one after the other, in one gq lease
# of 1 GB on GPU 2 or 4. No time is judged, so the card may be shared. RULES.md says how the answer is read. LLM-built (R26/A66), not
# expert-reviewed. Plain shell: it starts no agent. Called once, by the coordinator.
#
#   queue_still_water.sh [--dry-run] OUT [BIN]      OUT: a folder outside the repository that does not exist yet
#
# BIN: the tool of the folder watch, built from a commit without local changes. Without it the tool is built from this checkout, before the lease.
# --dry-run prints the commands and writes nothing. Exit: 0 an option is named or it is more than one (OUT/table.md), 1 it cannot be told, 2 wrong
# call or OUT exists, 4 wrong tool or case, 7 wrong card or no lease, otherwise the code of the step that failed (124 or 137: ended after 100 minutes).
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
ROOT=$(readlink -f "$HERE/../../../..")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
STILL=(python3 "$HERE/still_water.py")
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 INSIDE=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
[ "${1:-}" = --inside ] && { INSIDE=1; shift; }         # the part that holds the lease; only this script calls it
[ $# -ge 1 ] && [ $# -le 2 ] && [[ "$1" != -* ]] || { sed -n '6,10p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")
BIN=${2:+$(readlink -m "$2")}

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
  step "${STILL[@]}" runs "$OUT"                        # refuses without a lease: gq runs the command without one when its broker cannot be reached
  exit 0
fi

unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over" >&2; exit 2; }
LEASE=("$GQ" run -c gpu.a2000:1GB -e 50m -n "M1-118 still water: twelve runs of tank_h40, no time judged, may share the card"
       -- timeout -k 60 100m bash "$SELF" --inside "$OUT")
[ $DRY = 0 ] || echo "# on the host, before the lease"
if [ -z "$BIN" ]; then
  [ $DRY = 1 ] || [ -z "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ] || { say "REFUSED: $ROOT has uncommitted changes" >&2; exit 4; }
  step "$GQ" run -c cpu:4 -e 5m -n "M1-118 still water: build of the tool" -- cargo build --release --locked --manifest-path "$HERE/watch/Cargo.toml" --target-dir "$ROOT/target/still_water"
  BIN=$ROOT/target/still_water/release/m1118-still-water
fi
step "${STILL[@]}" prepare "$BIN" "$OUT"
if [ $DRY = 1 ]; then
  echo "# what that command does"
  "${STILL[@]}" prepare "$BIN" "$OUT" --dry-run
  echo "# one lease for the twelve runs"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives"
  "${STILL[@]}" runs "$OUT" --dry-run
  echo "# on the host, after the lease"
else
  say "queueing for 1 GB of an RTX A2000; log: $OUT/card.log"
  step "${LEASE[@]}" > "$OUT/card.log" 2>&1
  say "the runs are done, the lease is given back"
fi
do_ "${STILL[@]}" judge "$OUT"; RC=$?
[ $DRY = 1 ] || say "done, answer $RC; table: $OUT/table.md"
exit $RC
