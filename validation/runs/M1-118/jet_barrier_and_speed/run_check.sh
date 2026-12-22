#!/usr/bin/env bash
# M1-118 Foundation Close-Out: B3_B1 Wall-Jet Barrier + listless.cu __fdividef Speed Recovery + Step-Averaged body_loads (R26/A108).
# LLM-built (R26/A108), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-118/jet_barrier_and_speed/run_check.sh /work/particlesimulation-data/validation/runs/M1-118/jet_barrier_and_speed/run1
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/jet_barrier_and_speed"
OUT="$1"

case "$(realpath -m "$OUT")" in
  "$(realpath "$ROOT")"/*)
    echo "error: OUT ($OUT) must lie outside the git repository" >&2
    exit 2
    ;;
esac

mkdir -p "$OUT"

echo "==> Building release binaries (particlesimulation + still_water/watch) under cpu:4 lease..."
gq run -c cpu:4 -e 15m -n "M1-118 A108 release build" -- bash -c "
  cargo build --release --locked --manifest-path '$ROOT/Cargo.toml' &&
  cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml'
"

cp "$ROOT/target/release/particlesimulation" "$OUT/particlesimulation"
cp "$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water" "$OUT/m1118-still-water"

echo "==> Preparing Stage 1 primary (b1) cases..."
python3 "$HERE/analyse.py" prepare-stage1 "$OUT" --candidate b1

run_stage1_candidate() {
  local cand="$1"
  local prog="$OUT/particlesimulation"
  local cdir="$OUT/stage1_$cand"
  mkdir -p "$cdir"

  if [ ! -f "$cdir/jet_032/record.json" ]; then
    echo "==> [Stage 1 / $cand] jet_032..."
    mkdir -p "$cdir/jet_032/states"
    "$prog" run "$OUT/cases/${cand}_jet_032.json" --out "$cdir/jet_032/record.json" \
      --save-dir "$cdir/jet_032/states" --save-every 0.05
  fi

  if [ ! -f "$cdir/splash_4mm/record.json" ]; then
    echo "==> [Stage 1 / $cand] splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${cand}_splash_4mm.json" "$cdir/splash_4mm" --save-every 0.005
  fi

  if [ ! -f "$cdir/ring_2mm/record.json" ]; then
    echo "==> [Stage 1 / $cand] ring_2mm..."
    mkdir -p "$cdir/ring_2mm"
    "$prog" run "$OUT/cases/${cand}_ring_2mm.json" --out "$cdir/ring_2mm/record.json" || true
  fi

  if [ ! -f "$cdir/fall_4mm/record.json" ]; then
    echo "==> [Stage 1 / $cand] fall_4mm..."
    mkdir -p "$cdir/fall_4mm/states"
    "$prog" run "$OUT/cases/${cand}_fall_4mm.json" --out "$cdir/fall_4mm/record.json" \
      --save-dir "$cdir/fall_4mm/states" --save-every 0.1
  fi
}

run_gpu_stage1() {
  run_stage1_candidate b1
  local dec
  dec="$(python3 "$HERE/analyse.py" decide-stage1-fallback "$OUT")"
  echo "==> Pre-committed Stage 1 decision after b1: $dec"
  case "$dec" in
    fallback:b2)
      python3 "$HERE/analyse.py" prepare-stage1 "$OUT" --candidate b2
      run_stage1_candidate b2
      ;;
  esac
}

run_gpu_stage2a() {
  local cand="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local d="$OUT/stage2a_$cand"
  mkdir -p "$d"

  python3 "$HERE/analyse.py" prepare-stage2a "$OUT" --candidate "$cand"

  for k in 0 1 2 3 4; do
    if [ ! -f "$d/tank_order_$k/result.json" ]; then
      echo "==> [Stage 2a / $cand] tank_h40 order $k..."
      mkdir -p "$d/tank_order_$k"
      "$watch" "$OUT/cases/s2a_${cand}_tank_h40.json" "$d/tank_order_$k" "$k"
    fi
  done

  if [ ! -f "$d/rest_edges_order_0/record.json" ]; then
    echo "==> [Stage 2a / $cand] rest_edges_4mm order 0..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2a_${cand}_rest_edges_4mm.json" "$d/rest_edges_order_0" --save-every 0.003333333
  fi
  for k in 1 2 3; do
    if [ ! -f "$d/rest_edges_order_$k/record.json" ]; then
      echo "==> [Stage 2a / $cand] rest_edges_4mm order $k..."
      python3 "$HERE/analyse.py" shuffle-rest-edges "$OUT" --candidate "$cand" --seed "$k"
      python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2a_${cand}_rest_edges_4mm.json" "$d/rest_edges_order_$k" \
        --save-every 0.003333333 --resume "$OUT/cases/s2a_${cand}_rest_edges_order_${k}.bin"
    fi
  done

  if [ ! -f "$d/jet_032_listless/record.json" ]; then
    echo "==> [Stage 2a / $cand] jet_032 (listless_float4=true)..."
    mkdir -p "$d/jet_032_listless/states"
    "$prog" run "$OUT/cases/s2a_${cand}_jet_032_listless.json" --out "$d/jet_032_listless/record.json" \
      --save-dir "$d/jet_032_listless/states" --save-every 0.05
  fi

  if [ ! -f "$d/splash_4mm_instant/record.json" ]; then
    echo "==> [Stage 2a / $cand] splash_4mm (step_average_body_loads=false)..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2a_${cand}_splash_4mm_instant.json" "$d/splash_4mm_instant" --save-every 0.005
  fi

  if [ ! -f "$d/splash_4mm_stepavg/record.json" ]; then
    echo "==> [Stage 2a / $cand] splash_4mm (step_average_body_loads=true)..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s2a_${cand}_splash_4mm_stepavg.json" "$d/splash_4mm_stepavg" --save-every 0.005
  fi
}

run_gpu_stage2b() {
  local prog="$OUT/particlesimulation"
  local gpu_id="${CUDA_VISIBLE_DEVICES%%,*}"
  if [ -z "$gpu_id" ]; then
    echo "error: CUDA_VISIBLE_DEVICES is empty inside GPU lease" >&2
    exit 7
  fi
  mkdir -p "$OUT/stage2b"

  python3 - "$OUT/stage2b/lease.json" "$gpu_id" <<'PY'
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

  run_one() {
    local name="$1"
    local case_json="$2"
    local state_bin="$3"
    local rdir="$OUT/stage2b/$name"
    mkdir -p "$rdir/states"
    local before after
    before="$(query_smi)"
    echo "==> [Stage 2b / $name] starting (before: $before)..."
    "$prog" run "$case_json" \
      --out "$rdir/record.json" \
      --resume "$state_bin" \
      --allow-other-revision \
      --end-time 3.0136 \
      --save-dir "$rdir/states" \
      --save-every 1
    after="$(query_smi)"
    echo "==> [Stage 2b / $name] done (after: $after)"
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

  echo "==> [Stage 2b / warmup] 500-step thermal warm-up (discarded)..."
  mkdir -p "$OUT/stage2b/warmup"
  "$prog" run "$OUT/cases/part2b_A.json" \
    --out "$OUT/stage2b/warmup/record.json" \
    --resume "$OUT/cases/base_2mm_3s_part2b_A.bin" \
    --allow-other-revision \
    --end-time 3.00340 \
    --save-every 1

  run_one "A1" "$OUT/cases/part2b_A.json" "$OUT/cases/base_2mm_3s_part2b_A.bin"
  run_one "B1" "$OUT/cases/part2b_B.json" "$OUT/cases/base_2mm_3s_part2b_B.bin"
  run_one "A2" "$OUT/cases/part2b_A.json" "$OUT/cases/base_2mm_3s_part2b_A.bin"
  run_one "B2" "$OUT/cases/part2b_B.json" "$OUT/cases/base_2mm_3s_part2b_B.bin"
}

export -f run_stage1_candidate run_gpu_stage1 run_gpu_stage2a run_gpu_stage2b
export OUT HERE

echo "==> Leasing RTX A2000 via gq for Stage 1 fast screen..."
gq run -c gpu.a2000 -c cpu:2 -e 25m -n "M1-118 A108 Stage 1 B3_B1 screen" -- bash -c 'run_gpu_stage1'

SEL="$(python3 "$HERE/analyse.py" select-stage2 "$OUT")"
echo "==> Stage 1 winner for Stage 2: $SEL"

if [ "$SEL" != "none" ]; then
  echo "==> Leasing RTX A2000 via gq for Stage 2a combined foundation verification ($SEL)..."
  gq run -c gpu.a2000 -c cpu:2 -e 35m -n "M1-118 A108 Stage 2a ($SEL + gravity_gate)" -- bash -c "run_gpu_stage2a '$SEL'"
else
  echo "==> Stage 1 did not pass; skipping Stage 2a cleanly per RULES.md."
fi

echo "==> Preparing Stage 2b warm-card interleaved A-B-A-B mixed_2mm throughput check ($SEL)..."
python3 "$HERE/analyse.py" prepare-stage2b "$OUT" --candidate "$SEL"

echo "==> Leasing ONE RTX A2000 via gq for Stage 2b warm-card A-B-A-B timing..."
gq run -c gpu.a2000 -c cpu:2 -e 15m -n "M1-118 A108 Stage 2b mixed_2mm warm A-B-A-B" -- bash -c 'run_gpu_stage2b'

echo "==> Judging results and rendering 2D spatial slice + timing figure..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
