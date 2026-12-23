#!/usr/bin/env bash
# M1-115 CUDA Kernel-Floor Sprint Lane 2: Warp-AABB Tile Compaction & Algebraic Slimming (wcsph.listless_slim_f32, R26/A114).
# LLM-built (R26/A114), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-115/listless_slim_f32/run_check.sh /work/particlesimulation-data/validation/runs/M1-115/listless_slim_f32/run1
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-115/listless_slim_f32"
OUT="$1"
BASE_STATE="/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin"

case "$(realpath -m "$OUT")" in
  "$(realpath "$ROOT")"/*)
    echo "error: OUT ($OUT) must lie outside the git repository" >&2
    exit 2
    ;;
esac

if [ ! -f "$BASE_STATE" ]; then
  echo "error: missing base_2mm_3s.bin at $BASE_STATE" >&2
  exit 2
fi

mkdir -p "$OUT"

echo "==> Building release binaries (particlesimulation + still_water/watch) & capturing ptxas sm_86..."
gq run -c cpu:4 -e 15m -n "M1-115 A114 release build + ptxas" -- bash -c "
  env CARGO_BUILD_JOBS=4 cargo build --release --features gpu --locked --manifest-path '$ROOT/Cargo.toml' --bin particlesimulation &&
  env CARGO_BUILD_JOBS=4 cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml' &&
  nvcc -ptx -arch=compute_80 -o '$OUT/listless_slim.ptx' '$ROOT/kernels/listless_slim.cu' &&
  {
    echo '=== listless_slim.ptx ==='
    ptxas -v --gpu-name=sm_86 '$OUT/listless_slim.ptx' -o '$OUT/listless_slim.cubin' 2>&1
  } > '$OUT/ptxas_sm86.txt' &&
  rm -f '$OUT/listless_slim.cubin'
"

cp "$ROOT/target/release/particlesimulation" "$OUT/particlesimulation"
cp "$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water" "$OUT/m1118-still-water"

echo "==> Preparing Stage 1 & Stage 2 cases and patched states..."
python3 "$HERE/analyse.py" prepare "$OUT"

run_gpu_all() {
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local gpu_id="${CUDA_VISIBLE_DEVICES%%,*}"
  if [ -z "$gpu_id" ]; then
    echo "error: CUDA_VISIBLE_DEVICES is empty inside GPU lease" >&2
    exit 7
  fi

  query_smi() {
    nvidia-smi -i "$gpu_id" --query-gpu=clocks.sm,temperature.gpu,power.draw --format=csv,noheader,nounits
  }

  run_one_mixed() {
    local name="$1"
    local case_json="$2"
    local state_bin="$3"
    local rdir="$OUT/stage1_mixed/$name"
    if [ -f "$rdir/record.json" ]; then
      echo "==> [Stage 1 mixed / $name] already done; skipping."
      return 0
    fi
    mkdir -p "$rdir"
    local before after
    before="$(query_smi)"
    echo "==> [Stage 1 mixed / $name] starting (before: $before)..."
    "$prog" run "$case_json" \
      --out "$rdir/record.json" \
      --resume "$state_bin" \
      --allow-other-revision \
      --allow-other-cfl \
      --end-time 3.0136 \
      --save-every 1
    after="$(query_smi)"
    python3 -c 'import json,sys; json.dump({"before":sys.argv[1],"after":sys.argv[2],"gpu_id":sys.argv[3]}, open(sys.argv[4],"w"), indent=2)' \
      "$before" "$after" "$gpu_id" "$rdir/telemetry.json"
    echo "==> [Stage 1 mixed / $name] done (after: $after)."
  }

  # Discarded 1500-step warm-up on this card
  if [ ! -f "$OUT/stage1_mixed/warmup_done" ]; then
    echo "==> [Stage 1 mixed] 1500-step discarded warm-up..."
    mkdir -p "$OUT/stage1_mixed/warmup"
    "$prog" run "$OUT/cases/mixed_B.json" \
      --out "$OUT/stage1_mixed/warmup/record.json" \
      --resume "$OUT/cases/base_2mm_3s_B.bin" \
      --allow-other-revision \
      --allow-other-cfl \
      --end-time 3.0168 \
      --save-every 1
    touch "$OUT/stage1_mixed/warmup_done"
  fi

  # Primary pair interleaved: A1 -> B1 -> A2 -> B2
  run_one_mixed A1 "$OUT/cases/mixed_A.json" "$OUT/cases/base_2mm_3s_A.bin"
  run_one_mixed B1 "$OUT/cases/mixed_B.json" "$OUT/cases/base_2mm_3s_B.bin"
  run_one_mixed A2 "$OUT/cases/mixed_A.json" "$OUT/cases/base_2mm_3s_A.bin"
  run_one_mixed B2 "$OUT/cases/mixed_B.json" "$OUT/cases/base_2mm_3s_B.bin"

  # Secondary pair (plain C_041_M2 + wall_map_fast_f32) interleaved on the same warm lease: Ap1 -> Bp1 -> Ap2 -> Bp2
  run_one_mixed Ap1 "$OUT/cases/mixed_Ap.json" "$OUT/cases/base_2mm_3s_Ap.bin"
  run_one_mixed Bp1 "$OUT/cases/mixed_Bp.json" "$OUT/cases/base_2mm_3s_Bp.bin"
  run_one_mixed Ap2 "$OUT/cases/mixed_Ap.json" "$OUT/cases/base_2mm_3s_Ap.bin"
  run_one_mixed Bp2 "$OUT/cases/mixed_Bp.json" "$OUT/cases/base_2mm_3s_Bp.bin"

  # Stage 2: 8-case equal-accuracy canary gate
  local s2="$OUT/stage2_canary"
  mkdir -p "$s2"

  # 1. tank_h40 (5 orders 0..4, w/ cures + wall_map_fast_f32 + listless_slim_f32)
  for k in 0 1 2 3 4; do
    if [ ! -f "$s2/tank_order_$k/result.json" ]; then
      echo "==> [Stage 2 1/8] tank_h40 order $k..."
      mkdir -p "$s2/tank_order_$k"
      "$watch" "$OUT/cases/s2_tank_h40.json" "$s2/tank_order_$k" "$k" || true
    fi
  done

  # 2. tank_h40_plain (plain C_041_M2 + wall_map_fast_f32 + listless_slim_f32)
  if [ ! -f "$s2/tank_h40_plain/record.json" ]; then
    echo "==> [Stage 2 2/8] tank_h40_plain (C_041_M2)..."
    mkdir -p "$s2/tank_h40_plain"
    "$prog" run "$OUT/cases/s2_tank_h40_plain.json" --out "$s2/tank_h40_plain/record.json" > "$s2/tank_h40_plain/run.log" 2>&1 || true
  fi

  # 3. rest_edges_4mm (4 orders 0..3, w/ cures)
  if [ ! -f "$s2/rest_edges_order_0/record.json" ]; then
    echo "==> [Stage 2 3/8] rest_edges_4mm order 0..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2_rest_edges_4mm.json" "$s2/rest_edges_order_0" --save-every 0.003333333 || true
  fi
  for k in 1 2 3; do
    if [ ! -f "$s2/rest_edges_order_$k/record.json" ]; then
      echo "==> [Stage 2 3/8] rest_edges_4mm order $k..."
      python3 "$HERE/analyse.py" shuffle-rest-edges "$OUT" --seed "$k"
      python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2_rest_edges_4mm.json" "$s2/rest_edges_order_$k" \
        --save-every 0.003333333 --resume "$OUT/cases/s2_rest_edges_order_${k}.bin" || true
    fi
  done

  # 4. splash_4mm (on-branch listless_slim_f32=false baseline + listless_slim_f32=true candidate)
  if [ ! -f "$s2/splash_4mm_base/record.json" ]; then
    echo "==> [Stage 2 4/8] splash_4mm baseline (listless_slim_f32=false)..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2_splash_4mm_base.json" "$s2/splash_4mm_base" --save-every 0.05 || true
  fi
  if [ ! -f "$s2/splash_4mm/record.json" ]; then
    echo "==> [Stage 2 4/8] splash_4mm candidate (listless_slim_f32=true)..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2_splash_4mm.json" "$s2/splash_4mm" --save-every 0.005 || true
  fi

  # 5. jet_032 (cfl_jet = (1.2/1.1) * 0.41, w/ cures)
  if [ ! -f "$s2/jet_032/record.json" ]; then
    echo "==> [Stage 2 5/8] jet_032..."
    mkdir -p "$s2/jet_032"
    "$prog" run "$OUT/cases/s2_jet_032.json" --out "$s2/jet_032/record.json" --frames "$s2/jet_032/frames" || true
  fi

  # 6. ring_2mm (w/ cures)
  if [ ! -f "$s2/ring_2mm/record.json" ]; then
    echo "==> [Stage 2 6/8] ring_2mm..."
    mkdir -p "$s2/ring_2mm"
    "$prog" run "$OUT/cases/s2_ring_2mm.json" --out "$s2/ring_2mm/record.json" > "$s2/ring_2mm/run.log" 2>&1 || true
  fi

  # 7. fall_4mm (w/ cures)
  if [ ! -f "$s2/fall_4mm/record.json" ]; then
    echo "==> [Stage 2 7/8] fall_4mm..."
    mkdir -p "$s2/fall_4mm"
    "$prog" run "$OUT/cases/s2_fall_4mm.json" --out "$s2/fall_4mm/record.json" --frames "$s2/fall_4mm/frames" || true
  fi

  # 8. film_roll & film_thin (w/ cures)
  for fn in film_roll film_thin; do
    if [ ! -f "$s2/$fn/record.json" ] && [ ! -f "$s2/$fn/run.log" ]; then
      echo "==> [Stage 2 8/8] $fn..."
      mkdir -p "$s2/$fn"
      "$prog" run "$OUT/cases/s2_${fn}.json" --out "$s2/$fn/record.json" > "$s2/$fn/run.log" 2>&1 || true
    fi
  done
}

export ROOT HERE OUT BASE_STATE
export -f run_gpu_all

echo "==> Running Stage 1 warm-card mixed_2mm & Stage 2 8-case canary gate under ONE RTX A2000 lease..."
gq run -c gpu.a2000 -c cpu:2 -e 55m -n "M1-115 A114 listless_slim_f32 Stage1+2" -- bash -c "set -euo pipefail; run_gpu_all"

echo "==> Judging results, rendering 2D slice figure, and verifying byte-identical determinism..."
TMP_PASS1="$(mktemp -d)"
trap 'rm -rf "$TMP_PASS1"' EXIT
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
cp "$HERE/result.json" "$TMP_PASS1/result_pass1.json"
cp "$HERE/table.md" "$TMP_PASS1/table_pass1.md"
cp "$HERE/SUMMARY.md" "$TMP_PASS1/SUMMARY_pass1.md"
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE"
cmp -s "$HERE/result.json" "$TMP_PASS1/result_pass1.json"
cmp -s "$HERE/table.md" "$TMP_PASS1/table_pass1.md"
cmp -s "$HERE/SUMMARY.md" "$TMP_PASS1/SUMMARY_pass1.md"
echo "==> Byte-identical judge re-run verified!"
