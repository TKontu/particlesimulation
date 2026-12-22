#!/usr/bin/env bash
# Decision 0033 §7 Non-Evacuating FZG-Width Single-Wheel Check on one RTX A2000 12 GB (M1-118, R26/A101).
# Usage:
#   bash validation/runs/M1-118/fzg_width_wheel_check/run_check.sh [OUT_DIR] [--stage preflight|1|2|all]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/fzg_width_wheel_check"
OUT="${1:-/work/particlesimulation-data/validation/runs/M1-118/fzg_width_wheel_check/run1}"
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
  "$GQ" run -c "cpu:4" -e 12m -n "M1-118 fzg_width_wheel_check release build (R26/A101)" -- \
    cargo build --release --locked --bin particlesimulation
fi

echo "[preflight] Building 12 FZG-width SceneCase JSONs and running --init-only preflight in $OUT..."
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
    "$GQ" run -c gpu.a2000 -c cpu:2 -e "$est" -n "M1-118 fzg_width_wheel_check stage $st (R26/A101)" -- \
      python3 "$HERE/analyse.py" run --stage "$st" --binary "$BIN" --out "$OUT"
  fi
}

if [[ "$STAGE" == "1" || "$STAGE" == "all" ]]; then
  run_gpu_stage "1" "15m"
  echo "[stage1] Checking 2 mm health before proceeding..."
  python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --stage-check 1
fi

if [[ "$STAGE" == "2" || "$STAGE" == "all" ]]; then
  run_gpu_stage "2" "150m"
  echo "[judge] Judging all runs, computing SHA-256 digests, and rendering 2D slices..."
  python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --render-slices
fi
