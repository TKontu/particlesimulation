# M1-118 `tank_h40` Gravity-Scaled Gate — Warm-Card Interleaved `mixed_2mm` Throughput Verification (R26/A105)

LLM-built (R26/A105), not expert-reviewed. Written and committed **before** any GPU run.
Item: [M1-118](../../../../backlog/items/M1-118.md).
Decisions: [decision 0032](../../../../docs/decisions/0032-small-cases-and-speed-first.md), [decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md) §1, §2 & §3.
References: [PR #342 `listless_full_set`](../../M1-115/listless_full_set/SUMMARY.md), [PR #361 `tank_h40_gravity_gate`](../tank_h40_gravity_gate/SUMMARY.md).

**Nothing has been measured on a card yet for this run. Zero edits under `crates/`, `kernels/`, `validation/metrics/`, or `validation/runs/M1-035/SCHEME.json`.**

## Question

In PR #361 (`tank_h40_gravity_gate`), Candidate `#1` passed **100% of every physics and accuracy check** across the entire Decision 0033 §1 foundation suite (`tank_h40` 5/5 orders, `rest_edges_4mm` 4/4 orders, `splash_4mm` 9/9, `ring_2mm`, `couette_050` Morris & `monaghan_central`, `mixed_2mm` std & `listless_float4` torque/parity, `fall_4mm`), recording `stage2_failed` solely because `mixed_2mm` (`listless_float4 = true`) wall-clock throughput read `-9.97%` against a cold-card baseline run 20 minutes earlier (~8% warm-card GPU clock droop across unrelated kernels + ~2.4% actual `fluid_rates` quartic-gate cost).

On a **single thermally steady (warm) NVIDIA RTX A2000 12 GB**, using back-to-back interleaved `A-B-A-B` timing inside ONE continuous `gq` lease, what is:
1. the true throughput delta of Candidate `#1` (`gravity_gate`) vs baseline (`locked_speed`), and
2. the official Decision 0033 §2 2000-step `mixed_2mm` `GPU-h/s` with the gravity-scaled cure active?

## Configurations Compared

Both configurations overlay `validation/runs/M1-035/SCHEME.json` (untouched) and resume from header-updated copies of `base_2mm_3s.bin` (SHA-256 `d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a`, identical fluid particle bits):

- **Baseline (`A` = `locked_speed`):**
  - `wall_map_corner_convex_only = false`
  - `riemann_dissipation_min_beta = 0.0`
  - `riemann_dissipation_gravity_cut = 0.0`
  - `riemann_dissipation_froude_scale = 0.0`
- **Candidate (`B` = `gravity_gate`, exact PR #361 Candidate `#1`):**
  - `wall_map_corner_convex_only = true`
  - `riemann_dissipation_min_beta = 0.50`
  - `riemann_dissipation_gravity_cut = 0.018`
  - `riemann_dissipation_froude_scale = 40.0`

## Execution Protocol (ONE Continuous Warm RTX A2000 Lease)

1. **Release build:** `cargo build --release --locked` under `gq run -c cpu:4 -e 15m`.
2. **Single dedicated RTX A2000 12 GB lease:** `gq run -c gpu.a2000 -c cpu:2 -e 20m` (never paused GPU 3, never RTX 3090).
3. **Thermal warm-up (discarded):** 1 run of `mixed_2mm` (500 steps, `--end-time 3.00340 --save-every 1`, Part 1 `locked_speed` stack) so the RTX A2000 reaches steady thermal/boost clock before timing starts.
4. **Telemetry:** Log `nvidia-smi --query-gpu=clocks.sm,temperature.gpu,power.draw --format=csv,noheader,nounits` immediately **before and after** every timed run (`A1`, `B1`, `A2`, `B2`, `A_500`, `B_500`) to confirm thermal steady state.

### Part 1 — Official Decision 0033 §2 2000-Step `mixed_2mm` (`A1 -> B1 -> A2 -> B2`)

- **Speed stack (matching PR #342 `listless_full_set` exactly):**
  - `listless_float4 = true`
  - `wall_map_half = true`
  - `wall_map_reach_test = true`
  - `shift_single_precision = true`
  - `reorder_every = 1000`
  - `--end-time 3.0136 --save-every 1` (`1996` steps, `simulated_dt_s = steps * dt_s = 13.609 ms`).
- **Interleaved order:** `A1 -> B1 -> A2 -> B2` back-to-back inside the same warm lease.
- **Metric definitions (matching PR #342 `listless_full_set`):**
  - `loop_s = wall_time_s - saving_s` (from `judges.speed`, where `saving_s = saved_states.seconds_per_save_mean * saved_states.written`).
  - `particle_steps_per_s = fluid_particles * steps / loop_s`.
  - `gpu_h_per_s = (loop_s / 3600.0) / simulated_dt_s` (gross `wall_time_s / 3600.0 / simulated_dt_s` is also reported for transparency).
- **Pre-committed Part 1 gates (ALL must pass):**
  1. **Repeat noise:** `|A2 - A1| / mean(A) <= 2.0%` AND `|B2 - B1| / mean(B) <= 2.0%` in `particle_steps_per_s`.
  2. **Speed overhead:** `mean(B_psps) / mean(A_psps) >= 0.97` (`Δpsps >= -3.0%`).
  3. **Official Decision 0033 §3 North Star target:** `mean(B_gpu_h_per_s) <= 1.15` GPU-h/s.
  4. **Accuracy & health (for every run `A1, B1, A2, B2`):**
     - `|Δtorque(B_i vs mean(A))| <= 2.0%` (and `|Δtorque(mean(B) vs mean(A))| <= 2.0%`)
     - `runaways <= 1`
     - `ledger_closes == true`
     - `program_checks == true` (`scene.acceptance.pass == true`)
     - `peak_vram_mib <= 1200`

### Part 2 — Direct Apples-to-Apples 500-Step `mixed_2mm` (`A_500 -> B_500`)

- **Speed stack (exact PR #361 Stage 2 `mixed_2mm_listless` config):**
  - `listless_float4 = true`
  - `wall_map_half = false`
  - `wall_map_reach_test = true`
  - `shift_single_precision = true`
  - no `reorder_every`
  - `--end-time 3.00340 --save-every 1` (`500` steps).
- **Interleaved order:** Immediately following Part 1 in the same warm lease, run `A_500 -> B_500`.
- **Pre-committed Part 2 gates (ALL must pass):**
  1. **Speed overhead:** `B_500_psps / A_500_psps >= 0.97` (`Δpsps >= -3.0%`).
  2. **Accuracy & health (for both `A_500` and `B_500`):**
     - `|Δtorque(B_500 vs A_500)| <= 2.0%`
     - `runaways <= 1`
     - `ledger_closes == true`
     - `program_checks == true` (`scene.acceptance.pass == true`)

## Pre-Committed Overall Verdicts

No limit is loosened and no failing run is repeated.

- **`pass_gravity_gate_speed`:** Part 1 ALL gates pass AND Part 2 ALL gates pass.
- **`fail_gravity_gate_speed`:** Any Part 1 or Part 2 gate fails (report exact CUDA stage timings `fluid_rates`, `density_reset`, `map_sums`, `shift`, `io`, `gpu_stage_sum`, and `nvidia-smi` GPU clock/temperature before and after each run).

## Raw Outputs & Reproducibility

- Raw outputs (`> 100 kB`) live outside git at `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_speed_check/run1` with SHA-256 digests recorded in `result.json`.
- `analyse.py` must be deterministic (re-running `analyse.py judge` produces byte-identical `result.json` and `table.md`) and emit zero absolute worktree paths.
