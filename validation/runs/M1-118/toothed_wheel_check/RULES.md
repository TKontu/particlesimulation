# Pre-Committed Rules — M1-118 Decision 0033 §7 Single Toothed FZG-Wheel Sensitivity Check (R26/A95)

**LLM-built (R26/A95), not expert-reviewed.** Committed **before** any GPU runs. Zero edits under `crates/`, `kernels/`, or `validation/metrics/`. Zero limits loosened.

## Objective

Determine whether PR #344's `fail_op11_suction_sensitive` verdict on a smooth cylinder (`-58.42% / -64.65%` steady torque and `-55.29% / -45.50%` `oil_carried` at `OP-11` when removing `-100 kPa` wall suction) was a **smooth-cylinder-only artifact** (where no teeth exist to scoop oil) or **persists on a real toothed FZG C-PT spur wheel** (`WallShape::InvoluteGear`), across **`OP-11` (`495 g`)** and **`OP-03` (`8.6 g`)** at **`2 mm` and `1 mm`** on one dedicated RTX A2000 12 GB (`gq` claim `gpu.a2000 cpu:2`, never paused GPU 3, never RTX 3090, queueing cleanly per Decision 0019).

This is a compact single-body M1-118 small case (`~30 min` on one RTX A2000), not the full two-gear M1-036 FZG study.

## Case Geometry & Physics (Single Toothed-Wheel `SceneCase`)

- **Housing (`WallShape::Outside`):** `[0.180, 0.160, 0.030] m` (`L_x × H_y × W_z`).
- **Wheel (`WallShape::InvoluteGear`, exact FZG C-PT wheel from `validation/data/fzg_cpt/rig.csv`):**
  - `centre_m = [0.090, 0.080, 0.015] m`
  - `module_m = 0.0045 m`, `teeth = 24`, `pressure_angle_deg = 20.0`, `profile_shift = 0.171`
  - `tip_diameter_m = 0.1184 m` (`R_a = 59.2 mm`), `root_diameter_m = 0.09829 m` (`R_f = 49.145 mm`)
  - `face_width_m = 0.014 m`, `start_angle_rad = 0.0`
- **Oil fill:** FVA3 oil at 40 °C (`rho = 864 kg/m³`, `nu = 95e-6 m²/s`, `mu = 0.08208 Pa·s`, `g = 9.81 m/s²` along `-y`), exact FZG wheel immersion `e_2 = 27.0 mm` (`fill_height_m = 0.080 - 0.0592 + 0.0270 = 0.0478 m`, leaving `20.8 mm` clearance under tips to housing floor), `clearance_spacings = 0.5`, `hydrostatic_init = true`, `wall_acceleration_pressure = true`, `speed_guard_fraction = 0.2`.
- **Operating points (exact FZG C-PT wheel speeds from `validation/data/fzg_cpt/operating_points.csv`):**
  - **`toothed_wheel_op11`** (`OP-11`, `n_2 = 2734.0 rpm`, `omega_2 = 286.3038 rad/s`, `v_tip = 16.949 m/s`, `a_c/g = 494.6 g`): `c0 = 170.0 m/s`, `end_time_s = 0.050 s` (`2.28` revolutions), `ramp_s = 0.010 s`, averaging window `[0.030, 0.050] s`, `--save-every 0.002` (`>= 11` steady saved states).
  - **`toothed_wheel_op03`** (`OP-03`, `n_2 = 360.0 rpm`, `omega_2 = 37.6991 rad/s`, `v_tip = 2.232 m/s`, `a_c/g = 8.58 g`): `c0 = 23.0 m/s`, `end_time_s = 0.200 s` (`1.20` revolutions), `ramp_s = 0.025 s`, averaging window `[0.120, 0.200] s`, `--save-every 0.008` (`>= 11` steady saved states).
