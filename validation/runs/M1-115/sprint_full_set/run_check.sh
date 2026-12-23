#!/usr/bin/env bash
# M1-115 Time-Step Sprint Lane 3: Revert Regressing 2C-2 + Official <= 0.550 GPU-h/s Full-Set Gate (R26/A111).
# LLM-built (R26/A111), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-115/sprint_full_set/run_check.sh /work/particlesimulation-data/validation/runs/M1-115/sprint_full_set/run1
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-115/sprint_full_set"
OUT="$1"
BIN_BASE="/work/particlesimulation-data/validation/runs/M1-115/shift_cadence_and_fast_reach/bin_base"
BASE_STATE="/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin"

case "$(realpath -m "$OUT")" in
  "$(realpath "$ROOT")"/*)
    echo "error: OUT ($OUT) must lie outside the git repository" >&2
    exit 2
    ;;
esac

if [ ! -x "$BIN_BASE" ]; then
  echo "error: missing parent (809ca27) base binary at $BIN_BASE" >&2
  exit 2
fi

mkdir -p "$OUT"

echo "==> Building new release binaries (particlesimulation + still_water/watch) under cpu:4 lease..."
gq run -c cpu:4 -e 15m -n "M1-115 A111 release build" -- bash -c "
  cargo build --release --features gpu --locked --manifest-path '$ROOT/Cargo.toml' --bin particlesimulation &&
  cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml'
"

cp "$ROOT/target/release/particlesimulation" "$OUT/particlesimulation"
cp "$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water" "$OUT/m1118-still-water"

echo "==> Preparing Stage 1a (warm-card interleaved mixed_2mm) cases..."
python3 "$HERE/analyse.py" prepare-stage1a "$OUT"

run_gpu_stage1a() {
  local prog_base="$BIN_BASE"
  local prog_new="$OUT/particlesimulation"
  local gpu_id="${CUDA_VISIBLE_DEVICES%%,*}"
  if [ -z "$gpu_id" ]; then
    echo "error: CUDA_VISIBLE_DEVICES is empty inside GPU lease" >&2
    exit 7
  fi
  mkdir -p "$OUT/stage1a"

  python3 - "$OUT/stage1a/lease.json" "$gpu_id" <<'PY'
import json, os, subprocess, sys
out_path, gpu_id = sys.argv[1], sys.argv[2]
smi = subprocess.check_output(
    ["nvidia-smi", "-i", gpu_id, "--query-gpu=index,name,pci.bus_id", "--format=csv,noheader"],
    text=True,
).strip()
parts = [p.strip() for p in smi.split(",")]
info = {
    "gq_lease": os.environ.get("GQ_LEASE"),
    "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
    "gpu_index": parts[0] if len(parts) > 0 else gpu_id,
    "gpu_name": parts[1] if len(parts) > 1 else None,
    "pci_bus_id": parts[2] if len(parts) > 2 else None,
}
with open(out_path, "w") as f:
    json.dump(info, f, indent=2)
    f.write("\n")
PY

  query_smi() {
    nvidia-smi -i "$gpu_id" --query-gpu=clocks.sm,temperature.gpu,power.draw --format=csv,noheader,nounits
  }

  run_one_mixed() {
    local name="$1"
    local prog="$2"
    local case_json="$3"
    local state_bin="$4"
    local extra_flag="$5"
    local rdir="$OUT/stage1a/$name"
    mkdir -p "$rdir"
    local before after
    before="$(query_smi)"
    echo "==> [Stage 1a / $name] starting (before: $before)..."
    if [ -n "$extra_flag" ]; then
      "$prog" run "$case_json" \
        --out "$rdir/record.json" \
        --resume "$state_bin" \
        --allow-other-revision \
        "$extra_flag" \
        --end-time 3.0136 \
        --save-every 1
    else
      "$prog" run "$case_json" \
        --out "$rdir/record.json" \
        --resume "$state_bin" \
        --allow-other-revision \
        --end-time 3.0136 \
        --save-every 1
    fi
    after="$(query_smi)"
    echo "==> [Stage 1a / $name] done (after: $after)"
    python3 - "$rdir/telemetry.json" "$before" "$after" <<'PY'
import json, sys
out_path, b_raw, a_raw = sys.argv[1], sys.argv[2], sys.argv[3]
def parse(s):
    clk, temp, pwr = [float(x.strip()) for x in s.split(",")[:3]]
    return {"clocks_sm_mhz": clk, "temperature_gpu_c": temp, "power_draw_w": pwr}
with open(out_path, "w") as f:
    json.dump({"before": parse(b_raw), "after": parse(a_raw)}, f, indent=2)
    f.write("\n")
PY
  }

  echo "==> [Stage 1a / warmup] 1500-step thermal warm-up (discarded)..."
  mkdir -p "$OUT/stage1a/warmup"
  "$prog_new" run "$OUT/cases/stage1a_AB.json" \
    --out "$OUT/stage1a/warmup/record.json" \
    --resume "$OUT/cases/base_2mm_3s_M1.bin" \
    --allow-other-revision \
    --end-time 3.01023 \
    --save-every 1

  # Part 1: 2C-1 isolated (2C-2 reverted), interleaved A1 -> B1 -> A2 -> B2
  run_one_mixed "A1" "$prog_base" "$OUT/cases/stage1a_AB.json" "$OUT/cases/base_2mm_3s_M1.bin" ""
  run_one_mixed "B1" "$prog_new"  "$OUT/cases/stage1a_AB.json" "$OUT/cases/base_2mm_3s_M1.bin" ""
  run_one_mixed "A2" "$prog_base" "$OUT/cases/stage1a_AB.json" "$OUT/cases/base_2mm_3s_M1.bin" ""
  run_one_mixed "B2" "$prog_new"  "$OUT/cases/stage1a_AB.json" "$OUT/cases/base_2mm_3s_M1.bin" ""

  # Part 2: 4 Sprint Candidates on the SAME warm lease, 2 interleaved repeats each
  for rep in 1 2; do
    run_one_mixed "C_041_M3_${rep}" "$prog_new" "$OUT/cases/stage1a_C_041_M3.json" "$OUT/cases/base_2mm_3s_M3.bin" "--allow-other-cfl"
    run_one_mixed "C_041_M2_${rep}" "$prog_new" "$OUT/cases/stage1a_C_041_M2.json" "$OUT/cases/base_2mm_3s_M2.bin" "--allow-other-cfl"
    run_one_mixed "C_041_M1_${rep}" "$prog_new" "$OUT/cases/stage1a_C_041_M1.json" "$OUT/cases/base_2mm_3s_M1.bin" "--allow-other-cfl"
    run_one_mixed "C_031_M3_${rep}" "$prog_new" "$OUT/cases/stage1a_C_031_M3.json" "$OUT/cases/base_2mm_3s_M3.bin" "--allow-other-cfl"
  done
}

run_stage1b_candidate() {
  local cand="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local d="$OUT/stage1b_${cand}"
  mkdir -p "$d"

  python3 "$HERE/analyse.py" prepare-stage1b "$OUT" --candidate "$cand"

  # 1. jet_032
  if [ ! -f "$d/jet_032/record.json" ]; then
    echo "==> [Stage 1b / $cand] 1/5 jet_032..."
    mkdir -p "$d/jet_032"
    "$prog" run "$OUT/cases/s1b_${cand}_jet_032.json" --out "$d/jet_032/record.json" --frames "$d/jet_032/frames" || true
  fi
  if ! python3 "$HERE/analyse.py" check-stage1b-case "$OUT" --candidate "$cand" --case jet_032; then
    echo "==> [Stage 1b / $cand] FAILED jet_032; advancing to next candidate."
    return 1
  fi

  # 2. tank_h40 (5 orders)
  for k in 0 1 2 3 4; do
    if [ ! -f "$d/tank_order_$k/result.json" ]; then
      echo "==> [Stage 1b / $cand] 2/5 tank_h40 order $k..."
      mkdir -p "$d/tank_order_$k"
      "$watch" "$OUT/cases/s1b_${cand}_tank_h40.json" "$d/tank_order_$k" "$k" || true
    fi
  done
  if ! python3 "$HERE/analyse.py" check-stage1b-case "$OUT" --candidate "$cand" --case tank_h40; then
    echo "==> [Stage 1b / $cand] FAILED tank_h40; advancing to next candidate."
    return 1
  fi

  # 3. rest_edges_4mm (4 orders)
  if [ ! -f "$d/rest_edges_order_0/record.json" ]; then
    echo "==> [Stage 1b / $cand] 3/5 rest_edges_4mm order 0..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s1b_${cand}_rest_edges_4mm.json" "$d/rest_edges_order_0" --save-every 0.003333333 || true
  fi
  for k in 1 2 3; do
    if [ ! -f "$d/rest_edges_order_$k/record.json" ]; then
      echo "==> [Stage 1b / $cand] 3/5 rest_edges_4mm order $k..."
      python3 "$HERE/analyse.py" shuffle-rest-edges "$OUT" --candidate "$cand" --seed "$k"
      python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s1b_${cand}_rest_edges_4mm.json" "$d/rest_edges_order_$k" \
        --save-every 0.003333333 --resume "$OUT/cases/s1b_${cand}_rest_edges_order_${k}.bin" || true
    fi
  done
  if ! python3 "$HERE/analyse.py" check-stage1b-case "$OUT" --candidate "$cand" --case rest_edges_4mm; then
    echo "==> [Stage 1b / $cand] FAILED rest_edges_4mm; advancing to next candidate."
    return 1
  fi

  # 4. splash_4mm
  if [ ! -f "$d/splash_4mm/record.json" ]; then
    echo "==> [Stage 1b / $cand] 4/5 splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s1b_${cand}_splash_4mm.json" "$d/splash_4mm" --save-every 0.005 || true
  fi
  if ! python3 "$HERE/analyse.py" check-stage1b-case "$OUT" --candidate "$cand" --case splash_4mm; then
    echo "==> [Stage 1b / $cand] FAILED splash_4mm; advancing to next candidate."
    return 1
  fi

  # 5. fall_4mm
  if [ ! -f "$d/fall_4mm/record.json" ]; then
    echo "==> [Stage 1b / $cand] 5/5 fall_4mm..."
    mkdir -p "$d/fall_4mm"
    "$prog" run "$OUT/cases/s1b_${cand}_fall_4mm.json" --out "$d/fall_4mm/record.json" --frames "$d/fall_4mm/frames" || true
  fi
  if ! python3 "$HERE/analyse.py" check-stage1b-case "$OUT" --candidate "$cand" --case fall_4mm; then
    echo "==> [Stage 1b / $cand] FAILED fall_4mm; advancing to next candidate."
    return 1
  fi

  echo "==> [Stage 1b / $cand] PASSED ALL 5/5 GATES! Stopping Stage 1b."
  return 0
}

run_gpu_stage1b() {
  local cands
  cands="$(python3 "$HERE/analyse.py" qualifying-candidates "$OUT")"
  if [ -z "$cands" ]; then
    echo "==> No Stage 1a qualifying candidates; skipping Stage 1b."
    return 0
  fi
  for cand in $cands; do
    if run_stage1b_candidate "$cand"; then
      return 0
    fi
  done
  echo "==> No candidate cleared all 5 Stage 1b gates."
}

export -f run_gpu_stage1a run_stage1b_candidate run_gpu_stage1b
export OUT HERE BIN_BASE ROOT BASE_STATE

echo "==> Leasing ONE RTX A2000 via gq for Stage 1a warm-card interleaved throughput..."
gq run -c gpu.a2000 -c cpu:2 -e 20m -n "M1-115 A111 Stage 1a warm mixed_2mm (2C-1 + 4 candidates)" -- bash -c 'run_gpu_stage1a'

echo "==> Leasing ONE RTX A2000 via gq for Stage 1b quick equal-accuracy selection..."
gq run -c gpu.a2000 -c cpu:2 -e 45m -n "M1-115 A111 Stage 1b quick equal-accuracy selection" -- bash -c 'run_gpu_stage1b'

WINNER_LINE="$(python3 "$HERE/analyse.py" selected-winner "$OUT")"
echo "==> Stage 1b selected winner: $WINNER_LINE"

if [ "$WINNER_LINE" != "NONE" ]; then
  read -r WIN_ID WIN_CFL WIN_M <<<"$WINNER_LINE"
  echo "==> Running host wall-read test under cpu:4 lease..."
  if [ ! -f "$OUT/wall_read.log" ]; then
    gq run -c cpu:4 -e 10m -n "M1-115 A111 wall_read host test" -- \
      python3 "$ROOT/validation/metrics/small_set/run.py" wall-read --out "$OUT/wall_read.log"
  fi

  WITH_ARGS=(reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 "cfl=${WIN_CFL}")
  if [ "$WIN_M" -gt 1 ]; then
    WITH_ARGS+=("shift_interval_steps=${WIN_M}")
  fi

  echo "==> Leasing ONE RTX A2000 via gq for Stage 2 official run.py full (${WIN_ID}: cfl=${WIN_CFL}, M=${WIN_M})..."
  if [ ! -d "$OUT/full_set" ]; then
    gq run -c gpu.a2000 -c cpu:2 -e 45m -n "M1-115 A111 Stage 2 run.py full (${WIN_ID})" -- \
      bash -c "python3 '$ROOT/validation/metrics/small_set/run.py' full \
        --binary '$OUT/particlesimulation' \
        --out '$OUT/full_set' \
        --state '$BASE_STATE' \
        --wall-read '$OUT/wall_read.log' \
        --with ${WITH_ARGS[*]} || true"
  fi
fi

echo "==> Judging results and rendering 2D spatial slice + timing figure..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
