# Cell-sorted `float4` listless traversal: host rounding & cell-occupancy study

LLM-built (R26/A84), not expert-reviewed. Host CPU only; zero GPU usage, zero edits to `crates/` or `kernels/`. Pre-check for [M1-115](../../../../backlog/items/M1-115.md) Tier-1 Step 2 (cell-sorted dyadic-`cell` `float4` working arrays + warp-per-cell shared-memory 27-cell listless traversal).

**Verdict: GO (with two mandatory kernel guardrails).**
Cell-relative `float4` with a 10-bit dyadic cell edge (`cell >= 2h + 2 * 0.1 * c0 * dt`) reproduces the current `f64`-diff / `f32`-pair kernels (`ps_wcsph_rates_f32`, `ps_wcsph_density_rate_f32`, `ps_particle_shift_map_f32`) to **~1 part in 10^6** (p99 relative error `1.54e-6` in acceleration, `3.42e-6` in post-kick density rate, `4` surface-class flips out of `342,965` particles in shift), keeps distance rounding coordinate-invariant at **`<= 5.9e-7 dp`** (`<= 5.7e-7 dp` at step start) even at `+1.0 m`, keeps `tank_h40` rest-lattice cancellation within **`3.7e-4 Pa` per spacing** (`0.0015%` of `rho0 g H`), and keeps **`98.7%`** of non-empty cells in `mixed_2mm` at **`<= 32` particles** (max `37`).

---

## 1. Representation tested

For each step, active liquid particles are cell-sorted by `cx + nx * (cy + ny * cz)` using a **10-bit dyadic `f32`-exact cell edge** `cell = k * 2^e` (`k in [512, 1024)`), chosen as the smallest such dyadic `>= 2h + 2 * 0.1 * c0 * dt`:

- `cell == (double)(float)cell` identically (0 ULP `f64 <-> f32` conversion error).
- `dcx * cell_f32` has **0 ULP** rounding error for `dcx in {-1, 0, +1}`, and `cx * cell` is exact in `float` for `|cx| < 16,384` (and in `double` for `|cx| < 2^43`).
- Because `cell >= 2h + 2 * 0.1 * c0 * dt`, any two particles within `2h` after a drift of up to `u_max * dt = 0.1 * c0 * dt` remain in the **step-start** 27-cell stencil — no re-sort is needed between `rates` and post-drift `shift`.

| Case | `dp` [mm] | `2h` [mm] | Threshold `2h + 0.2 c0 dt` [mm] | Dyadic `cell` [mm] (`k * 2^e`) | Overhead vs threshold | Overhead vs `2h` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `mixed_2mm` (342,965 active) | 2.0 | 6.0000 | 6.136364 | `6.141663` (`805 * 2^-17`) | +0.086% | +2.36% |
| `rest_4mm` (48,412 active) | 4.0 | 12.0000 | 12.272702 | `12.283325` (`805 * 2^-16`) | +0.087% | +2.36% |
| `tank_h40` (16,000 active) | 2.5 | 7.5000 | 7.670452 | `7.675171` (`1006 * 2^-17`) | +0.062% | +2.34% |

Working arrays packed in `f64` at step start (and updated for `x'` after drift relative to step-start cell origins):
- `pos_drho_s = (x - (ox + cx * cell), y - (oy + cy * cell), z - (oz + cz * cell), rho - rho0)` (`float4`)
- `vel_vol_s  = (vx, vy, vz, m / rho)` (`float4`)
- Inner-loop pair separation: `dx = (pos_j.x - pos_i.x) + (float)dcx * cell_f32` (and `dy`, `dz`).

Reference baseline: exact fluid-fluid pair math of `kernels/wcsph.cu` (`ps_wcsph_rates_f32`, `ps_wcsph_density_rate_f32` on post-kick `v'`, and `ps_particle_shift_map_f32` on post-drift `x'` using exact post-drift neighbours) with `f64` position differences cast to `float`. Every active particle in all cases was evaluated (no subsampling).

---

## 2. Neighbour-set parity & coordinate invariance

