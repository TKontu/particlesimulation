# Pre-Committed Rules — M1-118 `jet_032` Cure `C2c` + `below_ksum = 0.95` on `exact_wall_map` (R26/A99)

**Authorship & status:** LLM-built (R26/A99), not expert-reviewed. Committed **before** any RTX A2000 GPU run of this study. Zero limits in `validation/metrics/small_set/cases.json` are loosened. All `WcsphParams` defaults remain unchanged (`0.0`); `validation/runs/M1-035/SCHEME.json`, `kernels/listless.cu`, and `kernels/wcsph.cu` remain untouched.

## Purpose & Offline Basis

Directly implements the #1-ranked zero-regression cure from [PR #349 `suction_and_jet_diagnosis/NOTES.md`](../suction_and_jet_diagnosis/NOTES.md) Part B after [PR #338](../jet_vdens_check/SUMMARY.md) and [PR #345](../jet_and_convex_cure/SUMMARY.md):

- **Symmetric inner linear ramp (`wall_density_ghost_ramp_spacings`):** Inside `w.d < wall_vramp`, blends `vfac` symmetrically from `1` at `w.d = wall_vramp` to `2` at `w.d = 0` (`ramp = clamp(1 - w.d / wall_vramp, 0, 1)`) with zero `into`-sign ratchet.
- **Mach-gated impact cushion (`wall_density_ghost_impact_mach`):** Inside `w.d < wall_vnear`, activates `vfac = 2` only when `u_in > wall_vmach * c0` (`u_in = size > 0 ? into / size : 0`), separating `jet_032` equilibrium particles (`u_in/c0 <= 0.00281`) from `splash_4mm` rim impacts (`u_in/c0` up to `0.00724`) and eliminating `ring_2mm`'s one-way density ratchet.
- **Two-sided density reset deadband (`density_reset_two_sided_below_ksum`):** Silences `293.34 Hz` negative kicks in `jet_032`'s healthy sheared wing (`ksum >= 0.9756`, `0% < 0.95`) while preserving two-sided collapse of folded oil voids in `fall_4mm` (`79.8–92.8% < 0.95`).

## Hardware & Raw Outputs

- **Card:** One NVIDIA RTX A2000 12 GB leased via `gq` (`gpu.a2000 cpu:2`; never paused GPU 3, never RTX 3090).
- **Raw outputs (`> 100 kB`):** Stored outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_cure/run1`, with full SHA-256 digests recorded in `result.json` and `SUMMARY.md`.
- **Read-only `mixed_2mm` start state:** `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin` (header-updated copies with identical liquid bits and updated `case_fnv1a64` + trailing checksum).
- **Read-only `dam_5mm` reference:** `validation/runs/M1-027/fig20_curves.csv` (or `/work/particlesimulation/validation/runs/M1-027/fig20_curves.csv`); if absent, `dam_5mm` scoring is honestly reported as skipped.

## Candidates & Pre-Committed Bounded Fallback

- **Candidate `#1` (primary):**
  - `wall_density_prescribed_velocity = true`
  - `wall_density_ghost_ramp_spacings = 0.30`
  - `wall_density_ghost_within_spacings = 0.75`
  - `wall_density_ghost_impact_mach = 0.0025`
  - `density_reset_two_sided_below_ksum = 0.95`
- **Bounded fallback (at most ONE fallback run if `#1` misses):**
  - **Fallback `#2a`:** Triggered iff `#1` passes `jet_032` (standard & `listless_float4`), `splash_4mm`, `ring_2mm`, `rest_4mm`, and `mixed_2mm` (standard & `listless_float4`) cleanly, and **only** `fall_4mm` misses `folded_excess_points < 3.0 pp`. Parameters: `below_ksum = 0.97` (keeping `C2c` unchanged: `ramp = 0.30`, `vnear = 0.75`, `vmach = 0.0025`).
  - **Fallback `#2b`:** Triggered iff `#1` passes `fall_4mm`, `splash_4mm`, `ring_2mm`, and `rest_4mm` cleanly, and `jet_032` misses `[0.95, 1.05]` or levelness. Parameters: `ramp = 0.25`, `vnear = 0.75`, `vmach = 0.0030`, `below_ksum = 0.95`.
  - If `#1` passes all criteria, no fallback is run. If `#1` fails multiple unrelated criteria (neither `#2a` nor `#2b` applies), no fallback is run and the verdict is `failed`.

