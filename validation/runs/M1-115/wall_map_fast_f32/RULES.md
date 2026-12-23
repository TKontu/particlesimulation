# Pre-Committed Validation Rules — M1-115 CUDA Kernel-Floor Sprint Lane 1 (`wcsph.wall_map_fast_f32`, R26/A113)

**Authorship & status:** LLM-built (R26/A113), not expert-reviewed. Committed before any GPU validation runs.

## 1. Objective & Scope

Validate opt-in `wcsph.wall_map_fast_f32` (default `false`, omitted from JSON when `false`) implemented in dedicated `kernels/wall_map_fast.cu` (keeping `kernels/{wall_map,listless,wcsph,pool}.cu`, `validation/metrics/small_set/cases.json` limits, and `validation/runs/M1-035/SCHEME.json` 100% untouched) on one dedicated RTX A2000 12 GB (`gq run -c gpu.a2000 -c cpu:2`, never paused GPU 3, never RTX 3090). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/wall_map_fast_f32/run1`.

## 2. PTX Register & Spill Gate (`ptxas -v --gpu-name=sm_86`)

Both `wall_map_fast.ptx` and `wall_map_fast_half.ptx` must satisfy:
- **0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads** on EVERY kernel.
- Register targets: `<= 48` regs on Pass-1 hot `ps_wall_map_rates_multi_f32_000`; `<= 40` regs (100% SM_86 occupancy) on `ps_wall_map_drho_multi_f32_noclamp`, `ps_wall_map_sums_multi_f32`, `ps_wall_map_project_shift_and_apply_multi_f32`, and `ps_wall_map_guard_multi_f32`.

## 3. Stage 1 — Warm-Card Interleaved `mixed_2mm` (`13.609 ms`, RTX A2000 12 GB)

Run inside ONE warm-card RTX A2000 lease (1500-step discarded warm-up from `base_2mm_3s.bin`), using the same compiled release binary:
- **Primary pair (`A` vs `B`, interleaved `A1 -> B1 -> A2 -> B2`):**
  - `A`: `C_041_M3` + merged M1-118 foundation cures (`wall_map_fast_f32 = false`)
  - `B`: `C_041_M3` + merged M1-118 foundation cures + `wall_map_fast_f32 = true`
- **Secondary pair (`A_plain` vs `B_plain`, interleaved `Ap1 -> Bp1 -> Ap2 -> Bp2` on the same warm lease):**
  - `A_plain`: `C_041_M2` (`wall_map_fast_f32 = false`)
  - `B_plain`: `C_041_M2` + `wall_map_fast_f32 = true`

**Pre-committed Stage 1 gates (primary pair `A` vs `B`):**
- Warm-card speedup `mean(A) / mean(B) >= 1.05x` (Decision 0033 §8)
- Repeat noise `<= 2.0%` on both `A` and `B`
- `|Δtorque| <= 2.0%` vs `mean(A)` (mean and each repeat)
- `VRAM <= 1200 MiB`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`
- Combined 4 wall-map stages (`map_rates + map_guard + map_sums + shift_projection`) `<= 1.00 ms/step`.

## 4. Stage 2 — 8-Case Equal-Accuracy Canary Gate (`C_041_M3 + M1-118 cures + wall_map_fast_f32`, plus plain `tank_h40` on `C_041_M2 + wall_map_fast_f32`)

1. **`tank_h40` (5 orders `0..4`, w/ cures + `wall_map_fast_f32`):** `max_u <= 9.9 mm/s`, `p_err <= 2.0%`, `guard_uses == 0`, `inside_tank == particles`, `stopped is None`.
2. **`tank_h40_plain` (`C_041_M2 + wall_map_fast_f32`, NO `gravity_gate`):** `p_err <= 2.0%`, `none_lost == true`.
3. **`rest_edges_4mm` (4 orders `0..3`, w/ cures + `wall_map_fast_f32`):** `sump_scatter < 100.0 Pa`, `housing_guard == 0`, `box_guard == 0`, `program_checks == true`.
4. **`splash_4mm` (w/ cures + `wall_map_fast_f32`):** 9/9 PASS (`sump_scatter < 124.0 Pa`, `runaways == 0`, torque in `[0.1, 0.2] N·m` and within `±5.0%` of `0.1447 N·m`, `late_bath_spread < 0.5%`, `put_back <= 0.161%`, `ledger_closes == true`, `program_checks == true`, `no_early_stop == true`).
5. **`jet_032` (`cfl_jet = (1.2/1.1) * 0.41`, w/ cures + `wall_map_fast_f32`):** level jet, `clumps < 5.0%`, `most_behind_plate <= 4`, `force_over_momentum_flux` in `[0.95, 1.59885]`.
6. **`ring_2mm` (w/ cures + `wall_map_fast_f32`):** `D_14ms` in `[0.75, 1.25]`, `0` guard, `oil_inside_gap == true`.
7. **`fall_4mm` (w/ cures + `wall_map_fast_f32`):** `folded_excess < 3.0 pp`, `clumps < 5.0%`, `deepest <= 0.5 dp`.
8. **`film_roll` & `film_thin` (w/ cures + `wall_map_fast_f32`):** NOT refused, `film_roll >= 0.43 s`, `film_thin >= 0.79 s`.

## 5. Pre-Committed Verdicts

- **`pass_lane1`:** PTX gate passes AND Stage 1 (`>= 1.05x` speedup + all `mixed_2mm` gates + 4 wall-map stages `<= 1.00 ms/step`) passes AND ALL 8 Stage 2 canary checks pass!
- **`failed`:** Otherwise (report exact failing gate transparently; never loosen limits).
