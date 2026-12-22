#!/bin/bash
# Card check of cell-sorted float4 listless traversal (M1-115 Tier-1 Step 2, R26/A86, LLM-built).
# Two gq leases in order: all GPU tests on a shared A2000, then (only if every test passed) the timed,
# accuracy, memory, and 5-order tank_h40 runs on one whole A2000. Rules: RULES.md beside it.
#
#   run_listless_check.sh [--dry-run] OUT     OUT: a folder outside the repository that does not exist yet
#   run_listless_check.sh --resume OUT        continue an interrupted check: valid answers stay, rest repeated
#
# Exit: 0 kept, 1 rejected, 3 cannot be told (OUT/table.md and OUT/result.json say why),
# 2 wrong call or OUT exists, 4 wrong checkout/program/case/state, 7 no lease or wrong card, 70 fault: no word.
set -u
SELF=$(readlink -f "${BASH_SOURCE[0]}")
HERE=$(dirname "$SELF")
GQ=${SMALL_SET_GQ:-/work/gpuqueue/bin/gq}
export CUDA_DEVICE_ORDER=PCI_BUS_ID PATH="/usr/local/cuda/bin:$PATH"
FAULT=70

say() { echo "$(date -u +%FT%TZ) $*"; }
DRY=0 RESUME=0 PART=all
case "${1:-}" in
  --dry-run) DRY=1; shift ;;
  --resume) RESUME=1; shift ;;
  --build|--tests|--timed) PART=$1; shift ;;
esac
[ $# -eq 1 ] && [[ "$1" != -* ]] || { sed -n '6,10p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")
TREE=$OUT/build/head
CHECK=$TREE/validation/runs/M1-115/listless_float4/check_listless.py

KID=
trap '[ -z "$KID" ] || { kill "$KID" 2>/dev/null; wait "$KID" 2>/dev/null; }' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

try() {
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
step() {
  try "$@"; local rc=$?
  case $rc in 0) ;; 2|4|7|130|143) exit $rc ;; *) say "FAULT: no word; go on with --resume $OUT"; exit $FAULT ;; esac
}

build() {
  step "$OUT/build/program.log" timeout -k 30 30m env -C "$TREE" cargo build --release --locked
  step "$OUT/build/tank_tool.log" timeout -k 30 30m env -C "$TREE" cargo build --release --locked --manifest-path validation/runs/M1-118/still_water/watch/Cargo.toml --target-dir target/still_water
  step "$OUT/build/gpu_tests.log" timeout -k 30 30m env -C "$TREE" cargo test --workspace --features gpu --locked --no-run
}
tests() {
  try "$OUT/gpu_tests.log" timeout -k 30 150m env -C "$TREE" CARGO_BUILD_JOBS=4 RUST_TEST_THREADS=4 cargo test --workspace --features gpu --locked --no-fail-fast; local rc=$?
  [ $DRY = 1 ] || echo $rc > "$OUT/gpu_tests.exit"
}
timed() { step "$OUT/runs.log" timeout -k 60 150m python3 "$CHECK" runs "$OUT"; }

if [ $PART = --build ]; then build; exit 0; fi
if [ $PART != all ]; then
  [ -n "${GQ_LEASE:-}" ] || { say "REFUSED: no gq lease"; exit 7; }
  case "${CUDA_VISIBLE_DEVICES:-none}" in 2|4) ;; *) say "REFUSED: card ${CUDA_VISIBLE_DEVICES:-none}, only GPU 2 or 4"; exit 7 ;; esac
  "${PART#--}"
  exit 0
fi

finish() {
  rm -f "$OUT/result.json" "$OUT/table.md"
  python3 "$CHECK" judge "$OUT"; local word=$?
  case $word in
    0|1|3) grep -q "^ \"exit\": $word,$" "$OUT/result.json" 2>/dev/null && exit $word ;;
    2|4|130|143) exit $word ;;
  esac
  say "FAULT: no word; go on with --resume $OUT"
  exit $FAULT
}

