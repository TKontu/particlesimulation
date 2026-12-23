#!/usr/bin/env bash
# M1-115 Time-Step Sprint Close-Out: Exact Periodic-z listless_float4, 1-Second apps.csv Polling,
# and Official <= 0.550 GPU-h/s Full-Set Gate (R26/A112).
# LLM-built (R26/A112), not expert-reviewed.
#
# Usage:
#   bash validation/runs/M1-115/sprint_055_closeout/run_check.sh /work/particlesimulation-data/validation/runs/M1-115/sprint_055_closeout/run1
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 OUT_DIR" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
HERE="$ROOT/validation/runs/M1-115/sprint_055_closeout"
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
gq run -c cpu:4 -e 15m -n "M1-115 A112 release build" -- bash -c "
  cargo build --release --features gpu --locked --manifest-path '$ROOT/Cargo.toml' --bin particlesimulation &&
  cargo build --release --locked --manifest-path '$ROOT/validation/runs/M1-118/still_water/watch/Cargo.toml'
"

cp "$ROOT/target/release/particlesimulation" "$OUT/particlesimulation"
cp "$ROOT/validation/runs/M1-118/still_water/watch/target/release/m1118-still-water" "$OUT/m1118-still-water"

run_stage1_candidate() {
  local cand="$1"
  local prog="$OUT/particlesimulation"
  local watch="$OUT/m1118-still-water"
  local d="$OUT/stage1_${cand}"
  mkdir -p "$d"

  python3 "$HERE/analyse.py" prepare-stage1 "$OUT" --candidate "$cand"

  # For C_041_M3, always run film_roll & film_thin first so we record C_041_M3 film behavior regardless
  if [ "$cand" = "C_041_M3" ]; then
    for fn in film_roll film_thin; do
      if [ ! -f "$d/$fn/record.json" ] && [ ! -f "$d/$fn/run.log" ]; then
        echo "==> [Stage 1 / $cand] $fn..."
        mkdir -p "$d/$fn"
        "$prog" run "$OUT/cases/s1_${cand}_${fn}.json" --out "$d/$fn/record.json" > "$d/$fn/run.log" 2>&1 || true
      fi
    done
  fi

  # Plain locked tank_h40 (NO gravity_gate)
  if [ ! -f "$d/tank_h40_plain/record.json" ]; then
    echo "==> [Stage 1 / $cand] tank_h40 (plain locked)..."
    mkdir -p "$d/tank_h40_plain"
    "$prog" run "$OUT/cases/s1_${cand}_tank_h40_plain.json" --out "$d/tank_h40_plain/record.json" > "$d/tank_h40_plain/run.log" 2>&1 || true
  fi
  if ! python3 "$HERE/analyse.py" check-stage1 "$OUT" --candidate "$cand" --part tank_h40_plain; then
    echo "==> [Stage 1 / $cand] FAILED plain tank_h40; advancing to next candidate."
    return 1
  fi

  # film_roll & film_thin (if not already run for C_041_M3)
  for fn in film_roll film_thin; do
    if [ ! -f "$d/$fn/record.json" ] && [ ! -f "$d/$fn/run.log" ]; then
      echo "==> [Stage 1 / $cand] $fn..."
      mkdir -p "$d/$fn"
      "$prog" run "$OUT/cases/s1_${cand}_${fn}.json" --out "$d/$fn/record.json" > "$d/$fn/run.log" 2>&1 || true
    fi
    if ! python3 "$HERE/analyse.py" check-stage1 "$OUT" --candidate "$cand" --part "$fn"; then
      echo "==> [Stage 1 / $cand] FAILED $fn; advancing to next candidate."
      return 1
    fi
  done

  if [ "$cand" = "C_041_M3" ]; then
    echo "==> [Stage 1 / $cand] PASSED plain tank_h40 + films (5/5 Stage 1b already cleared in PR #377)!"
    return 0
  fi

  # For non-C_041_M3 candidates, also verify 5 Stage-1b quick equal-accuracy gates
  if [ ! -f "$d/jet_032/record.json" ]; then
    echo "==> [Stage 1 / $cand] Stage 1b 1/5 jet_032..."
    mkdir -p "$d/jet_032"
    "$prog" run "$OUT/cases/s1b_${cand}_jet_032.json" --out "$d/jet_032/record.json" --frames "$d/jet_032/frames" || true
  fi
  if ! python3 "$HERE/analyse.py" check-stage1 "$OUT" --candidate "$cand" --part jet_032; then
    echo "==> [Stage 1 / $cand] FAILED jet_032; advancing."
    return 1
  fi

  for k in 0 1 2 3 4; do
    if [ ! -f "$d/tank_order_$k/result.json" ]; then
      echo "==> [Stage 1 / $cand] Stage 1b 2/5 tank_h40 order $k..."
      mkdir -p "$d/tank_order_$k"
      "$watch" "$OUT/cases/s1b_${cand}_tank_h40.json" "$d/tank_order_$k" "$k" || true
    fi
  done
  if ! python3 "$HERE/analyse.py" check-stage1 "$OUT" --candidate "$cand" --part tank_h40; then
    echo "==> [Stage 1 / $cand] FAILED 5-order tank_h40; advancing."
    return 1
  fi

  if [ ! -f "$d/rest_edges_order_0/record.json" ]; then
    echo "==> [Stage 1 / $cand] Stage 1b 3/5 rest_edges_4mm order 0..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s1b_${cand}_rest_edges_4mm.json" "$d/rest_edges_order_0" --save-every 0.003333333 || true
  fi
  for k in 1 2 3; do
    if [ ! -f "$d/rest_edges_order_$k/record.json" ]; then
      echo "==> [Stage 1 / $cand] Stage 1b 3/5 rest_edges_4mm order $k..."
      python3 "$HERE/analyse.py" shuffle-rest-edges "$OUT" --candidate "$cand" --seed "$k"
      python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s1b_${cand}_rest_edges_4mm.json" "$d/rest_edges_order_$k" \
        --save-every 0.003333333 --resume "$OUT/cases/s1b_${cand}_rest_edges_order_${k}.bin" || true
    fi
  done
  if ! python3 "$HERE/analyse.py" check-stage1 "$OUT" --candidate "$cand" --part rest_edges_4mm; then
    echo "==> [Stage 1 / $cand] FAILED 4-order rest_edges_4mm; advancing."
    return 1
  fi

  if [ ! -f "$d/splash_4mm/record.json" ]; then
    echo "==> [Stage 1 / $cand] Stage 1b 4/5 splash_4mm..."
    python3 "$HERE/analyse.py" run-scene "$prog" "$OUT/cases/s1b_${cand}_splash_4mm.json" "$d/splash_4mm" --save-every 0.005 || true
  fi
  if ! python3 "$HERE/analyse.py" check-stage1 "$OUT" --candidate "$cand" --part splash_4mm; then
    echo "==> [Stage 1 / $cand] FAILED splash_4mm; advancing."
    return 1
  fi

  if [ ! -f "$d/fall_4mm/record.json" ]; then
    echo "==> [Stage 1 / $cand] Stage 1b 5/5 fall_4mm..."
    mkdir -p "$d/fall_4mm"
    "$prog" run "$OUT/cases/s1b_${cand}_fall_4mm.json" --out "$d/fall_4mm/record.json" --frames "$d/fall_4mm/frames" || true
  fi
  if ! python3 "$HERE/analyse.py" check-stage1 "$OUT" --candidate "$cand" --part fall_4mm; then
    echo "==> [Stage 1 / $cand] FAILED fall_4mm; advancing."
    return 1
  fi

  echo "==> [Stage 1 / $cand] PASSED ALL Stage 1 gates! Stopping Stage 1."
  return 0
}