- **Spacings:** `dp = 2.0 mm` (`~27k` particles) and `dp = 1.0 mm` (`~215k` particles, combined housing + involute gear wall maps `< 1.0 GiB`).
- **Three film-suction / viscosity regimes** (exact apples-to-apples match with PR #344 `fast_wheel_check`, all natively supported on `main` with `wall_map_half = false`):
  1. **`locked_baseline`:** locked `validation/runs/M1-035/SCHEME.json` + `wall_map_corner_convex_only = true` + M1-115 speed stack (`wall_map_reach_test = true`, `shift_single_precision = true`, `listless_float4 = true`, `wall_map_half = false`).
  2. **`no_wall_suction`:** same + `wall_pressure_non_negative = true` (zero wall suction bound).
  3. **`monaghan_central`:** same + `viscosity_form = "monaghan_central"` + `viscous_cfl = 0.05` (required by `wall_map.rs:787`; film-holding & coarse-BL `2 mm -> 1 mm` viscosity check on toothed geometry).

## Metrics Definitions

For each run:
- **`torque_nm`:** time-mean of `|torque_about_axis_nm|` of body `wheel` over `[average_from_s, end_time_s]` from `record.json` (`scene.body_loads.bodies[0].series`), plus signed mean, standard deviation, and sample count.
- **`power_w`:** single-wheel churning power `P = |T| * omega_2` (reported alongside Liu et al. 2018's `88.7 W` full-rig FZG wheel CFD reference, explicitly noting compact single-wheel housing `[180×160×30] mm` vs full 2-gear `[260×171×56] mm` housing).
- **`oil_carried`:** time-mean over all saved states in `[average_from_s, end_time_s]` (`>= 11` samples) of the active fluid mass fraction above the shaft axis (`y > 0.080 m`), i.e., `count(y > 0.080 m) / count(active_fluid)`.
- **`runaways_pct`:** percentage of fluid particles removed/lost (`0.0%` for closed-housing `SceneCase` without `circulation`).
- **`wall_map_guard`:** total uses, per-group uses (`housing`, `wheel`), and impulse magnitudes (`|impulse_n_s|` and wheel axial moment impulse `moment_origin_nm_s[2]`).
- **Relative deltas vs `locked_baseline`** (computed separately at each `(op, dp_mm)` pair):
  - `delta_torque_pct = 100 * (torque_variant - torque_baseline) / torque_baseline`
  - `delta_oil_carried_pct = 100 * (oil_variant - oil_baseline) / oil_baseline`

## Staged Execution & Pre-Committed Gates

### Stage 1 — Host CPU `--init-only` Preflight (All 12 Case JSONs)
- Clean release binary built via `gq run -c cpu:4 -- cargo build --release --locked --bin particlesimulation` (after committing `RULES.md` so `code_revision` has no `-dirty` suffix).
- Every case passes `--init-only` with exit 0, `fluid_inside_bodies == 0`, `0` validation errors, exact `N`, mass, `WallMap::build` wall time, and combined `1 mm` wall maps `< 1.0 GiB`.

### Stage 2 — `2 mm` Fast Check (6 Runs on One RTX A2000)
- Runs `{op11, op03} × {locked_baseline, no_wall_suction, monaghan_central}` at `dp = 2 mm`.
- **Stage 2 health gate (required before Stage 3):**
  - All 6 runs reach `end_time_s` with `0` early stops, `acceptance.pass == true`, `runaways_pct < 0.1%`, and `>= 11` saved states in `[average_from_s, end_time_s]`.
  - Non-trivial steady `oil_carried` (`> 0.005`, i.e., `> 0.5%` of oil lifted above `y = 0.080 m`) in `locked_baseline` at both `OP-11` and `OP-03`.
  - Torque, single-wheel churning power `P = |T| * omega_2`, `oil_carried`, and `wall_map_guard` uses are computed and inspected before launching Stage 3.

### Stage 3 — `1 mm` Full Check (6 Runs on One RTX A2000)
- Runs `{op11, op03} × {locked_baseline, no_wall_suction, monaghan_central}` at `dp = 1 mm`.
- **Primary Decision 0033 §7 Toothed-Gear Gate (`OP-11`, `495 g`, `2 mm` AND `1 mm`, `no_wall_suction` vs `locked_baseline`):**
  - **`|delta_torque_pct| < 5.0%`** AND **`|delta_oil_carried_pct| < 10.0%`** at BOTH `2 mm` and `1 mm`.
  - `0` early stops, `acceptance.pass == true`, `runaways_pct < 0.1%`.
- **Secondary Decision 0033 §7 Item 3 Gate (`OP-03`, `8.6 g`, `2 mm` AND `1 mm`, `no_wall_suction` vs `locked_baseline`):**
  - Evaluated against the same `< 5.0%` torque and `< 10.0%` `oil_carried` thresholds and reported honestly (`pass` or `sensitive_at_9g`).
- **Diagnostics reported honestly:**
  - Direct side-by-side comparison vs PR #344 smooth-cylinder deltas (`-58.42% / -64.65%` torque, `-55.29% / -45.50%` `oil_carried`, `46.3x` guard drop at `OP-11`).
  - Single-wheel churning power `P = |T| * omega_2` alongside Liu et al. 2018's `88.7 W` full-rig FZG wheel CFD reference.
  - `monaghan_central` vs `locked_baseline` `2 mm -> 1 mm` torque and `oil_carried` deltas and whether `|ΔT(1 mm)| < |ΔT(2 mm)|`.
  - `wall_map_guard` uses and impulse across all 3 variants.

## Overall Verdict Definitions

- **`pass_both_op11_and_op03`:** Stage 1–3 all healthy (`0` early stops, `runaways_pct < 0.1%`, `baseline_oil_nontrivial` at all four `(op, dp)` pairs), Primary `OP-11` gate passes at both `2 mm` and `1 mm` (`|Δtorque| < 5%`, `|Δoil_carried| < 10%`), AND Secondary `OP-03` gate passes at both `2 mm` and `1 mm`.
- **`pass_op11_op03_sensitive`:** Stage 1–3 all healthy (including `baseline_oil_nontrivial`), Primary `OP-11` gate passes at both `2 mm` and `1 mm`, while `OP-03` (`8.6 g`) exceeds `5%` torque or `10%` `oil_carried` at one or both spacings.
- **`fail_op11_suction_sensitive`:** Stage 1–3 all healthy (including `baseline_oil_nontrivial`), but `OP-11` (`495 g`) exceeds `5%` torque or `10%` `oil_carried` at `2 mm` or `1 mm`.
- **`stage_failed`:** One or more runs stopped early, failed `acceptance.pass`, exceeded `0.1%` runaways, had insufficient steady-window saved states, or failed `baseline_oil_nontrivial` (`<= 0.5%`).
