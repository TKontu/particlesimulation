# Pre-Committed Rules — M1-118 `wall_map_corner_convex_only` Isolation & `jet_032` Hybrid Cure (R26/A92)

**Authorship & status:** LLM-built (R26/A92), not expert-reviewed. Committed **before** any RTX A2000 GPU run of this study. Zero limits in `validation/metrics/small_set/cases.json` are loosened. `WcsphParams` defaults and `validation/runs/M1-035/SCHEME.json` remain untouched (all new/tested options stay opt-in, off by default).

## Purpose & Track 1 Offline Basis

1. **Stage A (Isolate `wall_map_corner_convex_only = true` alone):** PR #337 showed `wall_map_corner_convex_only = true` + `riemann_dissipation_min_beta = 0.05` cured `rest_edges_4mm` (`100.95 -> 68.66 Pa`), while `beta_min = 0.05` caused `ring_2mm` (`+7.37%`) and `splash_4mm` (`+15.41%`) dynamic regressions. Stage A isolates `wall_map_corner_convex_only = true` with `riemann_dissipation_min_beta = 0.0` to verify zero dynamic regression.
2. **Stage B (`jet_032` hybrid cure & full regression):** Offline diagnosis of PR #338's archived raw runs (`/work/particlesimulation-data/validation/runs/M1-118/jet_vdens_check/run1/{jet_vdens_locked,splash_4mm,fall_4mm}`) showed:
   - **(1a) Outer-wing `293.34 Hz` sawtooth:** Even with `wall_density_prescribed_velocity = true` closing the stagnation wall gap (`phi_G = 0.9930`), `100%` of near-plate particles (`d < 4 dp`) sit outside the Marrone `2h` free-surface band (`in_band = 0%`) and `93%` of wing particles have a normal disordered-lattice kernel-sum deficit `ksum in [0.9789, 0.996]` (`0.00% < 0.97`, `min = 0.9718`), causing `ps_density_reset_two_sided@100` (`c0 = 50 m/s`, `relaxation = 0.02`) to inject `-531 Pa` kicks every 100 steps. By contrast, folded surface oil in `fall_4mm` has `84.4%` (`t = 0.22 s`) to `99.5%` (`t = 0.50 s`) of interior particles at `ksum < 0.97` (`median 0.92–0.93`). Opt-in `wcsph.density_reset_two_sided_below_ksum = 0.97` silences negative kicks for healthy sheared liquid (`ksum >= 0.97`) while preserving two-sided collapse of genuine folded voids (`ksum < 0.97`).
   - **(1b) Near-wall cushion (`wall_density_ghost_within_spacings`):** With `wall_density_prescribed_velocity = true` globally, `jet_vdens_locked` had `927 847` guard uses (`478` particles in `d/dp < 0.25`) and `splash_4mm` had `188 508` disk guard uses (`96.4%` of `d < 0` on the spinning disk rim at `4.38 m/s`, `572` particles in `0 <= d/dp < 0.5`). Wiring `wall_density_ghost_within_spacings` (`wall_vnear`) into `exact_wall_map` (`kernels/wall_map.cu`) restores the `2 * rho * into` mirror-ghost cushion strictly when `w.d < wall_vnear && into > 0`, while keeping `1 * rho * into` outside `wall_vnear` or when receding.

## Hardware & Raw Outputs

