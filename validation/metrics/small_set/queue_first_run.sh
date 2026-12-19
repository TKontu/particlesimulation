#!/bin/bash
# First run of the small set (M1-118): quick subset twice, rounding drift, and one program against itself in speed mode, on one RTX A2000 in
# one gq lease. LLM-built (R26/A57), not expert-reviewed. Plain shell: it starts no agent. Called once, by the coordinator.
#
#   queue_first_run.sh [--dry-run] OUT [BIN]      OUT: a folder outside the repository that does not exist yet
#
# BIN: a release program built from a commit without local changes. Without it the program is built from this checkout, before the lease.
# --dry-run prints the commands and writes nothing. Exit: 0 all ran and nothing new is wrong, 1 all ran but a figure or a run is bad (see the
# tables), 2 wrong call or OUT exists, 4 wrong program, case or state, 7 wrong card or no lease, otherwise the code of the step that failed.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
ROOT=$(readlink -f "$HERE/../../..")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
STATE=${SMALL_SET_STATE:-$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["state"]["path"])' "$HERE/cases.json")}
RUN=(python3 "$HERE/run.py")
export CUDA_DEVICE_ORDER=PCI_BUS_ID

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 INSIDE=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
[ "${1:-}" = --inside ] && { INSIDE=1; shift; }         # the part that holds the lease; only this script calls it
[ $# -ge 1 ] && [ $# -le 2 ] && [[ "$1" != -* ]] || { sed -n '5,10p' "$SELF" >&2; exit 2; }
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
if [ $INSIDE = 1 ]; then
  [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }   # gq runs the command without one when its broker cannot be reached
  step "${RUN[@]}" quick --binary "$P" --state "$STATE" --out "$OUT/quick1" --judge-later
  step "${RUN[@]}" quick --binary "$P" --state "$STATE" --out "$OUT/quick2" --judge-later
  step "${RUN[@]}" drift --binary "$P" --state "$STATE" --quick "$OUT/quick1" --out "$OUT/drift" --judge-later
  step "${RUN[@]}" speed --against "$P" --binary "$P" --state "$STATE" --out "$OUT/speed_self" --judge-later
  exit 0
fi

unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over"; exit 2; }
case "$OUT/" in "$ROOT"/*) say "REFUSED: $OUT lies in the repository; raw output stays outside git"; exit 2 ;; esac
LEASE=("$GQ" run -c gpu.a2000 -e 60m -n "M1-118 small set, first run: quick twice, rounding drift, speed of one program against itself"
       -- timeout -k 60 75m bash "$SELF" --inside "$OUT")
if [ $DRY = 1 ]; then echo "# on the host, before the lease"; fi
step mkdir -p "$OUT"
if [ -z "$BIN" ]; then
  [ $DRY = 1 ] || [ -z "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ] || { say "REFUSED: $ROOT has uncommitted changes"; rmdir "$OUT"; exit 4; }
  step "$GQ" run -c cpu:8 -e 5m -n "M1-118 small set: release build" -- cargo build --release --manifest-path "$ROOT/Cargo.toml"
  BIN=$ROOT/target/release/particlesimulation
fi
step cp "$BIN" "$P"
step "${RUN[@]}" check --binary "$P" --state "$STATE"
step "$GQ" run -c cpu:8 -e 8m -n "M1-118 small set: host test wall_read" -- "${RUN[@]}" wall-read --out "$OUT/wall_read.log"
if [ $DRY = 1 ]; then
  echo "# one lease for every run on the card"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives"
  for m in "quick --out $OUT/quick1" "quick --out $OUT/quick2" "drift --quick $OUT/quick1 --out $OUT/drift" "speed --against $P --out $OUT/speed_self"; do
    read -ra a <<< "$m"
    echo "## $m"
    "${RUN[@]}" "${a[@]}" --binary "$P" --state "$STATE" --dry-run
  done
else
  say "queueing for an RTX A2000; log: $OUT/card.log"
  step "${LEASE[@]}" > "$OUT/card.log" 2>&1
  say "the runs are done, the card is free"
fi
[ $DRY = 0 ] || echo "# on the host, after the lease"
WORST=0
# A judge that finds something wrong (1) does not keep the others from judging.
judge() { do_ "$@"; local rc=$?; [ $rc -le 1 ] || { say "STOP: exit $rc from: $*"; exit $rc; }; [ $rc -eq 0 ] || WORST=1; }
judge "${RUN[@]}" judge "$OUT/quick1" --wall-read "$OUT/wall_read.log"
judge "${RUN[@]}" judge "$OUT/quick2" --wall-read "$OUT/wall_read.log"
judge "${RUN[@]}" repeat "$OUT/quick1" "$OUT/quick2"
judge "${RUN[@]}" judge "$OUT/drift"
judge "${RUN[@]}" judge "$OUT/speed_self"
[ $DRY = 1 ] || say "done, worst answer $WORST; tables: $OUT/{quick1,quick2,drift,speed_self}/table.md"
exit $WORST
