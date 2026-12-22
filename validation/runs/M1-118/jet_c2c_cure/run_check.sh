#!/usr/bin/env bash
# M1-118 Foundation: Decision 0033 §1 jet_032 Cure C2c + below_ksum = 0.95 on exact_wall_map (R26/A99).
# Usage:
#   bash validation/runs/M1-118/jet_c2c_cure/run_check.sh [OUT_DIR]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/jet_c2c_cure"
OUT="${1:-/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_cure/run1}"

BIN="$ROOT/target/release/particlesimulation"
GQ="/work/gpuqueue/bin/gq"
export PATH="/usr/local/cuda/bin:$PATH"

if [[ ! -x "$BIN" ]]; then
  echo "[build] Building release particlesimulation..."
  if [[ -n "${GQ_LEASE:-}" ]]; then
    cargo build --release --locked --bin particlesimulation --manifest-path "$ROOT/Cargo.toml"
  else
    "$GQ" run -c cpu:4 -e 15m -n "M1-118 jet_c2c_cure release build (R26/A99)" -- \
      cargo build --release --locked --bin particlesimulation --manifest-path "$ROOT/Cargo.toml"
  fi
fi

echo "[prepare] Generating and preflight-checking baseline + Candidate #1 cases in $OUT..."
python3 "$HERE/analyse.py" prepare --binary "$BIN" --out "$OUT"

if [[ -n "${GQ_LEASE:-}" ]]; then
  echo "[run] Already inside gq lease $GQ_LEASE; running validation suite..."
  python3 "$HERE/analyse.py" run --out "$OUT"
else
  echo "[run] Submitting validation suite to gq (gpu.a2000 cpu:2, est=75m)..."
  "$GQ" run -c gpu.a2000 -c cpu:2 -e 75m -n "M1-118 jet_c2c_cure validation (R26/A99)" -- \
    python3 "$HERE/analyse.py" run --out "$OUT"
fi

echo "[judge] Judging outputs and rendering 2D slices..."
python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --render-slices
