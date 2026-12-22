# Pre-committed rules — M1-118 `tank_h40` Host-Computed Gravity-Scaled Gate (R26/A102)

**Authorship & status:** LLM-built (R26/A102), not expert-reviewed. Committed before any RTX A2000 GPU validation run of this study.

## Purpose

Verify on one RTX A2000 12 GB that pairing the zero-memory concave-corner gate (`wall_map_corner_convex_only = true`) with the host-computed gravity-scaled velocity cutoff (`riemann_dissipation_gravity_cut = c_v`) and Froude-to-Mach floor cap (`riemann_dissipation_froude_scale = k_g`) — with **zero CUDA kernel edits** (`kernels/wcsph.cu`, `kernels/listless.cu`, `kernels/wall_map.cu`, `validation/metrics/`, and `SCHEME.json` 100% untouched):

```text
v_g = sqrt(|g| * h)
v_cut = c_v * v_g             (when v_g > 0; exact beta_low_eff = 0, inv_vcut2 = 0 when v_g == 0)
beta_low_eff = min(beta_min, k_g * v_g / c0)
```

simultaneously passes the Decision 0033 §1 still-water foundation gate (`tank_h40` 5/5 memory orders `<= 9.9 mm/s`, `rest_edges_4mm` 4/4 memory orders `< 100 Pa`) with zero regression on `splash_4mm`, `ring_2mm`, `couette_050`, `mixed_2mm` (standard & `listless_float4` parity + throughput), and `fall_4mm`, without loosening any limit in `validation/metrics/small_set/cases.json`.

## Hardware & raw outputs

- Card: one RTX A2000 12 GB leased via `gq` (`gpu.a2000 cpu:2`, never paused GPU 3, never RTX 3090, queued cleanly per Decision 0019).
- Raw outputs above 100 kB stay outside git in `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_gravity_gate/run1`, with full per-file SHA-256 digests recorded in `result.json`.
- Read-only `mixed_2mm` start state: `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin` (`SHA-256: d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a`). Header-updated copies keep identical liquid bits and update `case_fnv1a64` and the trailing FNV-1a 64 checksum.

## Pre-committed candidates & bounded fallback rule

All candidates pair with `wall_map_corner_convex_only = true` and `riemann_dissipation_limiter = true` (leaving `SCHEME.json` untouched):

- **Candidate `#1` (`primary`):** `riemann_dissipation_min_beta = 0.50`, `riemann_dissipation_gravity_cut = 0.018`, `riemann_dissipation_froude_scale = 40.0`
  - `tank_h40` (`c0 = 14.007 m/s`, `h = 3.75 mm`, `v_g = 0.1918 m/s`): `beta_eff = 0.500`, `v_cut = 3.45 mm/s`.
  - `splash_4mm` & `rest_edges_4mm` (`c0 = 100.0 m/s`, `h = 6.0 mm`, `v_g = 0.2426 m/s`): `beta_eff = 0.0970`, `v_cut = 4.37 mm/s`.
  - `mixed_2mm` (`c0 = 100.0 m/s`, `h = 3.0 mm`, `v_g = 0.1716 m/s`): `beta_eff = 0.0686`, `v_cut = 3.09 mm/s`.
  - `ring_2mm` & `couette_050` (`|g| = 0`): `beta_eff = 0.0`, `inv_vcut2 = 0.0` (bit-identical!).
- **Pre-committed bounded fallback (at most ONE fallback in Stage 1 if `#1` misses cleanly on ONE side):**
  - **`#2a` (`fallback_2a`):** triggered ONLY if `#1` passes `tank_h40` order 0 AND `rest_edges_4mm` order 0 cleanly, and `splash_4mm` misses `-5%`: `riemann_dissipation_min_beta = 0.50`, `riemann_dissipation_gravity_cut = 0.015`, `riemann_dissipation_froude_scale = 36.0` (`tank_h40`: `0.493 / 2.88 mm/s`; `splash_4mm`: `0.0873 / 3.64 mm/s`).
  - **`#2b` (`fallback_2b`):** triggered ONLY if `#1` passes `tank_h40` order 0 AND `splash_4mm` cleanly, and `rest_edges_4mm` order 0 misses `>= 100 Pa`: `riemann_dissipation_min_beta = 0.50`, `riemann_dissipation_gravity_cut = 0.020`, `riemann_dissipation_froude_scale = 44.0` (`tank_h40`: `0.500 / 3.84 mm/s`; `splash_4mm`/`rest_edges_4mm`: `0.1067 / 4.85 mm/s`).
  - If `#1` passes all 3 Stage-1 checks, proceed directly to Stage 2 (no fallback). If `#1` fails `tank_h40` order 0 or fails both `rest_edges_4mm` order 0 and `splash_4mm`, stop cleanly (`stage1_failed`) without running any fallback or Stage 2. If the single triggered fallback fails any Stage-1 check, skip Stage 2 cleanly (`stage1_failed`).

