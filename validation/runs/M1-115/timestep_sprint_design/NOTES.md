# Advisory Engineering Design: Post-Foundation 1–2 Day Time-Step Speed Sprint (`<= 0.55 GPU-h/s`)

- **Date:** 2026-12-22 (supervised round 20, ledger R26)
- **Authorship & authorization:** LLM-built advisory consultation (`gemini-4-carbon-high`, not expert-reviewed), explicitly authorized by operator ruling `timestep-sprint-055` (recorded in Decision 0033 amendment [PR #369](https://github.com/TKontu/particlesimulation/pull/369)) under Decision 0033 §2 & §8. Zero solver edits, zero GPU runs.
- **1-line keystone justification:** Designing the `<= 0.55 GPU-h/s` dual-criteria / multi-time-stepping + acoustic Courant architecture on `listless_float4` is a major solver-strategy inflection point explicitly authorized by `timestep-sprint-055`, where choosing the wrong substepping / Verlet-skin / shift-cadence formulation would waste 1–2 days of GPU sprint budget or break equal accuracy on the small-case set.

---

## Executive Summary & Ranked Verdict

To reach **`<= 0.550 GPU-h/s`** from the post-`A108` baseline (**`0.8696 GPU-h/s`**, `21.34 ms/step` at `dt = 6.818 µs`, `16.12 M ps/s` on one RTX A2000 12 GB), we need **`>= 1.581×`** net speedup (`<= 1,980 wall-s / sim-s`).

1. **Rank #1 — Lever 1 (`cfl: 0.25 -> 0.34` [primary, `1.351×`] or `0.41` [stretch, `1.619×`]):**
   - Exact 3D Wendland C2 ($h = 1.5\,\Delta p$) lattice dispersion + parabolic continuity stability analysis proves our true linear limit is **not** wave speed ($c_0 \Delta t / h \le 1.741$), but **Pass-2 explicit parabolic continuity damping** ($\gamma_\rho \Delta t = [3.163_{\text{Riemann-jump}} + 0.658_{\delta\text{-SPH}}] \frac{\mathrm{cfl}}{1.1} \le 2 \implies \mathrm{cfl}_{\text{crit,lattice}} = 0.576$).
   - **`cfl = 0.34`** ($\gamma_\rho \Delta t = 1.181$, $|G_{\text{Nyquist}}| = 0.181 \ll 1$) has huge nonlinear compression margin; **`cfl = 0.41`** ($\gamma_\rho \Delta t = 1.424$, $|G| = 0.424$) hits **`0.537 GPU-h/s` alone**; **`cfl = 0.50`** ($\gamma_\rho \Delta t = 1.737$ lattice, `> 2.0` under `15–25%` local splash compression) is expected to fail/ring in `splash_4mm`/`mixed_2mm`.
   - `B3_B1` (`dt_crit / dt_CFL(0.25) = 12.13×`) retains `6.07×` margin even at `cfl = 0.50`. Acoustic CFL binds **100%** in `mixed_2mm`, `splash_4mm`, and FZG `OP-11`/`OP-03` (`40×–705×` below `dt_viscous`, even under `monaghan_central`'s `viscous_cfl = 0.05`).
2. **Rank #2 — Lever 2A (Outer-step shifting cadence `shift_interval_steps = M`, `M = 3` primary [`1.234×`], `M = 2` conservative [`1.166×`], `M = 4` stretch [`1.271×`]):**
   - Skipping `repack_pos + map_sums + shift + shift_projection + apply_shift` (`wcsph.rs:1751-1764`, **`6.076 ms/step` = `28.5%` of step**) on `M - 1` of `M` steps with `dt_shift = M * dt` and **unchanged `max_shift = 0.05 dp`** while **keeping `map_guard` every step (`M_guard = 1`)** saves **`4.05 ms/step` (`M = 3`)** with zero cell-size enlargement.
   - **Combo `1 (cfl = 0.34) + 2A (M = 3)` = `0.522 GPU-h/s` (`1.664×`, `22.0×` over `11.5` default) — beats `<= 0.55` with zero CUDA kernel edits.**
3. **Rank #3 — Lever 2C (Surgical `< 25`-line CUDA inner-loop & `1:64` FP64 reach-reject cleanup [`1.380×` alone at `cfl = 0.25, M = 1`]):**
   - **`2C-2` (`kernels/wall_map.cu:21-28, 123-133`, 100.000% BIT-IDENTICAL, `-3.48 ms/step` at `M = 1` / `-2.49 ms/step` at `M = 3`):** All 15 per-body wall-map launches currently run **three IEEE `div.rn.f64` (`(v - o) / step`) + nine FP64 FMAs** on 100% of `344,068` threads *before* testing `reach_bits`, hitting a `5.96 ms/step` `1:64` FP64 pipe floor on SM_86 (`78 GFLOPS` FP64). A 15-line FP32 `inv_step_f` reach-block pre-reject (falling through to unmodified FP64 within `±0.05` cells of a reach-block boundary and whenever `reach_bits & bit != 0`) cuts `map_rates` (`2.30 -> 1.05 ms`), `map_guard` (`1.15 -> 0.40 ms`), and `map_sums + shift_proj` (`2.58 -> 1.10 ms`) with **zero bit changes**.
   - **`2C-1` (`kernels/listless.cu:274, 398, 498`, `<= 2 ULP` `< 2e-7`, `-2.40 ms/step` at `M = 1` / `-1.97 ms/step` at `M = 3`):** `build.rs:35` compiles `listless.cu` without `-prec-div=false`, leaving two remaining 15-instruction IEEE `div.rn.f32` on 100% of `31.94M` pairs (`pstar` and `ustar`) plus `sqrtf(r2)` in `shift`. Switching to `__fdividef` (keeping `dP = (p_i - p_j) + rbar * gdx` numerator intact so hydrostatic `dP == 0` stays exact `0.0f`) + `r2 * rsqrtf(r2)` cuts `fluid_rates` `-0.85 ms`, `second_density_rate` `-0.90 ms`, and `shift` `-0.65 ms/run`.
   - **Three independent paths beat `<= 0.55 GPU-h/s`:** `cfl = 0.34 + 2C` = **`0.467 GPU-h/s`** (even at `M = 1`); `M = 3 + 2C` = **`0.523 GPU-h/s`** (even at `cfl = 0.25`); and **`cfl = 0.34 + M = 3 + 2C` = `0.388 GPU-h/s` (`29.6×` over `11.5` default)**.
4. **Rank #4 (DO NOT BUILD — KILLED BY ARITHMETIC) — Lever 2B (Verlet-skin / frozen-sort acoustic substepping on `listless_float4`):**
   - In PR #363 (`result.json`), `neighbour_hash` (`0.222 ms`) + CUB `neighbour_sort` (`0.078 ms`) costs only **`0.300 ms/step` (`1.4%` of step)**. Skipping sort for `M = 2..4` saves at most `0.16–0.24 ms/step`, whereas widening `cell` from `2h + 2 u_max dt` (`6.14 mm`, `median = 25`, `98.7% <= 32` particles/cell) to `2h + 2 M u_max dt` (`6.37–6.74 mm`) adds `+9.2%..+29.4%` 3D cell volume AND pushes `50–85%` of bulk cells over the 32-lane shared-memory warp-tile cliff (`1 -> 2` tiles), **losing `+0.61 to +3.90 ms/step` net (`0.89–0.95×` regression)**.

---

## 1. Stage-by-Stage & Combination Speedup Projection (`mixed_2mm`, Official Decision 0033 §2 13.609 ms Window)

Calibrated to PR #363 Part 1 (`validation/runs/M1-118/tank_h40_speed_check/result.json`, RTX A2000 12 GB, `N = 344,068`, `dt_0 = 6.81818 µs`, `T_sim = 0.013609091 s`), including automatic dyadic cell-volume overhead (`+0.15 ms` at `0.34`, `+0.28 ms` at `0.41`, `+0.46 ms` at `0.50`). Note that `judges.speed()` already subtracts end-of-run `saving_s` (`0.80–0.93 ms/step`) from `timers.io_s` (`1.524 ms/step`), leaving `~0.31–0.44 ms/step` of non-save loop host work.

| Stage / Metric (`mixed_2mm`) | PR #363 `A` (`locked`) | **Post-`A108` Base** (`0.25`) | **L1a** `cfl=0.34` | **L1b** `cfl=0.41` | **L2A** `M=3` (`0.25`) | **L2B** Verlet `M=3` | **L2C** (`2C-1+2`) (`0.25`) | **Combo 1+2A** (`0.34, M=3`) | **Combo 1+2C** (`0.34, M=1`) | **Combo 2A+2C** (`0.25, M=3`) | **Combo 1+2A+2C** (`0.34, M=3`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `fluid_rates` [ms/step] | 5.304 | **5.838** | 5.926 | 6.002 | 5.838 | 6.950 | 4.988 | 5.926 | 5.063 | 4.988 | **5.063** |
| `second_density_rate` [ms/step] | 3.961 | **3.985** | 4.045 | 4.097 | 3.985 | 4.740 | 3.085 | 4.045 | 3.132 | 3.085 | **3.132** |
| `map_rates` (Pass 1+2) [ms/step] | 2.550 | **2.300** | 2.300 | 2.300 | 2.300 | 2.300 | 1.050 | 2.300 | 1.050 | 1.050 | **1.050** |
| `shift` (+ `apply_shift`) [ms/step] | 3.485 | **3.501** | 3.503 | 3.505 | 1.167 | 1.380 | 2.851 | 1.168 | 2.853 | 0.950 | **0.951** |
| `map_sums` (+ `repack`) [ms/step] | 1.377 | **1.383** | 1.383 | 1.383 | 0.461 | 0.514 | 0.633 | 0.461 | 0.633 | 0.211 | **0.211** |
| `shift_projection` [ms/step] | 1.189 | **1.192** | 1.192 | 1.192 | 0.397 | 0.397 | 0.462 | 0.397 | 0.462 | 0.154 | **0.154** |
| `map_guard` (every step) [ms/step] | 1.144 | **1.147** | 1.147 | 1.147 | 1.147 | 1.147 | 0.397 | 1.147 | 0.397 | 0.397 | **0.397** |
| `hash` + `sort` + `cell_order` [ms] | 0.310 | **0.305** | 0.305 | 0.305 | 0.305 | 0.103 | 0.305 | 0.305 | 0.305 | 0.305 | **0.305** |
| `reset` + `inputs` + `kick` + `int` + `coll` | 1.384 | **1.386** | 1.386 | 1.386 | 1.386 | 1.440 | 1.386 | 1.386 | 1.386 | 1.386 | **1.386** |
| Non-save loop `io`/sync [ms/step] | 0.439 | **0.307** | 0.307 | 0.307 | 0.307 | 0.307 | 0.307 | 0.307 | 0.307 | 0.307 | **0.307** |
| **Net `loop` [ms/step]** | **21.143** | **21.344** | **21.494** | **21.624** | **17.293** | **19.28–23.9** | **15.464** | **17.442** | **15.588** | **12.833** | **12.956** |
| **`dt` [µs]** (`steps / 13.609 ms`) | `6.818` (`1996`) | `6.818` (`1996`) | `9.273` (`1468`) | `11.182` (`1217`) | `6.818` (`1996`) | `6.818` (`1996`) | `6.818` (`1996`) | `9.273` (`1468`) | `9.273` (`1468`) | `6.818` (`1996`) | **`9.273` (`1468`)** |
| **Projected `GPU-h/s`** | `0.8614` | **`0.8696`** | **`0.6439`** | **`0.5372`** | **`0.7045`** | `0.785–0.975` | **`0.6300`** | **`0.5225`** | **`0.4670`** | **`0.5228`** | **`0.3881`** |
| **Speedup vs Post-`A108` (`>= 1.58×`)** | `1.010×` | **`1.000×`** | `1.351×` | **`1.619×`** | `1.234×` | `0.89–1.11×` | `1.380×` | **`1.664×`** | **`1.862×`** | **`1.663×`** | **`2.241×`** |
| **Meets `<= 0.550 GPU-h/s`?** | No | No | No (needs 2A/2C) | **YES** | No (needs 1/2C) | **KILLED** | No (needs 1/2A) | **YES** | **YES** | **YES** | **YES (29% margin)** |

---

## 2. Key Code Gotchas & Equal-Accuracy Kill Rules

- **Lever 1 (`cfl`) code gotchas:**
  1. `scene.rs:771-775` & `saved_state.rs:124-132, 236-237` overwrite `dt_s` from `base_2mm_3s.bin`'s `header.dt_bits` (`6.818 µs`) and compute `time_s = steps_done * d.dt_s` -> Day-1 zero-edit screen patches `wcsph.cfl`, `dt_bits`, `step = round(3.0 / dt_new)`, and `steps` in the temp state copy; Lane 2 adds clean `time_offset_s` + `step_offset` on `Solver` and strips `cfl` in `without_end`.
  2. `validation/metrics/small_set/run.py:415` checks `v["steps"] != c["steps"]` -> Lane 3 updates `run.py` to check `derived.steps` when `--with cfl=...` is active (zero tolerance changes in `cases.json`).
  3. `cases.json:296` (`jet_032`) uses `own_options.cfl = 0.272727...` (`1.2/1.1 × 0.25`) -> scale `jet_032` by `(1.2/1.1) * cfl_target`.
- **Lever 2A (`shift_interval_steps = M`):** Keep `max_shift = 0.05 dp` unchanged (do NOT multiply by `M`), keep `map_guard` every step (`M_guard = 1`), and keep `pool.save_step_start` every step whenever `particle_shifting > 0 || wall_map_guard`.
- **Kill rules (Decision 0033 §2 & §8):**
  - **Lever 1:** Fast-screen `cfl in {0.34, 0.41, 0.50}` on `rest_edges_4mm`, `tank_h40` (2 orders), `splash_4mm`, `jet_032`, `ring_2mm`, and `13.609 ms` `mixed_2mm`; fall back `0.50 -> 0.41 -> 0.34 -> 0.25` on first miss (if `rest_edges_4mm >= 100 Pa` alone, test constant-ms reset `N_reset = round(25 / cfl)` once).
  - **Lever 2A:** Screen `M in {3, 4, 2}` at winning `cfl*`; kill if `jet_032` `clumps >= 5%` or force leaves `[0.95, 1.05]`, `splash_4mm` misses `±5%` / `0.161%`, `fall_4mm >= 3.0 pp`, `blob_flight > 1.685 dp`, or gain `< 1.10×`.
  - **Lever 2C:** `2C-2` must be **100% bit-identical** on a 100k-point host/GPU oracle test; `2C-1` must keep `<= 64` regs & `0 B` spill on `sm_86`; kill individually if gain `< 1.05×` on warm `A-B-A-B` `mixed_2mm` or any check regresses.

---

## 3. Ordered 1–2 Day Execution Roadmap (3 Bounded Lanes Immediately After `A108` Lands)

1. **Sprint Lane 1 (Day 1 AM — Zero-Solver-Edit `cfl` Screen, ~25 min on 1 RTX A2000):** `validation/runs/M1-115/cfl_screen/` with pre-committed `RULES.md` screening `cfl in {0.34, 0.41, 0.50}` on the post-`A108` binary across the 6-case Stage 1 screen + warm interleaved `13.609 ms` `mixed_2mm`.
2. **Sprint Lane 2 (Day 1 PM — Opt-In `shift_interval_steps` [`2A`] + Fast Reach/SFU [`2C`] + Clean `cfl` Resume, ~35 min on 1 RTX A2000):** ~55 lines across `wcsph.rs`, `scene.rs`, `saved_state.rs`, `kernels/wall_map.cu:123-133` (`2C-2`), and `kernels/listless.cu:274, 398, 498` (`2C-1`); verify `ptxas <= 64` regs / `0 B` spill, bit-identical `2C-2` GPU test, warm `A-B-A-B` `mixed_2mm` (`2C` isolated, then `cfl* + 2C + M in {3, 2, 4}`), and 5-order `tank_h40` + 4-order `rest_edges_4mm` + `splash_4mm` + `jet_032` + `ring_2mm` + `fall_4mm`. Target: **`0.39–0.52 GPU-h/s`**.
3. **Sprint Lane 3 (Day 2 — Official `run.py full` Equal-Accuracy Gate & Decision/Review Record, ~80 min on 1 RTX A2000):** Extend `validation/metrics/small_set/run.py` (`OPTIONS` + `derived.steps` check for `cfl != 0.25`, zero tolerance changes), run official `run.py full` + 2-repeat `13.609 ms` `mixed_2mm` (`<= 2%` noise) + 5-order `tank_h40` + 4-order `rest_edges_4mm` on one dedicated RTX A2000, update `review/index.html` with 2D slices & `#progress-summary`, and release `M1-035` (`1.0 mm`) & FZG (`M1-036`).
