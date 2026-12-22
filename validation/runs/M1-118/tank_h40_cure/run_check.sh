#!/usr/bin/env bash
# M1-118 tank_h40 still-water cure: RTX A2000 confirmatory + 5-order + zero-regression runner (R26/A89).
# LLM-built (R26/A89), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-118/tank_h40_cure/run_check.sh /work/particlesimulation-data/validation/runs/M1-118/tank_h40_cure/run1
#
# Runs Stages 1..4 from RULES.md under one RTX A2000 gq lease (never GPU 3, never 3090).
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-118/tank_h40_cure"
OUT="$1"
mkdir -p "$OUT"

echo "==> Building release binaries (particlesimulation + still_water/watch)..."
cargo build --release --locked --manifest-path "$ROOT/Cargo.toml"
cargo build --release --locked --manifest-path "$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml"

PROG="$ROOT/target/release/particlesimulation"
WATCH="$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water"

cp "$PROG" "$OUT/particlesimulation"
cp "$WATCH" "$OUT/m1118-still-water"

echo "==> Preparing Stage 1 & Stage 2 cases..."
python3 "$HERE/analyse.py" prepare "$OUT" --stage confirm
python3 "$HERE/analyse.py" prepare "$OUT" --stage sweep

run_gpu_stages() {
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"

  # Stage 1: Confirmatory check of A88 diagnosis (no corner push + no limiter)
  if [ ! -f "$OUT/confirm_no_corner_no_lim/result.json" ]; then
    echo "==> [Stage 1] confirm_no_corner_no_lim (order 0)..."
    mkdir -p "$OUT/confirm_no_corner_no_lim"
    "$watch" "$OUT/cases/confirm_no_corner_no_lim.json" "$OUT/confirm_no_corner_no_lim" 0
  fi

  # Stage 2: beta_min sweep on order 0 ({0.02, 0.05})
  if [ ! -f "$OUT/sweep_beta_002/result.json" ]; then
    echo "==> [Stage 2a] sweep_beta_002 (order 0, beta_min=0.02)..."
    mkdir -p "$OUT/sweep_beta_002"
    "$watch" "$OUT/cases/sweep_beta_002.json" "$OUT/sweep_beta_002" 0
  fi
  if [ ! -f "$OUT/sweep_beta_005/result.json" ]; then
    echo "==> [Stage 2b] sweep_beta_005 (order 0, beta_min=0.05)..."
    mkdir -p "$OUT/sweep_beta_005"
    "$watch" "$OUT/cases/sweep_beta_005.json" "$OUT/sweep_beta_005" 0
  fi

  # Pick chosen beta_min per RULES.md (smallest passing value with >10% margin below 9.9 mm/s, i.e. <= 8.91 mm/s)
  local chosen_beta
  chosen_beta="$(python3 - "$OUT" <<'PY'
import csv, json, pathlib, sys
out = pathlib.Path(sys.argv[1])
def ok(tag, end_lim=9.9, mean_lim=9.9):
    p = out / f"sweep_beta_{tag}/result.json"
    hp = out / f"sweep_beta_{tag}/history.csv"
    if not p.is_file(): return False
    r = json.loads(p.read_text())
    end_mm = 1000.0 * float(r["fastest_at_end_m_s"])
    p_err = 100.0 * max(abs(float(s["relative_error"])) for s in r["pressure_samples"])
    late_mean = end_mm
    if hp.is_file():
        rows = list(csv.DictReader(hp.open()))
        late = [1000.0 * float(q["fastest_m_s"]) for q in rows if float(q["t_s"]) > 1.0]
        if late: late_mean = sum(late) / len(late)
    return end_mm <= end_lim and late_mean <= mean_lim and p_err <= 2.0 and int(r["inside_tank"]) == 16000
if ok("002", 8.91, 9.9):
    print("0.02")
elif ok("005", 9.9, 9.9):
    print("0.05")
elif ok("002", 9.9, 9.9):
    print("0.02")
else:
    print("0.05")
PY
)"
  echo "$chosen_beta" > "$OUT/chosen_beta_min.txt"
  echo "==> Chosen beta_min = $chosen_beta"

  python3 "$HERE/analyse.py" prepare "$OUT" --beta-min "$chosen_beta" --stage cure

  # Reuse order 0 from sweep if exact match
  local tag="005"
  if [ "$chosen_beta" = "0.02" ]; then tag="002"; fi
  if [ ! -f "$OUT/tank_order_0/result.json" ]; then
    cp -a "$OUT/sweep_beta_$tag" "$OUT/tank_order_0"
  fi

  # Stage 3: Remaining 4 memory orders (1..4)
  for k in 1 2 3 4; do
    if [ ! -f "$OUT/tank_order_$k/result.json" ]; then
      echo "==> [Stage 3] tank_order_$k (beta_min=$chosen_beta)..."
      mkdir -p "$OUT/tank_order_$k"
      "$watch" "$OUT/cases/tank_cure.json" "$OUT/tank_order_$k" "$k"
    fi
  done

  # Stage 4: Dynamic & convex-corner regression cases
  if [ ! -f "$OUT/rest_edges_4mm/record.json" ]; then
    echo "==> [Stage 4a] rest_edges_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/rest_edges_4mm.json" "$OUT/rest_edges_4mm" --save-every 0.003333333
  fi

  if [ ! -f "$OUT/ring_2mm/record.json" ]; then
    echo "==> [Stage 4b] ring_2mm..."
    mkdir -p "$OUT/ring_2mm"
    "$prog" run "$OUT/cases/ring_2mm.json" --out "$OUT/ring_2mm/record.json" || true
  fi

  if [ ! -f "$OUT/splash_4mm/record.json" ]; then
    echo "==> [Stage 4c] splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/splash_4mm.json" "$OUT/splash_4mm" --save-every 0.005
  fi

  if [ ! -f "$OUT/mixed_2mm/record.json" ]; then
    echo "==> [Stage 4d] mixed_2mm (standard)..."
    mkdir -p "$OUT/mixed_2mm"
    "$prog" run "$OUT/cases/mixed_2mm.json" --out "$OUT/mixed_2mm/record.json" \
      --resume "$OUT/cases/base_2mm_3s_cured.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi

  if [ ! -f "$OUT/mixed_2mm_listless/record.json" ]; then
    echo "==> [Stage 4e] mixed_2mm (listless_float4=true)..."
    mkdir -p "$OUT/mixed_2mm_listless"
    "$prog" run "$OUT/cases/mixed_2mm_listless.json" --out "$OUT/mixed_2mm_listless/record.json" \
      --resume "$OUT/cases/base_2mm_3s_cured_listless.bin" --allow-other-revision --end-time 3.00272 --save-every 1
  fi
}

export -f run_gpu_stages
export OUT HERE

echo "==> Leasing RTX A2000 via gq..."
gq run -c gpu.a2000 -c cpu:2 -e 45m -n "M1-118 tank_h40 cure validation (R26/A89)" -- bash -c 'run_gpu_stages'

CHOSEN="$(cat "$OUT/chosen_beta_min.txt")"
echo "==> Judging results and rendering 2D slices..."
python3 "$HERE/analyse.py" judge "$OUT" --beta-min "$CHOSEN" --repo-out "$HERE" --render-slices
