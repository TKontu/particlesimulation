# Pre-Committed Rules — M1-118 Decision 0033 §7 Small Fast-Wheel Sensitivity Check (R26/A94)

**LLM-built (R26/A94), not expert-reviewed.** Committed **before** any GPU runs. Zero edits under `crates/`, `kernels/`, or `validation/metrics/`. Zero limits loosened.

## Objective

Execute the Decision 0033 §7 small fast-wheel sensitivity check designed in [PR #340 `film_second_cause/NOTES.md`](../film_second_cause/NOTES.md) Part A3 on one dedicated RTX A2000 12 GB (`gq` claim `gpu.a2000 cpu:2`, never paused GPU 3, never RTX 3090, queueing cleanly per Decision 0019).

This tests whether thin-film hanging-suction loss matters at FZG C-PT centrifugal accelerations (`OP-11`: `624.4 g`, `OP-03`: `11.0 g`) across two spacings (`2 mm` and `1 mm`) and also measures the `2 mm -> 1 mm` resolution behaviour of `monaghan_central` under FZG churning conditions.

## Case Geometry & Physics (Smooth-Cylinder `SceneCase`)

- **Housing (`WallShape::Outside`):** `[0.160, 0.140, 0.030] m` (`L_x × H_y × W_z`).
- **Wheel (`WallShape::Cylinder`):** centre `[0.080, 0.070, 0.015] m`, radius `R = 0.050 m`, face width `L = 0.014 m` (matching FZG C-PT face width), axis `+z`.
- **Oil fill:** FVA3 oil at 40 °C (`rho = 864 kg/m³`, `nu = 95e-6 m²/s`, `mu = 0.08208 Pa·s`, `g = 9.81 m/s²` along `-y`), initial oil surface `fill_height_m = 0.035 m` (wheel bottom at `y = 0.020 m`, immersion `e = 0.015 m`, nominal fluid volume `0.15766 L`), `clearance_spacings = 0.5`, `hydrostatic_init = true`, `wall_acceleration_pressure = true`, `speed_guard_fraction = 0.2`.
- **Operating points:**
  - **`fast_wheel_op11`** (`OP-11`, `624.4 g`): `omega = 350.0 rad/s` (`v_tip = 17.50 m/s`), `c0 = 175.0 m/s`, `end_time_s = 0.050 s`, `ramp_s = 0.010 s`, averaging window `[0.030, 0.050] s`, `--save-every 0.002` (`>= 11` saved states in the averaging window).
  - **`fast_wheel_op03`** (`OP-03`, `11.0 g`): `omega = 46.5 rad/s` (`v_tip = 2.325 m/s`), `c0 = 23.25 m/s`, `end_time_s = 0.250 s`, `ramp_s = 0.025 s`, averaging window `[0.150, 0.250] s`, `--save-every 0.010` (`>= 11` saved states in the averaging window).
- **Spacings:** `dp = 2.0 mm` and `dp = 1.0 mm`.
- **Three film-suction / viscosity regimes** (all natively supported on `main` with `wall_map_half = false` so all three share identical f32 wall maps):
  1. **`locked_baseline`:** locked `validation/runs/M1-035/SCHEME.json` + `wall_map_corner_convex_only = true` + M1-115 speed stack (`wall_map_reach_test = true`, `shift_single_precision = true`, `listless_float4 = true`, `wall_map_half = false`).
  2. **`no_wall_suction`:** same + `wall_pressure_non_negative = true` (zero wall suction bound — removes all hanging-film wall suction).
  3. **`monaghan_central`:** same + `viscosity_form = "monaghan_central"` + `viscous_cfl = 0.05` (required by `wall_map.rs:786`; `dt` remains acoustic-limited since `dt_viscous >> dt_acoustic` at both spacings).

## Metrics Definitions

For each run:
- **`torque_nm`:** time-mean of `|torque_about_axis_nm|` of body `wheel` over `[average_from_s, end_time_s]` from `record.json` (`scene.body_loads.bodies[0].series`), plus signed mean, standard deviation, and sample count.
- **`oil_carried`:** time-mean over all saved states in `[average_from_s, end_time_s]` (`>= 11` samples) of the active fluid mass fraction above the shaft axis (`y > 0.070 m`), i.e., `count(y > 0.070 m) / count(active_fluid)` (equal to mass fraction since all fluid particles have identical mass).
- **`runaways_pct`:** percentage of fluid particles removed/lost (`0.0%` for closed-housing `SceneCase` without `circulation`, which aborts if any particle exceeds `speed_guard_fraction * c0`).
- **Relative deltas vs `locked_baseline`** (computed separately at each `(op, dp_mm)` pair):
  - `delta_torque_pct = 100 * (torque_variant - torque_baseline) / torque_baseline`
  - `delta_oil_carried_pct = 100 * (oil_variant - oil_baseline) / oil_baseline`

## Staged Execution & Pre-Committed Gates

### Stage 1 — Host CPU `--init-only` Preflight (All 12 Case JSONs)
- Clean release binary built via `gq run -c cpu:4 -- cargo build --release --locked --bin particlesimulation`.
- Every case passes `--init-only` with exit 0, `fluid_inside_bodies == 0`, `0` validation errors, and exact `N` / mass recorded.
- At `1 mm`, combined housing + cylinder wall-map memory `< 1.0 GiB` (verified on `locked_baseline`, `no_wall_suction`, and `monaghan_central`).

### Stage 2 — `2 mm` Fast Check (6 Runs on One RTX A2000)
- Runs `{op11, op03} × {locked_baseline, no_wall_suction, monaghan_central}` at `dp = 2 mm`.
- **Stage 2 health gate (required before Stage 3):**
  - All 6 runs reach `end_time_s` with `0` early stops, `acceptance.pass == true`, `runaways_pct < 0.1%`, and `>= 11` saved states in `[average_from_s, end_time_s]`.
  - Non-trivial steady `oil_carried` (`> 0.005`, i.e., `> 0.5%` of oil lifted above `y = 0.070 m`) in `locked_baseline` at both `OP-11` and `OP-03`.
  - Torque and `oil_carried` deltas are computed and inspected before launching Stage 3.

### Stage 3 — `1 mm` Full Check (6 Runs on One RTX A2000)
- Runs `{op11, op03} × {locked_baseline, no_wall_suction, monaghan_central}` at `dp = 1 mm`.
- **Primary Decision 0033 §7 Gate (`OP-11`, `624.4 g`, `2 mm` AND `1 mm`, `no_wall_suction` vs `locked_baseline`):**
  - **`|delta_torque_pct| < 5.0%`** AND **`|delta_oil_carried_pct| < 10.0%`** at BOTH `2 mm` and `1 mm`.
  - `0` early stops, `acceptance.pass == true`, `runaways_pct < 0.1%`.
- **Secondary Decision 0033 §7 Item 3 Gate (`OP-03`, `11.0 g`, `2 mm` AND `1 mm`, `no_wall_suction` vs `locked_baseline`):**
  - Evaluated against the same `< 5.0%` torque and `< 10.0%` `oil_carried` thresholds and reported honestly (`pass` or `sensitive_at_11g`) to answer whether film sticking matters at `11 g` oil-distribution speed.
- **Film-Holding & Coarse-BL Check (`monaghan_central` vs `locked_baseline` at `2 mm` and `1 mm` for `OP-11` and `OP-03`):**
  - Report exact `delta_torque_pct` and `delta_oil_carried_pct` at both spacings and whether `|delta_torque_pct(1 mm)| < |delta_torque_pct(2 mm)|` (directly testing PR #327's coarse-BL first-layer prediction under FZG churning).

## Overall Verdict Definitions

- **`pass_both_op11_and_op03`:** Stage 1–3 all healthy (`0` early stops, `runaways_pct < 0.1%`), Primary `OP-11` gate passes at both `2 mm` and `1 mm` (`|Δtorque| < 5%`, `|Δoil_carried| < 10%`), AND Secondary `OP-03` gate passes at both `2 mm` and `1 mm`.
- **`pass_op11_op03_sensitive`:** Stage 1–3 all healthy, Primary `OP-11` gate passes at both `2 mm` and `1 mm`, while `OP-03` (`11 g`) exceeds `5%` torque or `10%` `oil_carried` at one or both spacings (confirming Decision 0033 §7 item 3 that `11 g` oil-distribution needs its own answer).
- **`fail_op11_suction_sensitive`:** Stage 1–3 all healthy, but `OP-11` (`624.4 g`) exceeds `5%` torque or `10%` `oil_carried` at `2 mm` or `1 mm`.
- **`stage_failed`:** One or more runs stopped early, failed `acceptance.pass`, exceeded `0.1%` runaways, or had insufficient steady-window saved states.
