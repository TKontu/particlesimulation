#!/usr/bin/env bash
# M1-118 tank_h40 low-Mach quartic gate: RTX A2000 validation runner (R26/A96).
# LLM-built (R26/A96), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-118/tank_h40_low_mach_gate/run_check.sh /work/particlesimulation-data/validation/runs/M1-118/tank_h40_low_mach_gate/run1
#
# Runs Candidate #1 (and at most ONE pre-committed bounded fallback per RULES.md)
# under one RTX A2000 gq lease (never paused GPU 3, never RTX 3090).
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/tank_h40_low_mach_gate"
OUT="$1"
mkdir -p "$OUT"

echo "==> Building release binaries (particlesimulation + still_water/watch)..."
gq run -c cpu:4 -e 15m -n "M1-118 low-Mach gate release build (R26/A96)" -- bash -c "
  cargo build --release --locked --manifest-path '$ROOT/Cargo.toml' &&
  cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml'
"

PROG="$ROOT/target/release/particlesimulation"
WATCH="$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water"

cp "$PROG" "$OUT/particlesimulation"
cp "$WATCH" "$OUT/m1118-still-water"

echo "==> Preparing baseline_ll and primary cases..."
python3 "$HERE/analyse.py" prepare "$OUT" --candidate baseline_ll
python3 "$HERE/analyse.py" prepare "$OUT" --candidate primary

run_candidate() {
  local cand="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local cdir="$OUT/$cand"
  mkdir -p "$cdir"

  # 1. tank_h40 across all 5 memory orders (0..4)
  for k in 0 1 2 3 4; do
    if [ ! -f "$cdir/tank_order_$k/result.json" ]; then
      echo "==> [$cand] tank_h40 order $k..."
      mkdir -p "$cdir/tank_order_$k"
      "$watch" "$OUT/cases/${cand}_tank_h40.json" "$cdir/tank_order_$k" "$k"
    fi
  done

  # 2. rest_edges_4mm
  if [ ! -f "$cdir/rest_edges_4mm/record.json" ]; then
    echo "==> [$cand] rest_edges_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${cand}_rest_edges_4mm.json" "$cdir/rest_edges_4mm" --save-every 0.003333333
  fi

  # 3. ring_2mm
  if [ ! -f "$cdir/ring_2mm/record.json" ]; then
    echo "==> [$cand] ring_2mm..."
    mkdir -p "$cdir/ring_2mm"
    "$prog" run "$OUT/cases/${cand}_ring_2mm.json" --out "$cdir/ring_2mm/record.json" || true
  fi

  # 4. splash_4mm
  if [ ! -f "$cdir/splash_4mm/record.json" ]; then
    echo "==> [$cand] splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${cand}_splash_4mm.json" "$cdir/splash_4mm" --save-every 0.005
  fi

  # 5a. mixed_2mm (standard)
  if [ ! -f "$cdir/mixed_2mm/record.json" ]; then
    echo "==> [$cand] mixed_2mm (standard)..."
    mkdir -p "$cdir/mixed_2mm"
    "$prog" run "$OUT/cases/${cand}_mixed_2mm.json" --out "$cdir/mixed_2mm/record.json" \
      --resume "$OUT/cases/${cand}_base_2mm_3s.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  # 5b. mixed_2mm (listless_float4 = true)
  if [ ! -f "$cdir/mixed_2mm_listless/record.json" ]; then
    echo "==> [$cand] mixed_2mm (listless_float4=true)..."
    mkdir -p "$cdir/mixed_2mm_listless"
    "$prog" run "$OUT/cases/${cand}_mixed_2mm_listless.json" --out "$cdir/mixed_2mm_listless/record.json" \
      --resume "$OUT/cases/${cand}_base_2mm_3s_listless.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  # 6a. couette_050 (locked Morris; exit 1 expected because locked Morris misses 3% torque limit)
  if [ ! -f "$cdir/couette_050_morris/record.json" ]; then
    echo "==> [$cand] couette_050 (locked Morris)..."
    mkdir -p "$cdir/couette_050_morris"
    "$prog" run "$OUT/cases/${cand}_couette_050_morris.json" --out "$cdir/couette_050_morris/record.json" || true
  fi

  # 6b. couette_050 (monaghan_central)
  if [ ! -f "$cdir/couette_050_central/record.json" ]; then
    echo "==> [$cand] couette_050 (monaghan_central)..."
    mkdir -p "$cdir/couette_050_central"
    "$prog" run "$OUT/cases/${cand}_couette_050_central.json" --out "$cdir/couette_050_central/record.json" || true
  fi
}

run_gpu_stages() {
  local prog="$OUT/particlesimulation"

  # Same-card baseline mixed_2mm (listless_float4 = true, gate off) for throughput comparison
  if [ ! -f "$OUT/baseline_mixed_2mm_listless/record.json" ]; then
    echo "==> [baseline] mixed_2mm (listless_float4=true, gate off)..."
    mkdir -p "$OUT/baseline_mixed_2mm_listless"
    "$prog" run "$OUT/cases/baseline_mixed_2mm_listless.json" --out "$OUT/baseline_mixed_2mm_listless/record.json" \
      --resume "$OUT/cases/base_2mm_3s_baseline_listless.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  run_candidate primary

  local fb
  fb="$(python3 "$HERE/analyse.py" decide-fallback "$OUT")"
  echo "==> Pre-committed fallback decision after primary: $fb"
  if [ "$fb" != "none" ]; then
    python3 "$HERE/analyse.py" prepare "$OUT" --candidate "$fb"
    run_candidate "$fb"
  fi
}

export -f run_candidate run_gpu_stages
export OUT HERE

echo "==> Leasing RTX A2000 via gq..."
gq run -c gpu.a2000 -c cpu:2 -e 55m -n "M1-118 tank_h40 low-Mach gate validation (R26/A96)" -- bash -c 'run_gpu_stages'

echo "==> Judging results and rendering 2D slices..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
