#!/usr/bin/env bash
# M1-118 monaghan_central resolution scaling on splash_2mm vs splash_4mm (R26/A98).
# Usage:
#   bash validation/runs/M1-118/central_splash_2mm/run_check.sh [OUT_DIR] [--stage 1|2|all]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/central_splash_2mm"
OUT="${1:-/work/particlesimulation-data/validation/runs/M1-118/central_splash_2mm/run1}"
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
  "$GQ" run -c "cpu:4" -e 12m -n "M1-118 central_splash_2mm release build (R26/A98)" -- \
    cargo build --release --locked --bin particlesimulation
fi

echo "[stage1] Building 4 SceneCase JSONs and running --init-only preflight in $OUT..."
python3 "$HERE/analyse.py" prepare --binary "$BIN" --out "$OUT"

if [[ "$STAGE" == "1" ]]; then
  echo "[done] Stage 1 preflight complete."
  exit 0
fi

run_gpu() {
  local est="$1"
  if [[ -n "${GQ_LEASE:-}" ]]; then
    echo "[stage2] Inside gq lease $GQ_LEASE; running 4mm & 2mm splash pairs..."
    python3 "$HERE/analyse.py" run --binary "$BIN" --out "$OUT"
  else
    echo "[stage2] Submitting 4mm & 2mm splash pairs to gq (gpu.a2000 cpu:2, est=$est)..."
    "$GQ" run -c gpu.a2000 -c cpu:2 -e "$est" -n "M1-118 central_splash_2mm 4mm+2mm runs (R26/A98)" -- \
      python3 "$HERE/analyse.py" run --binary "$BIN" --out "$OUT"
  fi
}

if [[ "$STAGE" == "2" || "$STAGE" == "all" ]]; then
  run_gpu "50m"
fi

echo "[judge] Judging all runs, computing torque decomposition & SHA-256 digests, and rendering 2D slices..."
python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --render-slices
