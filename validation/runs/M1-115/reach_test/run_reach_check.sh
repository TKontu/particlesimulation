#!/bin/bash
# GPU check of the reach test of the wall maps (M1-115 step 1, R26/A63, LLM-built): the GPU tests, old against new in turn through the small set, and the new program
# without the option, in one gq lease on one A2000. Plain shell: it starts no agent. The coordinator calls it once, from a clean checkout of the head to check,
# after PR #287 has its result and is merged into it. Rules and words: RULES.md beside it.
#
#   run_reach_check.sh [--dry-run] [OUT]      OUT: a folder that does not exist yet (default: a new one named by the time)
#   PARENT=<revision> run_reach_check.sh ...  the old program (default: where the head left origin/main)
#
# --dry-run prints the commands, runs nothing and writes nothing. Exit: 0 kept, 1 rejected, 3 cannot be told (OUT/result.json and OUT/table.md say
# why), 2 wrong call or OUT exists, 4 wrong checkout, program, case or state, or PR #287 is missing, 7 wrong card or no lease, otherwise the code of the failed step.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
RUNS=/work/particlesimulation/.agent-runs/R26/M1-115-reach-test
GQ=/work/gpuqueue/bin/gq
EVERY=1000                                                   # both programs sort the oil of the scenes every so many steps, as EVERY in check_reach.py
export CUDA_DEVICE_ORDER=PCI_BUS_ID PATH="/usr/local/cuda/bin:$PATH"

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 PART=all
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
case "${1:-}" in --build|--inside) PART=$1; shift ;; esac    # the parts under a lease; only this script calls them
[ $# -le 1 ] && [[ "${1:-}" != -* ]] || { sed -n '6,10p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "${1:-$RUNS/run-$(date -u +%Y%m%dT%H%M%SZ)}")
HEAD_TREE=$OUT/build/head                                    # everything is taken from this clone: the checkout may change while the lease waits
PROGRAM=target/release/particlesimulation
SET=validation/metrics/small_set/run.py
CHECK=validation/runs/M1-115/reach_test/check_reach.py
do_() { if [ $DRY = 1 ]; then printf '%q ' "$@"; echo; else "$@"; fi; }
refuse() { if [ $DRY = 1 ]; then echo "# a real start would be refused now: $*"; else say "REFUSED: $*"; exit 4; fi; }

# Whatever ends this script also ends what it started: the lease must not outlive it.
KID=
trap '[ -z "$KID" ] || { kill "$KID" 2>/dev/null; wait "$KID" 2>/dev/null; }' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

try() {  # try LOG COMMAND...: run it and log it
  local log=$1; shift
  if [ $DRY = 1 ]; then printf '%q ' "$@"; echo "> $log 2>&1"; return 0; fi
  say "start: $log"
  "$@" > "$log" 2>&1 & KID=$!
  wait "$KID"; local rc=$?
  KID=
  say "ended with $rc: $log"
  [ $rc -eq 0 ] || tail -5 "$log"
  return $rc
}
step() { try "$@" || exit $?; }                              # and stop the script when it fails

build() {
  local who
  for who in parent head; do step "$OUT/build/$who.log" timeout -k 30 30m env -C "$OUT/build/$who" cargo build --release --locked; done
  step "$OUT/build/gpu_tests.log" timeout -k 30 30m env -C "$HEAD_TREE" cargo test --workspace --features gpu --locked --no-run
}
card() {
  step "$OUT/gpu_tests.log" timeout -k 30 60m env -C "$HEAD_TREE" cargo test --workspace --features gpu --locked
  step "$OUT/runs.log" timeout -k 60 60m python3 "$HEAD_TREE/$CHECK" runs "$OUT"
}

if [ $PART = --build ]; then build; exit 0; fi
if [ $PART = --inside ]; then
  # gq sets GQ_LEASE and the card. It runs the command without a lease when its broker cannot be reached: refused here.
  [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }
  case "${CUDA_VISIBLE_DEVICES:-none}" in 2|4) ;; *) say "REFUSED: card ${CUDA_VISIBLE_DEVICES:-none}, only GPU 2 or 4"; exit 7 ;; esac
  card
  exit 0
