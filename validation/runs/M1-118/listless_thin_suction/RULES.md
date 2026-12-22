# Pre-Committed Rules — M1-118 `no_suction_below_kernel_sum = 0.75` on `listless_float4` & FZG-Width Single-Wheel Suction Check (R26/A106)

**LLM-built (R26/A106), not expert-reviewed.** Committed **before** any GPU validation runs. Zero limits loosened.

## Objective

Test whether wiring existing opt-in `no_suction_below_kernel_sum = 0.75` on `listless_float4` — which removes unphysical sparse/exposed-droplet `-100 kPa` wall and fluid-fluid suction (`ksum < 0.75`) while preserving dense submerged trailing-flank gauge pressure (`ksum >= 0.75`) — cures Decision 0033 §7 toothed-gear suction sensitivity in the exact FZG C-PT housing (`260×171×56 mm`, `776 mL` bath) without regressing the small-case set (`splash_4mm`, `ring_2mm`, `rest_4mm`, `mixed_2mm`).

## Archived Baselines (PR #360 `fzg_width_wheel_check`, Reused Directly)

All `locked_baseline` and `no_wall_suction` (`wall_pressure_non_negative = true`) FZG-width single-wheel runs at `2 mm` and `1 mm` are reused directly from PR #360's archived raw outputs at:
- `/work/particlesimulation-data/validation/runs/M1-118/fzg_width_wheel_check/run1`
- Archived SHA-256 digests verified against `validation/runs/M1-118/fzg_width_wheel_check/result.json` on every `judge` invocation.

## New Variant Under Test (`thin_suction_075`)

- **FZG-width single-wheel (`OP-11` `2734 rpm / 494.64 g`, `OP-03` `360 rpm / 8.58 g`, at `2 mm` & `1 mm`):**
  Exact match to PR #360 `validation/runs/M1-118/fzg_width_wheel_check/build_cases.py` geometry, FVA3 @ 40 °C oil (`rho = 864.0 kg/m³`, `mu = 0.08208 Pa·s`, `h_oil = 53.3 mm`, `e_2 = 27.0 mm`), `SCHEME.json`, `wall_map_corner_convex_only = true`, `wall_map_reach_test = true`, `shift_single_precision = true`, `listless_float4 = true`, `wall_map_half = false`, with:
  - `no_suction_below_kernel_sum = 0.75`
  - `wall_pressure_non_negative = false`
  - `tensile_pressure_floor_pa = null` (required by `validate_run_controls` when `no_suction_below_kernel_sum > 0`)
- **Small-set regressions (`no_suction_below_kernel_sum = 0.75`, `wall_pressure_non_negative = false`, `tensile_pressure_floor_pa = null`, `wall_map_corner_convex_only = true`, `wall_map_reach_test = true`, `shift_single_precision = true`):**
  - `splash_4mm` (`listless_float4 = true`)
  - `ring_2mm` (`listless_float4 = true`)
  - `rest_4mm` (`listless_float4 = true`)
  - `mixed_2mm` (both standard `listless_float4 = false` and `listless_float4 = true`, resumed from `base_2mm_3s.bin` with header patched for `no_suction_below_kernel_sum = 0.75`, `wall_map_corner_convex_only = true`, `tensile_pressure_floor_pa = null`)

## Staged Execution & Pre-Committed Gates (RTX A2000 12 GB via `gq run -c gpu.a2000 -c cpu:2`, never GPU 3, never RTX 3090)

### Stage 1 (~18 min GPU on RTX A2000)
1. FZG-width `2 mm` `OP-11` & `OP-03` (`thin_suction_075`, 2 runs).
2. Small-set regressions (5 runs: `splash_4mm`, `ring_2mm`, `rest_4mm`, `mixed_2mm` std, `mixed_2mm` `listless_float4`).
3. **Stage 1 health gate (required before Stage 2):**
   - `0` early stops and `0` runaways (`runaways_pct < 0.1%`, `acceptance.pass == true`, `>= 11` steady saved states) on both FZG `2 mm` runs.
   - All 4 small-set regression cases (`splash_4mm`, `ring_2mm`, `rest_4mm`, `mixed_2mm` std & `listless_float4`) complete cleanly with `0` early stops.

### Stage 2 (~35–40 min GPU on RTX A2000, only if Stage 1 healthy)
- FZG-width `1 mm` `OP-11` & `OP-03` (`thin_suction_075`, 2 runs only).

## Pre-Committed Scientific & Regression Gates

1. **Primary Decision 0033 §7 Toothed-Gear Suction Gate (`OP-11`, `1 mm`, `thin_suction_075` vs archived PR #360 `no_wall_suction`):**
   - `|delta_torque_vs_nws_pct| < 5.0%` AND `|delta_oil_carried_vs_nws_pct| < 10.0%`
   - (Also report `OP-11 2 mm`, `OP-03 2 mm`, `OP-03 1 mm` vs both `no_wall_suction` and `locked_baseline`, including `n_near_gear`, `P [W]`, and `wall_map_guard` reduction factor.)
2. **Small-Set Non-Regression Limits (all 4 cases must pass):**
   - `splash_4mm`: `9/9 PASS` (`all_passed == true`), torque within `±5.0%` of `0.1447 N·m`, `put_back_pct <= 0.161%`, `sump_scatter_pa < 100.0 Pa`, `0` runaways.
   - `ring_2mm`: `drag_D_14ms` within `±2.0%` of `0.9075`, `0` guard uses.
   - `rest_4mm`: `sump_scatter_pa < 100.0 Pa`, `0` guard uses.
   - `mixed_2mm` (std & `listless_float4`): torque within `±2.0%` of `0.11936 N·m`, `listless_float4` torque parity `<= 0.5%`, `<= 1` runaway, `ledger_closes == true`.

## Pre-Committed Verdicts

- **`pass_thin_suction_cured`:** `all_healthy == true` (`0` early stops and `0` runaways on all FZG runs, all small-set runs complete cleanly) AND Primary `OP-11 1 mm` `thin_suction_075` vs `no_wall_suction` passes (`|Δtorque| < 5.0%` and `|Δoil_carried| < 10.0%`) AND all 4 small-set regression cases pass their limits.
- **`partial_or_sensitive`:** `all_healthy == true`, but at least one scientific or small-set regression gate misses its limit.
- **`unhealthy_or_failed`:** Any run is missing, stopped early, failed `acceptance.pass`, had `runaways_pct >= 0.1%` (or `> 0` FZG runaways), or failed archived PR #360 SHA-256 verification.