## Stage 1 fast screen (3 checks)

1. **`tank_h40` order 0 (via `still_water/watch`):** `end_fastest_mm_s <= 9.9` mm/s, `worst_pressure_error_pct <= 2.0` %, `inside_tank == 16000`, `guard_uses == 0`.
2. **`rest_edges_4mm` order 0:** `sump_scatter_pa < 100.0` Pa, `housing_guard_uses == 0`, `box_guard_uses == 0`, `program_checks == true`.
3. **`splash_4mm` (9/9 PASS against `cases.json`):** `sump_scatter_pa < 100.0` Pa, `runaways <= 0`, `torque_nm` in `[0.1, 0.2]` AND within `±5.0 %` of `0.1447` N m, `late_bath_spread_pct < 0.5`, `put_back_pct <= 0.161` % AND within `±0.10` pp of `0.0843` %, `ledger_closes == true`, `program_checks == true`.

## Stage 2 full foundation verification (only if Stage 1 passes)

1. **`tank_h40` all 5 memory orders (`0..4`):** EVERY order `end_fastest_mm_s <= 9.9` mm/s, `worst_pressure_error_pct <= 2.0` %, `inside_tank == 16000`, `guard_uses == 0`.
2. **`rest_edges_4mm` all 4 memory orders (`0..3`):** order 0 from start, orders 1–3 resumed from order 0's first saved state shuffled with seeds `1, 2, 3` (`reorder_state.py`); EVERY order `sump_scatter_pa < 100.0` Pa, `housing_guard_uses == 0`, `box_guard_uses == 0`, `program_checks == true`.
3. **`ring_2mm`** (baseline `drag_D_14ms = 0.9075`, `|g| = 0`): `drag_D_14ms` in `[0.75, 1.25]` AND within `±2.0 %` of `0.9075`, `deepest_oil_in_wall_spacings <= 0.5`, `oil_inside_gap == true`.
4. **`couette_050`** (`|g| = 0`):
   - Locked Morris: `|torque_error_with_sign_pct - (-37.70748)| <= 0.2` pp, `oil_inside_gap == true`.
   - `monaghan_central` (`viscous_cfl = 0.05`): `|torque_error_with_sign_pct - (-0.90683)| <= 0.2` pp, `profile_error_pct <= 3.0` %, `torque_error_pct <= 3.0` %, `oil_inside_gap == true`.
5. **`mixed_2mm` (standard AND `listless_float4 = true`, header-updated copy of `base_2mm_3s.bin`):**
   - Standard: `torque_nm` within `±2.0 %` of same-card baseline, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
   - `listless_float4 = true` (`wall_map_reach_test = true`, `shift_single_precision = true`): `torque_nm` within `±2.0 %` of same-card baseline, `listless_float4` parity within `±0.5 %` of standard, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`, AND throughput (`particle_steps_per_s`) within `±3.0 %` of same-card baseline `mixed_2mm` (`listless_float4 = true`, gate off).
6. **`fall_4mm`:** `folded_excess_points < 3.0` pp (and not `None`), `clumps_pct < 5.0` %, `deepest_oil_in_wall_spacings <= 0.5` dp.

## Overall verdict

- **`passed`:** Stage 1 passed AND Stage 2 passed every single criterion 1–6 above.
- **`stage1_failed`:** Neither `#1` nor the single permitted fallback passed all 3 Stage-1 checks (Stage 2 skipped cleanly).
- **`stage2_failed`:** Stage 1 passed, Stage 2 ran, and at least one Stage-2 criterion failed. Never loosen a limit or repeat a valid failing run.
