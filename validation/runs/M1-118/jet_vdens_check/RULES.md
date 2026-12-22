# Pre-Committed Rules — M1-118 `wall_density_prescribed_velocity = true` Check (R26/A90)

**LLM-built (R26/A90), not expert-reviewed.** Committed **before** any GPU runs. Zero limits in `validation/metrics/small_set/cases.json` are loosened. Zero solver edits (`crates/` and `kernels/` are completely untouched).

## Objective

Test the already-implemented, opt-in flag `wcsph.wall_density_prescribed_velocity = true` (`kernels/wall_map.cu:183`) on one RTX A2000 12 GB (`gq` claim `gpu.a2000 cpu:2`, never paused GPU 3, never RTX 3090), directly evaluating the minimal cure predicted offline in [R26/A87 (`jet_pressure_cause/NOTES.md`)](../jet_pressure_cause/NOTES.md).

## Stage 1 — `jet_032` Confirmatory Runs

All three runs start from the canonical `jet_032` case of `validation/metrics/small_set/cases.json` with `validation/runs/M1-035/SCHEME.json` + `jet_032` `own_options` (`cfl = 0.2727272727272727`, `speed_guard_fraction = 0.2`) and `wall_density_prescribed_velocity = true`:

1. **`jet_vdens_locked` (primary gate):** `wall_density_prescribed_velocity = true` with locked `density_reset_interval_steps = 100`, `density_reset_two_sided = true`, `density_reset_relaxation = 0.02`, `tensile_pressure_floor_pa = -100000.0`.
2. **`jet_vdens_reset_off` (control):** `wall_density_prescribed_velocity = true` with `density_reset_interval_steps = 0`, `density_reset_two_sided = false`, `density_reset_relaxation = 0.0`, isolating whether any residual sawtooth or clamping bias remains from two-sided density reset once the wall gap closes.
3. **`jet_vdens_listless` (parity check):** `wall_density_prescribed_velocity = true` with `listless_float4 = true`, `wall_map_reach_test = true`, `shift_single_precision = true` (the companion flags required by `wcsph.rs:1058-1061`), checking parity with `jet_vdens_locked`.

### Stage 1 Pass / Fail Criteria

- **`jet_vdens_locked` passes** iff ALL of the following hold (exact `cases.json` limits):
  - `force_over_momentum_flux` (judge's clamped value, steady `0.15–0.30 s` window) in `[0.95, 1.05]` AND steady/level per `judges.jet`.
  - `clumps_pct < 5.0`.
  - `most_behind_plate_at_a_saved_time <= 4`.
- **Additional metrics reported honestly for all three Stage 1 runs** (and compared against archived `jet_locked` at `/work/particlesimulation-data/validation/runs/M1-118/option_switches/jet_locked`, where clamped = `1.5997`, signed = `1.3232`, `std_t(F) = 0.8116`, negative-probe fraction = `29.1%`, `phi_G = 0.7545`, 1st-layer `S_tot = 0.8809`):
  - Clamped and signed `force_over_momentum_flux` (`0.15–0.30 s`), `std_t(F)`, negative-probe fraction, lost momentum, wall-map `F_p`, `phi_G`, 1st-layer `[0, 1 dp)` occupancy and `S_tot`, `wall_map_guard` uses.
- **Stage 2 gating rule:** Stage 2 runs iff `jet_vdens_locked` **passes** OR shows **clear improvement** (defined pre-run as: `jet_vdens_locked` finishes all steps with `most_behind_plate_at_a_saved_time <= 4`, `clumps_pct < 5.0`, AND `|force_over_momentum_flux_clamped - 1.0| <= 0.15` — cutting the locked `+0.60` excess by at least 75 %). If neither holds, Stage 2 is skipped and the overall verdict is `stage1_failed`.

## Stage 2 — Small-Set Regression & Diagnostic Runs

All Stage 2 runs use the exact canonical case from `validation/metrics/small_set/cases.json` + `SCHEME.json` + each case's `own_options`, with only `wcsph.wall_density_prescribed_velocity = true` added.

### Regression Cases (Must Pass Every `cases.json` Check + Parity Bounds)

Locked baselines from `validation/metrics/small_set/accepted.json` and `jet_fall_cases_first_run/NOTES.md`:

| Case | `cases.json` limits (unchanged) | Parity / regression bound vs locked (`false`) |
| --- | --- | --- |
| `rest_4mm` | `sump_scatter_pa < 100`, `housing_guard_uses <= 0`, `program_checks == true` | All 3 pass |
| `ring_2mm` | `drag_D_14ms` in `[0.75, 1.25]`, `deepest_oil_in_wall_spacings <= 0.5`, `oil_inside_gap == true` | All 3 pass |
| `splash_4mm` | `sump_scatter_pa < 124`, `runaways <= 0`, `torque_nm` in `[0.1, 0.2]`, `late_bath_spread_pct < 0.5`, `put_back_pct < 0.161`, `ledger_closes == true`, `program_checks == true` | All 7 pass; `torque_nm` within `±5%` of accepted (`0.1447 N m`), `put_back_pct` within `±0.1 pp` of accepted (`0.0843%`); wall-map guard uses, `ever_put_back_pct`, bath spread, and `runaways` reported honestly |
| `mixed_2mm` | `ledger_closes == true`, `runaways <= 1`, `torque_nm` within `±2%` of accepted (`0.11936 N m`), `program_checks == true` | All 4 pass |
| `fall_4mm` | `folded_excess_points < 3.0`, `clumps_pct < 5.0`, `deepest_oil_in_wall_spacings <= 0.5` | All 3 pass |

### Diagnostic Cases (Known Failures in `cases.json`; Reported Honestly Before/After)

| Case | Locked (`false`) baseline | `cases.json` band | Reported metrics |
| --- | --- | --- | --- |
| `dam_5mm` | `front_speed = 1.78707`, `area_peak_mb = 360.3938`, `later_over_measured = 1.88874`, `impulse_88ms_mb_s = 8.13805` | `front_speed` `[1.40, 1.72]`, `area_peak_mb` `[75.06, 130.98]`, `later_over_measured` `[0.9166, 1.1348]`, `impulse_88ms_mb_s` `[2.124, 7.672]` | All 4 Lobovsky scores (using `fig20_curves.csv` if locally available, else clearly reported as skipped), `guard_uses`, `max_speed_m_s` |
| `tank_h40` (order 0) | `worst_pressure_error_pct = 1.74%`, `fastest_mm_s = 295.45`, `none_lost = true` | `worst_pressure_error_pct <= 2%`, `fastest_mm_s <= 9.9`, `none_lost == true` | All 3 metrics before/after |

## Overall Verdict Definitions

- **`pass`:** Stage 1 `jet_vdens_locked` passes all 3 `cases.json` checks AND every Stage 2 regression check passes (all `cases.json` limits + `splash_4mm` torque/put-back parity + `mixed_2mm` torque/runaway parity).
- **`partial_stage1_pass_regression_shift`:** Stage 1 `jet_vdens_locked` passes, but one or more Stage 2 regression checks fail or breach parity bounds.
- **`partial_stage1_improved`:** Stage 1 `jet_vdens_locked` does not meet `[0.95, 1.05]` (e.g. residual reset sawtooth cleared only in `jet_vdens_reset_off`), but clears the Stage 2 gate (`|clamped - 1.0| <= 0.15`), and Stage 2 ran to completion.
- **`stage1_failed`:** Stage 1 `jet_vdens_locked` fails the Stage 2 gate (or stops early / leaks behind plate / clumps >= 5%).
