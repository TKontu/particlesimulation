#!/usr/bin/env bash
# M1-118 Foundation: Isolate wall_map_corner_convex_only alone & cure jet_032 hybrid (R26/A92).
# Usage:
#   bash validation/runs/M1-118/jet_and_convex_cure/run_check.sh [OUT_DIR] [--stage a|b1|b2|all]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/jet_and_convex_cure"
OUT="${1:-/work/particlesimulation-data/validation/runs/M1-118/jet_and_convex_cure/run1}"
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
  echo "[build] Building release particlesimulation..."
  cargo build --release --locked --bin particlesimulation --manifest-path "$ROOT/Cargo.toml"
fi

echo "[prepare] Generating and preflight-checking Stage A & Stage B1 case JSONs in $OUT..."
python3 "$HERE/analyse.py" prepare --binary "$BIN" --out "$OUT"

if [[ "$STAGE" == "a" ]]; then
  EST="30m"
elif [[ "$STAGE" == "b1" ]]; then
  EST="35m"
elif [[ "$STAGE" == "b2" ]]; then
  EST="55m"
else
  EST="110m"
fi

if [[ -n "${GQ_LEASE:-}" ]]; then
  echo "[run] Already inside gq lease $GQ_LEASE; running stage=$STAGE..."
  python3 "$HERE/analyse.py" run --stage "$STAGE" --out "$OUT"
else
  echo "[run] Submitting stage=$STAGE to gq (gpu.a2000 cpu:2, est=$EST)..."
  "$GQ" run -c gpu.a2000 -c cpu:2 -e "$EST" -n "M1-118 jet_and_convex_cure stage $STAGE (R26/A92)" -- \
    python3 "$HERE/analyse.py" run --stage "$STAGE" --out "$OUT"
fi

echo "[judge] Judging outputs and rendering 2D slices..."
python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --render-slices