## Verification Suite & Pass Criteria

All candidate runs use canonical `validation/metrics/small_set/cases.json` + `SCHEME.json` + case `own_options` + candidate overrides. Same-card `mixed_2mm` baseline (standard & `listless_float4`, locked options) is run alongside `#1` to measure exact step-throughput parity free of card-to-card clock drift.

1. **`jet_032` (standard AND `listless_float4 = true`):**
   - `clamped` and `signed` `force_over_momentum_flux` (`0.15–0.30 s`) both in `[0.95, 1.05]`
   - Level: `std_t_signed < 0.05` AND `judges.jet` steadiness check passes (`judge_force` present and in `[0.95, 1.05]`)
   - `most_behind_plate == 0`, `clumps_pct == 0.0` (`< 5.0%`), `guard_uses < 50,000` (vs `927,847` in PR #338)
   - `listless_float4` parity `<= 1.0%` on both `clamped` and `signed` force vs standard `jet_032`
2. **`splash_4mm` (all 9/9 checks):**
   - `sump_scatter_pa < 100.0`
   - `runaways <= 0`
   - `torque_nm in [0.1, 0.2]` AND within `±5.0%` of locked `0.1447 N m`
   - `late_bath_spread_pct < 0.5`
   - `put_back_pct <= 0.161%` AND within `±0.10 pp` of locked `0.0843%`
   - `ledger_closes == true`, `program_checks == true`
3. **`ring_2mm`:**
   - `drag_D_14ms` in `[0.75, 1.25]` AND within `±2.0%` of locked `0.9075`
   - `deepest_oil_in_wall_spacings <= 0.5`, `oil_inside_gap == true`
   - `rho_max < 892.0 kg/m³` (confirming zero density ratchet vs PR #345's `917.56 kg/m³`)
4. **`rest_4mm`:**
   - `housing_guard_uses == 0`, `sump_scatter_pa < 100.0`, `program_checks == true`
5. **`fall_4mm`:**
   - `folded_excess_points < 3.0`, `clumps_pct < 5.0`, `deepest_oil_in_wall_spacings <= 0.5`
6. **`mixed_2mm` (standard AND `listless_float4 = true`):**
   - `torque_nm` within `±2.0%` of locked `0.11936 N m`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`
   - `listless_float4` torque parity `<= 0.5%` vs standard `mixed_2mm`
   - Step throughput (`psps`) within `±3.0%` of same-card locked baseline (both standard and `listless_float4`)
7. **`dam_5mm` (1 draw, diagnostic — does not fail overall verdict):**
   - Report all 4 Lobovsky scores (`front_speed`, `area_peak_mb`, `later_over_measured`, `impulse_88ms_mb_s`) and `guard_uses` vs locked (`1.7871 / 360.39 / 1.8887 / 8.1380`) and PR #338 (`1.7717 / 297.10 / 1.6621 / 7.1246`), or record skipped if `fig20_curves.csv` is absent.

## Overall Verdict

- **`passed_primary`:** Candidate `#1` passes all 6 required suites (1–6).
- **`passed_fallback_2a`:** Candidate `#1` triggered fallback `#2a` and `#2a` passed all 6 required suites.
- **`passed_fallback_2b`:** Candidate `#1` triggered fallback `#2b` and `#2b` passed all 6 required suites.
- **`failed`:** Neither `#1` nor any triggered fallback passed all 6 required suites.
