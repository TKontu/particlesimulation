#!/usr/bin/env bash
# M1-115 CUDA Kernel-Floor Sprint Lane 3: Bit-Identical Elementwise Fusions, 192 B GPU Wall-Load
# Reduction, Batched Guard Syncs, & Official <= 0.300 GPU-h/s Full Small-Set Close-Out (R26/A115).
# LLM-built (R26/A115), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-115/cuda_floor_closeout/run_check.sh /work/particlesimulation-data/validation/runs/M1-115/cuda_floor_closeout/run1
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-115/cuda_floor_closeout"
OUT="$1"
BASE_COMMIT="7ee2564eb630f3017a80cfe95aed8134f449c222"
BASE_STATE="/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin"
FIG20_LOCAL="$ROOT/validation/runs/M1-027/fig20_curves.csv"
FIG20_SRC="/work/particlesimulation/validation/runs/M1-027/fig20_curves.csv"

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

BASE_TMP=""
COPIED_FIG20=0
cleanup() {
  if [ -n "$BASE_TMP" ] && [ -d "$BASE_TMP" ]; then
    rm -rf "$BASE_TMP"
  fi
  if [ "$COPIED_FIG20" -eq 1 ] && [ -f "$FIG20_LOCAL" ]; then
    rm -f "$FIG20_LOCAL"
  fi
}
trap cleanup EXIT

if [ ! -f "$FIG20_LOCAL" ] && [ -f "$FIG20_SRC" ]; then
  cp "$FIG20_SRC" "$FIG20_LOCAL"
  COPIED_FIG20=1
fi

echo "==> Building base_7ee2564 and Lane 3 HEAD release binaries + capturing ptxas sm_86..."
BASE_TMP="/tmp/ps-base-7ee2564-$$"
rm -rf "$BASE_TMP"
mkdir -p "$BASE_TMP"
git -C "$ROOT" archive "$BASE_COMMIT" | tar -x -C "$BASE_TMP"

gq run -c cpu:8 -e 20m -n "M1-115 A115 release builds (base+HEAD) + ptxas" -- bash -c "
  set -euo pipefail
  export CARGO_BUILD_JOBS=4
  if [ ! -x '$OUT/particlesimulation_base' ]; then
    cargo build --release --features gpu --locked --manifest-path '$BASE_TMP/Cargo.toml' --bin particlesimulation
    cp '$BASE_TMP/target/release/particlesimulation' '$OUT/particlesimulation_base'
  fi
  cargo build --release --features gpu --locked --manifest-path '$ROOT/Cargo.toml' --bin particlesimulation
  cp '$ROOT/target/release/particlesimulation' '$OUT/particlesimulation'
  nvcc -ptx -arch=compute_80 -o '$OUT/listless.ptx' '$ROOT/kernels/listless.cu'
  nvcc -ptx -arch=compute_80 -o '$OUT/wcsph.ptx' '$ROOT/kernels/wcsph.cu'
  nvcc -ptx -arch=compute_80 -fmad=false -o '$OUT/pool.ptx' '$ROOT/kernels/pool.cu'
  {
    echo '=== listless.ptx ==='
    ptxas -v --gpu-name=sm_86 '$OUT/listless.ptx' -o '$OUT/listless.cubin' 2>&1
    echo '=== wcsph.ptx ==='
    ptxas -v --gpu-name=sm_86 '$OUT/wcsph.ptx' -o '$OUT/wcsph.cubin' 2>&1
    echo '=== pool.ptx ==='
    ptxas -v --gpu-name=sm_86 '$OUT/pool.ptx' -o '$OUT/pool.cubin' 2>&1
  } > '$OUT/ptxas_sm86.txt'
  rm -f '$OUT/listless.cubin' '$OUT/wcsph.cubin' '$OUT/pool.cubin'
"

echo "==> Preparing Stage 1 warm-card interleaved mixed_2mm cases & patched states..."
python3 "$HERE/analyse.py" prepare "$OUT"

