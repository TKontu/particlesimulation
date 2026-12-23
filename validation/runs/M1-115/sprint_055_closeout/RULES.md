# Pre-Committed Validation Rules — M1-115 Time-Step Sprint Close-Out (R26/A112)

**Authorship & status:** LLM-built (R26/A112), not expert-reviewed. Committed before any GPU validation run.

## 1. Objective & Scope

Close out the bounded `<= 0.550 GPU-h/s` time-step speed sprint at equal accuracy on one dedicated RTX A2000 12 GB (Decision 0033 §1–§3 & §8, operator ruling `timestep-sprint-055`) with **zero `.cu` kernel edits, zero edits to `validation/metrics/small_set/cases.json` limits, and zero changes to solver defaults**:

1. **Exact periodic-z `listless_float4` support** (`neighbours.rs`, `wcsph.rs`): allow thin periodic-z domains (`period_z >= 3 * support_m`, e.g. `film_roll`/`film_thin` at `10 * dp`) at high `cfl`, re-sorting before `shift` only when `cell_z < cell_threshold` (`0.000 ms` overhead on `mixed_2mm` and all non-periodic / wide-periodic cases).
2. **1-second `apps.csv` polling & optional M1-118 foundation cures in `run.py --with`**: poll `apps.csv` at `-l 1` (matching `smi.csv`) so fast `listless_float4` runs (`ring_2mm`) are logged as exclusive; accept optional `wall_map_corner_convex_only` and `riemann_dissipation_gravity_gate` (off unless explicitly passed).
3. **Validate on ONE dedicated RTX A2000 12 GB** via `gq run -c gpu.a2000 -c cpu:2` (never paused GPU 3, never RTX 3090). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/sprint_055_closeout/run1`.

## 2. Stage 1 — Fast Plain-Locked Candidate Screen (RTX A2000 Lease)

Screen `C_041_M3`, `C_041_M2`, `C_041_M1`, `C_031_M3` in speed priority order (`C_041_M3 -> C_041_M2 -> C_041_M1 -> C_031_M3`):

1. **Always run `film_roll` & `film_thin` on `C_041_M3` first** so `C_041_M3` film behavior is recorded regardless of plain `tank_h40`.
2. **Plain locked `tank_h40`** (default locked scheme + speed options, NO `gravity_gate`):
   - `worst_pressure_error_pct <= 2.0%` and `none_lost == true`.
3. **`film_roll` & `film_thin`**:
   - Must NOT be refused (`status != "refused"`), and stop times must be no earlier than baseline (`film_roll >= 0.43 s` or reaches `1.25 s`; `film_thin >= 0.79 s` or reaches `1.25 s`).
4. **Stage-1b quick equal-accuracy gates** (for any candidate other than `C_041_M3`, which already cleared 5/5 in PR #377):
   - `jet_032` (`cfl_jet = (1.2/1.1) * cfl`): level jet, `clumps < 5.0%`, `most_behind_plate <= 4`, `force_over_momentum_flux` in `[0.95, 1.59885]`.
   - `tank_h40` (5 orders `0..4` with `gravity_gate + wall_map_corner_convex_only`): `max_u <= 9.9 mm/s`, `p_err <= 2.0%`, `guard_uses == 0`, `inside_tank == particles`, `stopped is None`.
   - `rest_edges_4mm` (4 orders `0..3` with `gravity_gate + wall_map_corner_convex_only`): `sump_scatter < 100.0 Pa`, `housing_guard == 0`, `box_guard == 0`, `program_checks == true`.
   - `splash_4mm`: 9/9 PASS (`sump_scatter < 124.0 Pa`, `runaways == 0`, `torque` in `[0.1, 0.2] N·m`, `torque` within `±5.0%` of `0.1447 N·m`, `late_bath_spread < 0.5%`, `put_back <= 0.161%`, `ledger_closes == true`, `program_checks == true`, `no_early_stop == true`).
   - `fall_4mm`: `folded_excess < 3.0 pp`, `clumps < 5.0%`, `deepest <= 0.5 dp`.

Stop Stage 1 as soon as the **fastest** qualifying plain-locked candidate `(cfl_plain*, M_plain*)` passes all Stage 1 checks.

## 3. Stage 2a — Official Decision 0033 §2 `mixed_2mm` + Official `run.py full` on Plain-Locked Winner `(cfl_plain*, M_plain*)`

Run if a plain-locked candidate qualified in Stage 1:

- **Warm-card interleaved `13.609 ms` `mixed_2mm`** (1500-step discarded warm-up, then interleaved `A1 (bin_base 809ca27) -> W1 -> A2 -> W2`):
  - `mean(gpu_h_per_s) <= 0.550`
  - Repeat noise `<= 2.0%` (both `A` and `W`)
  - `|Δtorque| <= 2.0%` vs mean `A` (mean and each repeat)
  - `VRAM <= 1200 MiB`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
- **Official `run.py full`** (host `wall-read` under `gq run -c cpu:4`, GPU suite under ONE dedicated `gq run -c gpu.a2000 -c cpu:2` lease) with `--with reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 cfl=<cfl_plain*> [shift_interval_steps=<M_plain*>]` (NO `gravity_gate`):
  - `>= 37` passing checks (`passes + passes, was failing >= 37`)
  - `0` `fails, new`
  - `0` new early stops (`film_roll >= 0.43 s`, `film_thin >= 0.79 s`, `0` refused/missing)
  - `ring_2mm` passes `3/3` (`0` `cannot be told` on `ring_2mm`).
  - Report any `scatter = 0` `fails, known and worse` rounding shifts transparently as in PR #342.

## 4. Stage 2b — Official Decision 0033 §2 `mixed_2mm` + Official `run.py full` on `C_041_M3` + Merged M1-118 Foundation Cures

**Always run Stage 2b** (`cfl = 0.41, shift_interval_steps = 3` + `wall_map_corner_convex_only` + `riemann_dissipation_gravity_gate`):

- **Warm-card interleaved `13.609 ms` `mixed_2mm`** (`A1 -> F1 -> A2 -> F2`, interleaved on the same warm-card lease as Stage 2a if Stage 2a runs):
  - `mean(gpu_h_per_s) <= 0.550`
  - Repeat noise `<= 2.0%` (both `A` and `F`)
  - `|Δtorque| <= 2.0%` vs mean `A` (mean and each repeat)
  - `VRAM <= 1200 MiB`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`.
