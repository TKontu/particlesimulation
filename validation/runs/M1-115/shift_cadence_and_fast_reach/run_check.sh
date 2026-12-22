#!/usr/bin/env bash
# M1-115 Time-Step Sprint Lane 2: Opt-In shift_interval_steps (2A) + Fast Reach & SFU (2C) + --allow-other-cfl Resume (R26/A110).
# LLM-built (R26/A110), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-115/shift_cadence_and_fast_reach/run_check.sh /work/particlesimulation-data/validation/runs/M1-115/shift_cadence_and_fast_reach/run1
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-115/shift_cadence_and_fast_reach"
OUT="$1"
BIN_BASE="/work/particlesimulation-data/validation/runs/M1-115/shift_cadence_and_fast_reach/bin_base"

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
gq run -c cpu:4 -e 15m -n "M1-115 A110 release build" -- bash -c "
  cargo build --release --features gpu --locked --manifest-path '$ROOT/Cargo.toml' --bin particlesimulation &&
  cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml'
"

cp "$ROOT/target/release/particlesimulation" "$OUT/particlesimulation"
cp "$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water" "$OUT/m1118-still-water"

echo "==> Preparing Stage 1 (warm-card interleaved mixed_2mm) cases..."
python3 "$HERE/analyse.py" prepare-stage1 "$OUT"

run_gpu_stage1() {
  local prog_base="$BIN_BASE"
  local prog_new="$OUT/particlesimulation"
  local gpu_id="${CUDA_VISIBLE_DEVICES%%,*}"
  if [ -z "$gpu_id" ]; then
    echo "error: CUDA_VISIBLE_DEVICES is empty inside GPU lease" >&2
    exit 7
  fi
  mkdir -p "$OUT/stage1"

  python3 - "$OUT/stage1/lease.json" "$gpu_id" <<'PY'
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
    local rdir="$OUT/stage1/$name"
    mkdir -p "$rdir"
    local before after
    before="$(query_smi)"
    echo "==> [Stage 1 / $name] starting (before: $before)..."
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
    echo "==> [Stage 1 / $name] done (after: $after)"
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

  echo "==> [Stage 1 / warmup] 500-step thermal warm-up (discarded)..."
  mkdir -p "$OUT/stage1/warmup"
  "$prog_new" run "$OUT/cases/stage1_AB.json" \
    --out "$OUT/stage1/warmup/record.json" \
    --resume "$OUT/cases/base_2mm_3s_M1.bin" \
    --allow-other-revision \
    --end-time 3.00340 \
    --save-every 1

  # Stage 1a: Lever 2C isolated (A1 -> B1 -> A2 -> B2)
  run_one_mixed "A1" "$prog_base" "$OUT/cases/stage1_AB.json" "$OUT/cases/base_2mm_3s_M1.bin" ""
  run_one_mixed "B1" "$prog_new"  "$OUT/cases/stage1_AB.json" "$OUT/cases/base_2mm_3s_M1.bin" ""
  run_one_mixed "A2" "$prog_base" "$OUT/cases/stage1_AB.json" "$OUT/cases/base_2mm_3s_M1.bin" ""
  run_one_mixed "B2" "$prog_new"  "$OUT/cases/stage1_AB.json" "$OUT/cases/base_2mm_3s_M1.bin" ""

  # Stage 1b: Lever 2A + 2C interleaved 2-repeat sweep
  for rep in 1 2; do
    run_one_mixed "C_025_M3_${rep}" "$prog_new" "$OUT/cases/stage1_C_025_M3.json" "$OUT/cases/base_2mm_3s_M3.bin" ""
    run_one_mixed "C_034_M1_${rep}" "$prog_new" "$OUT/cases/stage1_C_034_M1.json" "$OUT/cases/base_2mm_3s_M1.bin" "--allow-other-cfl"
    run_one_mixed "C_034_M3_${rep}" "$prog_new" "$OUT/cases/stage1_C_034_M3.json" "$OUT/cases/base_2mm_3s_M3.bin" "--allow-other-cfl"
    run_one_mixed "C_034_M2_${rep}" "$prog_new" "$OUT/cases/stage1_C_034_M2.json" "$OUT/cases/base_2mm_3s_M2.bin" "--allow-other-cfl"
  done
}

