# Pre-committed rules — M1-118 `tank_h40` Still-Water Cure (R26/A89)

**Authorship & status:** LLM-built (R26/A89), not expert-reviewed. Committed before any RTX A2000 GPU run of this study.

## Purpose

Verify on one RTX A2000 12 GB that the two minimal opt-in cures diagnosed offline in [R26/A88 (`tank_h40_cause/NOTES.md`)](../tank_h40_cause/NOTES.md):

1. `wcsph.wall_map_corner_convex_only: bool` (default `false`): exact zero-memory 3D Wendland C2 half-space gate `w.s < 0.95 * S_flat(w.d / reach)` on `wall_map_corner_exact_normal`, blocking concave inner corners while preserving convex outer corners (`collector_tank`).
2. `wcsph.riemann_dissipation_min_beta: f64` (default `0.0`): low-speed fluid-fluid Riemann dissipation floor `beta = max(beta_min, min(3 * max(du, 0) / c0, 1))` in `kernels/wcsph.cu` and `kernels/listless.cu` (leaving `kernels/wall_map.cu` untouched).

cure `tank_h40` across all 5 memory orders without loosening any limit in `validation/metrics/small_set/cases.json` and with zero regression on dynamic and convex-corner small-set cases.

## Hardware & raw outputs

- Card: one RTX A2000 12 GB leased via `gq` (`gpu.a2000`, never paused GPU 3, never RTX 3090).
- Raw outputs above 100 kB stay outside git in `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_cure/run1`, with SHA-256 digests recorded in `result.json` and `SUMMARY.md`.
- Read-only `mixed_2mm` start state: `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin` (`SHA-256: d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a`). For `mixed_2mm` with opt-in flags, the runner writes a copy of `base_2mm_3s.bin` with identical liquid bits and updated header case + FNV-1a 64 checksum (matching `validation/runs/M1-115/listless_float4/RULES.md`).

## Stage 1 — Confirmatory check of A88 diagnosis (1 run)

- **Case:** `tank_h40` (`16 000` particles, `1.5 s`, damped to `1.0 s`, memory order `0`), locked `SCHEME.json` with `wall_map_corner_exact_normal = false` and `riemann_dissipation_limiter = false`.
- **Pass criteria:**
  - `end_fastest_mm_s <= 9.9` mm/s (and `late_mean_fastest_mm_s <= 9.9` mm/s)
  - `worst_pressure_error_pct <= 2.0` %
  - `inside_tank == 16000` (`none_lost == true`)
- **If failed:** A88's secondary-cause hypothesis is refuted; stop and report honestly.

## Stage 2 — `beta_min` selection on `tank_h40` order 0 (at most 2 runs)

- **Case:** `tank_h40` order `0`, locked `SCHEME.json` + `wall_map_corner_convex_only = true` + `riemann_dissipation_min_beta = beta_min`.
- **Sweep set:** `{0.02, 0.05}` (at most 2 values; test `0.02` first, then `0.05` if `0.02` fails or to compare margin).
- **Selection rule:** Pick the smallest `beta_min` in `{0.02, 0.05}` that passes `end_fastest_mm_s <= 9.9` mm/s, `late_mean_fastest_mm_s <= 9.9` mm/s, `worst_pressure_error_pct <= 2.0` %, and `inside_tank == 16000` with comfortable margin (if `0.02` is within `10 %` of the `9.9` mm/s limit, also test `0.05` and pick the passing value with safe margin across memory orders; if both fail, report `failed` without tuning beyond `{0.02, 0.05}`).

## Stage 3 — 5-order `tank_h40` foundation gate (5 runs, orders `0..4`)

- **Case:** `tank_h40`, memory orders `0, 1, 2, 3, 4` (via `still_water/watch` built from this revision), locked `SCHEME.json` + `wall_map_corner_convex_only = true` + `riemann_dissipation_min_beta = chosen beta_min`.
- **Pass criteria (ALL 5/5 orders must pass; no limit loosened):**
  - `end_fastest_mm_s <= 9.9` mm/s
  - `worst_pressure_error_pct <= 2.0` %
  - `inside_tank == 16000` (`none_lost == true`)

## Stage 4 — Zero-regression check on dynamic & convex-corner cases (5 runs)

All runs use locked `SCHEME.json` + `wall_map_corner_convex_only = true` + `riemann_dissipation_min_beta = chosen beta_min`, compared against the accepted locked baselines in `validation/runs/M1-118/first_run/summary.json` (`152f13d`) and `validation/runs/M1-118/file_cases_first_run/NOTES.md` (`2604e59`):

1. **`rest_edges_4mm`** (concave tank + convex box at rest):
   - `sump_scatter_pa < 100.0` Pa (accepted locked baseline failed at `100.95` Pa — record whether the cure also resolves this miss)
   - `housing_guard_uses == 0`
   - `box_guard_uses == 0`
   - `program_checks == true`
2. **`ring_2mm`** (turning wall shear start-up; accepted locked baseline `drag_D_14ms = 0.9075`, `deepest = -0.321462` dp):
   - `drag_D_14ms` in `[0.75, 1.25]` AND within `±2.0 %` of locked baseline (`0.9075`)
   - `deepest_oil_in_wall_spacings <= 0.5`
   - `oil_inside_gap == true`
3. **`splash_4mm`** (dynamic splash + convex `collector_tank` corners; accepted locked baseline `torque_nm = 0.1447`, `put_back_pct = 0.0843 %`):
   - Passes all 7 `cases.json` limits: `sump_scatter_pa < 124`, `runaways <= 0`, `torque_nm in [0.1, 0.2]`, `late_bath_spread_pct < 0.5`, `put_back_pct < 0.161`, `ledger_closes == true`, `program_checks == true`
   - `torque_nm` within `±5.0 %` of locked baseline (`0.1447` N m)
   - `put_back_pct` within `±0.10` percentage points of locked baseline (`0.0843 %`), confirming M1-106 convex `collector_tank` corner protection is preserved
4. **`mixed_2mm` (locked path, `listless_float4 = false`)** (accepted locked baseline `torque_nm = 0.11936`, `runaways = 1`):
   - `torque_nm` within `±2.0 %` of locked baseline (`0.11936` N m)
   - `runaways <= 1`
   - `ledger_closes == true`
   - `program_checks == true`
5. **`mixed_2mm` (`listless_float4 = true`, `wall_map_reach_test = true`, `shift_single_precision = true`)**:
   - `torque_nm` within `±2.0 %` of locked baseline (`0.11936` N m) AND within `±1.0 %` of cured `mixed_2mm` (`listless_float4 = false`) to verify `listless.cu` parity
   - `runaways <= 1`
   - `ledger_closes == true`
   - `program_checks == true`

## Overall verdict

- **`passed`:** Stage 1 passes, Stage 3 passes in 5/5 memory orders, and all 5 Stage 4 runs pass every criterion above.
- **`failed`:** Any criterion in Stages 1, 3, or 4 fails, or any run faults/stops early. Never loosen a limit or repeat a valid failing run.
