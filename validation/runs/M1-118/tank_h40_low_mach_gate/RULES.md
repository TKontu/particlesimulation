# Pre-committed rules — M1-118 `tank_h40` Galilean-Invariant Low-Mach Quartic Gate (R26/A96)

**Authorship & status:** LLM-built (R26/A96), not expert-reviewed. Committed before any RTX A2000 GPU run of this study.

## Purpose

Verify on one RTX A2000 12 GB that pairing the zero-memory concave-corner gate (`wall_map_corner_convex_only = true`, PR #337 / PR #345) with the opt-in Galilean-invariant low-Mach quartic gate (`riemann_dissipation_low_mach_cut > 0`, ranked #1 offline in [PR #340 `film_second_cause/NOTES.md`](../film_second_cause/NOTES.md) Part B):

```c
beta_low = (q2 > 1e8) ? 0 : beta_min / (1 + q2 * q2),  where q2 = |v_rel|^2 / (c0 * low_mach_cut)^2
beta = max(beta_limiter, beta_low)
```

simultaneously cures `tank_h40` across all 5 memory orders (`<= 9.9 mm/s`) AND `rest_edges_4mm` (`< 100 Pa`), with zero dynamic regression on `ring_2mm`, `splash_4mm`, `mixed_2mm` (standard and `listless_float4` parity + throughput), and `couette_050` (locked Morris and `monaghan_central`), without loosening any limit in `validation/metrics/small_set/cases.json`.

## Hardware & raw outputs

- Card: one RTX A2000 12 GB leased via `gq` (`gpu.a2000 cpu:2`, never paused GPU 3, never RTX 3090, queued cleanly per Decision 0019).
- Raw outputs above 100 kB stay outside git in `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_low_mach_gate/run1`, with full per-file SHA-256 digests recorded in `result.json`.
- Read-only `mixed_2mm` start state: `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin` (`SHA-256: d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a`). Header-updated copies keep identical liquid bits and update `case_fnv1a64` and the trailing FNV-1a 64 checksum.

## Pre-committed candidates & bounded fallback rule

- **Candidate `#1` (primary):** `wall_map_corner_convex_only = true`, `riemann_dissipation_min_beta = 1.0`, `riemann_dissipation_low_mach_cut = 2e-4`.
- **Bounded fallback (at most ONE fallback if `#1` misses):**
  - If `#1` passes `tank_h40` 5/5 orders (`<= 9.9 mm/s`) AND `rest_edges_4mm` (`< 100 Pa`) but misses a dynamic tolerance (`ring_2mm`, `splash_4mm`, `mixed_2mm`, or `couette_050`), test fallback **`#2`**: `wall_map_corner_convex_only = true`, `riemann_dissipation_min_beta = 0.5`, `riemann_dissipation_low_mach_cut = 2e-4`.
  - If `#1` passes all dynamic checks cleanly (`ring_2mm`, `splash_4mm`, `mixed_2mm`, `couette_050`) but any `tank_h40` order exceeds `9.9 mm/s` or `rest_edges_4mm >= 100 Pa`, test fallback **`#2b`**: `wall_map_corner_convex_only = true`, `riemann_dissipation_min_beta = 1.0`, `riemann_dissipation_low_mach_cut = 3e-4`.
  - If `#1` passes all checks, stop immediately (no fallback needed). If `#1` fails both static and dynamic criteria, stop and report `failed` without tuning.

## Pass criteria (evaluated per candidate; no limit loosened)

1. **`tank_h40` (all 5 memory orders `0, 1, 2, 3, 4` via `still_water/watch`):**
   - EVERY order `end_fastest_mm_s <= 9.9` mm/s
   - EVERY order `worst_pressure_error_pct <= 2.0` %
   - EVERY order `inside_tank == 16000`
2. **`rest_edges_4mm`:**
   - `sump_scatter_pa < 100.0` Pa (accepted locked baseline failed at `100.95` Pa)
   - `housing_guard_uses == 0`
   - `box_guard_uses == 0`
   - `program_checks == true`
3. **`ring_2mm`** (accepted locked baseline `drag_D_14ms = 0.9075`, `deepest = -0.3215` dp):
   - `drag_D_14ms` in `[0.75, 1.25]` AND within `±2.0 %` of `0.9075`
   - `deepest_oil_in_wall_spacings <= 0.5`
   - `oil_inside_gap == true`
4. **`splash_4mm`** (accepted locked baseline `torque_nm = 0.1447`, `put_back_pct = 0.0843 %`):
   - All 9/9 checks pass: `sump_scatter_pa < 100.0` Pa, `runaways <= 0`, `torque_nm` in `[0.1, 0.2]` AND within `±5.0 %` of `0.1447` N m, `late_bath_spread_pct < 0.5`, `put_back_pct < 0.161` AND within `±0.10` pp of `0.0843 %`, `ledger_closes == true`, `program_checks == true`.
5. **`mixed_2mm` (standard AND `listless_float4 = true`, header-updated copy of `base_2mm_3s.bin`):**
   - Standard `mixed_2mm`: `torque_nm` within `±2.0 %` of `0.11936` N m, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
   - `mixed_2mm` (`listless_float4 = true`, `wall_map_reach_test = true`, `shift_single_precision = true`): `torque_nm` within `±2.0 %` of `0.11936` N m, `listless_float4` parity within `±0.5 %` of standard `mixed_2mm`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`, AND step throughput (`particle_steps_per_s`) within `±3.0 %` of same-card baseline `mixed_2mm` (`listless_float4 = true` with `wall_map_corner_convex_only = false`, `riemann_dissipation_min_beta = 0.0`, `riemann_dissipation_low_mach_cut = 0.0`).
6. **`couette_050` (locked Morris AND `monaghan_central` with `viscous_cfl = 0.05`):**
   - Locked Morris: `|torque_error_with_sign_pct - (-37.70748)| <= 0.2` pp, `oil_inside_gap == true`.
   - `monaghan_central`: `|torque_error_with_sign_pct - (-0.90683)| <= 0.2` pp, `profile_error_pct <= 3.0` %, `torque_error_pct <= 3.0` %, `oil_inside_gap == true`.

## Overall verdict

- **`passed`:** Candidate `#1` (or the pre-committed bounded fallback `#2` / `#2b` if triggered) passes every single criterion 1–6 above.
- **`failed`:** Neither Candidate `#1` nor any permitted fallback passes all criteria 1–6, or any run faults/stops early. Never loosen a limit or repeat a valid failing run.