run_stage1_mixed() {
  local prog_base="$OUT/particlesimulation_base"
  local prog_new="$OUT/particlesimulation"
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
    local prog="$2"
    local case_json="$3"
    local state_bin="$4"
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

  # Discarded 1500-step thermal warm-up on this card
  if [ ! -f "$OUT/stage1_mixed/warmup_done" ]; then
    echo "==> [Stage 1 mixed] 1500-step discarded thermal warm-up..."
    mkdir -p "$OUT/stage1_mixed/warmup"
    "$prog_new" run "$OUT/cases/mixed_primary.json" \
      --out "$OUT/stage1_mixed/warmup/record.json" \
      --resume "$OUT/cases/base_2mm_3s_primary.bin" \
      --allow-other-revision \
      --allow-other-cfl \
      --end-time 3.0168 \
      --save-every 1
    touch "$OUT/stage1_mixed/warmup_done"
  fi

  # Primary pair interleaved: A1 (base_7ee2564) -> B1 (HEAD) -> A2 -> B2
  run_one_mixed A1 "$prog_base" "$OUT/cases/mixed_primary.json" "$OUT/cases/base_2mm_3s_primary.bin"
  run_one_mixed B1 "$prog_new"  "$OUT/cases/mixed_primary.json" "$OUT/cases/base_2mm_3s_primary.bin"
  run_one_mixed A2 "$prog_base" "$OUT/cases/mixed_primary.json" "$OUT/cases/base_2mm_3s_primary.bin"
  run_one_mixed B2 "$prog_new"  "$OUT/cases/mixed_primary.json" "$OUT/cases/base_2mm_3s_primary.bin"

  # Secondary pair (plain C_041_M2) interleaved on the same warm lease: Ap1 -> Bp1 -> Ap2 -> Bp2
  run_one_mixed Ap1 "$prog_base" "$OUT/cases/mixed_plain.json" "$OUT/cases/base_2mm_3s_plain.bin"
  run_one_mixed Bp1 "$prog_new"  "$OUT/cases/mixed_plain.json" "$OUT/cases/base_2mm_3s_plain.bin"
  run_one_mixed Ap2 "$prog_base" "$OUT/cases/mixed_plain.json" "$OUT/cases/base_2mm_3s_plain.bin"
  run_one_mixed Bp2 "$prog_new"  "$OUT/cases/mixed_plain.json" "$OUT/cases/base_2mm_3s_plain.bin"
}

export ROOT HERE OUT BASE_STATE
export -f run_stage1_mixed

echo "==> Leasing ONE RTX A2000 via gq for Stage 1 warm-card interleaved mixed_2mm..."
gq run -c gpu.a2000 -c cpu:4 -e 20m -n "M1-115 A115 Stage 1 warm mixed_2mm" -- bash -c "set -euo pipefail; run_stage1_mixed"

echo "==> Running host wall-read test under cpu:4 lease..."
if [ ! -f "$OUT/wall_read.log" ]; then
  gq run -c cpu:4 -e 10m -n "M1-115 A115 wall_read host test" -- \
    python3 "$ROOT/validation/metrics/small_set/run.py" wall-read --out "$OUT/wall_read.log"
fi

if [ ! -f "$OUT/full_set_2a/result.json" ]; then
  rm -rf "$OUT/full_set_2a"
  WITH_2A=(reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 wall_map_fast_f32 listless_slim_f32 cfl=0.41 shift_interval_steps=3 wall_map_corner_convex_only riemann_dissipation_gravity_gate)
  echo "==> Leasing ONE RTX A2000 via gq for Stage 2a official run.py full (C_041_M3 + cures + full CUDA floor stack)..."
  gq run -c gpu.a2000 -c cpu:4 -e 45m -n "M1-115 A115 Stage 2a run.py full (primary)" -- \
    bash -c "python3 '$ROOT/validation/metrics/small_set/run.py' full \
      --binary '$OUT/particlesimulation' \
      --out '$OUT/full_set_2a' \
      --state '$BASE_STATE' \
      --wall-read '$OUT/wall_read.log' \
      --with ${WITH_2A[*]} || true"
fi

if [ ! -f "$OUT/full_set_2b/result.json" ]; then
  rm -rf "$OUT/full_set_2b"
  WITH_2B=(reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 wall_map_fast_f32 listless_slim_f32 cfl=0.41 shift_interval_steps=2)
  echo "==> Leasing ONE RTX A2000 via gq for Stage 2b official run.py full (C_041_M2 plain + full CUDA floor stack)..."
  gq run -c gpu.a2000 -c cpu:4 -e 45m -n "M1-115 A115 Stage 2b run.py full (plain)" -- \
    bash -c "python3 '$ROOT/validation/metrics/small_set/run.py' full \
      --binary '$OUT/particlesimulation' \
      --out '$OUT/full_set_2b' \
      --state '$BASE_STATE' \
      --wall-read '$OUT/wall_read.log' \
      --with ${WITH_2B[*]} || true"
fi

echo "==> Judging results, rendering 6-panel 2D slice + speed ladder figure, and verifying byte-identical determinism..."
TMP_PASS1="$(mktemp -d)"
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
cp "$HERE/result.json" "$TMP_PASS1/result_pass1.json"
cp "$HERE/table.md" "$TMP_PASS1/table_pass1.md"
cp "$HERE/SUMMARY.md" "$TMP_PASS1/SUMMARY_pass1.md"
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE"
cmp -s "$HERE/result.json" "$TMP_PASS1/result_pass1.json"
cmp -s "$HERE/table.md" "$TMP_PASS1/table_pass1.md"
cmp -s "$HERE/SUMMARY.md" "$TMP_PASS1/SUMMARY_pass1.md"
rm -rf "$TMP_PASS1"
echo "==> Byte-identical judge re-run verified!"
