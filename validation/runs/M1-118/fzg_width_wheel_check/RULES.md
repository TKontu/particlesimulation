# Pre-Committed Rules — M1-118 Decision 0033 §7 Non-Evacuating FZG-Width Single-Wheel Check (R26/A101)

**LLM-built (R26/A101), not expert-reviewed.** Committed **before** any GPU runs. Zero edits under `crates/`, `kernels/`, or `validation/metrics/`. Zero limits loosened.

## Objective

Test whether replacing PR #347's compact `180×160×30 mm` (`258 mL`) box — which evacuated `87.9%` of near-gear oil and collapsed `OP-11 1 mm` torque `29.7x` (`0.5138 -> 0.01729 N·m`, `4.95 W`, PR #349) — with the exact FZG C-PT interior housing (`260×171×56 mm`, `776 mL` bath = `3.01x` compact) from `validation/data/fzg_cpt/rig.csv`:

1. Eliminates compact-box sump evacuation (`n_near_gear` retention and ramp-to-steady torque ratio);
2. Resolves `OP-11` (`494.64 g`) suction sensitivity (`< 5.0%` torque and `< 10.0%` `oil_carried`) and `monaghan_central`'s `+62.50%` `OP-11 1 mm` jump; or
3. Establishes the exact non-evacuating FZG-width baseline that `no_suction_below_kernel_sum = 0.75` on `listless_float4` will be compared against once `R26/A99` merges.

## Case Geometry & Physics (Exact FZG C-PT Dimensions from `validation/data/fzg_cpt/rig.csv`)

- **Housing (`WallShape::Outside`):** `L_h = 0.260 m`, `H_h = 0.171 m`, `W_h = 0.056 m` (`260 × 171 × 56 mm`).
- **Single FZG C-PT Spur Wheel (`WallShape::InvoluteGear`):**
  - `centre_m = [0.130, 0.0855, 0.028] m` (`L_h / 2`, `y_axis = 85.5 mm`, `W_h / 2 = 28.0 mm`)
  - `module_m = 0.0045 m`, `teeth = 24`, `pressure_angle_deg = 20.0`, `profile_shift = 0.171`
  - `tip_diameter_m = 0.1184 m` (`R_a = 59.2 mm`), `root_diameter_m = 0.09829 m` (`R_f = 49.145 mm`)
  - `face_width_m = 0.014 m`, `start_angle_rad = 0.0`
