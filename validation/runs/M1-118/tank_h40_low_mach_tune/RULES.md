# Pre-committed rules — M1-118 `tank_h40` Tighter Low-Mach Operating-Point Sweep (R26/A100)

**Authorship & status:** LLM-built (R26/A100), not expert-reviewed. Committed before any RTX A2000 GPU run of this study.

## Purpose

With **ZERO edits under `crates/`, `kernels/`, or `validation/metrics/`**, determine cleanly on one RTX A2000 12 GB whether the already-merged Galilean-invariant low-Mach quartic gate (`wcsph.riemann_dissipation_low_mach_cut > 0`, PR #350) paired with `wall_map_corner_convex_only = true` (PR #337 / PR #345) has a zero-regression operating point that passes all 12/12 checks — curing `tank_h40` (`<= 9.9 mm/s` across 5 memory orders) and `rest_edges_4mm` (`< 100 Pa`) without freezing the quiescent `splash_4mm` oil bath (`torque` within `±5.0%` of `0.1447 N m`, 9/9 checks) — OR whether `c0_oil / c0_water = 5.7x` requires a viscosity-capped / `nu_phys`-scaled gate in a subsequent solver lane.

No limit in `validation/metrics/small_set/cases.json` is loosened.

## Hardware & raw outputs

- Build: `gq run -c cpu:4`.
- GPU runs: one RTX A2000 12 GB leased via `gq` (`gpu.a2000 cpu:2`, never paused GPU 3, never RTX 3090, queued cleanly per Decision 0019).
- Raw outputs above 100 kB stay outside git in `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_low_mach_tune/run1`, with full per-file SHA-256 digests recorded in `result.json`.
- Read-only `mixed_2mm` start state (Stage 2 only): `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin` (`SHA-256: d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a`).

## Stage 1 — Fast 3-Point Screen (3 cases per point: `splash_4mm`, `tank_h40` order 0, `rest_edges_4mm`)

All three points keep `wall_map_corner_convex_only = true` and `riemann_dissipation_limiter = true`:

| Point | `riemann_dissipation_min_beta` | `riemann_dissipation_low_mach_cut` | `v_cut` in `splash_4mm` (`c0=80 m/s`) | `v_cut` in `tank_h40` (`c0=14 m/s`) | Quiescent `nu_art` vs PR #350 `#1` |
| --- | ---: | ---: | ---: | ---: | ---: |
| `P1` | `0.20` | `1.0e-4` | `8.0 mm/s` | `1.40 mm/s` | `5.0x` lower |
| `P2` | `0.15` | `7.5e-5` | `6.0 mm/s` | `1.05 mm/s` | `6.7x` lower |
| `P3` | `0.10` | `5.0e-5` | `4.0 mm/s` | `0.70 mm/s` | `10.0x` lower |

### Stage 1 pass criterion (per point)

A point passes Stage 1 if and only if ALL three cases pass:

1. **`splash_4mm` (all 9/9 checks; locked baseline `torque_nm = 0.1447`, `put_back_pct = 0.0843%`):**
   - `sump_scatter_pa < 100.0` Pa
   - `runaways <= 0`
   - `torque_nm` in `[0.1, 0.2]` N m AND within `±5.0%` of `0.1447` N m
   - `late_bath_spread_pct < 0.5`
   - `put_back_pct < 0.161` AND within `±0.10` pp of `0.0843%`
   - `ledger_closes == true`
   - `program_checks == true`
2. **`tank_h40` order 0 (via `still_water/watch`):**
   - `end_fastest_mm_s <= 9.9` mm/s
   - `worst_pressure_error_pct <= 2.0` %
   - `inside_tank == 16000`
   - `guard_uses == 0`
3. **`rest_edges_4mm`:**
   - `sump_scatter_pa < 100.0` Pa (accepted locked baseline failed at `100.95` Pa)
   - `housing_guard_uses == 0`
   - `box_guard_uses == 0`
   - `program_checks == true`

### Stage 1 stopping / selection rule

- If **NO** Stage-1 point passes all 3 checks: stop cleanly after Stage 1 (do NOT run Stage 2), record pre-committed verdict **`stage1_no_operating_point`**, and compute from the 5-point `(beta_min, Ma_cut)` response surface (`#1` `(1.0, 2e-4)`, `#2` `(0.5, 2e-4)` from PR #350 + `P1`, `P2`, `P3`) the exact physical diagnosis and next-round cure specification.
- If **at least one** Stage-1 point passes all 3 checks: select the passing point with the **largest `tank_h40` speed margin** (lowest `tank_h40` order-0 `end_fastest_mm_s`; ties broken by `P1 > P2 > P3`) and run Stage 2 on that selected point only.

## Stage 2 — Full 12/12 Confirmation (selected passing Stage-1 point only)

1. **`tank_h40` remaining 4 memory orders (`1, 2, 3, 4`):**
   - ALL 5/5 orders (`0..4`) satisfy `end_fastest_mm_s <= 9.9` mm/s, `worst_pressure_error_pct <= 2.0` %, `inside_tank == 16000`, `guard_uses == 0`.
2. **`ring_2mm` (locked baseline `drag_D_14ms = 0.9075`):**
   - `drag_D_14ms` in `[0.75, 1.25]` AND within `±2.0%` of `0.9075`, `deepest_oil_in_wall_spacings <= 0.5`, `oil_inside_gap == true`.
3. **`mixed_2mm` (standard AND `listless_float4 = true`, header-updated copy of `base_2mm_3s.bin`):**
   - Standard: `torque_nm` within `±2.0%` of `0.11936` N m, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
   - `listless_float4 = true` (`wall_map_reach_test = true`, `shift_single_precision = true`): `torque_nm` within `±2.0%` of `0.11936` N m, parity within `±0.5%` of standard `mixed_2mm`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`, AND throughput (`particle_steps_per_s`) within `±3.0%` of same-card baseline `mixed_2mm` (`listless_float4 = true`, gate off).
4. **`couette_050` (locked Morris AND `monaghan_central` with `viscous_cfl = 0.05`):**
   - Locked Morris: `|torque_error_with_sign_pct - (-37.70748)| <= 0.2` pp, `oil_inside_gap == true`.
   - `monaghan_central`: `|torque_error_with_sign_pct - (-0.90683)| <= 0.2` pp, `profile_error_pct <= 3.0` %, `torque_error_pct <= 3.0` %, `oil_inside_gap == true`.

## Overall verdict

- **`passed`:** At least one Stage-1 point passed all 3 checks AND the selected point passed all 12/12 checks in Stage 2.
- **`stage2_failed`:** At least one Stage-1 point passed, Stage 2 ran on the selected point, and one or more Stage-2 checks failed.
- **`stage1_no_operating_point`:** None of `P1`, `P2`, `P3` passed all 3 Stage-1 checks; Stage 2 was skipped cleanly.
