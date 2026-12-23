# M1-036 — FZG C-PT Gearbox Validation Run Plan (Offline Prep)

> [!CAUTION]
> **HOLD IN FORCE — DO NOT RUN ANY GPU SIMULATION YET.**
> Execution of M1-036 (and M1-035 1.0 mm) is blocked on operator gate `lift-m1-035-m1-036-hold` ([decision 0033](../../../docs/decisions/0033-cost-of-a-trusted-second.md), [M1-036](../../../backlog/items/M1-036.md)). This document is the pre-staged, zero-GPU execution plan ready to launch the moment the operator lifts the hold.

**Authorship & basis:** LLM-built (R26/A116), not expert-reviewed.
**Validated solver profile:** `cuda-floor-030` ([A115 close-out](../../M1-115/cuda_floor_closeout/SUMMARY.md), PR #387, `0.22601 GPU-h/s`, `37.82 M fluid-particle-steps/s` on `mixed_2mm`, `39` passing `run.py full` checks, `0` `fails, new`, `0` new early stops).
**Reference data & assumptions:** [validation/data/fzg_cpt/README.md](../../data/fzg_cpt/README.md), [rig.csv](../../data/fzg_cpt/rig.csv), [operating_points.csv](../../data/fzg_cpt/operating_points.csv).
**Pre-committed draft gates:** [RULES.md](RULES.md).
**CPU preflight evidence:** [PREFLIGHT.md](PREFLIGHT.md) and [preflight.json](preflight.json).
**Raw output location (once hold lifts):** `/work/particlesimulation-data/validation/runs/M1-036/` (files `> 100 kB` never committed to git; SHA-256 manifest recorded in `result.json` per [validation/RAW_OUTPUTS.md](../../RAW_OUTPUTS.md)).

---

## Staged Execution Plan

### Stage 0 — CPU-Only `--init-only` Preflight (COMPLETED OFFLINE)

- **Scope:** `OP-03`, `OP-10`, `OP-11` × `{2.0, 1.5, 1.0 mm}` (`--profile cuda-floor-030`) + `OP-11 1.5 mm` sensitivity variants (`--no-wall-suction`, `--monaghan-central`) + `M1-035 base_1.0mm` `WallMap` sizing audit.
- **Outcome:** Recorded in [PREFLIGHT.md](PREFLIGHT.md) and [preflight.json](preflight.json). Zero GPU time used.

### Stage 1 — `OP-03` Oil Distribution (`2.0 / 1.5 / 1.0 mm`, `T_sim = 1.0 s`)

- **Physics target:** Liu et al. 2018 Table 3 & Fig. 4 — FVA3 oil at 40 °C (`ρ = 864 kg/m³`, `ν = 95 mm²/s`), `e_1 = 9.0 mm`, `n_1 = 540 rpm` (`n_2 = 360 rpm`, `v_t = 2.1 m/s`, `v_tip1 = 2.333 m/s`, `9.0` pinion / `6.0` wheel revs).
- **Runs:**
  1. `op03_2mm`, `op03_15mm`, `op03_1mm` (`--profile cuda-floor-030 --end-time-s 1.0 --ramp-s 0.05`, CLI `--save-every 0.1`).
  2. Paired wall-suction sensitivity: `op03_15mm_no_suction` (and/or `op03_1mm_no_suction`, `--no-wall-suction`) — directly motivated by M1-118 PR #360 (`toothed_wheel_check`), where removing wall suction shifted `OP-03` (`8.58 g`) single-wheel torque by `-14.44%` and `oil_carried` by `-20.45%` at `1 mm` (`-19.13%` / `-39.13%` at `2 mm`).
- **Checks (see [RULES.md](RULES.md)):**
  - Exact fluid mass/count conservation (closed housing) and `scene.acceptance.pass == true`.
  - `0` fluid particles inside housing walls; `0` deeper than `dp` inside gears; runaways `<= 1%`.
  - `wall_map_guard` uses, impulse, and ever-put-back fraction within limits.
  - Measured GPU-h/s and peak VRAM `<= 12 GB` on RTX A2000.
  - Qualitative 2D XY/XZ spatial oil-distribution slices (`analyse.py --render-slices`) compared against Liu et al. 2018 Fig. 4 (colliding tracks above mesh zone, top-cover dripping).
- **LLM-built RTX A2000 estimate (`estimate.py`, `cuda-floor-030`):** `0.01 + 0.05 + 0.23..0.28 h` ≈ **`0.29–0.34 GPU-h`** (plus `~0.05–0.28 h` for the paired `no_wall_suction` run).

### Stage 2 — `OP-10` Shakedown + `OP-11` Primary Churning Loss (`2.0 / 1.5 / 1.0 mm`, `T_sim = 0.5 s`)

- **Gate from Stage 1:** Stage 1 `op03_2mm`, `op03_15mm`, `op03_1mm` must pass all health gates before launching `1.0 mm` churning runs.
- **Physics targets (Liu et al. 2018 Fig. 7, pixel-digitised in `operating_points.csv`):**
  - **`OP-10` shakedown:** `n_1 = 2734 rpm` (`v_t = 10.5 m/s`, `22.8` pinion / `15.2` wheel revs in `0.5 s`), measured **`23.9 ± 14.0 W`** (FVM CFD `27.9 W`, pinion share `23.4%`).
  - **`OP-11` primary quantitative gate:** `n_1 = 4101 rpm` (`v_t = 15.7 m/s`, `34.2` pinion / `22.8` wheel revs in `0.5 s`), measured **`98.9 ± 21.5 W`** (FVM CFD `102.2 W`, pinion share `13.3%`, paper range `13–23%`).
- **Runs:**
  1. `op10_2mm`, `op10_15mm`, `op10_1mm` (`--profile cuda-floor-030 --end-time-s 0.5 --ramp-s 0.05`, CLI `--save-every 0.05`).
  2. `op11_2mm`, `op11_15mm`, `op11_1mm` (`--profile cuda-floor-030 --end-time-s 0.5 --ramp-s 0.05`, CLI `--save-every 0.05`).
  3. Paired physics sensitivities at `1.5 mm` (and `1.0 mm` if `1.5 mm` shows `> 10%` delta):
     - `op11_15mm_no_suction` (`--no-wall-suction`, `wall_pressure_non_negative: true`) — M1-118 PR #360 showed `-26.82%` torque shift at `1 mm` `OP-11` on a single toothed wheel.
     - `op11_15mm_monaghan_central` (`--monaghan-central`, `viscosity_form: "monaghan_central"`, `viscous_cfl: 0.05`) — M1-118 `couette_050` showed `-37.7%` Morris shear-torque deficit and PR #360 showed `+62.50%` `OP-11` torque shift at `1 mm` with `monaghan_central`.
- **Checks:** Steady-window (`0.20–0.50 s`) `T_1`, `T_2`, `P_1 = |T_1 ω_1|`, `P_2 = |T_2 ω_2|`, `P_total = P_1 + P_2`, pinion share `P_1 / P_total`, Fig. 7 z-score & band (`±1 SD`, `±2 SD`), spacing convergence (`2.0 -> 1.5 -> 1.0 mm`), and all health gates.
- **LLM-built RTX A2000 estimate (`cuda-floor-030`, 1 repeat):**
  - `OP-10` (`0.5 s` × 3 spacings): `0.04 + 0.12 + 0.59..0.70 h` ≈ **`0.74–0.86 GPU-h`**.
  - `OP-11` (`0.5 s` × 3 spacings): `0.05 + 0.17 + 0.88..1.06 h` ≈ **`1.11–1.28 GPU-h`**.
  - Sensitivity pair at `1.5 mm`: `~0.35 GPU-h` ([PREFLIGHT.md](PREFLIGHT.md) confirms `monaghan_central` remains acoustic-limited at `1.5 mm`: `dt_viscous = 266.4 µs` vs `dt_acoustic = 4.73 µs`, adding `0.219 GiB` for the `K_kl` map table).

### Stage 3 — `OP-12` (`201.1 ± 31.4 W`) & Decision 0033 §9 3-Repeat Uncertainty Band

- **Gate from Stage 2:** Launch Stage 3 only after Stage 2 passes all health gates and `OP-11` spacing convergence + sensitivity deltas are reviewed.
- **Runs:**
  1. `op12_2mm`, `op12_15mm`, `op12_1mm` (`n_1 = 5225 rpm`, `v_t = 20.0 m/s`, `0.5 s`, `43.5` pinion / `29.0` wheel revs).
  2. Two additional independent repeats (`rep2`, `rep3`) of `OP-10`, `OP-11`, `OP-12` across `{2.0, 1.5, 1.0 mm}` per Decision 0033 §9 (establishing empirical SPH run-to-run scatter against the experimental SD).
- **LLM-built RTX A2000 estimate (`estimate.py`):** Full Decision 0033 §3 study (Stages 1 + 2 + 3 with 3 repeats) totals **`10.06–11.65 GPU-h`** on one RTX A2000 (budget: `60.0 GPU-h`).

---

## Launch Commands (Ready After Hold-Lift)

```sh
# 1. Generate case JSONs (example: Stage 1 OP-03 and Stage 2 OP-11 at 1.5 mm)
OUT=/work/particlesimulation-data/validation/runs/M1-036/run1
mkdir -p "$OUT/cases"
python3 -I validation/data/fzg_cpt/build_case.py --op OP-03 --dp-mm 1.5 --end-time-s 1.0 --profile cuda-floor-030 --save-every-s 0.1 --out "$OUT/cases/op03_15mm.json"
python3 -I validation/data/fzg_cpt/build_case.py --op OP-11 --dp-mm 1.5 --end-time-s 0.5 --profile cuda-floor-030 --save-every-s 0.05 --out "$OUT/cases/op11_15mm.json"
python3 -I validation/data/fzg_cpt/build_case.py --op OP-11 --dp-mm 1.5 --end-time-s 0.5 --profile cuda-floor-030 --no-wall-suction --out "$OUT/cases/op11_15mm_no_suction.json"
python3 -I validation/data/fzg_cpt/build_case.py --op OP-11 --dp-mm 1.5 --end-time-s 0.5 --profile cuda-floor-030 --monaghan-central --out "$OUT/cases/op11_15mm_monaghan_central.json"

# 2. Run on RTX A2000 via gq (ONLY after operator lifts hold!)
# Note: --save-every writes resumable PSSTATE checkpoints (record.state_<step>.bin, last 2 kept).
# To capture multiple slice times (e.g. t = 0.10, 0.30, 0.50 s), run staged --end-time / --resume legs
# and convert each checkpoint to state_*.bin via validation/metrics/small_set/judges.py::write_watch_state.
gq run -c gpu.a2000 -e 30m -n "M1-036 OP-11 1.5mm cuda-floor-030" -- \
  target/release/particlesimulation run "$OUT/cases/op11_15mm.json" \
  --out "$OUT/op11_15mm/record.json" --save-every 0.05

# 3. Analyse record.json (and render 6-panel 2D slices once state_*.bin snapshots are placed in $OUT/op11_15mm)
python3 validation/runs/M1-036/analyse.py --run-dir "$OUT/op11_15mm" --op OP-11 --out-json "$OUT/op11_15mm/analysis.json" --render-slices "$OUT/op11_15mm/slices.png"
```