fi

REPO=$(git -C "$HERE" rev-parse --show-toplevel) && HEAD=$(git -C "$REPO" rev-parse HEAD) || exit 4
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over"; exit 2; }
case "$OUT/" in "$REPO"/*) say "REFUSED: $OUT lies in the repository; raw output stays outside git"; exit 2 ;; esac
[ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || refuse "$REPO has changes that are not committed"
PARENT=$(git -C "$REPO" rev-parse --verify -q "${PARENT:-$(git -C "$REPO" merge-base HEAD origin/main)}^{commit}") || { say "REFUSED: no such parent"; exit 4; }
git -C "$REPO" merge-base --is-ancestor "$PARENT" "$HEAD" && [ "$HEAD" != "$PARENT" ] || { say "REFUSED: $HEAD does not follow the parent $PARENT; name the old revision with PARENT="; exit 4; }
git -C "$REPO" cat-file -e "$PARENT:validation/runs/M1-115/reach_test/RULES.md" 2>/dev/null && refuse "the parent $PARENT already has the reach test"
git -C "$REPO" grep -q -e --reorder-every "$PARENT" -- crates/particlesimulation/src/main.rs || refuse "the parent $PARENT cannot keep the oil sorted (PR #287)"
READY=$(python3 "$REPO/$CHECK" ready) || refuse "$READY"
unset GQ_LEASE CUDA_VISIBLE_DEVICES                          # only gq may set them

HOST=("$GQ" run -c cpu:8 -e 20m -n "M1-115 reach test: build parent and head" -- bash "$SELF" --build "$OUT")
LEASE=("$GQ" run -c gpu.a2000 -e 75m -n "M1-115 reach test: GPU tests, old against new on the small set" -- bash "$SELF" --inside "$OUT")
clone() {  # a clone has its own .git, so cargo does not build again in the lease (a worktree has none where build.rs looks)
  do_ git clone -q --no-local --no-checkout "$REPO" "$OUT/build/$1" && do_ git -C "$OUT/build/$1" checkout -q --detach "$2" || exit 1
}
[ $DRY = 0 ] || echo "# on the host, before the card is leased"
do_ mkdir -p "$(dirname "$OUT")" && do_ mkdir "$OUT" "$OUT/build" || exit 2
clone parent "$PARENT"; clone head "$HEAD"
if [ $DRY = 1 ]; then
  do_ "${HOST[@]}"
  echo "# what that command runs"; build
fi
[ $DRY = 1 ] || { say "output: $OUT"; step "$OUT/build.log" "${HOST[@]}"; }
# Without a card: each program fills the cases as the set says, the state is the right one, and the new program knows the sort.
for who in parent head; do step "$OUT/check_$who.log" python3 "$HEAD_TREE/$SET" check --binary "$OUT/build/$who/$PROGRAM"; done
step "$OUT/option.log" "$HEAD_TREE/$PROGRAM" run "$HEAD_TREE/cases/splash_collector/splash_collector.json" --init-only --reorder-every $EVERY
if [ $DRY = 1 ]; then
  echo "# one lease for everything on the card"
  do_ "${LEASE[@]}"
  echo "# what that command runs, with the card gq gives"; card
  echo "# what check_reach.py runs"
  python3 "$REPO/$CHECK" runs "$OUT" --dry-run || exit $?
  echo "# on the host, after the lease"
  do_ python3 "$HEAD_TREE/$CHECK" judge "$OUT"
  exit 0
fi
say "queueing for the card; log: $OUT/card.log"
try "$OUT/card.log" "${LEASE[@]}"; RC=$?
[ $RC -ne 7 ] || exit 7
# Also after an error: a failed GPU test or a stopped run is an answer.
python3 "$HEAD_TREE/$CHECK" judge "$OUT"; WORD=$?
[ $RC -eq 0 ] || [ $WORD -ne 0 ] || exit $RC
exit $WORD