| Case | Step-start ref pairs | Missed (`r_f64 < 2h`, `r_f32 >= 2h`) | Extra | `max \|r_f32 - r_f64\| / dp` | Post-drift missed (step-start cells) | Post-drift extra | `max_drift / cell` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mixed_2mm` | 31,935,800 | **2** | **0** | `5.64e-7` | **2** | **2** | `0.00934` |
| `rest_4mm` | 4,540,980 | 176 | 138 | `5.50e-7` | 278 | 216 | `7.38e-5` |
| `tank_h40` (hydro, origin) | 1,409,632 | 118,968* | 0 | `3.87e-7` | 5,878* | 0 | `1.69e-4` |
| `tank_h40` (hydro, `+1.0 m`, fixed origin) | 1,510,944 | 220,280* | 0 | `3.87e-7` | 14,246* | 0 | `1.69e-4` |
| `tank_h40` (hydro, `+1.0 m`, shifted origin) | 1,510,944 | 220,280* | 0 | `3.87e-7` | 13,264* | 0 | `1.69e-4` |

\*On the exact `tank_h40` uniform lattice (`h = 1.5 dp`), the outer lattice shell `(±3, 0, 0)` and `(±2, ±2, ±1)` sits at **exact `r = 3 dp = 2h`**. Because `dp = 0.0025` is not a binary fraction, `r_f64` rounds 1 ULP below `2h` for a subset of those pairs (`W ~ 1e-64`, `dW ~ 1e-48`), whereas `r_f32` rounds to `2h` (`W = dW = 0`). Zero pairs strictly inside `2h - 1e-6 dp` are missed in any case, including post-drift `shift` using step-start cells.

**Coordinate invariance:** shifting `tank_h40` to `+1.0 m` with a fixed grid origin (`cx ~ 130`) keeps `max |r_f32 - r_f64| / dp = 3.87e-7` (identical to origin to 6 digits, vs `~2.4e-5 dp` for naive global `float` positions at `1.0 m`).

---

## 3. Rounding errors in `a`, `drho`, and `shift`

### Acceleration (`ps_wcsph_rates_f32`) and density rate (`ps_wcsph_rates_f32` & post-kick `ps_wcsph_density_rate_f32`)

| Case | Metric | RMS scale | Median abs (rel) | 99% abs (rel) | Max abs (rel) |
| --- | --- | ---: | ---: | ---: | ---: |
| `mixed_2mm` | `a` [m/s^2] | `95.36` | `4.34e-5` (`4.55e-7`) | `1.47e-4` (`1.54e-6`) | `3.16e-3` (`3.32e-5`) |
| `mixed_2mm` | `drho` step start [kg/(m^3 s)] | `2835.3` | `1.83e-4` (`6.46e-8`) | `9.64e-3` (`3.40e-6`) | `1.242` (`4.38e-4`) |
| `mixed_2mm` | `drho` post-kick [kg/(m^3 s)] | `2841.5` | `1.83e-4` (`6.44e-8`) | `9.72e-3` (`3.42e-6`) | `1.243` (`4.37e-4`) |
| `rest_4mm` | `a` [m/s^2] | `45.93` | `1.34e-5` (`2.91e-7`) | `5.13e-5` (`1.12e-6`) | `1.06e-4` (`2.31e-6`) |
| `rest_4mm` | `drho` post-kick [kg/(m^3 s)] | `395.3` | `1.53e-5` (`3.86e-8`) | `2.90e-4` (`7.33e-7`) | `0.620` (`1.57e-3`) |
| `tank_h40` (hydro, origin) | `a` [m/s^2] | `98.26` | `1.67e-5` (`1.70e-7`) | `7.59e-5` (`7.72e-7`) | `1.12e-4` (`1.14e-6`) |
| `tank_h40` (hydro, `+1.0 m` fixed) | `a` [m/s^2] | `98.26` | `1.76e-5` (`1.79e-7`) | `9.23e-5` (`9.40e-7`) | `1.55e-4` (`1.57e-6`) |

### Post-drift particle shift (`ps_particle_shift_map_f32`, fluid-fluid part, step-start cells)

| Case | Active (`\|s\| > 1e-6 dp`) | Class flips | Median [dp] (rel active) | 99% [dp] (rel active) | Max [dp] | Max without flip [dp] | `max \|dGamma\|` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mixed_2mm` | 243,833 | **4** | `1.98e-11` (`6.04e-6`) | `6.05e-10` (`3.86e-5`) | `1.29e-4` | `4.36e-7` | `4.77e-7` |
| `rest_4mm` | 6,092 | **0** | `1.24e-12` (`1.18e-6`) | `1.19e-11` (`2.91e-6`) | `4.84e-11` | `4.84e-11` | `3.58e-7` |
| `tank_h40` (hydro, origin) | 3,136 | **0** | `4.44e-14` (`1.09e-6`) | `9.27e-11` (`3.41e-5`) | `2.08e-10` | `2.08e-10` | `3.58e-7` |
| `tank_h40` (hydro, `+1.0 m` fixed) | 3,136 | **0** | `5.43e-14` (`1.27e-6`) | `9.34e-11` (`3.49e-5`) | `2.12e-10` | `2.12e-10` | `4.77e-7` |

In `mixed_2mm`, the 4 class flips out of 342,965 particles (max `1.29e-4 dp`, cap `0.05 dp`) are smaller than the 6 flips (`2.2e-4 dp`) already accepted in the `shift_f32` host study.

---

## 4. `tank_h40` rest-lattice cancellation (6,664 interior particles)

