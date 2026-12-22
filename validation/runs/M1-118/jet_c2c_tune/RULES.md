# Pre-Committed Rules — M1-118 Zero-Edit RTX A2000 Sweep of A103 Rank #1 `jet_032` Cures `T1` & `T2` (`below_ksum = 0.90`) (R26/A104)

**Authorship & status:** LLM-built (R26/A104), not expert-reviewed. Committed **before** any RTX A2000 GPU run of this study. **ZERO edits under `crates/`, `kernels/`, `validation/metrics/`, or `validation/runs/M1-035/SCHEME.json`.** Every flag tested here is already merged on `main` (PR #356, `9780b38`, defaults `0.0`). Zero limits in `validation/metrics/small_set/cases.json` are loosened (honoring Decision 0033 §1 & §2).

## Purpose & Offline Basis

Direct RTX A2000 card test of [PR #358 `jet_c2c_diagnosis/NOTES.md`](../jet_c2c_diagnosis/NOTES.md) Rank #1 Stage 1 following [PR #356 `jet_c2c_cure/SUMMARY.md`](../jet_c2c_cure/SUMMARY.md):

1. **Silencing the `293.34 Hz` `jet_032` sawtooth (`below_ksum = 0.90`):** PR #358 showed `wall_map_ksum_lattice = true` shifts discrete `s_lat` `-0.0148..-0.0170` below continuum `S_wall`, putting `42.46%` of `c1_jet_032` `L1` wing particles (`min ksum_lat = 0.9299`) below `0.95`. Lowering `density_reset_two_sided_below_ksum` to `0.90` yields `0.00%` `jet_032` wing triggers (`106x` kick drop `-645.09 -> -6.07 Pa`) while retaining `28.58% / 20.49%` active `fall_4mm` reset.
2. **Arresting slow-approacher slip-past (`ramp = 0.50 / 0.55 dp`):** PR #358 showed `85.11%` of `splash_4mm` and `100%` of `jet_032` inward approachers in `[0.30, 0.75) dp` slipped past `impact_mach = 0.0025`, inflating `N(< 0.30 dp)` `4.77x` (`splash_4mm`) / `2.71x` (`jet_032`) and driving first-layer Morris shear (`99.5%` of the `+31.72%` torque rise) and guard uses (`26,716` / `219,827`). Widening the symmetric ramp to `0.50–0.55 dp` (and tightening `impact_mach` to `0.0015` in `T1`, or removing the velocity-sign discontinuity completely in `T2`) tests whether the guard uses and torque shift fall into band without re-opening the `jet_032` wall gap.
3. **Analytic `ring_2mm` judging:** PR #358 proved `C2c`'s `drag_D_14ms = 0.9398` (`rho_max = 891.97 < 892 kg/m³`, `guard = 0`) is `34.9%` closer to the exact analytic Taylor-Couette startup solution (`D = 1.0000`) than gapped locked `0.9075`. Stage 1 judges `ring_2mm` against its canonical `cases.json` analytic band `[0.75, 1.25]` plus zero ratchet (`rho_max < 892.0 kg/m³`, `guard_uses == 0`), while reporting exact error vs `1.0000` and delta vs locked `0.9075`.

## Hardware & Raw Outputs

- **Card:** One NVIDIA RTX A2000 12 GB leased via `gq` (`gq run -c gpu.a2000 -c cpu:2 -e 35m`; never paused GPU 3, never RTX 3090).
- **Raw outputs (`> 100 kB`):** Stored outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_tune/run1`, with full SHA-256 digests recorded in `result.json` and `SUMMARY.md`.
- **Read-only `mixed_2mm` start state (Stage 2):** `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin`.
- **Read-only `dam_5mm` reference (Stage 2 diagnostic):** `validation/runs/M1-027/fig20_curves.csv` (or `/work/particlesimulation/validation/runs/M1-027/fig20_curves.csv`); if absent, `dam_5mm` scoring is honestly reported as skipped.

## Stage 1 — Fast RTX A2000 Screen (8 Runs, Both Candidates)

Two zero-edit candidates run across 4 decisive cases (`jet_032` standard, `splash_4mm`, `ring_2mm`, `fall_4mm`):

1. **`T1` (`t1`, A103 Rank #1 — wider symmetric ramp + tighter Mach gate + `below_ksum = 0.90`):**
   - `wall_density_prescribed_velocity = true`
   - `wall_density_ghost_ramp_spacings = 0.50`
   - `wall_density_ghost_within_spacings = 0.75`
   - `wall_density_ghost_impact_mach = 0.0015`
   - `density_reset_two_sided_below_ksum = 0.90`
2. **`T2` (`t2`, A103 Rank #1b/#2 — pure symmetric ramp + `below_ksum = 0.90`, zero velocity-sign discontinuity):**
   - `wall_density_prescribed_velocity = true`
   - `wall_density_ghost_ramp_spacings = 0.55`
   - `wall_density_ghost_within_spacings = 0.0`
   - `wall_density_ghost_impact_mach = 0.0`
   - `density_reset_two_sided_below_ksum = 0.90`

### Stage 1 Pass Criteria

1. **`jet_032` (standard):**
   - `clamped` AND `signed` `force_over_momentum_flux` (`0.15–0.30 s`) in `[0.95, 1.05]`
   - `std_t_signed < 0.05`
   - `judges.jet` steadiness passes (`judge_force` present and in `[0.95, 1.05]`)
   - `most_behind_plate == 0`, `clumps_pct < 5.0%`, `guard_uses < 50,000`
2. **`splash_4mm`:**
   - `sump_scatter_pa < 100.0`, `runaways <= 0`
   - `torque_nm in [0.1, 0.2]` (`cases.json` band; ALSO report exact `%` delta vs locked `0.1447 N·m` and record separately whether `|ΔT| <= 5.0%`)
   - `late_bath_spread_pct < 0.5`, `put_back_pct <= 0.161%`
   - `ledger_closes == true`, `program_checks == true`
3. **`ring_2mm`:**
   - `drag_D_14ms in [0.75, 1.25]` (`cases.json` analytic band around `D = 1.0000`; ALSO report error vs `1.0000` and delta vs locked `0.9075`)
   - `deepest_oil_in_wall_spacings <= 0.5`, `oil_inside_gap == true`
   - `rho_max < 892.0 kg/m³`, `guard_uses == 0`
4. **`fall_4mm`:**
   - `folded_excess_points < 3.0`, `clumps_pct < 5.0`, `deepest_oil_in_wall_spacings <= 0.5`

## Stage 2 — Gated Full Verification (Only for Best Passing Stage 1 Candidate)

- **Selection:** Runs ONLY for the best passing Stage 1 candidate (`T1` preferred if both `T1` and `T2` pass). If neither `T1` nor `T2` passes all 4 Stage 1 cases, Stage 2 is **skipped cleanly** with verdict `stage1_no_operating_point`.
- **Stage 2 Cases & Pass Criteria (`gq run -c gpu.a2000 -c cpu:2 -e 35m`):**
  1. **`jet_032` (`listless_float4 = true`):** All `jet_032` criteria above AND `<= 1.0%` parity vs standard `jet_032` on both `clamped` and `signed` force.
  2. **`rest_4mm`:** `housing_guard_uses == 0`, `sump_scatter_pa < 100.0`, `program_checks == true`.
  3. **`mixed_2mm` (standard & `listless_float4`, plus same-card locked `mixed_2mm` standard & `listless_float4` baseline):**
     - `torque_nm` within `±2.0%` of locked `0.11936 N·m`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`
     - `listless_float4` torque parity `<= 0.5%` vs standard `mixed_2mm`
     - Step throughput (`psps`) within `±3.0%` of same-card locked baseline (both standard and `listless_float4`)
  4. **`dam_5mm` (1 draw, diagnostic — does not fail overall verdict):** Report all 4 Lobovsky scores if `fig20_curves.csv` is present, else record skipped honestly.

## Overall Verdict & Required Diagnostics

- **`passed_t1`:** `T1` passes Stage 1 and Stage 2.
- **`passed_t2`:** `T1` fails Stage 1; `T2` passes Stage 1 and Stage 2.
- **`stage2_failed_t1` / `stage2_failed_t2`:** Selected candidate passed Stage 1 but failed Stage 2.
- **`stage1_no_operating_point`:** Neither `T1` nor `T2` passed Stage 1; Stage 2 skipped cleanly.

Regardless of verdict, `SUMMARY.md` and `result.json` explicitly diagnose:
- **(a)** Whether `below_ksum = 0.90` silenced the `293 Hz` sawtooth (`std_t` vs PR #356 `0.1537`).
- **(b)** Whether `fall_4mm` held `< 3.0 pp` or requires A103 Stage 2's 1-line wall-excluded reset (`d >= 2.0 dp`).
- **(c)** How much `ramp = 0.50/0.55 dp` reduced `jet_032` and `splash_4mm` guard uses and torque shift, and whether Rank #3 continuity/momentum decoupling is needed.
