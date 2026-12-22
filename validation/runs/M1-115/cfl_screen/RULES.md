# Pre-Committed Rules — M1-115 Time-Step Sprint Lane 1: Zero-Solver-Edit `cfl in {0.34, 0.41, 0.50}` Screen on Post-`A108` Binary (R26/A109)

**Authorship & status:** LLM-built (R26/A109), not expert-reviewed. Committed **before** any RTX A2000 GPU validation run of this study. Zero edits under `crates/`, `kernels/`, `validation/metrics/`, or `validation/runs/M1-035/SCHEME.json`. Zero limits in `validation/metrics/small_set/cases.json` are loosened (honoring Decision 0033 §1, §2, §3 & §8 and operator ruling `timestep-sprint-055`).

## Purpose & Quantitative Basis

Advisory sprint design [validation/runs/M1-115/timestep_sprint_design/NOTES.md](../timestep_sprint_design/NOTES.md) (§1–§3) ranks **Lever 1 (`cfl` increase from `0.25`)** #1 toward the `<= 0.550 GPU-h/s` sprint target from the post-`A108` (`809ca27`) baseline (`~0.870 GPU-h/s` on `mixed_2mm`). Exact 3D Wendland C2 ($h = 1.5\,\Delta p$) parabolic continuity stability analysis predicts `cfl_crit,lattice = 0.576`, with:
- **`cfl = 0.34`:** primary candidate (projected `~1.35×`, `~0.644 GPU-h/s`, large nonlinear compression margin).
- **`cfl = 0.41`:** stretch candidate (projected `~1.62×`, `~0.537 GPU-h/s`, potentially hitting `<= 0.550 GPU-h/s` alone).
- **`cfl = 0.50`:** upper boundary probe (projected `~1.95×`, expected to test nonlinear splash compression margin).

This study executes **Sprint Lane 1** with **zero solver, kernel, or small-set edits** on the post-`A108` (`809ca27`) release binary.

## Hardware, Fast Stack & Raw Outputs

- **Card:** One NVIDIA RTX A2000 12 GB leased via `gq` (`gq run -c gpu.a2000 -c cpu:2`; never paused GPU 3, never RTX 3090).
- **Raw outputs (`> 100 kB`):** Stored outside git at `/work/particlesimulation-data/validation/runs/M1-115/cfl_screen/run1`, with full SHA-256 manifest in `result.json` and `SUMMARY.md`.
- **Read-only `mixed_2mm` start state:** `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin` (SHA-256 `d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a`, never modified).
- **`locked_speed` stack:** `validation/runs/M1-035/SCHEME.json` + each case's `own_options` from `cases.json` + `listless_float4 = true`, `wall_map_half = true`, `wall_map_reach_test = true`, `shift_single_precision = true` (plus `reorder_every = 1000` on `scene` cases `splash_4mm`, `rest_edges_4mm`, `mixed_2mm`; omitted on `couette`/`dam_break`/`wcsph` cases which refuse `reorder_every`).
- **`gravity_gate` overlay:** `wall_map_corner_convex_only = true`, `riemann_dissipation_min_beta = 0.50`, `riemann_dissipation_gravity_cut = 0.018`, `riemann_dissipation_froude_scale = 40.0`.

## Stage 1 — Fast Equal-Accuracy Screen (`cfl in {0.34, 0.41, 0.50}` vs `cfl = 0.25` Baseline)

Every candidate `cfl in {0.34, 0.41, 0.50}` and the `cfl = 0.25` baseline run on the same post-`A108` binary across 6 small-set cases. Because changing `cfl` changes `steps = ceil(end_time_s / dt)`, every run is verified to reach its full `end_time_s` (`steps_done == derived.steps`, zero early stops) rather than comparing against `cfl = 0.25`'s hardcoded `cases.json["steps"]`, with all `cases.json` accuracy limits unchanged.

### Stage 1 Pass Criteria (ALL 6 Core Cases + `fall_4mm` Must Pass)

1. **`splash_4mm`** (`locked_speed` stack):
   - Full `end_time_s` reached (`steps_done == steps`, no early stop).
   - `9/9 PASS`: all `small_set` `judges.splash` checks (`sump_scatter_pa < 124.0 Pa`, `runaways == 0`, `torque_nm` in `[0.1, 0.2]`, `late_bath_spread_pct < 0.5%`, `put_back_pct <= 0.161%`, `ledger_closes == true`, `program_checks == true`), full steps completed, AND `torque_nm` within `±5.0%` of the `cfl = 0.25` baseline on the same binary.
2. **`ring_2mm`** (`locked_speed` stack):
   - Full `end_time_s` reached (`steps == derived.steps`).
   - `drag_D_14ms` in `[0.75, 1.25]` AND within `±2.0%` of the `cfl = 0.25` baseline.
   - `deepest_oil_in_wall_spacings <= 0.5`, `oil_inside_gap == true`, `guard_uses == 0`.
3. **`jet_032`** (`locked_speed` stack; `cfl = (1.2 / 1.1) * cfl_target`, matching `cases.json` `own_options.cfl = 0.2727272727272727` at `cfl_target = 0.25`):
   - Full `end_time_s` reached (`steps == derived.steps`).
   - `clumps_pct < 5.0%`, `most_behind_plate <= 4`.
   - Both `clamped` and `signed` `force_over_momentum_flux` (`0.15–0.30 s`) within `±2.0%` of the `cfl = 0.25` baseline (zero regression).
4. **`blob_flight`** (`locked_speed` stack):
   - Full `end_time_s` reached (`steps == derived.steps`, `0` early stops).
   - `centre_off_parabola_spacings <= 0.10 dp`.
   - `worst_place_off_spacings <= 1.685 dp` (no regression vs `cases.json` known failure `1.68456402 dp`).
