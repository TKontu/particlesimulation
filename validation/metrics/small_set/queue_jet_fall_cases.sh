#!/bin/bash
# The steady jet and the falling cubes, jet_032 and fall_4mm of the small set (M1-118, build step 5), with one program, on one RTX A2000 in one gq lease.
# LLM-built (R26/A62), not expert-reviewed. Plain shell: it starts no agent. Called by the coordinator.
#
#   queue_jet_fall_cases.sh [--dry-run] OUT [BIN]      OUT: a folder outside the repository that does not exist yet
#
# BIN: a release program built from a commit without local changes. Without it the program is built from this checkout, before the lease.
# --dry-run prints the commands and writes nothing. Exit: 0 all ran and nothing new is wrong, 1 all ran but a figure or a run is bad (see the
# table), 2 wrong call or OUT exists, 4 wrong program or case, 7 wrong card or no lease, otherwise the code of the step that failed.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
ROOT=$(readlink -f "$HERE/../../..")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
RUN=(python3 "$HERE/run.py")
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 INSIDE=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
[ "${1:-}" = --inside ] && { INSIDE=1; shift; }         # the part that holds the lease; only this script calls it
[ $# -ge 1 ] && [ $# -le 2 ] && [[ "$1" != -* ]] || { sed -n '5,9p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")
BIN=${2:+$(readlink -f "$2")}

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

P=$OUT/program
CASES=("${RUN[@]}" cases --group jet_fall --binary "$P" --out "$OUT/jet_fall" --judge-later)
if [ $INSIDE = 1 ]; then
  [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }   # gq runs the command without one when its broker cannot be reached
  step "${CASES[@]}"
  exit 0
fi

unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over"; exit 2; }
case "$OUT/" in "$ROOT"/*) say "REFUSED: $OUT lies in the repository; raw output stays outside git"; exit 2 ;; esac
# The time limits of the two cases add up to 65 min, so they end a hanging run before the 70 min do.
LEASE=("$GQ" run -c gpu.a2000 -e 40m -n "M1-118 small set: steady jet and falling cubes, one program" -- timeout -k 60 70m bash "$SELF" --inside "$OUT")
[ $DRY = 0 ] || echo "# on the host, before the lease"
step mkdir -p "$OUT"
if [ -z "$BIN" ]; then
  [ $DRY = 1 ] || [ -z "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ] || { say "REFUSED: $ROOT has uncommitted changes"; rmdir "$OUT"; exit 4; }
  step "$GQ" run -c cpu:8 -e 5m -n "M1-118 small set: release build" -- cargo build --release --manifest-path "$ROOT/Cargo.toml"
  BIN=$ROOT/target/release/particlesimulation
fi
step cp "$BIN" "$P"
step "${RUN[@]}" check --group jet_fall --binary "$P"
if [ $DRY = 1 ]; then
  echo "# one lease for every run on the card"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives"
  "${CASES[@]}" --dry-run
  echo "# on the host, after the lease"
else
  say "queueing for an RTX A2000; log: $OUT/card.log"
  step "${LEASE[@]}" > "$OUT/card.log" 2>&1
  say "the runs are done, the card is free"
fi
do_ "${RUN[@]}" judge "$OUT/jet_fall"; WORST=$?                         # 3 to 6 min: the falling cubes are read 401 times
[ $WORST -le 1 ] || { say "STOP: exit $WORST from the judge"; exit $WORST; }
[ $DRY = 1 ] || say "done, answer $WORST; table: $OUT/jet_fall/table.md"
exit $WORST
