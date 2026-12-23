# Pre-Committed Validation Rules — M1-115 CUDA Kernel-Floor Sprint Lane 2 (`wcsph.listless_slim_f32`, R26/A114)

**Authorship & status:** LLM-built (R26/A114), not expert-reviewed. Committed before any GPU validation runs.

## 1. Objective & Scope

Validate opt-in `wcsph.listless_slim_f32` (default `false`, omitted from JSON when `false`) implemented in dedicated `kernels/listless_slim.cu` (keeping `kernels/{listless,wall_map,wall_map_fast,wcsph,pool}.cu`, `validation/metrics/small_set/cases.json` limits, and `validation/runs/M1-035/SCHEME.json` 100% untouched) on one dedicated RTX A2000 12 GB (`gq run -c gpu.a2000 -c cpu:2`, never paused GPU 3, never RTX 3090). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/listless_slim_f32/run1`.

## 2. PTX Register & Spill Gate (`ptxas -v --gpu-name=sm_86`)

`listless_slim.ptx` must satisfy:
- **0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads** on EVERY kernel.
- Register targets:
  - `<= 44` regs on all 4 `ps_listless_density_rate_slim_f32_*` (`>= 83.3%` SM_86 occupancy; stretch `<= 40` = `100%`).
  - `<= 48` regs on all 4 hot `ps_listless_rates_nodrho_slim_f32_m_*` (`VISC_CENTRAL=false, HAS_THIN=false`, `83.3%` occupancy) and both `ps_listless_shift_map_slim_f32_*` (`83.3%` occupancy).

## 3. Stage 1 — Warm-Card Interleaved `mixed_2mm` (`13.609 ms`, RTX A2000 12 GB)

Run inside ONE warm-card RTX A2000 lease (1500-step discarded warm-up from `base_2mm_3s.bin`), using the same compiled release binary:
- **Primary pair (`A` vs `B`, interleaved `A1 -> B1 -> A2 -> B2`):**
  - `A`: `C_041_M3` + merged M1-118 foundation cures + `wall_map_fast_f32 = true` (`listless_slim_f32 = false`, Lane 1 baseline)
  - `B`: `C_041_M3` + merged M1-118 foundation cures + `wall_map_fast_f32 = true` + `listless_slim_f32 = true`
- **Secondary pair (`A_plain` vs `B_plain`, interleaved `Ap1 -> Bp1 -> Ap2 -> Bp2` on the same warm lease):**
  - `A_plain`: `C_041_M2` + `wall_map_fast_f32 = true` (`listless_slim_f32 = false`)
  - `B_plain`: `C_041_M2` + `wall_map_fast_f32 = true` + `listless_slim_f32 = true`

**Pre-committed Stage 1 gates (primary pair `A` vs `B`):**
- Warm-card speedup `mean(A) / mean(B) >= 1.05x` (Decision 0033 §8)
- **North Star milestone:** `mean(B) <= 0.3000 GPU-h/s` (Decision 0033 `cuda-floor-sprint-030` target)
- Repeat noise `<= 2.0%` on both `A` and `B`
- `|Δtorque| <= 2.0%` vs `mean(A)` (mean and each repeat)
- `VRAM <= 1200 MiB`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`

## 4. Stage 2 — 8-Case Equal-Accuracy Canary Gate (`C_041_M3 + M1-118 cures + wall_map_fast_f32 + listless_slim_f32`, plus plain `tank_h40` on `C_041_M2 + wall_map_fast_f32 + listless_slim_f32`)

1. **`tank_h40` (5 orders `0..4`, w/ cures):** `max_u <= 9.9 mm/s`, `p_err <= 2.0%`, `guard_uses == 0`, `inside_tank == particles`, `stopped is None`.
2. **`tank_h40_plain` (`C_041_M2 + wall_map_fast_f32 + listless_slim_f32`, NO `gravity_gate`):** `p_err <= 2.0%`, `none_lost == true`.
3. **`rest_edges_4mm` (4 orders `0..3`, w/ cures):** `sump_scatter < 100.0 Pa`, `housing_guard == 0`, `box_guard == 0`, `program_checks == true`.
4. **`splash_4mm` (w/ cures):** ALL official `cases.json` & health limits PASS (`sump_scatter < 124.0 Pa`, `runaways == 0`, torque in `[0.1, 0.2] N·m`, `late_bath_spread < 0.5%`, `put_back <= 0.161%`, `ledger_closes == true`, `program_checks == true`, `no_early_stop == true`) **AND** `|Δtorque| <= 2.0%` vs its on-branch `listless_slim_f32 = false` baseline (`splash_4mm_base` run on the same compiled release binary).
5. **`jet_032` (`cfl_jet = (1.2/1.1) * 0.41`, w/ cures):** level jet, `clumps < 5.0%`, `most_behind_plate <= 4`, `force_over_momentum_flux` in `[0.95, 1.59885]`.
6. **`ring_2mm` (w/ cures):** `D_14ms` in `[0.75, 1.25]`, `0` guard, `oil_inside_gap == true`.
7. **`fall_4mm` (w/ cures):** `folded_excess < 3.0 pp`, `clumps < 5.0%`, `deepest <= 0.5 dp`.
8. **`film_roll` & `film_thin` (w/ cures):** NOT refused, `film_roll >= 0.43 s`, `film_thin >= 0.79 s`.

## 5. Pre-Committed Verdicts

- **`pass_lane2`:** PTX gate passes AND Stage 1 (`>= 1.05x` speedup + `<= 0.3000 GPU-h/s` + all `mixed_2mm` gates) passes AND ALL 8 Stage 2 canary checks pass!
- **`pass_gain_over_030`:** PTX gate passes, Stage 1 passes `>= 1.05x` & all parity/noise/VRAM gates, ALL 8 Stage 2 canary checks pass, but `mean(B) > 0.3000 GPU-h/s` (still kept under Decision 0033 §8 for Lane 3 to finish).
- **`failed`:** Otherwise (report exact failing gate transparently; never loosen limits).