REPO=$(git -C "$HERE" rev-parse --show-toplevel) && HEAD=$(git -C "$REPO" rev-parse HEAD) || exit 4
case "$OUT/" in "$REPO"/*) say "REFUSED: $OUT lies in the repository; raw output stays outside git"; exit 2 ;; esac
if [ $RESUME = 1 ]; then
  [ -f "$OUT/run.json" ] || { say "REFUSED: $OUT was never ready for the card; start again with a new folder"; exit 2; }
else
  [ ! -e "$OUT" ] || { say "REFUSED: $OUT exists; nothing is written over (--resume goes on with it)"; exit 2; }
  [ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || { if [ $DRY = 1 ]; then echo "# a real start would be refused now: uncommitted changes"; else say "REFUSED: $REPO has uncommitted changes"; exit 4; fi; }
fi
unset GQ_LEASE CUDA_VISIBLE_DEVICES
HOST=("$GQ" run -c cpu:4 -e 25m -n "M1-115 listless float4: build" -- bash "$SELF" --build "$OUT")
TESTS=("$GQ" run -c gpu.a2000:1GB -c cpu:4 -e 90m -n "M1-115 listless float4: GPU tests, nothing timed" -- bash "$SELF" --tests "$OUT")
TIMED=("$GQ" run -c gpu.a2000 -c cpu:2 -e 75m -n "M1-115 listless float4: speed, memory, accuracy and 5-order tank_h40, whole card" -- bash "$SELF" --timed "$OUT")

if [ $DRY = 1 ]; then
  echo "# on the host, before a card is leased"
  printf '%q ' mkdir -p "$OUT/build"; echo
  printf '%q ' git clone -q --no-local --no-checkout "$REPO" "$TREE"; echo
  printf '%q ' git -C "$TREE" checkout -q --detach "$HEAD"; echo
  printf '%q ' "${HOST[@]}"; echo
  echo "# what that command runs"; build
  step "$OUT/prepare.log" python3 "$CHECK" prepare "$OUT"
  echo "# the GPU tests, on a part of a card"
  printf '%q ' "${TESTS[@]}"; echo
  echo "# what that command runs, with the card gq gives"; tests
  echo "# the next lease is taken only if this ends with 0: every test passed"
  step "$OUT/gate.log" python3 "$CHECK" gate "$OUT"
  echo "# the runs, on a whole card"
  printf '%q ' "${TIMED[@]}"; echo
  echo "# what that command runs, with the card gq gives"; timed
  echo "# what check_listless.py runs"
  python3 "$HERE/check_listless.py" runs "$OUT" --dry-run || exit $?
  echo "# on the host, after the leases"
  printf '%q ' python3 "$CHECK" judge "$OUT"; echo
  exit 0
fi

if [ $RESUME = 0 ]; then
  mkdir -p "$OUT/build" || exit 2
  git clone -q --no-local --no-checkout "$REPO" "$TREE" && git -C "$TREE" checkout -q --detach "$HEAD" || exit 4
  say "output: $OUT"
  step "$OUT/build.log" "${HOST[@]}"
  step "$OUT/prepare.log" python3 "$CHECK" prepare "$OUT"
else
  rm -f "$OUT/result.json" "$OUT/table.md"
fi
if [ $RESUME = 0 ] || ! python3 "$CHECK" gate "$OUT" > "$OUT/gate.log" 2>&1; then
  if [ -e "$OUT/gpu_tests.log" ]; then
    AT=$OUT/attempts/gpu_tests-$(date -u +%Y%m%dT%H%M%S%N) && mkdir -p "$AT" && mv "$OUT"/gpu_tests.* "$AT" || exit $FAULT
  fi
  step "$OUT/tests.log" "${TESTS[@]}"
  python3 "$CHECK" gate "$OUT" > "$OUT/gate.log" 2>&1 || { cat "$OUT/gate.log"; say "the second lease is not taken"; finish; }
fi
say "queueing for a whole card; log: $OUT/card.log"
step "$OUT/card.log" "${TIMED[@]}"
finish