- **Official `run.py full`** with `--with reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 cfl=0.41 shift_interval_steps=3 wall_map_corner_convex_only riemann_dissipation_gravity_gate`:
  - `>= 38` passing checks (`passes + passes, was failing >= 38`)
  - `0` `fails, new`
  - `0` new early stops (`film_roll >= 0.43 s`, `film_thin >= 0.79 s`, `0` refused/missing)
  - `ring_2mm` passes `3/3` (`0` `cannot be told` on `ring_2mm`)
  - `tank_h40` passes `3/3` (`fastest_mm_s <= 9.9 mm/s`, `worst_pressure_error_pct <= 2.0%`, `none_lost == true`).

## 5. Pre-Committed Verdicts

- **`pass_sprint_055`:** Stage 2a plain-locked winner passes ALL Stage 2a `mixed_2mm` (`<= 0.550 GPU-h/s`) + official `run.py full` (`>= 37` passing checks, `0` `fails, new`, `0` new early stops, `ring_2mm` 3/3) gates! (Stage 2b results reported alongside.)
- **`pass_sprint_055_with_foundation_cures`:** Stage 2a plain-locked does not clear, while Stage 2b (`C_041_M3` + merged M1-118 `wall_map_corner_convex_only` + `riemann_dissipation_gravity_gate`) clears ALL Stage 2b `mixed_2mm` (`<= 0.550 GPU-h/s`) + official `run.py full` (`>= 38` passing checks, `0` `fails, new`, `0` new early stops, `ring_2mm` 3/3, `tank_h40` 3/3) gates!
- **`failed`:** Neither Stage 2a nor Stage 2b clears.