- **Card:** One NVIDIA RTX A2000 12 GB leased via `gq` (`gpu.a2000 cpu:2`; never paused GPU 3, never RTX 3090).
- **Raw outputs (`> 100 kB`):** Stored outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_and_convex_cure/run1`, with SHA-256 digests recorded in `result.json` and `SUMMARY.md`.
- **Read-only `mixed_2mm` start state:** `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin`. For `mixed_2mm` with opt-in flags, the runner writes a copy with identical liquid bits and updated header case + FNV-1a 64 checksum.
- **Read-only `dam_5mm` reference:** `/work/particlesimulation/validation/runs/M1-027/fig20_curves.csv` (if present; otherwise `dam_5mm` scoring is honestly reported as skipped).

## Stage A — Isolate `wall_map_corner_convex_only = true` Alone (5 runs)

All Stage A runs use canonical `validation/metrics/small_set/cases.json` + `SCHEME.json` + case `own_options` + `wall_map_corner_convex_only = true` (`riemann_dissipation_min_beta = 0.0`, `wall_density_prescribed_velocity = false`).

1. **`stage_a_rest_edges_4mm`:** `sump_scatter_pa < 100.0` (vs locked `100.95` FAIL), `housing_guard_uses == 0`, `box_guard_uses == 0`, `program_checks == true`.
2. **`stage_a_ring_2mm`:** `drag_D_14ms` in `[0.75, 1.25]` AND within `±2.0%` of locked (`0.9075`), `deepest_oil_in_wall_spacings <= 0.5`, `oil_inside_gap == true`.
3. **`stage_a_splash_4mm`:** All 7 `cases.json` limits (`sump_scatter_pa < 124`, `runaways <= 0`, `torque_nm in [0.1, 0.2]`, `late_bath_spread_pct < 0.5`, `put_back_pct < 0.161`, `ledger_closes == true`, `program_checks == true`), AND `torque_nm` within `±5.0%` of locked (`0.1447 N m`), AND `put_back_pct` within `±0.10 pp` of locked (`0.0843%`).
4. **`stage_a_mixed_2mm` (standard):** `torque_nm` within `±2.0%` of locked (`0.11936 N m`), `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
5. **`stage_a_mixed_2mm_listless` (`listless_float4 = true`, `wall_map_reach_test = true`, `shift_single_precision = true`):** `torque_nm` within `±2.0%` of locked (`0.11936 N m`) AND within `±0.5%` of `stage_a_mixed_2mm` (`0%` expected parity), `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.

- **Stage A verdict:** `passed` iff all 5 runs pass every criterion above; else `failed`.

## Stage B — `jet_032` Hybrid Cure Sweep & Full Regression Check

All Stage B runs use canonical `cases.json` + `SCHEME.json` + case `own_options` + `wall_density_prescribed_velocity = true` + `wall_density_ghost_within_spacings = wall_vnear` + `density_reset_two_sided_below_ksum = 0.97`.

### Stage B1 — `wall_vnear` Sweep (`{0.5, 0.75}` dp, 4 runs)

For each `wall_vnear` in `{0.5, 0.75}`:
- Run `jet_032` (`stage_b_jet_vnear050`, `stage_b_jet_vnear075`) and `splash_4mm` (`stage_b_splash_vnear050`, `stage_b_splash_vnear075`).
- **Selection rule:** Pick the smallest `wall_vnear` in `{0.5, 0.75}` where:
  - `jet_032` passes: `force_over_momentum_flux` (clamped AND signed, `0.15–0.30 s`) in `[0.95, 1.05]`, steady/level per `judges.jet`, `clumps_pct < 5.0`, `most_behind_plate_at_a_saved_time <= 4`; AND
  - `splash_4mm` passes all 7 `cases.json` limits + `torque_nm` within `±5.0%` of `0.1447` + `put_back_pct` within `±0.10 pp` of `0.0843%`.
- If neither candidate passes both `jet_032` and `splash_4mm`, select the candidate with fewer failed criteria (tie-break: smaller `wall_vnear`) so Stage B2 still collects full diagnostic evidence, and record Stage B verdict as `failed`.

### Stage B2 — Full Regression & Parity Check at Selected `wall_vnear` (7 runs)

1. **`stage_b_jet_listless` (`jet_032` with `listless_float4 = true`, `wall_map_reach_test = true`, `shift_single_precision = true`):** Passes `jet_032` limits (`[0.95, 1.05]`, steady/level, `clumps_pct < 5%`, `most_behind_plate <= 4`) AND clamped/signed `force_over_momentum_flux` within `±1.0%` of standard `jet_032`.
2. **`stage_b_rest_4mm`:** `sump_scatter_pa < 100.0`, `housing_guard_uses <= 0`, `program_checks == true`.
3. **`stage_b_ring_2mm`:** `drag_D_14ms` in `[0.75, 1.25]` AND within `±2.0%` of locked (`0.9075`), `deepest_oil_in_wall_spacings <= 0.5`, `oil_inside_gap == true`.
4. **`stage_b_fall_4mm`:** `folded_excess_points < 3.0`, `clumps_pct < 5.0`, `deepest_oil_in_wall_spacings <= 0.5`.
5. **`stage_b_mixed_2mm` (standard):** `torque_nm` within `±2.0%` of locked (`0.11936 N m`), `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
6. **`stage_b_mixed_2mm_listless` (`listless_float4 = true`, `wall_map_reach_test = true`, `shift_single_precision = true`):** `torque_nm` within `±2.0%` of locked AND within `±0.5%` of `stage_b_mixed_2mm`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
7. **`stage_b_dam_5mm` (diagnostic, known failure in `cases.json`):** Report all 4 Lobovsky scores (`front_speed`, `area_peak_mb`, `later_over_measured`, `impulse_88ms_mb_s`), `guard_uses`, and `max_speed_m_s` honestly vs locked baseline (`1.7871`, `360.39 mb`, `1.8887`, `8.1380 mb s`). Does not fail Stage B if still outside `cases.json` bands.

- **Stage B verdict:** `passed` iff selected candidate passes `jet_032`, `splash_4mm`, `jet_listless`, `rest_4mm`, `ring_2mm`, `fall_4mm`, `mixed_2mm`, and `mixed_2mm_listless` on every criterion above; else `failed`.

## Overall Verdict

- **`passed`:** Both Stage A and Stage B pass.
- **`stage_a_passed_stage_b_failed`:** Stage A passes; Stage B fails one or more criteria.
- **`stage_a_failed_stage_b_passed`:** Stage B passes; Stage A fails one or more criteria.
- **`failed`:** Both Stage A and Stage B fail.
