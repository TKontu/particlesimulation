# Pre-Committed Rules — M1-115 Time-Step Sprint Lane 2: Opt-In `shift_interval_steps` (Lever `2A`) + Bit-Exact FP32 Wall-Map Reach Pre-Reject & `listless.cu` SFU (Lever `2C`) + Clean `--allow-other-cfl` Resume (R26/A110)

**Authorship & status:** LLM-built (R26/A110), not expert-reviewed. Committed **before** any RTX A2000 GPU validation run of this study. Zero edits under `kernels/wcsph.cu`, `kernels/neighbours.cu`, `validation/metrics/`, or `validation/runs/M1-035/SCHEME.json`. Zero limits in `validation/metrics/small_set/cases.json` are loosened (honoring Decision 0033 §1, §2, §3 & §8 and operator ruling `timestep-sprint-055`).

## Purpose & Quantitative Basis

Sprint Lane 2 from advisory design [NOTES.md](../timestep_sprint_design/NOTES.md) §3 targets **`<= 0.550 GPU-h/s`** on one RTX A2000 12 GB at equal accuracy across the small-case set while keeping all existing defaults and `case_hash` outputs 100% unchanged:

1. **Lever `2C-2` (`kernels/wall_map.cu::nothing_to_read`):** Conservative FP32 reach-block pre-reject (`eps = 0.05f + 1e-4f * max(|q|, scale)`) before the unmodified FP64 `grid_place` calls, eliminating `1:64` SM_86 FP64 pipe bottlenecks on rejected threads with **100.000% bit-identical** output and `0 B` spill.
2. **Lever `2C-1` (`kernels/listless.cu`):** Replaces remaining IEEE `div.rn.f32` in `listless_rates_impl` (`pstar`, `dP / (rbar * c0)`) and `ps_listless_density_rate_f32` (`ustar`, keeping `dP = (p_i - p_j) + rbar * gdx` intact) with `__fdividef`, and `sqrtf(r2)` in `ps_listless_shift_map_f32` with `r2 * rsqrtf(r2)` after `if (r2 <= r2_min) continue;`, keeping `<= 64` registers and `0 B` spill on all 11 kernels.
3. **Lever `2A` (`wcsph.shift_interval_steps: u32`, default `1`):** Opt-in outer-step shifting cadence running `repack_pos + shift + density_follows_shift + apply_shift` every `M` steps with `dt_shift = M * dt` and unchanged `max_shift = 0.05 * dp`, while keeping `pool.save_step_start` and `wall_map_guard` every step.
4. **Clean `--allow-other-cfl` resume:** Opt-in CLI flag (`default false`) accepting a resumed state that differs *only* in `wcsph.cfl` and advancing `time_s = time_offset_s + (steps_done - step_offset) * dt_s` with the new derived `dt_s`.

## Hardware, Reference Binary & Raw Outputs

- **Card:** NVIDIA RTX A2000 12 GB leased via `gq` (`gq run -c "gpu.a2000 cpu:2"`; never paused GPU 3, never RTX 3090).
- **Parent (`809ca27`) untouched release binary:** `/work/particlesimulation-data/validation/runs/M1-115/shift_cadence_and_fast_reach/bin_base` (`sha256: e5ca2fe59a452f27b6c5b36c4e1543b3bc715c64edc8ca7dadd4bb43a0dce9e3`).
- **Raw outputs (`> 100 kB`):** Stored outside git at `/work/particlesimulation-data/validation/runs/M1-115/shift_cadence_and_fast_reach/run1`, with full SHA-256 manifest in `result.json` and `SUMMARY.md`.
- **Read-only `mixed_2mm` start state:** `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin`.

## Stage 1 — Warm-Card Interleaved Official Decision 0033 §2 `13.609 ms` `mixed_2mm` Throughput (ONE RTX A2000 Lease)

All runs execute inside ONE continuous warm RTX A2000 lease on `mixed_2mm` (`listless_float4 = true`, `wall_map_half = true`, `wall_map_reach_test = true`, `shift_single_precision = true`, `reorder_every = 1000`, `--end-time 3.0136 --save-every 1`), preceded by 1 discarded 500-step thermal warm-up, with `nvidia-smi` SM clock / temperature / power logged before and after every timed run.

### Stage 1a — Lever `2C` Isolated (`cfl = 0.25, M = 1`, `1996` steps)

