#!/bin/bash
# GPU check of the particle state in cell order (M1-115, R26/A61 and A68, LLM-built), in two gq leases one after the other: the GPU tests on an A2000
# that others may use too (nothing is timed), then on an A2000 alone old against new through the small set, the new program without the option, and
# mixed oil over 2000 steps. Plain shell: it starts no agent. The coordinator calls it once, from a clean checkout of the head to check. Rules and
# words: RULES.md beside it. The word needs both leases.
#
#   run_cell_order_check.sh [--dry-run] [OUT]      OUT: a folder that does not exist yet (default: a new one named by the time)
#
# --dry-run prints the commands, runs nothing and writes nothing. Exit: 0 kept, 1 rejected, 3 cannot be told (OUT/result.json and OUT/table.md say
# why), 2 wrong call or OUT exists, 4 wrong checkout, program, case or state, 7 wrong card or no lease, otherwise the code of the step that failed.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
RUNS=/work/particlesimulation/.agent-runs/R26/M1-115-cell-order
GQ=/work/gpuqueue/bin/gq
PARENT=95b726eec5e95a50a57ddbf64487affd2e6b4c84             # main that was last merged into this branch (PR #294)
EVERY=1000
export CUDA_DEVICE_ORDER=PCI_BUS_ID PATH="/usr/local/cuda/bin:$PATH"

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 PART=all
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
case "${1:-}" in --build|--tests|--timed) PART=$1; shift ;; esac    # the parts under a lease; only this script calls them
[ $# -le 1 ] && [[ "${1:-}" != -* ]] || { sed -n '7,10p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "${1:-$RUNS/run-$(date -u +%Y%m%dT%H%M%SZ)}")
HEAD_TREE=$OUT/build/head                                    # everything is taken from this clone: the checkout may change while the lease waits
PROGRAM=target/release/particlesimulation
SET=validation/metrics/small_set/run.py
CHECK=validation/runs/M1-115/cell_order/check_cell_order.py
do_() { if [ $DRY = 1 ]; then printf '%q ' "$@"; echo; else "$@"; fi; }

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

THREADS=4                                                    # of the build and the GPU tests, as their leases claim
build() {
  export CARGO_BUILD_JOBS=$THREADS
  local who
  for who in parent head; do step "$OUT/build/$who.log" timeout -k 30 30m env -C "$OUT/build/$who" cargo build --release --locked; done
  step "$OUT/build/gpu_tests.log" timeout -k 30 30m env -C "$HEAD_TREE" cargo test --workspace --features gpu --locked --no-run
}
tests() {  # the judge needs the code: a crash or the time limit (124) adds no failed test to the log
  try "$OUT/gpu_tests.log" timeout -k 30 150m env -C "$HEAD_TREE" CARGO_BUILD_JOBS=$THREADS RUST_TEST_THREADS=$THREADS cargo test --workspace --features gpu --locked --no-fail-fast
  local rc=$?
  [ $DRY = 1 ] || echo $rc > "$OUT/gpu_tests.exit" || exit 1
  return $rc
}
timed() {
  step "$OUT/speed.log" timeout -k 60 60m python3 "$HEAD_TREE/$SET" speed --against "$OUT/build/parent/$PROGRAM" --binary "$HEAD_TREE/$PROGRAM" --reorder-every $EVERY --out "$OUT/speed" --judge-later
  step "$OUT/more.log" timeout -k 60 70m python3 "$HEAD_TREE/$CHECK" runs "$OUT"
}

if [ $PART = --build ]; then build; exit 0; fi
if [ $PART != all ]; then
  # gq sets GQ_LEASE and the card. It runs the command without a lease when its broker cannot be reached: refused here.
  [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }
  case "${CUDA_VISIBLE_DEVICES:-none}" in 2|4) ;; *) say "REFUSED: card ${CUDA_VISIBLE_DEVICES:-none}, only GPU 2 or 4"; exit 7 ;; esac
  ${PART#--}
  exit $?
fi

REPO=$(git -C "$HERE" rev-parse --show-toplevel) && HEAD=$(git -C "$REPO" rev-parse HEAD) || exit 4
[ $DRY = 1 ] || [ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || { say "REFUSED: $REPO has changes that are not committed"; exit 4; }
git -C "$REPO" merge-base --is-ancestor $PARENT "$HEAD" && [ "$HEAD" != $PARENT ] || { say "REFUSED: $HEAD does not follow the parent $PARENT"; exit 4; }
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over"; exit 2; }
case "$OUT/" in "$REPO"/*) say "REFUSED: $OUT lies in the repository; raw output stays outside git"; exit 2 ;; esac
unset GQ_LEASE CUDA_VISIBLE_DEVICES                          # only gq may set them

HOST=("$GQ" run -c cpu:$THREADS -e 12m -n "M1-115 cell order: build parent and head" -- bash "$SELF" --build "$OUT")
TESTS=("$GQ" run -c gpu.a2000:1GB -c cpu:$THREADS -e 90m -n "M1-115 cell order: GPU tests, nothing timed" -- bash "$SELF" --tests "$OUT")
TIMED=("$GQ" run -c gpu.a2000 -c cpu:2 -e 50m -n "M1-115 cell order: old against new on the small set, mixed oil over 2000 steps" -- bash "$SELF" --timed "$OUT")
clone() {  # a clone has its own .git, so cargo does not build again in the lease (a worktree has none where build.rs looks)
  do_ git clone -q --no-local --no-checkout "$REPO" "$OUT/build/$1" && do_ git -C "$OUT/build/$1" checkout -q --detach "$2" || exit 1
}
[ $DRY = 0 ] || echo "# on the host, before the card is leased"
do_ mkdir -p "$(dirname "$OUT")" && do_ mkdir "$OUT" "$OUT/build" || exit 2
clone parent $PARENT; clone head "$HEAD"
if [ $DRY = 1 ]; then
  do_ "${HOST[@]}"
  echo "# what that command runs"; build
fi
[ $DRY = 1 ] || { say "output: $OUT"; step "$OUT/build.log" "${HOST[@]}"; }
# Without a card: the program fills the cases as the set says, the state is the right one, and the program knows the option.
step "$OUT/check.log" python3 "$HEAD_TREE/$SET" check --binary "$HEAD_TREE/$PROGRAM"
step "$OUT/option.log" "$HEAD_TREE/$PROGRAM" run "$HEAD_TREE/cases/splash_collector/splash_collector.json" --init-only --reorder-every $EVERY
if [ $DRY = 1 ]; then
  echo "# the GPU tests, on a card that others may use too"
  do_ "${TESTS[@]}"
  echo "# what that command runs, with the card gq gives"; tests
  echo "# everything that is timed, on a card alone"
  do_ "${TIMED[@]}"
  echo "# what that command runs, with the card gq gives"; timed
  echo "# what run.py speed runs"
  python3 "$REPO/$SET" speed --against "$OUT/build/parent/$PROGRAM" --binary "$HEAD_TREE/$PROGRAM" --reorder-every $EVERY --out "$OUT/speed" --dry-run || exit $?
  echo "# what check_cell_order.py runs"
  python3 "$REPO/$CHECK" runs "$OUT" --dry-run || exit $?
  echo "# on the host, after the lease"
  do_ python3 "$HEAD_TREE/$CHECK" judge "$OUT"
  exit 0
fi
# A failed GPU test rejects the option, but the speed is measured all the same: the answer is wanted.
say "queueing for a part of a card; log: $OUT/tests.log"
try "$OUT/tests.log" "${TESTS[@]}"; TRC=$?
[ $TRC -ne 7 ] || exit 7
say "queueing for a whole card; log: $OUT/card.log"
try "$OUT/card.log" "${TIMED[@]}"; RC=$?
[ $RC -ne 7 ] || exit 7
[ $RC -ne 0 ] || RC=$TRC
# Also after an error: a failed GPU test or a stopped run is an answer.
python3 "$HEAD_TREE/$CHECK" judge "$OUT"; WORD=$?
[ $RC -eq 0 ] || [ $WORD -ne 0 ] || exit $RC
exit $WORD