| `tank_h40` configuration | `max \|a_ref\|` [m/s^2] | `max \|a_f4\|` [m/s^2] | `max \|a_f4 - a_ref\|` [m/s^2] | Equiv. `dP` over `1 dp` [Pa] | Equiv. `dP` over `H = 0.10 m` [Pa] | Share of `rho0 g H` (981 Pa) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Uniform `P = 981 Pa`, `g = 0`, origin | `3.13e-5` | `1.46e-4` | `1.28e-4` | `3.20e-4` | `1.28e-2` | `0.0013%` |
| Uniform `P = 981 Pa`, `g = 0`, `+1.0 m` fixed | `7.13e-5` | `1.38e-4` | `1.48e-4` | `3.70e-4` | `1.48e-2` | `0.0015%` |
| Hydrostatic `g = 9.81`, origin | `0.17124` | `0.17125` | `9.59e-5` | `2.40e-4` | `9.59e-3` | `0.0010%` |
| Hydrostatic `g = 9.81`, `+1.0 m` fixed | `0.17125` | `0.17130` | `1.40e-4` | `3.49e-4` | `1.40e-2` | `0.0014%` |
| Hydrostatic `g = 9.81`, `+1.0 m` shifted | `0.17124` | `0.17125` | `9.59e-5` | `2.40e-4` | `9.59e-3` | `0.0010%` |

- At uniform `P = 0` (`rho = rho0`, `g = 0`), both `a_ref` and `a_f4` are identically `0.0 m/s^2` (`0.0 Pa`).
- At uniform `P = 981 Pa` (`g = 0`, non-trivial symmetric pair cancellation), `f32` accumulation already leaves `3.1e-5`–`7.1e-5 m/s^2` in the baseline `f64`-diff kernel; `float4` cell-relative adds `1.3e-4`–`1.5e-4 m/s^2`, equivalent to `0.0013%`–`0.0015%` of `rho0 g H` (more than **1,300x below** the 2% pressure tolerance of `tank_h40`), and `max |drho_f4 - drho_ref| = 0.0`.
- With shifted origin (`ox = 1.0 - pad`), `+1.0 m` results are **bit-identical** to origin.

---

## 5. Cell-occupancy distribution & warp-per-cell tiling

| Case | Non-empty cells | Mean | Median | p95 | p99 | Max | `<= 32` | `<= 64` | Cells `> 32` | 1-warp-per-32-tile efficiency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mixed_2mm` (342,965) | 18,362 | 18.68 | 25.0 | 31.0 | 33.0 | **37** | **98.7%** | 100.0% | 234 | **57.6%** |
| `rest_4mm` (48,412) | 2,016 | 24.01 | 27.0 | 36.0 | 36.0 | **48** | **86.3%** | 100.0% | 276 | **66.0%** |
| `tank_h40` (origin, 16,000) | 637 | 25.12 | 27.0 | 36.0 | 36.0 | **36** | **94.3%** | 100.0% | 36 | **74.3%** |
| `tank_h40` (`+1.0 m` fixed) | 686 | 23.32 | 24.0 | 36.0 | 48.0 | **64** | **81.9%** | 100.0% | 124 | **61.7%** |

- In `mixed_2mm`, bulk cells sit right at the sweet spot (`median = 25`, `p95 = 31`, `98.7% <= 32`), so a single 32-thread warp handles almost every cell in one tile, loading neighbour cells into `32 * 32 B = 1 KiB` shared memory per warp.
- Overall warp efficiency in `mixed_2mm` is `57.6%` because free-surface / splash cells have fewer particles (`mean = 18.68` vs `median = 25`).

---

## 6. Verdict: GO (with two required guardrails)

**GO** for Step 2 CUDA implementation (`wcsph.listless_float4`) in the next round, subject to two guardrails directly motivated by this study:

1. **Tiled cell loops (`ceil(cell_len / 32)` tiles, never assume `cell_len <= 32`):** 1.3% of cells in `mixed_2mm` (max 37), 13.7% in `rest_4mm` (max 48), and 18.1% in non-aligned `tank_h40` (max 64) exceed 32 particles. Both the target-cell loop (`i_base += 32`) and the shared-memory neighbour-cell loader (`j_base += 32`) must tile over arbitrary cell lengths so no particle is ever dropped or overflows shared memory.
2. **Keep `f64` canonical state & step-start dyadic cell packing:** `x, y, z, vx, vy, vz, rho` remain `f64` on device; `pos_drho_s` and `vel_vol_s` are ephemeral per-step `float4` working buffers packed in `f64` relative to `ox + cx * cell` (with `cell = k * 2^e`, 10-bit `k`, `>= 2h + 2 * 0.1 * c0 * dt`). Before post-drift `shift`, re-pack `pos_drho_s` relative to the **step-start** cell origins `(cx, cy, cz)` without re-sorting; if any particle exceeds `0.1 * c0` (speed guard), the existing solver guard stops the run as before.

## Repeat

```bash
python3 validation/runs/M1-115/listless_float4/test_host_study.py
python3 validation/runs/M1-115/listless_float4/host_study.py
```

Raw metrics: [host_summary.json](host_summary.json). Saved states read-only: `/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin` (`d003dc91...`) and `/work/particlesimulation-data/validation/runs/M1-118/first_run/quick1/rest_4mm/states/record.state_0000000245.bin` (`0f48d194...`).
