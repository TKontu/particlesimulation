#!/usr/bin/env bash
# RTX A2000 official Decision 0033 §2 2000-step mixed_2mm & full small-set verification of listless_float4 (R26/A91).
# LLM-built, not expert-reviewed.
set -euo pipefail

OUT="${1:-/work/particlesimulation-data/validation/runs/M1-115/listless_full_set/run1}"
ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
BIN="${BIN:-$ROOT/target/release/particlesimulation}"
WALL_READ="$OUT/wall_read.log"
ANALYSE="$ROOT/validation/runs/M1-115/listless_full_set/analyse.py"
RUN_PY="$ROOT/validation/metrics/small_set/run.py"
REPO_OUT="$ROOT/validation/runs/M1-115/listless_full_set"

case "$(realpath -m "$OUT")" in
  "$(realpath "$ROOT")"/*)
    echo "error: OUT ($OUT) must lie outside the git repository" >&2
    exit 2
    ;;
esac

if [ ! -x "$BIN" ]; then
  echo "error: release binary missing at $BIN (build with cargo build --release --locked -p particlesimulation)" >&2
  exit 4
fi

mkdir -p "$OUT"

# 1. Host wall_read test (no GPU)
if [ ! -f "$WALL_READ" ]; then
  echo "=== Running host wall_read test ==="
  python3 "$RUN_PY" wall-read --out "$WALL_READ"
fi

# 2. Verify full small-set option compatibility before GPU runs
echo "=== Checking full small-set option compatibility ==="
python3 "$RUN_PY" check --group full --binary "$BIN" \
  --with reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 \
  | tee "$OUT/check_full.log"

run_gpu_work() {
  echo "=== Official Decision 0033 §2: 2000-step mixed_2mm x2 ==="
  python3 "$ANALYSE" run-mixed2000 "$OUT" --binary "$BIN"

  echo "=== Full small set (run.py full --with ...) ==="
  if [ ! -f "$OUT/full_set/result.json" ]; then
    if [ -d "$OUT/full_set" ] && [ ! -f "$OUT/full_set/run.json" ]; then
      rm -rf "$OUT/full_set"
    fi
    if [ ! -d "$OUT/full_set" ]; then
      # Note: run.py full returns exit 1 when dam_5mm has single-draw 'cannot be told' or film stops early.
      set +e
      python3 "$RUN_PY" full \
        --binary "$BIN" \
        --out "$OUT/full_set" \
        --wall-read "$WALL_READ" \
        --with reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4
      full_rc=$?
      set -e
      echo "run.py full exited with code $full_rc"
    else
      set +e
      python3 "$RUN_PY" judge "$OUT/full_set" --wall-read "$WALL_READ"
      full_rc=$?
      set -e
      echo "run.py judge exited with code $full_rc"
    fi
  fi
}

# 3. Execute GPU workload inside a dedicated RTX A2000 lease
if [ -n "${GQ_LEASE:-}" ]; then
  run_gpu_work
else
  gq run -c gpu.a2000 -c cpu:2 -e 75m -n "R26/A91 M1-115 listless_float4 2000-step mixed_2mm + full small set" -- \
    bash -c "set -euo pipefail; export BIN='$BIN'; $(declare -f run_gpu_work); OUT='$OUT'; ANALYSE='$ANALYSE'; RUN_PY='$RUN_PY'; WALL_READ='$WALL_READ'; run_gpu_work"
fi

# 4. Judge, write result.json/table.md, and render 2D particle slices
echo "=== Analysing results and rendering 2D slices ==="
python3 "$ANALYSE" judge "$OUT" --out-dir "$REPO_OUT" --render-slices