- **Oil bath:** FVA3 @ 40 °C (`rho = 864.0 kg/m³`, `nu = 95.0e-6 m²/s`, `mu = 0.08208 Pa·s`, `g = 9.81 m/s²` along `-y`), fill height `h_oil = y_axis - z_oil_rel = 85.5 - 32.2 = 53.3 mm` (exact wheel immersion `e_2 = 27.0 mm`, `26.3 mm` clearance below wheel tip; `~776 mL` bath = `3.01x` compact `258 mL`), `clearance_spacings = 0.5`, `hydrostatic_init = true`, `wall_acceleration_pressure = true`, `speed_guard_fraction = 0.2`.
- **Operating points (exact match to PR #347 `toothed_wheel_check`):**
  - **`op11` (`OP-11`):** `n_2 = 2734.0 rpm` (`omega = 286.3038 rad/s`, `v_tip = 16.949 m/s`, `494.64 g`), `c0 = 170.0 m/s`, `end_time_s = 0.050 s`, `ramp_s = 0.010 s`, ramp diagnostic window `[0.004, 0.010] s`, steady averaging window `[0.030, 0.050] s`, `--save-every 0.002` (`>= 11` steady saved states), `sample_every_steps = {2.0: 50, 1.0: 100}`.
  - **`op03` (`OP-03`):** `n_2 = 360.0 rpm` (`omega = 37.6991 rad/s`, `v_tip = 2.232 m/s`, `8.58 g`), `c0 = 23.0 m/s`, `end_time_s = 0.200 s`, `ramp_s = 0.025 s`, ramp diagnostic window `[0.010, 0.025] s`, steady averaging window `[0.120, 0.200] s`, `--save-every 0.008` (`>= 11` steady saved states), `sample_every_steps = {2.0: 40, 1.0: 80}`.
- **Spacings:** `dp = 2.0 mm` (Stage 1, 6 runs) and `dp = 1.0 mm` (Stage 2, 6 runs).
- **Three regimes (exact match to PR #347, reusing `validation/runs/M1-035/SCHEME.json` + `wall_map_corner_convex_only = true` + `wall_map_reach_test = true` + `shift_single_precision = true` + `listless_float4 = true` + `wall_map_half = false`):**
  1. `locked_baseline` (`wall_pressure_non_negative = false`, `viscosity_form = "morris"`)
  2. `no_wall_suction` (`wall_pressure_non_negative = true`, `viscosity_form = "morris"`)
  3. `monaghan_central` (`wall_pressure_non_negative = false`, `viscosity_form = "monaghan_central"`, `viscous_cfl = 0.05`)

## Metrics & Diagnostic Definitions

For each run:
- **`torque_nm`:** time-mean of `|torque_about_axis_nm|` of body `wheel` over `[average_from_s, end_time_s]` from `record.json` (`scene.body_loads.bodies[0].series`), plus ramp-window mean (`[0.004, 0.010] s` `OP-11` / `[0.010, 0.025] s` `OP-03`), peak `|T|`, and `ramp_to_steady_ratio`.
- **`power_w`:** single-wheel churning power `P = |T| * omega_2` [W] (compared against PR #347's compact-box `4.95 W` and Liu et al. 2018's `88.7 W` full-rig 2-gear CFD).
- **`oil_carried`:** time-mean over all saved states in `[average_from_s, end_time_s]` (`>= 11` samples) of the active fluid mass fraction above the shaft axis (`y > y_axis = 0.0855 m`).
- **`n_near_gear` (exact PR #349 definition):** active fluid particles within `r <= R_a + 3 dp` and `|z - z_c| <= b_2/2 + 3 dp`, tracked from first saved state (`start`) to final saved state (`end`) to quantify sump evacuation (`near_gear_drop_pct`).
- **`runaways_pct`:** percentage of fluid particles removed/lost (`< 0.1%` required).
- **`wall_map_guard`:** total uses, per-group uses (`housing`, `wheel`), and impulse norms (`|J|` in N·s and axial moment impulse `moment_origin_nm_s[2]`).
- **Relative deltas vs `locked_baseline`** at each `(op, dp_mm)` pair:
  - `delta_torque_pct = 100 * (torque_variant - torque_baseline) / torque_baseline`
  - `delta_oil_carried_pct = 100 * (oil_variant - oil_baseline) / oil_baseline`

## Staged Execution & Pre-Committed Gates

### Preflight — Release Build & Host CPU `--init-only` (All 12 Cases)
- Build clean release binary via `gq run -c cpu:4 -- cargo build --release --locked --bin particlesimulation` after committing `RULES.md` (clean `code_revision`).
- All 12 cases pass `--init-only` with exit 0, `fluid_inside_bodies == 0`, exact particle counts, and `1 mm` wall maps within `MAX_MAP_NODES` (`< 64M` nodes) and 12 GB RTX A2000 VRAM (`< 3.0 GiB` combined map estimate).

### Stage 1 — `2 mm` Fast Check (6 Runs on One RTX A2000, ~15m lease)
- Runs `{op11, op03} × {locked_baseline, no_wall_suction, monaghan_central}` at `dp = 2 mm` under `gq run -c gpu.a2000 -c cpu:2` (never paused GPU 3, never RTX 3090).
- Stage 1 health gate (required before Stage 2): `0` early stops, `acceptance.pass == true`, `runaways_pct < 0.1%`, `>= 11` steady saved states, and `baseline_oil_carried > 0.5%` at both `OP-11` and `OP-03`.

### Stage 2 — `1 mm` Full Check (6 Runs on One RTX A2000, ~90m lease)
- Runs `{op11, op03} × {locked_baseline, no_wall_suction, monaghan_central}` at `dp = 1 mm` under a separate `gq run -c gpu.a2000 -c cpu:2` lease.
- **Primary Decision 0033 §7 Gate (`OP-11`, `494.64 g`, `no_wall_suction` vs `locked_baseline`):**
  - `|delta_torque_pct| < 5.0%` AND `|delta_oil_carried_pct| < 10.0%` at **BOTH** `2 mm` and `1 mm`.
- **Secondary Decision 0033 §7 Item 3 Gate (`OP-03`, `8.58 g`, `no_wall_suction` vs `locked_baseline`):**
  - Evaluated against the same `< 5.0%` torque and `< 10.0%` `oil_carried` thresholds and reported separately.

## Pre-Committed Verdicts

- **`pass_op11_suction_insensitive`:** `all_healthy == true` (`0` early stops, `0` runaways, all `12/12` runs reach `end_time_s` with `>= 11` steady-window saved states and baseline `oil_carried > 0.5%`) AND Primary `OP-11` gate passes at both `2 mm` and `1 mm` (`|Δtorque| < 5.0%` and `|Δoil_carried| < 10.0%`). Secondary `OP-03` gate is reported separately.
- **`fail_op11_suction_sensitive`:** `all_healthy == true`, but Primary `OP-11` gate exceeds `5.0%` torque or `10.0%` `oil_carried` at `2 mm` or `1 mm`.
- **`incomplete_or_unhealthy`:** Any run is missing, stopped early, failed `acceptance.pass`, had `runaways_pct >= 0.1%`, had `< 11` steady-window saved states, or had baseline `oil_carried <= 0.5%`.