Interleaved `A1 (bin_base 809ca27) -> B1 (new 2C) -> A2 -> B2`.
Pre-committed gates (ALL must pass):
1. **Speedup:** `mean(B_psps) / mean(A_psps) >= 1.15` (and `mean(A_gpu_h_per_s) / mean(B_gpu_h_per_s) >= 1.15`).
2. **Repeat noise:** `|A2 - A1| / mean(A) <= 2.0%` AND `|B2 - B1| / mean(B) <= 2.0%`.
3. **Torque parity:** `|Δtorque(mean(B) vs mean(A))| <= 2.0%` AND `|Δtorque(B_i vs mean(A))| <= 2.0%`.
4. **VRAM & health:** `peak_vram_mib <= 1200.0`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true` across all 4 runs.
5. **Stage breakdown:** Report per-stage `ms/step` for `map_rates`, `map_guard`, `map_sums`, `shift_projection`, `fluid_rates`, `second_density_rate`, `shift`.

### Stage 1b — Lever `2A + 2C` Throughput Sweep (`--allow-other-cfl`)

Interleaved 2-repeat warm runs (`r1` then `r2` across all 4 candidates) on the SAME RTX A2000 lease:
1. `C_025_M3`: `cfl = 0.25, shift_interval_steps = 3` (+ `2C`)
2. `C_034_M1`: `cfl = 0.34, shift_interval_steps = 1` (+ `2C`, `--allow-other-cfl`)
3. `C_034_M3`: `cfl = 0.34, shift_interval_steps = 3` (+ `2C`, `--allow-other-cfl`)
4. `C_034_M2`: `cfl = 0.34, shift_interval_steps = 2` (+ `2C`, `--allow-other-cfl`)

Pre-committed gates per candidate (ALL must pass for that candidate to qualify):
1. **Target throughput:** `mean(gpu_h_per_s) <= 0.550`.
2. **Repeat noise:** `|r2 - r1| / mean(r) <= 2.0%`.
3. **Torque parity vs `A`:** `|Δtorque(mean(cand) vs mean(A))| <= 2.0%` AND `|Δtorque(r_i vs mean(A))| <= 2.0%`.
4. **VRAM & health:** `peak_vram_mib <= 1200.0`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true` across both repeats.

## Stage 2 — Equal-Accuracy Gate

Evaluates **`C_025_M3`** AND **`C_034_M3`** (and automatically falls back to **`C_034_M2`** and **`C_034_M1`** if `C_034_M3` misses any gate) on the same RTX A2000 using the fast stack (`listless_float4 = true`, `wall_map_half = true`, `wall_map_reach_test = true`, `shift_single_precision = true`). Plus one `jet_032` reference run at `cfl = 0.25, M = 1` (`cfl_jet = (1.2/1.1) * 0.25`) to anchor the `±2.0%` jet force parity check.

All 7 cases must pass for a candidate to pass Stage 2:
1. **`splash_4mm`:** `9/9 PASS` (`small_set` `judges.splash` all checks pass), `torque_nm` within `±5.0%` of `0.1447 N·m` (`[0.137465, 0.151935]`), `put_back_pct <= 0.161%`, `sump_scatter_pa < 124.0 Pa`, `runaways == 0`.
2. **`ring_2mm`:** `drag_D_14ms` in `[0.75, 1.25]`, `deepest_oil_in_wall_spacings <= 0.5 dp`, `oil_inside_gap == true`, `guard_uses == 0`.
3. **`jet_032` (`cfl_jet = (1.2/1.1) * cfl`):** level jet (`judges.jet` succeeds), `clumps_pct < 5.0%`, `most_behind_plate_at_a_saved_time <= 4`, and `force_over_momentum_flux` within `±2.0%` of the `cfl = 0.25, M = 1` reference run.
4. **`fall_4mm`:** `folded_excess_points < 3.0 pp`, `clumps_pct < 5.0%`, `deepest_oil_in_wall_spacings <= 0.5 dp`.
5. **`blob_flight`:** `centre_off_parabola_spacings <= 0.10 dp`, `worst_place_off_spacings <= 1.685 dp`, `0` early stops.
6. **`tank_h40` (all 5 memory orders `0..4` with `gravity_gate + wall_map_corner_convex_only`):** `max_u <= 9.9 mm/s`, `p_err <= 2.0%`, `guard_uses == 0`.
7. **`rest_edges_4mm` (all 4 memory orders `0..3` with `gravity_gate + wall_map_corner_convex_only`):** `sump_scatter_pa < 100.0 Pa`, `housing_guard_uses == 0`, `box_guard_uses == 0`, `program_checks == true`.

## Pre-Committed Overall Verdicts

No limit is loosened and no failing run is repeated.

- **`pass_target_055`:** Stage 1a passes AND at least one candidate passes Stage 1b (`<= 0.550 GPU-h/s` + all Stage 1b gates) AND passes ALL 7 Stage 2 equal-accuracy gates.
- **`pass_2c_only`:** Stage 1a (`2C` isolated) passes cleanly, while every `<= 0.550 GPU-h/s` candidate misses at least one Stage 1b or Stage 2 gate.
- **`failed`:** Stage 1a fails, or any run is unhealthy.

## Determinism & Hygiene

`analyse.py judge` must be deterministic (byte-identical `result.json`, `table.md`, `SUMMARY.md` across consecutive runs) with zero absolute worktree paths and a full `raw_sha256` manifest.