run_gpu_stage1() {
  for cand in C_041_M3 C_041_M2 C_041_M1 C_031_M3; do
    if run_stage1_candidate "$cand"; then
      return 0
    fi
  done
  echo "==> No plain-locked candidate cleared Stage 1."
}

run_gpu_stage2_mixed() {
  local plain_winner="$1"
  local prog_base="$BIN_BASE"
  local prog_new="$OUT/particlesimulation"
  local gpu_id="${CUDA_VISIBLE_DEVICES%%,*}"
  if [ -z "$gpu_id" ]; then
    echo "error: CUDA_VISIBLE_DEVICES is empty inside GPU lease" >&2
    exit 7
  fi
  mkdir -p "$OUT/stage2_mixed"

  query_smi() {
    nvidia-smi -i "$gpu_id" --query-gpu=clocks.sm,temperature.gpu,power.draw --format=csv,noheader,nounits
  }

  run_one_mixed() {
    local name="$1"
    local prog="$2"
    local case_json="$3"
    local state_bin="$4"
    local extra_flag="$5"
    local rdir="$OUT/stage2_mixed/$name"
    mkdir -p "$rdir"
    local before after
    before="$(query_smi)"
    echo "==> [Stage 2 mixed / $name] starting (before: $before)..."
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
    echo "==> [Stage 2 mixed / $name] done (after: $after)"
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

  echo "==> [Stage 2 mixed / warmup] 1500-step thermal warm-up (discarded)..."
  mkdir -p "$OUT/stage2_mixed/warmup"
  "$prog_new" run "$OUT/cases/stage2_A.json" \
    --out "$OUT/stage2_mixed/warmup/record.json" \
    --resume "$OUT/cases/base_2mm_3s_A.bin" \
    --allow-other-revision \
    --end-time 3.01023 \
    --save-every 1

  for rep in 1 2; do
    run_one_mixed "A${rep}" "$prog_base" "$OUT/cases/stage2_A.json" "$OUT/cases/base_2mm_3s_A.bin" ""
    if [ "$plain_winner" != "NONE" ]; then
      run_one_mixed "W${rep}" "$prog_new" "$OUT/cases/stage2a_W.json" "$OUT/cases/base_2mm_3s_W.bin" "--allow-other-cfl"
    fi
    run_one_mixed "F${rep}" "$prog_new" "$OUT/cases/stage2b_F.json" "$OUT/cases/base_2mm_3s_F.bin" "--allow-other-cfl"
  done
}

export -f run_stage1_candidate run_gpu_stage1 run_gpu_stage2_mixed
export OUT HERE BIN_BASE ROOT BASE_STATE

echo "==> Leasing ONE RTX A2000 via gq for Stage 1 plain-locked candidate screen..."
gq run -c gpu.a2000 -c cpu:2 -e 60m -n "M1-115 A112 Stage 1 plain-locked screen" -- bash -c 'run_gpu_stage1'

WINNER_LINE="$(python3 "$HERE/analyse.py" plain-winner "$OUT")"
echo "==> Stage 1 plain-locked winner: $WINNER_LINE"
WIN_ID="NONE"
WIN_CFL=""
WIN_M=""
if [ "$WINNER_LINE" != "NONE" ]; then
  read -r WIN_ID WIN_CFL WIN_M <<<"$WINNER_LINE"
fi

echo "==> Preparing Stage 2 warm-card interleaved mixed_2mm cases..."
python3 "$HERE/analyse.py" prepare-stage2-mixed "$OUT" --plain-winner "$WIN_ID"

echo "==> Leasing ONE RTX A2000 via gq for Stage 2 warm-card interleaved mixed_2mm..."
gq run -c gpu.a2000 -c cpu:2 -e 20m -n "M1-115 A112 Stage 2 warm mixed_2mm" -- bash -c "run_gpu_stage2_mixed '$WIN_ID'"

echo "==> Running host wall-read test under cpu:4 lease..."
if [ ! -f "$OUT/wall_read.log" ]; then
  gq run -c cpu:4 -e 10m -n "M1-115 A112 wall_read host test" -- \
    python3 "$ROOT/validation/metrics/small_set/run.py" wall-read --out "$OUT/wall_read.log"
fi

if [ "$WIN_ID" != "NONE" ] && [ ! -d "$OUT/full_set_2a" ]; then
  WITH_2A=(reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 "cfl=${WIN_CFL}")
  if [ "$WIN_M" -gt 1 ]; then
    WITH_2A+=("shift_interval_steps=${WIN_M}")
  fi
  echo "==> Leasing ONE RTX A2000 via gq for Stage 2a official run.py full (${WIN_ID}: cfl=${WIN_CFL}, M=${WIN_M})..."
  gq run -c gpu.a2000 -c cpu:2 -e 45m -n "M1-115 A112 Stage 2a run.py full (${WIN_ID})" -- \
    bash -c "python3 '$ROOT/validation/metrics/small_set/run.py' full \
      --binary '$OUT/particlesimulation' \
      --out '$OUT/full_set_2a' \
      --state '$BASE_STATE' \
      --wall-read '$OUT/wall_read.log' \
      --with ${WITH_2A[*]} || true"
fi

if [ ! -d "$OUT/full_set_2b" ]; then
  WITH_2B=(reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 cfl=0.41 shift_interval_steps=3 wall_map_corner_convex_only riemann_dissipation_gravity_gate)
  echo "==> Leasing ONE RTX A2000 via gq for Stage 2b official run.py full (C_041_M3 + M1-118 foundation cures)..."
  gq run -c gpu.a2000 -c cpu:2 -e 45m -n "M1-115 A112 Stage 2b run.py full (C_041_M3 + cures)" -- \
    bash -c "python3 '$ROOT/validation/metrics/small_set/run.py' full \
      --binary '$OUT/particlesimulation' \
      --out '$OUT/full_set_2b' \
      --state '$BASE_STATE' \
      --wall-read '$OUT/wall_read.log' \
      --with ${WITH_2B[*]} || true"
fi

echo "==> Judging results and rendering 6-panel 2D spatial slice + close-out figure..."
python3 "$HERE/analyse.py" judge "$OUT" --repo-out "$HERE" --render-slices
