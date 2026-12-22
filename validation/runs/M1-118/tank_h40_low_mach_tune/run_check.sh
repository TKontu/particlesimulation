#!/usr/bin/env bash
# M1-118 tank_h40 tighter low-Mach operating-point sweep: RTX A2000 runner (R26/A100).
# LLM-built (R26/A100), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-118/tank_h40_low_mach_tune/run_check.sh /work/particlesimulation-data/validation/runs/M1-118/tank_h40_low_mach_tune/run1
#
# Runs Stage 1 (P1, P2, P3: splash_4mm, tank_h40 order 0, rest_edges_4mm) and,
# ONLY if at least one Stage-1 point passes all 3 checks, Stage 2 full 12/12
# confirmation on the passing point with largest tank_h40 speed margin.
# Uses one RTX A2000 gq lease (never paused GPU 3, never RTX 3090).
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/tank_h40_low_mach_tune"
OUT="$1"
mkdir -p "$OUT"

echo "==> Building release binaries (particlesimulation + still_water/watch)..."
gq run -c cpu:4 -e 15m -n "M1-118 low-Mach tune release build (R26/A100)" -- bash -c "
  cargo build --release --locked --manifest-path '$ROOT/Cargo.toml' &&
  cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml'
"

PROG="$ROOT/target/release/particlesimulation"
WATCH="$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water"

cp "$PROG" "$OUT/particlesimulation"
cp "$WATCH" "$OUT/m1118-still-water"

echo "==> Preparing Stage-1 cases (P1, P2, P3)..."
python3 "$HERE/analyse.py" prepare-stage1 "$OUT"

run_stage1_point() {
  local pt="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local pdir="$OUT/$pt"
  mkdir -p "$pdir"

  if [ ! -f "$pdir/splash_4mm/record.json" ]; then
    echo "==> [Stage 1 / $pt] splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${pt}_splash_4mm.json" "$pdir/splash_4mm" --save-every 0.005
  fi

  if [ ! -f "$pdir/tank_order_0/result.json" ]; then
    echo "==> [Stage 1 / $pt] tank_h40 order 0..."
    mkdir -p "$pdir/tank_order_0"
    "$watch" "$OUT/cases/${pt}_tank_h40.json" "$pdir/tank_order_0" 0
  fi

  if [ ! -f "$pdir/rest_edges_4mm/record.json" ]; then
    echo "==> [Stage 1 / $pt] rest_edges_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${pt}_rest_edges_4mm.json" "$pdir/rest_edges_4mm" --save-every 0.003333333
  fi
}

run_stage2_point() {
  local pt="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local pdir="$OUT/$pt"
  mkdir -p "$pdir"

  python3 "$HERE/analyse.py" prepare-stage2 "$OUT" --point "$pt"

  # Same-card baseline mixed_2mm (listless_float4 = true, gate off) for throughput parity
  if [ ! -f "$OUT/baseline_mixed_2mm_listless/record.json" ]; then
    echo "==> [Stage 2 / baseline] mixed_2mm (listless_float4=true, gate off)..."
    mkdir -p "$OUT/baseline_mixed_2mm_listless"
    "$prog" run "$OUT/cases/baseline_mixed_2mm_listless.json" --out "$OUT/baseline_mixed_2mm_listless/record.json" \
      --resume "$OUT/cases/base_2mm_3s_baseline_listless.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  # Remaining 4 tank_h40 memory orders (1..4)
  for k in 1 2 3 4; do
    if [ ! -f "$pdir/tank_order_$k/result.json" ]; then
      echo "==> [Stage 2 / $pt] tank_h40 order $k..."
      mkdir -p "$pdir/tank_order_$k"
      "$watch" "$OUT/cases/${pt}_tank_h40.json" "$pdir/tank_order_$k" "$k"
    fi
  done

  # ring_2mm
  if [ ! -f "$pdir/ring_2mm/record.json" ]; then
    echo "==> [Stage 2 / $pt] ring_2mm..."
    mkdir -p "$pdir/ring_2mm"
    "$prog" run "$OUT/cases/${pt}_ring_2mm.json" --out "$pdir/ring_2mm/record.json" || true
  fi

  # mixed_2mm (standard)
  if [ ! -f "$pdir/mixed_2mm/record.json" ]; then
    echo "==> [Stage 2 / $pt] mixed_2mm (standard)..."
    mkdir -p "$pdir/mixed_2mm"
    "$prog" run "$OUT/cases/${pt}_mixed_2mm.json" --out "$pdir/mixed_2mm/record.json" \
      --resume "$OUT/cases/${pt}_base_2mm_3s.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  # mixed_2mm (listless_float4 = true)
  if [ ! -f "$pdir/mixed_2mm_listless/record.json" ]; then
    echo "==> [Stage 2 / $pt] mixed_2mm (listless_float4=true)..."
    mkdir -p "$pdir/mixed_2mm_listless"
    "$prog" run "$OUT/cases/${pt}_mixed_2mm_listless.json" --out "$pdir/mixed_2mm_listless/record.json" \
      --resume "$OUT/cases/${pt}_base_2mm_3s_listless.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  # couette_050 (locked Morris; exit 1 expected because locked Morris misses 3% torque limit)
  if [ ! -f "$pdir/couette_050_morris/record.json" ]; then
    echo "==> [Stage 2 / $pt] couette_050 (locked Morris)..."
    mkdir -p "$pdir/couette_050_morris"
    "$prog" run "$OUT/cases/${pt}_couette_050_morris.json" --out "$pdir/couette_050_morris/record.json" || true
  fi

  # couette_050 (monaghan_central)
  if [ ! -f "$pdir/couette_050_central/record.json" ]; then
    echo "==> [Stage 2 / $pt] couette_050 (monaghan_central)..."
    mkdir -p "$pdir/couette_050_central"
    "$prog" run "$OUT/cases/${pt}_couette_050_central.json" --out "$pdir/couette_050_central/record.json" || true
  fi
}

run_gpu_stages() {
  for pt in P1 P2 P3; do
    run_stage1_point "$pt"
  done

  local sel
  sel="$(python3 "$HERE/analyse.py" select-stage2 "$OUT")"
  echo "==> Pre-committed Stage-2 selection after Stage 1: $sel"
  if [ "$sel" != "none" ]; then
    run_stage2_point "$sel"
  else
    echo "==> No Stage-1 point passed all 3 checks; skipping Stage 2 per RULES.md."
  fi
}

export -f run_stage1_point run_stage2_point run_gpu_stages
export OUT HERE

echo "==> Leasing RTX A2000 via gq..."
gq run -c gpu.a2000 -c cpu:2 -e 25m -n "M1-118 tank_h40 low-Mach tune sweep (R26/A100)" -- bash -c 'run_gpu_stages'

echo "==> Judging results and rendering 2D slices..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
