#!/usr/bin/env bash
# M1-118 tank_h40 host-computed gravity-scaled gate: RTX A2000 runner (R26/A102).
# LLM-built (R26/A102), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-118/tank_h40_gravity_gate/run_check.sh /work/particlesimulation-data/validation/runs/M1-118/tank_h40_gravity_gate/run1
#
# Runs Stage 1 (primary + at most ONE pre-committed bounded fallback per RULES.md)
# and, ONLY if Stage 1 passes all 3 checks, Stage 2 full foundation verification
# (tank_h40 5 orders, rest_edges_4mm 4 orders, ring_2mm, couette_050, mixed_2mm std+ll, fall_4mm)
# on RTX A2000 via gq (never paused GPU 3, never RTX 3090).
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/tank_h40_gravity_gate"
OUT="$1"
mkdir -p "$OUT"

echo "==> Building release binaries (particlesimulation + still_water/watch)..."
gq run -c cpu:4 -e 15m -n "M1-118 gravity-gate release build (R26/A102)" -- bash -c "
  cargo build --release --locked --manifest-path '$ROOT/Cargo.toml' &&
  cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml'
"

PROG="$ROOT/target/release/particlesimulation"
WATCH="$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water"

cp "$PROG" "$OUT/particlesimulation"
cp "$WATCH" "$OUT/m1118-still-water"

echo "==> Preparing Stage-1 primary cases..."
python3 "$HERE/analyse.py" prepare-stage1 "$OUT" --candidate primary

run_stage1_candidate() {
  local cand="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local cdir="$OUT/$cand"
  mkdir -p "$cdir"

  # 1. tank_h40 order 0
  if [ ! -f "$cdir/tank_order_0/result.json" ]; then
    echo "==> [Stage 1 / $cand] tank_h40 order 0..."
    mkdir -p "$cdir/tank_order_0"
    "$watch" "$OUT/cases/${cand}_tank_h40.json" "$cdir/tank_order_0" 0
  fi

  # 2. rest_edges_4mm order 0
  if [ ! -f "$cdir/rest_edges_order_0/record.json" ]; then
    echo "==> [Stage 1 / $cand] rest_edges_4mm order 0..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${cand}_rest_edges_4mm.json" "$cdir/rest_edges_order_0" --save-every 0.003333333
  fi

  # 3. splash_4mm
  if [ ! -f "$cdir/splash_4mm/record.json" ]; then
    echo "==> [Stage 1 / $cand] splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${cand}_splash_4mm.json" "$cdir/splash_4mm" --save-every 0.005
  fi
}

