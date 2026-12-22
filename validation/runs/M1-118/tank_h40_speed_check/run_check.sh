#!/usr/bin/env bash
# M1-118 tank_h40 gravity-scaled gate: warm-card interleaved mixed_2mm throughput check (R26/A105).
# LLM-built (R26/A105), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-118/tank_h40_speed_check/run_check.sh /work/particlesimulation-data/validation/runs/M1-118/tank_h40_speed_check/run1
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/tank_h40_speed_check"
OUT="$1"

case "$(realpath -m "$OUT")" in
  "$(realpath "$ROOT")"/*)
    echo "error: OUT ($OUT) must lie outside the git repository" >&2
    exit 2
    ;;
esac

mkdir -p "$OUT/runs"

echo "==> Building release binary (particlesimulation) under cpu:4 lease..."
gq run -c cpu:4 -e 15m -n "M1-118 tank_h40_speed_check release build (R26/A105)" -- \
  cargo build --release --locked --manifest-path "$ROOT/Cargo.toml"

cp "$ROOT/target/release/particlesimulation" "$OUT/particlesimulation"

echo "==> Preparing Part 1 (2000-step) and Part 2 (500-step) cases & header-patched states..."
python3 "$HERE/analyse.py" prepare "$OUT"

run_warm_suite() {
  local prog="$OUT/particlesimulation"
  local gpu_id="${CUDA_VISIBLE_DEVICES%%,*}"
  if [ -z "$gpu_id" ]; then
    echo "error: CUDA_VISIBLE_DEVICES is empty inside GPU lease" >&2
    exit 7
  fi

  # Record lease & GPU identity
  python3 - "$OUT/lease.json" "$gpu_id" <<'PY'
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
    local end_time="$4"
    local rdir="$OUT/runs/$name"
    mkdir -p "$rdir"
    local before after
    before="$(query_smi)"
    echo "==> [$name] starting (before: $before)..."
    "$prog" run "$case_json" \
      --out "$rdir/record.json" \
      --resume "$state_bin" \
      --allow-other-revision \
      --end-time "$end_time" \
      --save-every 1
    after="$(query_smi)"
    echo "==> [$name] done (after: $after)"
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

  # 0. Discarded thermal warm-up (500 steps)
  echo "==> [warmup] 500-step thermal warm-up (discarded)..."
  mkdir -p "$OUT/runs/warmup"
  "$prog" run "$OUT/cases/part1_A.json" \
    --out "$OUT/runs/warmup/record.json" \
    --resume "$OUT/cases/base_2mm_3s_part1_A.bin" \
    --allow-other-revision \
    --end-time 3.00340 \
    --save-every 1

  # 1. Part 1 — Official Decision 0033 §2 2000-step interleaved A1 -> B1 -> A2 -> B2
  run_one "A1" "$OUT/cases/part1_A.json" "$OUT/cases/base_2mm_3s_part1_A.bin" "3.0136"
  run_one "B1" "$OUT/cases/part1_B.json" "$OUT/cases/base_2mm_3s_part1_B.bin" "3.0136"
  run_one "A2" "$OUT/cases/part1_A.json" "$OUT/cases/base_2mm_3s_part1_A.bin" "3.0136"
  run_one "B2" "$OUT/cases/part1_B.json" "$OUT/cases/base_2mm_3s_part1_B.bin" "3.0136"

  # 2. Part 2 — Direct apples-to-apples 500-step PR #361 Stage 2 config (A_500 -> B_500)
  run_one "A_500" "$OUT/cases/part2_A.json" "$OUT/cases/base_2mm_3s_part2_A.bin" "3.00340"
  run_one "B_500" "$OUT/cases/part2_B.json" "$OUT/cases/base_2mm_3s_part2_B.bin" "3.00340"
}

export -f run_warm_suite
export OUT HERE

echo "==> Leasing ONE RTX A2000 12 GB via gq for continuous warm-card A-B-A-B timing..."
if [ -n "${GQ_LEASE:-}" ]; then
  run_warm_suite
else
  gq run -c gpu.a2000 -c cpu:2 -e 20m -n "M1-118 tank_h40_speed_check warm A-B-A-B (R26/A105)" -- \
    bash -c 'run_warm_suite'
fi

echo "==> Judging results and rendering 2D spatial slice + timing figure..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
