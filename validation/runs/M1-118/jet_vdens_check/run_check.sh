#!/usr/bin/env bash
# Confirmatory RTX A2000 check of wcsph.wall_density_prescribed_velocity = true (M1-118, R26/A90).
# Usage:
#   bash validation/runs/M1-118/jet_vdens_check/run_check.sh [OUT_DIR] [--stage 1|2|all]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/jet_vdens_check"
OUT="${1:-/work/particlesimulation-data/validation/runs/M1-118/jet_vdens_check/run1}"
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
  echo "[build] Building release particlesimulation under cpu:4 lease..."
  "$GQ" run -c "cpu:4" -e 12m -n "M1-118 jet_vdens_check release build" -- \
    cargo build --release --locked --bin particlesimulation
fi

echo "[prepare] Generating and preflight-checking case JSONs in $OUT..."
python3 "$HERE/analyse.py" prepare --binary "$BIN" --out "$OUT"

if [[ "$STAGE" == "1" ]]; then
  EST="25m"
elif [[ "$STAGE" == "2" ]]; then
  EST="80m"
else
  EST="105m"
fi

if [[ -n "${GQ_LEASE:-}" ]]; then
  echo "[run] Already inside gq lease $GQ_LEASE; running stage=$STAGE..."
  python3 "$HERE/analyse.py" run --stage "$STAGE" --out "$OUT"
else
  echo "[run] Submitting stage=$STAGE to gq (gpu.a2000 cpu:2, est=$EST)..."
  "$GQ" run -c gpu.a2000 -c cpu:2 -e "$EST" -n "M1-118 jet_vdens_check stage $STAGE (R26/A90)" -- \
    python3 "$HERE/analyse.py" run --stage "$STAGE" --out "$OUT"
fi

echo "[judge] Judging outputs and rendering slices..."
python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --render-slices