run_stage2_candidate() {
  local cand="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local d="$OUT/stage2_${cand}"
  mkdir -p "$d"

  python3 "$HERE/analyse.py" prepare-stage2 "$OUT" --candidate "$cand"

  if [ ! -f "$OUT/stage2_ref_jet_032/record.json" ]; then
    echo "==> [Stage 2 / ref] jet_032 (cfl=0.25, M=1)..."
    mkdir -p "$OUT/stage2_ref_jet_032"
    "$prog" run "$OUT/cases/s2_ref_jet_032.json" --out "$OUT/stage2_ref_jet_032/record.json" \
      --frames "$OUT/stage2_ref_jet_032/frames"
  fi

  if [ ! -f "$d/splash_4mm/record.json" ]; then
    echo "==> [Stage 2 / $cand] splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2_${cand}_splash_4mm.json" "$d/splash_4mm" --save-every 0.005
  fi

  if [ ! -f "$d/ring_2mm/record.json" ]; then
    echo "==> [Stage 2 / $cand] ring_2mm..."
    mkdir -p "$d/ring_2mm"
    "$prog" run "$OUT/cases/s2_${cand}_ring_2mm.json" --out "$d/ring_2mm/record.json" || true
  fi

  if [ ! -f "$d/jet_032/record.json" ]; then
    echo "==> [Stage 2 / $cand] jet_032..."
    mkdir -p "$d/jet_032"
    "$prog" run "$OUT/cases/s2_${cand}_jet_032.json" --out "$d/jet_032/record.json" \
      --frames "$d/jet_032/frames"
  fi

  if [ ! -f "$d/fall_4mm/record.json" ]; then
    echo "==> [Stage 2 / $cand] fall_4mm..."
    mkdir -p "$d/fall_4mm"
    "$prog" run "$OUT/cases/s2_${cand}_fall_4mm.json" --out "$d/fall_4mm/record.json" \
      --frames "$d/fall_4mm/frames"
  fi

  if [ ! -f "$d/blob_flight/record.json" ]; then
    echo "==> [Stage 2 / $cand] blob_flight..."
    mkdir -p "$d/blob_flight"
    "$prog" run "$OUT/cases/s2_${cand}_blob_flight.json" --out "$d/blob_flight/record.json" \
      --frames "$d/blob_flight/frames"
  fi

  for k in 0 1 2 3 4; do
    if [ ! -f "$d/tank_order_$k/result.json" ]; then
      echo "==> [Stage 2 / $cand] tank_h40 order $k..."
      mkdir -p "$d/tank_order_$k"
      "$watch" "$OUT/cases/s2_${cand}_tank_h40.json" "$d/tank_order_$k" "$k"
    fi
  done

  if [ ! -f "$d/rest_edges_order_0/record.json" ]; then
    echo "==> [Stage 2 / $cand] rest_edges_4mm order 0..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2_${cand}_rest_edges_4mm.json" "$d/rest_edges_order_0" --save-every 0.003333333
  fi
  for k in 1 2 3; do
    if [ ! -f "$d/rest_edges_order_$k/record.json" ]; then
      echo "==> [Stage 2 / $cand] rest_edges_4mm order $k..."
      python3 "$HERE/analyse.py" shuffle-rest-edges "$OUT" --candidate "$cand" --seed "$k"
      python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2_${cand}_rest_edges_4mm.json" "$d/rest_edges_order_$k" \
        --save-every 0.003333333 --resume "$OUT/cases/s2_${cand}_rest_edges_order_${k}.bin"
    fi
  done
}

run_gpu_stage2() {
  run_stage2_candidate C_025_M3
  run_stage2_candidate C_034_M3

  local dec
  dec="$(python3 "$HERE/analyse.py" decide-stage2-fallback "$OUT")"
  echo "==> Pre-committed Stage 2 fallback decision after C_034_M3: $dec"
  if [ "$dec" = "fallback:C_034_M2" ]; then
    run_stage2_candidate C_034_M2
    dec="$(python3 "$HERE/analyse.py" decide-stage2-fallback "$OUT")"
    echo "==> Pre-committed Stage 2 fallback decision after C_034_M2: $dec"
    if [ "$dec" = "fallback:C_034_M1" ]; then
      run_stage2_candidate C_034_M1
    fi
  fi
}

export -f run_gpu_stage1 run_stage2_candidate run_gpu_stage2
export OUT HERE BIN_BASE

echo "==> Leasing ONE RTX A2000 via gq for Stage 1 warm-card interleaved throughput..."
gq run -c gpu.a2000 -c cpu:2 -e 20m -n "M1-115 A110 Stage 1 warm mixed_2mm (2C + 2A+2C)" -- bash -c 'run_gpu_stage1'

echo "==> Leasing RTX A2000 via gq for Stage 2 equal-accuracy gate..."
gq run -c gpu.a2000 -c cpu:2 -e 45m -n "M1-115 A110 Stage 2 equal-accuracy gate" -- bash -c 'run_gpu_stage2'

echo "==> Judging results and rendering 2D spatial slice + timing figure..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
