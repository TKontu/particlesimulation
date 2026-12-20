#!/bin/bash
# Card check of the central viscosity form with the exact wall map (M1-118, R26/A73, LLM-built): couette_050 at 0.5 and 1.0 mm, splash_4mm with and
# without the form, the GPU tests, in one gq lease on one RTX A2000. Plain shell: it starts no agent. The coordinator calls it once, from a clean checkout
# of the head to check. Rules and words: RULES.md beside it.
#
#   run_central_check.sh [--dry-run] OUT      OUT: a folder outside the repository that does not exist yet
#
# --dry-run prints the commands, runs nothing and writes nothing. Exit: 0 kept, 1 rejected, 3 cannot be told (OUT/table.md and OUT/result.json say
# why), 2 wrong call or OUT exists, 4 wrong checkout, program or case, 7 wrong card or no lease, otherwise the code of the failed step.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}                     # the tests put a stand-in here
export CUDA_DEVICE_ORDER=PCI_BUS_ID PATH="/usr/local/cuda/bin:$PATH"

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 PART=all
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
case "${1:-}" in --build|--inside) PART=$1; shift ;; esac    # the parts under a lease; only this script calls them
[ $# -eq 1 ] && [[ "$1" != -* ]] || { sed -n '6,9p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")
TREE=$OUT/build/head                                         # everything is taken from this clone: the checkout may change while the lease waits
CHECK=$TREE/${HERE#"$(git -C "$HERE" rev-parse --show-toplevel)"/}/check_central.py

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
  step "$OUT/build/program.log" timeout -k 30 30m env -C "$TREE" cargo build --release --locked
  step "$OUT/build/gpu_tests.log" timeout -k 30 30m env -C "$TREE" cargo test --workspace --features gpu --locked --no-run
}
card() {  # a failed test or a stopped run is an answer, so nothing here ends the rest
  try "$OUT/runs.log" timeout -k 60 45m python3 "$CHECK" runs "$OUT"; local rc=$?
  [ $rc -ne 7 ] || exit 7
  try "$OUT/gpu_tests.log" python3 "$CHECK" watch "$OUT/gpu_tests_card" timeout -k 30 150m env -C "$TREE" CARGO_BUILD_JOBS=4 RUST_TEST_THREADS=4 cargo test --workspace --features gpu --locked --no-fail-fast; rc=$?
  [ $DRY = 1 ] || echo $rc > "$OUT/gpu_tests.exit"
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
[ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || { if [ $DRY = 1 ]; then echo "# a real start would be refused now: uncommitted changes"; else say "REFUSED: $REPO has uncommitted changes"; exit 4; fi; }
unset GQ_LEASE CUDA_VISIBLE_DEVICES                          # only gq may set them
HOST=("$GQ" run -c cpu:8 -e 20m -n "M1-118 central viscosity: build" -- bash "$SELF" --build "$OUT")
LEASE=("$GQ" run -c gpu.a2000 -c cpu:4 -e 80m -n "M1-118 central viscosity: two rings, two splashes, GPU tests" -- bash "$SELF" --inside "$OUT")

if [ $DRY = 1 ]; then
  echo "# on the host, before the card is leased"
  printf '%q ' mkdir -p "$OUT/build"; echo
  printf '%q ' git clone -q --no-local --no-checkout "$REPO" "$TREE"; echo
  printf '%q ' git -C "$TREE" checkout -q --detach "$HEAD"; echo
  printf '%q ' "${HOST[@]}"; echo
  echo "# what that command runs"; build
  try "$OUT/prepare.log" python3 "$CHECK" prepare "$TREE/target/release/particlesimulation" "$OUT"
  echo "# one lease for everything on the card"
  printf '%q ' "${LEASE[@]}"; echo
  echo "# what that command runs, with the card gq gives"; card
  echo "# what check_central.py runs"
  python3 "$HERE/check_central.py" runs "$OUT" --dry-run || exit $?
  echo "# on the host, after the lease"
  printf '%q ' python3 "$CHECK" judge "$OUT"; echo
  exit 0
fi
mkdir -p "$OUT/build" || exit 2
# A clone has its own .git, so cargo does not build again in the lease (a worktree has none where build.rs looks).
git clone -q --no-local --no-checkout "$REPO" "$TREE" && git -C "$TREE" checkout -q --detach "$HEAD" || exit 4
say "output: $OUT"
step "$OUT/build.log" "${HOST[@]}"
step "$OUT/prepare.log" python3 "$CHECK" prepare "$TREE/target/release/particlesimulation" "$OUT"
say "queueing for the card; log: $OUT/card.log"
try "$OUT/card.log" "${LEASE[@]}"; RC=$?
[ $RC -ne 7 ] || exit 7
python3 "$CHECK" judge "$OUT"; WORD=$?
[ $RC -eq 0 ] || [ $WORD -ne 0 ] || exit $RC
exit $WORD
