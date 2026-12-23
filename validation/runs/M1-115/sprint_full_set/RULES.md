# Pre-Committed Validation Rules — M1-115 Time-Step Sprint Lane 3 (R26/A111)

**Authorship & status:** LLM-built (R26/A111), not expert-reviewed. Committed before any GPU validation run.

## 1. Objective & Scope

Close out the bounded 1–2 day `<= 0.550 GPU-h/s` time-step speed sprint at equal accuracy on one dedicated RTX A2000 12 GB (Decision 0033 §2–§3 & §8, operator ruling `timestep-sprint-055`) with **zero edits to `validation/metrics/small_set/cases.json` limits and zero changes to solver defaults**:

1. **Revert regressing `2C-2`** (`kernels/wall_map.cu::nothing_to_read` FP32 pre-reject) back to `809ca27`, while keeping `2C-1` (`kernels/listless.cu` `__fdividef` + `rsqrtf`), `2A` (`shift_interval_steps`), and `--allow-other-cfl`.
2. **Extend `validation/metrics/small_set/run.py --with`** for `shift_interval_steps=<int>` and `cfl=<float>` (zero edits to `cases.json`).
3. **Validate on ONE dedicated RTX A2000 12 GB** via `gq run -c "gpu.a2000 cpu:2"` (never paused GPU 3, never RTX 3090). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/sprint_full_set/run1`.

## 2. Stage 1a — Warm-Card Interleaved Official Decision 0033 §2 `mixed_2mm` (ONE RTX A2000 Lease)

- **Thermal warm-up:** 1500-step discarded warm-up (`--end-time 3.01023`, `cfl = 0.25, M = 1`) before `A1` so the RTX A2000 reaches steady thermal equilibrium (`>= 65°C`).
- **Part 1 (`2C-1` isolated, `cfl = 0.25, M = 1`, `1996` steps, `13.609 ms`):** Interleaved `A1 (bin_base 809ca27) -> B1 (new 2C-1, 2C-2 reverted) -> A2 -> B2`.
  - Pre-committed gates:
    - `speedup >= 1.03x` (both `psps` and `GPU-h/s`)
    - Repeat noise `<= 2.0%` for both `A` and `B`
    - `|Δtorque| <= 0.1%` (mean and each `B` repeat vs mean `A`)
    - `VRAM <= 1200 MiB`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`
    - Full per-stage timings reported (`fluid_rates`, `second_density_rate`, `shift`, `map_rates`, `map_guard`, `map_sums`, `shift_projection`).
- **Part 2 (4 Sprint Candidates on the SAME warm lease, 2 interleaved repeats each):**
  1. `C_041_M3`: `cfl = 0.41, shift_interval_steps = 3`
  2. `C_041_M2`: `cfl = 0.41, shift_interval_steps = 2`
  3. `C_041_M1`: `cfl = 0.41, shift_interval_steps = 1`
  4. `C_031_M3`: `cfl = 0.31, shift_interval_steps = 3`
  - Pre-committed gates per candidate:
    - `mean(gpu_h_per_s) <= 0.550`
    - Repeat noise `<= 2.0%`
    - `|Δtorque| <= 2.0%` vs mean `A` (mean and each repeat)
    - `VRAM <= 1200 MiB`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.

## 3. Stage 1b — Quick Equal-Accuracy Candidate Selection (RTX A2000 Lease)

Evaluate Stage 1a qualifying candidates in speed priority order (`C_041_M3` -> `C_041_M2` -> `C_041_M1` -> `C_031_M3`). Within each candidate, run the 5 quick gates in fast-fail order (`jet_032` -> `tank_h40` -> `rest_edges_4mm` -> `splash_4mm` -> `fall_4mm`); if any gate fails, disqualify that candidate and advance to the next. Stop Stage 1b as soon as the fastest candidate passes all 5 gates:

1. **`jet_032`** (`cfl_jet = (1.2/1.1) * cfl`): level jet (`judges.jet` succeeds), `clumps < 5.0%`, `most_behind_plate <= 4`, and `force_over_momentum_flux` in `[0.95, 1.59885]` (within or strictly no worse than `cases.json` `known_failures` `1.59885`).
2. **`tank_h40`** (all 5 orders `0..4` with `gravity_gate + wall_map_corner_convex_only`): `max_u <= 9.9 mm/s`, `p_err <= 2.0%`, `guard_uses == 0`, `inside_tank == particles`, `stopped is None`.
3. **`rest_edges_4mm`** (all 4 orders `0..3` with `gravity_gate + wall_map_corner_convex_only`): `sump_scatter < 100.0 Pa`, `housing_guard == 0`, `box_guard == 0`, `program_checks == true`.
4. **`splash_4mm`**: `9/9 PASS` — `sump_scatter < 124.0 Pa`, `runaways == 0`, `torque` in `[0.1, 0.2] N·m`, `torque` within `±5.0%` of `0.1447 N·m`, `late_bath_spread < 0.5%`, `put_back <= 0.161%`, `ledger_closes == true`, `program_checks == true`, `no_early_stop == true`.
5. **`fall_4mm`**: `folded_excess < 3.0 pp`, `clumps < 5.0%`, `deepest <= 0.5 dp`.

## 4. Stage 2 — Official Decision 0033 §2 `run.py full` Equal-Accuracy Gate

Run on the selected Stage 1b winner `(cfl*, M*)`:

- Host `wall-read`: `gq run -c cpu:4 -- python3 validation/metrics/small_set/run.py wall-read --out <raw>/wall_read.log`.
- GPU `run.py full`: ONE dedicated RTX A2000 lease (`gq run -c "gpu.a2000 cpu:2"`) running:
  ```bash
  python3 validation/metrics/small_set/run.py full \
    --binary <new_release_bin> \
    --out <raw>/full_set \
    --state /work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin \
    --wall-read <raw>/wall_read.log \
    --with reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 cfl=<cfl*> [shift_interval_steps=<M*>]
  ```
- Report EVERY check count honestly (`passes`, `passes, was failing`, `fails, known`, `fails, known and worse`, `fails, new`, `stopped`, `cannot be told`) from `<raw>/full_set/result.json`.

## 5. Pre-Committed Verdicts

- **`pass_sprint_055`:** Stage 1a `2C-1` passes (`>= 1.03x`), selected winner `(cfl*, M*)` passes ALL Stage 1a (`<= 0.550 GPU-h/s`, noise `<= 2.0%`, `|Δtorque| <= 2.0%`, `VRAM <= 1200 MiB`) + ALL 5 Stage 1b gates, AND in official `run.py full` achieves:
  - `0` `fails, new`
  - `0` new early stops (no unexpected `stopped`/`refused`/`missing` cases; `film_roll` stops no earlier than baseline `0.43 s` and `film_thin` stops no earlier than baseline `0.79 s`)
  - `37/37` passing checks passing (`passes + passes, was failing >= 37`, reporting any `scatter = 0` `fails, known and worse` rounding shifts transparently as in PR #342).
- **`pass_2c1_only`:** Stage 1a `2C-1` passes (`>= 1.03x`), while no candidate clears all Stage 1a + 1b + 2 gates.
- **`failed`:** Stage 1a `2C-1` fails or any Stage 1a run is unhealthy.
