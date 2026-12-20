#!/bin/bash
# The full small set once with sort, reach test and half-precision wall maps together (M1-115, M1-118), in one gq lease of one whole RTX A2000.
# RULES.md beside it says how the answer is read. LLM-built (R26/A77), not expert-reviewed. Plain shell: it starts no agent. Called by the coordinator.
#
#   queue_full_set.sh [--dry-run] [OUT [PROGRAM]]      OUT: a folder outside the repository that does not exist yet (default: the data folder)
#
# PROGRAM: a release program built from a commit without local changes. Without it the program is built from this checkout, before the card is leased.
# --dry-run prints the commands and writes nothing. Whatever was run is judged, also after a stop. Nothing else of this project may run meanwhile.
# Exit: 0 no answer changed, 1 an answer changed, 3 cannot be told (OUT/table.md); 2 wrong call or OUT exists, 4 wrong program, case, state or curves,
# 7 wrong card or no lease, otherwise the code of the step that failed (124 or 137: the card part ran into its time limit).
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
ROOT=$(readlink -f "$HERE/../../../..")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}              # the tests put a stand-in here
RUN=(python3 "$ROOT/validation/metrics/small_set/run.py")
ANSWER=(python3 "$HERE/full_set.py")
WITH=(--with reorder_every=1000 wall_map_reach_test wall_map_half)
CURVES=$ROOT/validation/runs/M1-027/fig20_curves.csv   # not in git (M1-075): dam_5mm cannot be judged without it
CURVES_FROM=${FULL_SET_CURVES:-/work/particlesimulation/.agent-runs/R26/fig20_curves.csv}
export CUDA_DEVICE_ORDER=PCI_BUS_ID CARGO_BUILD_JOBS=4 RUST_TEST_THREADS=4

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 PART=all
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
case "${1:-}" in --host|--card|--judging) PART=$1; shift ;; esac   # the parts under a lease; only this script calls them
[ $# -le 2 ] && [[ "${1:-}" != -* ]] || { sed -n '5,10p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "${1:-/work/particlesimulation-data/validation/runs/M1-118/full_set_options}")
BIN=${2:+$(readlink -f "$2")}
P=$OUT/program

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

host() {
  if [ -z "$BIN" ]; then
    step cargo build --release --locked --manifest-path "$ROOT/Cargo.toml"
    BIN=$ROOT/target/release/particlesimulation
  fi
  step cp "$BIN" "$P"
  step "${RUN[@]}" check --group full --binary "$P" "${WITH[@]}"
  step "${RUN[@]}" wall-read --out "$OUT/wall_read.log"
}
FULL=("${RUN[@]}" full --binary "$P" --out "$OUT/full" --judge-later "${WITH[@]}")
CONTROL=("${RUN[@]}" cases --group files --only blob_flight --binary "$P" --out "$OUT/control" --judge-later)   # it has no recorded answer
card() {
  "$GQ" status > "$OUT/leases_at_the_start.txt" 2>&1    # who else was at work: the speed counts only if nothing of this project was
  step "${CONTROL[@]}"
  step "${FULL[@]}"
  "$GQ" status > "$OUT/leases_at_the_end.txt" 2>&1
}
judging() {
  step "${ANSWER[@]}" rates "$OUT"                       # before the judge of the set, which deletes saved states
  local rc d
  for d in control full; do
    [ $DRY = 1 ] || [ -f "$OUT/$d/run.json" ] || continue
    if [ $d = full ]; then do_ "${RUN[@]}" judge "$OUT/full" --wall-read "$OUT/wall_read.log"; else do_ "${RUN[@]}" judge "$OUT/control"; fi
    rc=$?
    [ $rc -le 1 ] || { say "STOP: exit $rc from the judge of $OUT/$d"; exit $rc; }   # 1: something is wrong in the set, as before: the rules say whether it is new
  done
  do_ "${ANSWER[@]}" judge "$OUT"
}

if [ $PART != all ]; then
  if [ $PART = --card ]; then [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }; fi   # gq runs the command without one when its broker cannot be reached
  "${PART#--}"
  exit $?
fi

unset GQ_LEASE CUDA_VISIBLE_DEVICES                     # only gq may set them
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over"; exit 2; }
case "$OUT/" in "$ROOT"/*) say "REFUSED: $OUT lies in the repository; raw output stays outside git"; exit 2 ;; esac
[ $DRY = 1 ] || [ -n "$BIN" ] || [ -z "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ] || { say "REFUSED: $ROOT has uncommitted changes"; exit 4; }
if [ ! -f "$CURVES" ]; then
  [ -f "$CURVES_FROM" ] || { say "REFUSED: $CURVES is absent, and so is $CURVES_FROM: dam_5mm could not be judged"; exit 4; }
  step install -m 644 "$CURVES_FROM" "$CURVES"          # git ignores it
fi
HOST=("$GQ" run -c cpu:4 -e 12m -n "M1-118 full set with options: build, host check, wall_read" -- bash "$SELF" --host "$OUT" ${BIN:+"$BIN"})
# One lease of less than two hours. The recorded runs of the same cases took 65 min; 110 min end a run that hangs.
CARD=("$GQ" run -c gpu.a2000 -c cpu:2 -e 80m -n "M1-118 full small set with sort, reach test, half maps; speed is measured, whole card" -- timeout -k 60 110m bash "$SELF" --card "$OUT")
JUDGING=("$GQ" run -c cpu:2 -e 15m -n "M1-118 full set with options: judging" -- bash "$SELF" --judging "$OUT")

[ $DRY = 0 ] || echo "# on the host, before the card is leased"
step mkdir -p "$OUT"
if [ $DRY = 1 ]; then do_ "${HOST[@]}"; echo "# what that command runs"; host; else step "${HOST[@]}"; fi
RAN=0
if [ $DRY = 1 ]; then
  echo "# one lease for every run on the card"
  do_ "${CARD[@]}"
  echo "# what that command runs, with the card gq gives"
  for m in CONTROL FULL; do
    declare -n c=$m
    echo "## ${c[*]}"
    "${c[@]}" --dry-run || exit $?
  done
  echo "# on the host, after the card is free"
  do_ "${JUDGING[@]}"
  echo "# what that command runs"
  judging
  exit 0
fi
say "queueing for a whole RTX A2000; log: $OUT/card.log"
do_ "${CARD[@]}" > "$OUT/card.log" 2>&1; RAN=$?
[ $RAN -ne 7 ] || { say "STOP: no lease or a wrong card; see $OUT/card.log"; exit 7; }
[ $RAN -eq 0 ] && say "the runs are done, the card is free" || say "STOP: exit $RAN from the card part; what was run is judged"
[ -f "$OUT/full/run.json" ] || { say "nothing to judge; see $OUT/card.log"; exit $RAN; }
do_ "${JUDGING[@]}"; RC=$?
say "done, answer $RC (0 no, 1 yes, 3 cannot be told); table: $OUT/table.md"
[ $RAN -eq 0 ] || exit $RAN
exit $RC
