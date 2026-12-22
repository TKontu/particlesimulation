#!/bin/bash
# Card check of fused fluid-rates and multi-body wall-map passes (M1-115, R26/A82, LLM-built).
# Three gq leases:
#   1. cpu:4 (25m): release build + GPU test build + ptxas -v --gpu-name=sm_86 verification (0 B stack, <= 64 regs)
#   2. gpu.a2000:1GB cpu:8 (90m): cargo test --workspace --features gpu --no-fail-fast
#   3. whole gpu.a2000 cpu:2 (45m): A-B-A-B timing (mixed_2mm, fresh_2mm, splash_4mm) + exact-parity (rest_4mm, ring_2mm)
#
#   run_fusion_check.sh [--dry-run] OUT
#   run_fusion_check.sh --resume OUT
#
# Exit: 0 kept, 1 rejected, 3 cannot be told, 2 wrong call / OUT exists, 4 wrong checkout/program/case/state,
# 7 no lease / wrong card, 70 fault.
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
[ $# -eq 1 ] && [[ "$1" != -* ]] || { sed -n '8,12p' "$SELF" >&2; exit 2; }
OUT=$(readlink -m "$1")
TREE=$OUT/build/head
CHECK=$TREE/validation/runs/M1-115/fused_rates_maps/check_fusion.py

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
  step "$OUT/build/gpu_tests.log" timeout -k 30 30m env -C "$TREE" cargo test --workspace --features gpu --locked --no-run
  if [ $DRY = 1 ]; then
    echo "ptxas -v --gpu-name=sm_86 $TREE/target/release/build/particlesimulation-*/out/wcsph.ptx -o $OUT/build/wcsph.cubin > $OUT/build/ptxas.log 2>&1"
    return 0
  fi
  local ptx
  ptx=$(find "$TREE/target/release/build" -name wcsph.ptx -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -n 1 | cut -d' ' -f2-)
  [ -n "$ptx" ] || { say "FAULT: wcsph.ptx not found under $TREE/target/release/build"; exit $FAULT; }
  step "$OUT/build/ptxas.log" ptxas -v --gpu-name=sm_86 "$ptx" -o "$OUT/build/wcsph.cubin"
  rm -f "$OUT/build/wcsph.cubin"
  python3 - "$CHECK" "$OUT/build/ptxas.log" "$OUT/build/ptxas.json" <<'PY' || exit $FAULT
import importlib.util, json, pathlib, sys
spec = importlib.util.spec_from_file_location("check_fusion", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
info = mod.parse_ptxas(pathlib.Path(sys.argv[2]).read_text(errors="replace"))
if info is None:
    print("ptxas output missing ps_wcsph_rates_f32_fast", file=sys.stderr)
    sys.exit(1)
pathlib.Path(sys.argv[3]).write_text(json.dumps(info, indent=1) + "\n")
print("ptxas:", info)
PY
}

tests() {
  try "$OUT/gpu_tests.log" timeout -k 30 150m env -C "$TREE" CARGO_BUILD_JOBS=4 RUST_TEST_THREADS=4 cargo test --workspace --features gpu --locked --no-fail-fast; local rc=$?
  [ $DRY = 1 ] || echo $rc > "$OUT/gpu_tests.exit"
}

timed() { step "$OUT/runs.log" timeout -k 60 90m python3 "$CHECK" runs "$OUT"; }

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
HOST=("$GQ" run -c cpu:4 -e 25m -n "M1-115 fused_rates_maps: build and ptxas" -- bash "$SELF" --build "$OUT")
TESTS=("$GQ" run -c gpu.a2000:1GB -c cpu:8 -e 90m -n "M1-115 fused_rates_maps: GPU tests" -- bash "$SELF" --tests "$OUT")
TIMED=("$GQ" run -c gpu.a2000 -c cpu:2 -e 45m -n "M1-115 fused_rates_maps: A-B-A-B timing and parity" -- bash "$SELF" --timed "$OUT")

if [ $DRY = 1 ]; then
  echo "# Lease 1: build and ptxas"
  printf '%q ' mkdir -p "$OUT/build"; echo
  printf '%q ' git clone -q --no-local --no-checkout "$REPO" "$TREE"; echo
  printf '%q ' git -C "$TREE" checkout -q --detach "$HEAD"; echo
  printf '%q ' "${HOST[@]}"; echo
  build
  step "$OUT/prepare.log" python3 "$CHECK" prepare "$OUT"
  echo "# Lease 2: GPU tests"
  printf '%q ' "${TESTS[@]}"; echo
  tests
  step "$OUT/gate.log" python3 "$CHECK" gate "$OUT"
  echo "# Lease 3: timed A-B-A-B and parity runs"
  printf '%q ' "${TIMED[@]}"; echo
  timed
  python3 "$HERE/check_fusion.py" runs "$OUT" --dry-run || exit $?
  echo "# Judge"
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
  python3 "$CHECK" gate "$OUT" > "$OUT/gate.log" 2>&1 || { cat "$OUT/gate.log"; say "the timed lease is not taken"; finish; }
fi
say "queueing for a whole card; log: $OUT/card.log"
step "$OUT/card.log" "${TIMED[@]}"
finish
