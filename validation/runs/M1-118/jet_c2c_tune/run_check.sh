#!/usr/bin/env bash
# M1-118 Zero-Edit RTX A2000 Sweep of A103 Rank #1 jet_032 Cures T1 & T2 (below_ksum = 0.90) (R26/A104).
# Usage:
#   bash validation/runs/M1-118/jet_c2c_tune/run_check.sh [OUT_DIR]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/jet_c2c_tune"
OUT="${1:-/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_tune/run1}"

BIN="$ROOT/target/release/particlesimulation"
GQ="/work/gpuqueue/bin/gq"
export PATH="/usr/local/cuda/bin:$PATH"

if [[ ! -x "$BIN" ]]; then
  echo "[build] Building release particlesimulation..."
  if [[ -n "${GQ_LEASE:-}" ]]; then
    cargo build --release --locked --bin particlesimulation --manifest-path "$ROOT/Cargo.toml"
  else
    "$GQ" run -c cpu:4 -e 15m -n "M1-118 jet_c2c_tune release build (R26/A104)" -- \
      cargo build --release --locked --bin particlesimulation --manifest-path "$ROOT/Cargo.toml"
  fi
fi

echo "[prepare-stage1] Generating and preflight-checking Stage 1 (T1 & T2) cases in $OUT..."
python3 "$HERE/analyse.py" prepare-stage1 --binary "$BIN" --out "$OUT"

if [[ -n "${GQ_LEASE:-}" ]]; then
  echo "[stage1] Already inside gq lease $GQ_LEASE; running Stage 1 screen..."
  python3 "$HERE/analyse.py" run-stage1 --out "$OUT"
else
  echo "[stage1] Submitting Stage 1 screen to gq (gpu.a2000 cpu:2, est=35m)..."
  "$GQ" run -c gpu.a2000 -c cpu:2 -e 35m -n "M1-118 jet_c2c_tune Stage 1 T1+T2 (R26/A104)" -- \
    python3 "$HERE/analyse.py" run-stage1 --out "$OUT"
fi

SELECTED="$(python3 "$HERE/analyse.py" select-stage2 --out "$OUT")"
if [[ "$SELECTED" != "none" ]]; then
  echo "[prepare-stage2] Stage 1 winner=$SELECTED; preparing Stage 2 + same-card baseline..."
  python3 "$HERE/analyse.py" prepare-stage2 --out "$OUT" --candidate "$SELECTED"
  if [[ -n "${GQ_LEASE:-}" ]]; then
    echo "[stage2] Already inside gq lease $GQ_LEASE; running Stage 2 ($SELECTED)..."
    python3 "$HERE/analyse.py" run-stage2 --out "$OUT" --candidate "$SELECTED"
  else
    echo "[stage2] Submitting Stage 2 ($SELECTED) to gq (gpu.a2000 cpu:2, est=35m)..."
    "$GQ" run -c gpu.a2000 -c cpu:2 -e 35m -n "M1-118 jet_c2c_tune Stage 2 $SELECTED (R26/A104)" -- \
      python3 "$HERE/analyse.py" run-stage2 --out "$OUT" --candidate "$SELECTED"
  fi
else
  echo "[stage2] Neither T1 nor T2 passed Stage 1; skipping Stage 2 cleanly (stage1_no_operating_point)."
fi

echo "[judge] Judging outputs and rendering 2D slices..."
python3 "$HERE/analyse.py" judge --out "$OUT" --report-dir "$HERE" --render-slices