run_stage2_candidate() {
  local cand="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local cdir="$OUT/$cand"
  mkdir -p "$cdir"

  python3 "$HERE/analyse.py" prepare-stage2 "$OUT" --candidate "$cand"

  # Same-card baseline mixed_2mm (listless_float4 = true, gate off) for torque & throughput parity
  if [ ! -f "$OUT/baseline_mixed_2mm_listless/record.json" ]; then
    echo "==> [Stage 2 / baseline] mixed_2mm (listless_float4=true, gate off)..."
    mkdir -p "$OUT/baseline_mixed_2mm_listless"
    "$prog" run "$OUT/cases/baseline_mixed_2mm_listless.json" --out "$OUT/baseline_mixed_2mm_listless/record.json" \
      --resume "$OUT/cases/base_2mm_3s_baseline_listless.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  # 1. Remaining 4 tank_h40 memory orders (1..4)
  for k in 1 2 3 4; do
    if [ ! -f "$cdir/tank_order_$k/result.json" ]; then
      echo "==> [Stage 2 / $cand] tank_h40 order $k..."
      mkdir -p "$cdir/tank_order_$k"
      "$watch" "$OUT/cases/${cand}_tank_h40.json" "$cdir/tank_order_$k" "$k"
    fi
  done

  # 2. Remaining 3 rest_edges_4mm memory orders (1..3) from shuffled order-0 first state
  for k in 1 2 3; do
    if [ ! -f "$cdir/rest_edges_order_$k/record.json" ]; then
      echo "==> [Stage 2 / $cand] rest_edges_4mm order $k (shuffled seed $k)..."
      python3 "$HERE/analyse.py" shuffle-rest-edges "$OUT" --candidate "$cand" --seed "$k"
      python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${cand}_rest_edges_4mm.json" "$cdir/rest_edges_order_$k" \
        --save-every 0.003333333 --resume "$OUT/cases/${cand}_rest_edges_order_${k}.bin"
    fi
  done

  # 3. ring_2mm
  if [ ! -f "$cdir/ring_2mm/record.json" ]; then
    echo "==> [Stage 2 / $cand] ring_2mm..."
    mkdir -p "$cdir/ring_2mm"
    "$prog" run "$OUT/cases/${cand}_ring_2mm.json" --out "$cdir/ring_2mm/record.json" || true
  fi

  # 4a. couette_050 (locked Morris; exit 1 expected because locked Morris misses 3% torque limit)
  if [ ! -f "$cdir/couette_050_morris/record.json" ]; then
    echo "==> [Stage 2 / $cand] couette_050 (locked Morris)..."
    mkdir -p "$cdir/couette_050_morris"
    "$prog" run "$OUT/cases/${cand}_couette_050_morris.json" --out "$cdir/couette_050_morris/record.json" || true
  fi

  # 4b. couette_050 (monaghan_central)
  if [ ! -f "$cdir/couette_050_central/record.json" ]; then
    echo "==> [Stage 2 / $cand] couette_050 (monaghan_central)..."
    mkdir -p "$cdir/couette_050_central"
    "$prog" run "$OUT/cases/${cand}_couette_050_central.json" --out "$cdir/couette_050_central/record.json" || true
  fi

  # 5a. mixed_2mm (standard)
  if [ ! -f "$cdir/mixed_2mm/record.json" ]; then
    echo "==> [Stage 2 / $cand] mixed_2mm (standard)..."
    mkdir -p "$cdir/mixed_2mm"
    "$prog" run "$OUT/cases/${cand}_mixed_2mm.json" --out "$cdir/mixed_2mm/record.json" \
      --resume "$OUT/cases/${cand}_base_2mm_3s.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  # 5b. mixed_2mm (listless_float4 = true)
  if [ ! -f "$cdir/mixed_2mm_listless/record.json" ]; then
    echo "==> [Stage 2 / $cand] mixed_2mm (listless_float4=true)..."
    mkdir -p "$cdir/mixed_2mm_listless"
    "$prog" run "$OUT/cases/${cand}_mixed_2mm_listless.json" --out "$cdir/mixed_2mm_listless/record.json" \
      --resume "$OUT/cases/${cand}_base_2mm_3s_listless.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  # 6. fall_4mm (dam_break with 401 state_times_s)
  if [ ! -f "$cdir/fall_4mm/record.json" ]; then
    echo "==> [Stage 2 / $cand] fall_4mm..."
    mkdir -p "$cdir/fall_4mm"
    "$prog" run "$OUT/cases/${cand}_fall_4mm.json" --out "$cdir/fall_4mm/record.json"
  fi
}

run_gpu_stage1() {
  run_stage1_candidate primary

  local dec
  dec="$(python3 "$HERE/analyse.py" decide-stage1-fallback "$OUT")"
  echo "==> Pre-committed Stage-1 decision after primary: $dec"
  case "$dec" in
    fallback:*)
      local fb="${dec#fallback:}"
      python3 "$HERE/analyse.py" prepare-stage1 "$OUT" --candidate "$fb"
      run_stage1_candidate "$fb"
      ;;
  esac
}

run_gpu_stage2() {
  local sel="$1"
  run_stage2_candidate "$sel"
}

export -f run_stage1_candidate run_stage2_candidate run_gpu_stage1 run_gpu_stage2
export OUT HERE

echo "==> Leasing RTX A2000 via gq for Stage 1 fast screen..."
gq run -c gpu.a2000 -c cpu:2 -e 15m -n "M1-118 gravity-gate Stage 1 screen (R26/A102)" -- bash -c 'run_gpu_stage1'

SEL="$(python3 "$HERE/analyse.py" select-stage2 "$OUT")"
echo "==> Stage-2 selection: $SEL"
if [ "$SEL" != "none" ]; then
  echo "==> Leasing RTX A2000 via gq for Stage 2 full foundation verification ($SEL)..."
  gq run -c gpu.a2000 -c cpu:2 -e 55m -n "M1-118 gravity-gate Stage 2 ($SEL, R26/A102)" -- bash -c "run_gpu_stage2 '$SEL'"
else
  echo "==> Stage 1 failed; skipping Stage 2 cleanly per RULES.md."
fi

echo "==> Judging results and rendering 2D slices..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
