# Pre-Committed Rules — M1-118 Foundation Close-Out: `B3_B1` Wall-Jet Barrier + `listless.cu` `__fdividef` Speed Recovery + Step-Averaged `body_loads` (R26/A108)

**Authorship & status:** LLM-built (R26/A108), not expert-reviewed. Committed **before** any RTX A2000 GPU validation run of this study. Zero edits under `kernels/wcsph.cu`, `kernels/neighbours.cu`, `validation/metrics/`, or `validation/runs/M1-035/SCHEME.json`. Zero limits in `validation/metrics/small_set/cases.json` are loosened (honoring Decision 0033 §1, §2 & §3).

## Purpose & Quantitative Basis

1. **Part A (`B3_B1` momentum-only wall barrier, PR #366 Part A):** Adds short-range normal barrier pressure `dp_bar = k * rho0 * c0^2 * s^p + beta_b * rho_i * c0 * max(u_in, 0) * s^2` (`s = 1 - max(d, 0) / r_bar` for `d < r_bar <= 0.48 dp`, exact `0.0` at hydrostatic rest `0.50 dp`) strictly after `if (density_only) return;` in `kernels/wall_map.cu`, leaving `drho/dt` untouched (`vfac = 1`) and preserving exact Newton 3rd-law load conservation.
2. **Part B (`listless.cu` `__fdividef` + `dvx/dvy/dvz` reuse, PR #366 Part B):** Replaces IEEE `div.rn.f32` and the `q2 > 1e8f` branch in `listless_rates_impl` with branchless `__fdividef(beta_min, 1.0f + q2 * q2)` and reuses `dvx/dvy/dvz`, targeting recovery of PR #363's `-3.69%` `mixed_2mm` throughput gap into `<= 3.0%` (`~-0.94%`, `~0.870 GPU-h/s`) at `<= 64` regs / `0 B` spill.
3. **Part C (opt-in `step_average_body_loads`, PR #327 / PR #352):** Accumulates `wall_loads_by_body` over every step in each `sample_every_steps` interval when `step_average_body_loads = true` (default `false`, zero hash/schema change when off) to remove single-step torque aliasing spikes.

## Hardware & Raw Outputs

- **Card:** NVIDIA RTX A2000 12 GB leased via `gq` (`gq run -c gpu.a2000 -c cpu:2`; never paused GPU 3, never RTX 3090).
- **Raw outputs (`> 100 kB`):** Stored outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_barrier_and_speed/run1`, with full SHA-256 manifest in `result.json` and `SUMMARY.md`.
- **Read-only `mixed_2mm` start state (Part 2b):** `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin`.

## Stage 1 — Fast RTX A2000 Screen (`B3_B1` Primary + Bounded Fallback)

All Stage 1 candidates overlay `validation/runs/M1-035/SCHEME.json` with:
- `wall_density_prescribed_velocity = true`
- `density_reset_two_sided_below_ksum = 0.90`
- `wall_map_corner_convex_only = true`

Candidates:
1. **`#1` Primary (`b1`):** `wall_barrier_spacings = 0.48`, `wall_barrier_stiffness = 0.02`, `wall_barrier_exponent = 2`, `wall_barrier_damping = 0.25`.
2. **`#2` Bounded Fallback (`b2`):** `wall_barrier_spacings = 0.45`, `wall_barrier_stiffness = 0.05`, `wall_barrier_exponent = 3`, `wall_barrier_damping = 0.25`. **ONLY run if `#1` misses at least one Stage 1 gate** (skipped if `#1` passes 4/4).

### Stage 1 Pass Criteria (ALL 4 Must Pass)

1. **`jet_032` (standard):**
   - `clamped` AND `signed` `force_over_momentum_flux` (`0.15–0.30 s`) in `[0.95, 1.05]`
   - `std_t_signed < 0.02`
   - `guard_uses < 50,000`
   - `most_behind_plate == 0`
   - `clumps_pct == 0.0%`
2. **`splash_4mm`:**
   - `9/9 PASS` (`small_set` `judges.splash` all checks pass)
   - `torque_nm` within `±5.0%` of locked `0.1447 N·m` (`[0.137465, 0.151935]`)
   - `put_back_pct <= 0.161%`
   - `sump_scatter_pa < 100.0 Pa`
   - `runaways == 0`
3. **`ring_2mm`:**
   - `drag_D_14ms` in `[0.75, 1.25]`
   - `rho_max < 892.0 kg/m³`
   - `guard_uses == 0`
4. **`fall_4mm`:**
   - `folded_excess_points < 3.0 pp`
   - `clumps_pct == 0.0%`
   - `deepest_oil_in_wall_spacings == 0.0`

## Stage 2 — Combined Foundation Verification (Part 2a) & Warm-Card Throughput Check (Part 2b)

### Part 2a — Full Combined Foundation Verification (ONLY if `#1` or `#2` Passed Stage 1)

Combines the passing Stage 1 `B3_B1` candidate with PR #361 `gravity_gate` (`riemann_dissipation_min_beta = 0.50`, `riemann_dissipation_gravity_cut = 0.018`, `riemann_dissipation_froude_scale = 40.0`):
1. **`tank_h40` (all 5 memory orders 0..4):** `max_u <= 9.9 mm/s`, `p_err <= 2.0%`, `guard_uses == 0` across all 5 orders.
2. **`rest_edges_4mm` (all 4 memory orders 0..3):** `sump_scatter_pa < 100.0 Pa`, `guard_uses == 0` across all 4 orders.
3. **`jet_032` (`listless_float4 = true`):** All Stage 1 `jet_032` gates pass AND `<= 0.5%` parity vs standard `jet_032` on both `clamped` and `signed` force.
4. **`splash_4mm` (`step_average_body_loads = true` vs `false`):** Both runs pass `splash_4mm` gates; report torque mean, sample-to-sample CV, and peak spike reduction.

### Part 2b — Warm-Card Back-to-Back Interleaved `A-B-A-B` Official Decision 0033 §2 2000-Step `mixed_2mm` Throughput Check (ALWAYS Run)

Uses the exact PR #363 Part 1 harness (`listless_float4 = true`, `wall_map_half = true`, `wall_map_reach_test = true`, `shift_single_precision = true`, `reorder_every = 1000`, `--end-time 3.0136 --save-every 1`, `1996` steps) inside ONE continuous warm RTX A2000 lease: 1 discarded 500-step warm-up followed by `A1 -> B1 -> A2 -> B2` with `nvidia-smi` clock/temp/power logged before and after every timed run.

- **`A` (`locked_speed`):** baseline fast stack (PR #363 `part1_A`).
- **`B`:** `locked_speed` + PR #361 `gravity_gate` (+ winning `B3_B1` + `wall_density_prescribed_velocity` + `below_ksum = 0.90` if Stage 1 passed, otherwise `gravity_gate` alone) with Part B `__fdividef` optimization.

Pre-committed Part 2b gates (ALL must pass):
1. **North Star:** `mean(B_gpu_h_per_s) <= 1.15` GPU-h/s.
2. **Speed overhead:** `mean(B_psps) / mean(A_psps) >= 0.97` (`Δpsps >= -3.0%`).
3. **Repeat noise:** `|A2 - A1| / mean(A) <= 2.0%` AND `|B2 - B1| / mean(B) <= 2.0%`.
4. **VRAM:** `peak_vram_mib <= 1200.0` across all 4 runs.
5. **Accuracy & health:** `|Δtorque(mean(B) vs mean(A))| <= 2.0%`, `|Δtorque(B_i vs mean(A))| <= 2.0%`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true` across all 4 runs.

## Pre-Committed Overall Verdicts

No limit is loosened and no failing run is repeated.

- **`pass_all`:** Stage 1 passes (`b1` or `b2`) AND Part 2a passes AND Part 2b passes.
- **`pass_speed_only`:** Part 2b passes, while Stage 1 or Part 2a misses at least one gate.
- **`pass_physics_only`:** Stage 1 AND Part 2a pass, while Part 2b misses at least one gate.
- **`failed`:** Both physics (Stage 1 / Part 2a) and speed (Part 2b) miss, or any run is unhealthy.

## Determinism & Hygiene

`analyse.py judge` must be deterministic (byte-identical `result.json`, `table.md`, `SUMMARY.md` across consecutive runs) with zero absolute worktree paths and a full `raw_sha256` manifest.
