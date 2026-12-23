#!/usr/bin/env bash
# M1-115 Time-Step Sprint Lane 1: Zero-Solver-Edit cfl in {0.34, 0.41, 0.50} Screen (R26/A109).
# LLM-built (R26/A109), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-115/cfl_screen/run_check.sh /work/particlesimulation-data/validation/runs/M1-115/cfl_screen/run1
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-115/cfl_screen"
OUT="$1"

case "$(realpath -m "$OUT")" in
  "$(realpath "$ROOT")"/*)
    echo "error: OUT ($OUT) must lie outside the git repository" >&2
    exit 2
    ;;
esac

mkdir -p "$OUT"

echo "==> Building release binaries (particlesimulation + still_water/watch) under cpu:4 lease..."
gq run -c cpu:4 -e 15m -n "M1-115 A109 release build" -- bash -c "
  cargo build --release --locked --manifest-path '$ROOT/Cargo.toml' &&
  cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml'
"

cp "$ROOT/target/release/particlesimulation" "$OUT/particlesimulation"
cp "$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water" "$OUT/m1118-still-water"

echo "==> Preparing Stage 1 cases (cfl in {0.25, 0.34, 0.41, 0.50})..."
python3 "$HERE/analyse.py" prepare-stage1 "$OUT"

run_stage1_tag() {
  local tag="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local cdir="$OUT/stage1/$tag"
  mkdir -p "$cdir"

  if [ ! -f "$cdir/splash_4mm/record.json" ]; then
    echo "==> [Stage 1 / $tag] splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${tag}_splash_4mm.json" "$cdir/splash_4mm" --save-every 0.005 || true
  fi

  if [ ! -f "$cdir/ring_2mm/record.json" ]; then
    echo "==> [Stage 1 / $tag] ring_2mm..."
    mkdir -p "$cdir/ring_2mm"
    "$prog" run "$OUT/cases/${tag}_ring_2mm.json" --out "$cdir/ring_2mm/record.json" || true
  fi

  if [ ! -f "$cdir/jet_032/record.json" ]; then
    echo "==> [Stage 1 / $tag] jet_032..."
    mkdir -p "$cdir/jet_032"
    "$prog" run "$OUT/cases/${tag}_jet_032.json" --out "$cdir/jet_032/record.json" --frames "$cdir/jet_032/frames" || true
  fi

  if [ ! -f "$cdir/blob_flight/record.json" ]; then
    echo "==> [Stage 1 / $tag] blob_flight..."
    mkdir -p "$cdir/blob_flight"
    "$prog" run "$OUT/cases/${tag}_blob_flight.json" --out "$cdir/blob_flight/record.json" --frames "$cdir/blob_flight/frames" || true
  fi

  if [ ! -f "$cdir/rest_edges_4mm/record.json" ]; then
    echo "==> [Stage 1 / $tag] rest_edges_4mm (order 0)..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${tag}_rest_edges_4mm.json" "$cdir/rest_edges_4mm" --save-every 0.003333333 || true
  fi

  for k in 0 1; do
    if [ ! -f "$cdir/tank_h40_order_$k/result.json" ]; then
      echo "==> [Stage 1 / $tag] tank_h40 order $k..."
      mkdir -p "$cdir/tank_h40_order_$k"
      "$watch" "$OUT/cases/${tag}_tank_h40.json" "$cdir/tank_h40_order_$k" "$k" || true
    fi
  done
}

run_gpu_stage1() {
  local prog="$OUT/particlesimulation"
  for tag in cfl_025 cfl_034 cfl_041 cfl_050; do
    run_stage1_tag "$tag"
  done

  # Pre-committed rest_edges_4mm constant-ms reset fallback (NOTES.md §2)
  for tag in cfl_034 cfl_041 cfl_050; do
    local fb
    fb="$(python3 "$HERE/analyse.py" check-rest-fallback "$OUT" --tag "$tag")"
    if [ "$fb" = "yes" ] && [ ! -f "$OUT/stage1/$tag/rest_edges_4mm_const_reset/record.json" ]; then
      echo "==> [Stage 1 / $tag] Triggering constant-ms reset fallback on rest_edges_4mm..."
      python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/${tag}_rest_edges_4mm_const_reset.json" \
        "$OUT/stage1/$tag/rest_edges_4mm_const_reset" --save-every 0.003333333 || true
    fi
  done

  # Run fall_4mm for Stage 1 core-passing cfl > 0.25 (plus cfl_034 and cfl_041 diagnostics)
  local fall_tags
  fall_tags="$(python3 "$HERE/analyse.py" list-fall-candidates "$OUT")"
  echo "==> Stage 1 core-passing candidates for fall_4mm: ${fall_tags:-none}"
  for tag in $fall_tags cfl_041 cfl_034; do
    local fdir="$OUT/stage1/$tag/fall_4mm"
    if [ ! -f "$fdir/record.json" ]; then
      echo "==> [Stage 1 / $tag] fall_4mm..."
      mkdir -p "$fdir"
      "$prog" run "$OUT/cases/${tag}_fall_4mm.json" --out "$fdir/record.json" --frames "$fdir/frames" || true
    fi
  done
}

run_gpu_stage2() {
  local prog="$OUT/particlesimulation"
  local gpu_id="${CUDA_VISIBLE_DEVICES%%,*}"
  if [ -z "$gpu_id" ]; then
    echo "error: CUDA_VISIBLE_DEVICES is empty inside GPU lease" >&2
    exit 7
  fi
  mkdir -p "$OUT/stage2"

  python3 - "$OUT/stage2/lease.json" "$gpu_id" <<'PY'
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
    local rdir="$OUT/stage2/$name"
    mkdir -p "$rdir/states"
    local before after
    before="$(query_smi)"
    echo "==> [Stage 2 / $name] starting (before: $before)..."
    "$prog" run "$case_json" \
      --out "$rdir/record.json" \
      --resume "$state_bin" \
      --allow-other-revision \
      --end-time 3.0136 \
      --save-every 1
    after="$(query_smi)"
    echo "==> [Stage 2 / $name] done (after: $after)"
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

  local plan_json gg_tag has_050
  plan_json="$(cat "$OUT/cases/stage2_meta.json")"
  gg_tag="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["gg_tag"])' "$plan_json")"
  has_050="$(python3 -c 'import json,sys; print("yes" if 0.5 in json.loads(sys.argv[1])["cfl_list"] else "no")' "$plan_json")"

  echo "==> [Stage 2 / warmup] 500-step thermal warm-up (discarded)..."
  mkdir -p "$OUT/stage2/warmup"
  "$prog" run "$OUT/cases/s2_cfl_025_locked.json" \
    --out "$OUT/stage2/warmup/record.json" \
    --resume "$OUT/cases/base_2mm_3s_cfl_025_locked.bin" \
    --allow-other-revision \
    --end-time 3.00340 \
    --save-every 1

  for rep in 1 2; do
    run_one "A_025_${rep}" "$OUT/cases/s2_cfl_025_locked.json" "$OUT/cases/base_2mm_3s_cfl_025_locked.bin"
    run_one "B_cfl_034_${rep}" "$OUT/cases/s2_cfl_034_locked.json" "$OUT/cases/base_2mm_3s_cfl_034_locked.bin"
    run_one "B_cfl_041_${rep}" "$OUT/cases/s2_cfl_041_locked.json" "$OUT/cases/base_2mm_3s_cfl_041_locked.bin"
    if [ "$has_050" = "yes" ]; then
      run_one "B_cfl_050_${rep}" "$OUT/cases/s2_cfl_050_locked.json" "$OUT/cases/base_2mm_3s_cfl_050_locked.bin"
    fi
    run_one "G_${gg_tag}_${rep}" "$OUT/cases/s2_${gg_tag}_gg.json" "$OUT/cases/base_2mm_3s_${gg_tag}_gg.bin"
  done
}

export -f run_stage1_tag run_gpu_stage1 run_gpu_stage2
export OUT HERE

echo "==> Leasing RTX A2000 via gq for Stage 1 fast equal-accuracy screen..."
gq run -c gpu.a2000 -c cpu:2 -e 25m -n "M1-115 A109 Stage 1 cfl screen" -- bash -c 'run_gpu_stage1'

if [ ! -f "$OUT/stage2/A_025_2/record.json" ]; then
  echo "==> Preparing Stage 2 warm-card interleaved mixed_2mm cases & patched PSSTATE v2 files..."
  python3 "$HERE/analyse.py" prepare-stage2 "$OUT"
  echo "==> Leasing ONE RTX A2000 via gq for Stage 2 warm-card interleaved mixed_2mm..."
  gq run -c gpu.a2000 -c cpu:2 -e 15m -n "M1-115 A109 Stage 2 warm mixed_2mm cfl screen" -- bash -c 'run_gpu_stage2'
else
  echo "==> Stage 2 warm-card results already present in $OUT/stage2; reusing without re-running."
fi

echo "==> Judging results and rendering 2D spatial slice + GPU-h/s figure..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
