#!/usr/bin/env bash
# M1-118 no_suction_below_kernel_sum = 0.75 on listless_float4:
# Stage 1 (FZG-width 2 mm OP-11 & OP-03 + small-set regressions) and Stage 2 (FZG-width 1 mm OP-11 & OP-03)
# on RTX A2000 12 GB via gq (never paused GPU 3, never RTX 3090). (R26/A106)
# Usage:
#   bash validation/runs/M1-118/listless_thin_suction/run_check.sh [OUT_DIR] [--stage preflight|1|2|all]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/listless_thin_suction"
OUT="${1:-/work/particlesimulation-data/validation/runs/M1-118/listless_thin_suction/run1}"
shift || true

STAGE="all"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --stage)
      STAGE="$2"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

BIN="$ROOT/target/release/particlesimulation"
GQ="/work/gpuqueue/bin/gq"
export PATH="/usr/local/cuda/bin:$PATH"

if [[ ! -x "$BIN" ]]; then
  echo "[build] Building clean release particlesimulation under cpu:4 lease..."
  "$GQ" run -c "cpu:4" -e 12m -n "M1-118 listless_thin_suction release build (R26/A106)" -- \
    cargo build --release --locked --bin particlesimulation
fi

echo "[preflight] Building case JSONs and running --init-only preflight in $OUT..."
python3 "$HERE/analyse.py" prepare --binary "$BIN" --out "$OUT"

if [[ "$STAGE" == "preflight" ]]; then
  echo "[done] Preflight complete."
  exit 0
fi

run_gpu_stage() {
  local st="$1"
  local est="$2"
  if [[ -n "${GQ_LEASE:-}" ]]; then
    echo "[stage${st}] Inside gq lease $GQ_LEASE; running stage=$st..."
    python3 "$HERE/analyse.py" run --stage "$st" --binary "$BIN" --out "$OUT"
  else
    echo "[stage${st}] Submitting stage=$st to gq (gpu.a2000 cpu:2, est=$est)..."
    "$GQ" run -c gpu.a2000 -c cpu:2 -e "$est" -n "M1-118 listless_thin_suction stage $st (R26/A106)" -- \
      python3 "$HERE/analyse.py" run --stage "$st" --binary "$BIN" --out "$OUT"
  fi
}

if [[ "$STAGE" == "1" || "$STAGE" == "all" ]]; then
  run_gpu_stage "1" "25m"
  echo "[stage1] Checking Stage 1 run health before Stage 2..."
  python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --stage-check 1
fi

if [[ "$STAGE" == "2" || "$STAGE" == "all" ]]; then
  run_gpu_stage "2" "55m"
  echo "[judge] Judging all runs, verifying archived PR #360 hashes, and rendering 2D slices..."
  python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --render-slices
fi
