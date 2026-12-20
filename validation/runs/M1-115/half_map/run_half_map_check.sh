#!/bin/bash
# GPU check of the half-precision wall map (M1-115 step 4, R26/A65, LLM-built): the GPU tests, old against new in turn through the small set, the quick subset with
# both, and device memory at 1.5 mm, in two gq leases: the runs on a whole A2000, then the GPU tests on a part of one. Plain shell: it starts no agent. The coordinator calls it once, from a clean checkout of the head to
# check, after PR #287 is merged into it and the tolerances of splash_4mm are set from the drift draws. Rules and words: RULES.md beside it.
#
#   run_half_map_check.sh [--dry-run] [OUT]      OUT: a folder that does not exist yet (default: a new one named by the time)
#   PARENT=<revision> run_half_map_check.sh ...  the old program (default: where the head left origin/main)
#
# --dry-run prints the commands, runs nothing and writes nothing. Exit: 0 kept, 1 rejected, 3 cannot be told (OUT/result.json and OUT/table.md say
# why), 2 wrong call or OUT exists, 4 wrong checkout, program, case or state, or PR #287 or the new tolerances are missing, 7 wrong card or no lease, otherwise the code of the failed step.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
RUNS=/work/particlesimulation/.agent-runs/R26/M1-115-half-map
GQ=/work/gpuqueue/bin/gq
export CUDA_DEVICE_ORDER=PCI_BUS_ID PATH="/usr/local/cuda/bin:$PATH"

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 PART=all
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
case "${1:-}" in --build|--timed|--tests) PART=$1; shift ;; esac    # the parts under a lease; only this script calls them
[ $# -le 1 ] && [[ "${1:-}" != -* ]] || { sed -n '6,10p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "${1:-$RUNS/run-$(date -u +%Y%m%dT%H%M%SZ)}")
HEAD_TREE=$OUT/build/head                                    # everything is taken from this clone: the checkout may change while the lease waits
PROGRAM=target/release/particlesimulation
CHECK=validation/runs/M1-115/half_map/check_half_map.py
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
timed() { step "$OUT/runs.log" timeout -k 60 80m python3 "$HEAD_TREE/$CHECK" runs "$OUT"; }
tests() {  # no time is judged here, so others may use the card too. A failed test is an answer: the judge reads the log and this exit code
  try "$OUT/gpu_tests.log" timeout -k 30 150m env -C "$HEAD_TREE" CARGO_BUILD_JOBS=4 RUST_TEST_THREADS=4 cargo test --workspace --features gpu --locked --no-fail-fast; local rc=$?
  [ $DRY = 1 ] || echo $rc > "$OUT/gpu_tests.exit"
}

if [ $PART = --build ]; then build; exit 0; fi
if [ $PART != all ]; then
  # gq sets GQ_LEASE and the card. It runs the command without a lease when its broker cannot be reached: refused here.
  [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }
  case "${CUDA_VISIBLE_DEVICES:-none}" in 2|4) ;; *) say "REFUSED: card ${CUDA_VISIBLE_DEVICES:-none}, only GPU 2 or 4"; exit 7 ;; esac
  "${PART#--}"
  exit 0
fi

REPO=$(git -C "$HERE" rev-parse --show-toplevel) && HEAD=$(git -C "$REPO" rev-parse HEAD) || exit 4
[ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over"; exit 2; }
case "$OUT/" in "$REPO"/*) say "REFUSED: $OUT lies in the repository; raw output stays outside git"; exit 2 ;; esac
[ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || refuse "$REPO has changes that are not committed"
PARENT=$(git -C "$REPO" rev-parse --verify -q "${PARENT:-$(git -C "$REPO" merge-base HEAD origin/main)}^{commit}") || { say "REFUSED: no such parent"; exit 4; }
git -C "$REPO" merge-base --is-ancestor "$PARENT" "$HEAD" && [ "$HEAD" != "$PARENT" ] || { say "REFUSED: $HEAD does not follow the parent $PARENT; name the old revision with PARENT="; exit 4; }
git -C "$REPO" cat-file -e "$PARENT:validation/runs/M1-115/half_map/RULES.md" 2>/dev/null && refuse "the parent $PARENT already has the half-precision map"
READY=$(python3 "$REPO/$CHECK" ready) || refuse "$READY"
unset GQ_LEASE CUDA_VISIBLE_DEVICES                          # only gq may set them

HOST=("$GQ" run -c cpu:8 -e 20m -n "M1-115 half map: build parent and head" -- bash "$SELF" --build "$OUT")
TIMED=("$GQ" run -c gpu.a2000 -c cpu:2 -e 60m -n "M1-115 half map: old against new on the small set, memory at 1.5 mm" -- bash "$SELF" --timed "$OUT")
TESTS=("$GQ" run -c gpu.a2000:1GB -c cpu:4 -e 90m -n "M1-115 half map: GPU tests, nothing timed" -- bash "$SELF" --tests "$OUT")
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
# Without a card: the case files, the start state for the option, and both programs take every case of the check.
step "$OUT/prepare.log" python3 "$HEAD_TREE/$CHECK" prepare "$OUT"
if [ $DRY = 1 ]; then
  echo "# the runs, on a whole card"
  do_ "${TIMED[@]}"
  echo "# what that command runs, with the card gq gives"; timed
  echo "# the GPU tests, on a part of a card"
  do_ "${TESTS[@]}"
  echo "# what that command runs, with the card gq gives"; tests
  echo "# what check_half_map.py runs"
  python3 "$REPO/$CHECK" runs "$OUT" --dry-run || exit $?
  echo "# on the host, after both leases"
  do_ python3 "$HEAD_TREE/$CHECK" judge "$OUT"
  exit 0
fi
say "queueing for the card; log: $OUT/card.log"
try "$OUT/card.log" "${TIMED[@]}"; RC=$?
[ $RC -ne 7 ] || exit 7
try "$OUT/tests.log" "${TESTS[@]}"; RT=$?                     # also when a run stopped: the judge names both
[ $RT -ne 7 ] || exit 7
[ $RC -ne 0 ] || RC=$RT
# Also after an error: a failed GPU test or a stopped run is an answer.
python3 "$HEAD_TREE/$CHECK" judge "$OUT"; WORD=$?
[ $RC -eq 0 ] || [ $WORD -ne 0 ] || exit $RC
exit $WORD