5. **`rest_edges_4mm`** (memory order 0, `locked_speed + gravity_gate`):
   - Full `end_time_s` reached (`steps_done == steps`, no early stop).
   - `sump_scatter_pa < 100.0 Pa`, `housing_guard_uses == 0`, `box_guard_uses == 0`, `program_checks == true`.
   - **Pre-committed fallback (`NOTES.md` §2):** if a `cfl > 0.25` candidate passes every other Stage 1 case and misses `rest_edges_4mm` `sump_scatter_pa < 100.0 Pa` alone (with zero guard uses and `program_checks == true`), test constant-ms reset cadence `density_reset_interval_steps = round(25 / cfl)` once on `rest_edges_4mm` and report both.
6. **`tank_h40`** (memory orders 0 & 1 via `m1118-still-water`, `locked_speed + gravity_gate`):
   - Full `end_time_s` reached (`steps_done == steps`, `stopped is None`) on both orders.
   - `end_fastest_mm_s <= 9.9 mm/s`, `max_pressure_error_pct <= 2.0%`, `none_lost == true` (`inside_tank == particles == 16000`), `guard_uses == 0` on both orders.
7. **`fall_4mm`** (`locked_speed` stack; run for every `cfl > 0.25` passing the 6 core Stage 1 cases):
   - Full `end_time_s` reached (`steps == derived.steps`).
   - `folded_excess_points < 3.0 pp`, `clumps_pct < 5.0%`, `deepest_oil_in_wall_spacings <= 0.5 dp`.

## Stage 2 — Warm-Card Interleaved Official Decision 0033 §2 `13.609 ms` `mixed_2mm` Throughput Check

From read-only `base_2mm_3s.bin`, temporary PSSTATE v2 copies are created for `cfl = 0.25` and each candidate `cfl`, patching `wcsph.cfl`, `dt_bits`, `step = floor(3.0 / dt_new)`, `time_s = step * dt_new`, `steps = step + 1`, `case_fnv1a64`, and the trailing FNV-1a 64-bit checksum while keeping every particle array byte-for-byte identical. Every timed run integrates the **exact same `13.609 ms` simulated window** (`--end-time 3.0136 --save-every 1`: `cfl = 0.25 -> 1996 steps`, `0.34 -> 1468 steps`, `0.41 -> 1217 steps`, `0.50 -> 998 steps`).

Inside ONE continuous warm RTX A2000 lease (`gq run -c gpu.a2000 -c cpu:2`):
1. One discarded 500-step thermal warm-up (`cfl = 0.25`, `--end-time 3.00340 --save-every 1`).
2. Interleaved 2-repeat `A1 -> B_034_1 -> B_041_1 [-> B_050_1] -> G_star_1 -> A2 -> B_034_2 -> B_041_2 [-> B_050_2] -> G_star_2` on the **same card**, logging `nvidia-smi` SM clock, temperature, and power before and after every timed run:
   - `A`: `cfl = 0.25`, `locked_speed`.
   - `B_034`, `B_041`: always run (`locked_speed`) to establish the diagnostic throughput curve even if one fails Stage 1.
   - `B_050`: run (`locked_speed`) if `cfl = 0.50` passed Stage 1.
   - `G_star`: winning `cfl*` (highest Stage 1-passing `cfl > 0.25`, or `0.34` diagnostic if none passed) with `locked_speed + gravity_gate`, measuring exact `GPU-h/s` with and without `gravity_gate`.

### Stage 2 Pass Criteria (Per Candidate `cfl`, ALL Must Pass)

1. `|Δtorque(mean(B) vs mean(A))| <= 2.0%` AND `|Δtorque(B_i vs mean(A))| <= 2.0%` (`i in {1, 2}`).
2. Repeat noise `|A2 - A1| / mean(A) <= 2.0%` AND `|B2 - B1| / mean(B) <= 2.0%`.
3. `max(peak_vram_mib) <= 1200.0 MiB`.
4. `max(runaways) <= 1`.
5. `ledger_closes == true`, `program_checks == true`, and exact expected step count (`1996 / 1468 / 1217 / 998`) on both repeats (and baseline `A1`/`A2`).

## Pre-Committed Overall Verdicts

No limit is loosened and no failing run is repeated. The winning `cfl*` is the **highest** `cfl in {0.50, 0.41, 0.34}` that passes ALL Stage 1 gates (including `fall_4mm`) AND ALL Stage 2 gates (with `locked_speed`).

- **`pass_cfl_target_055`:** at least one `cfl > 0.25` passes ALL Stage 1 & Stage 2 gates AND achieves `mean(GPU-h/s) <= 0.550`.
- **`pass_cfl_needs_lever2`:** at least one `cfl > 0.25` passes ALL Stage 1 & Stage 2 gates with `speedup >= 1.25×` vs `cfl = 0.25` (while `mean(GPU-h/s) > 0.550`), ready to pair with Sprint Lane 2 (`2A + 2C`).
- **`failed`:** no `cfl > 0.25` passes ALL Stage 1 & Stage 2 equal-accuracy gates (or baseline `A` is unhealthy), falling back to `cfl = 0.25`.

## Determinism & Hygiene

`analyse.py judge` must be deterministic (byte-identical `result.json`, `table.md`, `SUMMARY.md` across consecutive runs), contain zero absolute worktree paths, include a full `raw_sha256` manifest, and render a 6-panel 2D spatial particle slice + `GPU-h/s` & stage-timing figure (`slices_cfl_screen.png`).
