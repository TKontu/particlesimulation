# M1-118 Offline Root-Cause Diagnosis: Thin-Film Second Detachment Cause, Decision 0033 §7 Fast-Wheel Spec, and `tank_h40` Cause-2 Zero-Dynamic-Regression Cure Analysis (R26/A93)

LLM-built (R26/A93 executor), not expert-reviewed. **100% offline first-principles diagnosis** (zero GPU runs, zero edits under `crates/`, `kernels/`, or `validation/metrics/`). All figures, force budgets, ablation results, and 22 archived raw input SHA-256 digests are deterministically reproduced by [analyse.py](analyse.py) into [summary.json](summary.json) (5/5 unit tests pass in [test_analyse.py](test_analyse.py)).

## Executive Summary

1. **Part A1 — 4 mm `film_thin` detachment (`0.73–0.81 s`, where `suction_evening` shifted release only `1.02–1.06x`):**
   - Exact-formula 3D cylindrical CPU reconstruction (768 particles, exact Wendland C2 cylindrical wall-map integrals) reproduces GPU `morris_locked` release at **`0.813 s`** vs archived **`0.792 s`** (`+2.6%`) and `suction_evening` at **`0.848 s`** (`1.043x` vs archived `1.024x`, range `1.02–1.06x`), while `monaghan_central` holds past `1.25 s` (`W_end = 0.116 N` vs archived `0.111 N`).
   - **Root cause (compound coarse-resolution + hanging-suction failure):** At `dp = 4 mm > h = 2.41 mm`, the film is a single sparse row (`60%` filled at `d = 0.5 dp = 2.0 mm`). On the rising side (`theta = 0`), Morris wall drag `4 nu L (U - u) = 3.57 m/s²` plus tangential wall weight `T_tt g = 2.60 m/s²` supplies only `6.17 m/s² < g = 9.81 m/s²`, forcing `2x` slip (`0.035` vs `0.017 m/s`) and **runaway lower-right pile-up** (`W` climbs `0.045 -> 0.090 N` archived, `0.093 N` CPU; sector `-45 deg` thickens from `2.0 mm` to `mean_d = 3.98 mm`, `max_d = 10.15 mm` by `0.78 s`). Doubling tangential wall drag alone (`morris_2x_L_t`) cuts pile-up (`max_d@0.6s: 4.23 -> 2.91 mm`) and delays release `+42%` (`0.813 -> 1.151 s`). Even with tangential gravity zeroed (`morris_no_gt`, zero pile-up), the single row still detaches at **`0.936 s`** because `T_rr g = 4.63 m/s²` leaves `+5.18 m/s²` unbalanced outward gravity, requiring `-22 Pa` suction where wall grip `G_r(d)` and `T_rr(d)` decay steeply with `d`. `suction_evening` barely moves 4 mm (`1.04x`) because fluid-fluid evening-out is intra-row only (`0.83 ms`), and `density_reset` has zero effect (`0.8135` vs `0.8130 s`).

2. **Part A2 — 1–2 mm `suction_evening` second-stage detachment (`0.58–0.74 s`):**
   - Extending the `film_release` 1D flat-wall host model past its original `0.60 s` cutoff reproduces the GPU second-stage detachment directly at `2 mm`: **`0.7226 s`** (vs archived GPU `suction_evening_roll_2mm_080_with` `0.5801 s`, with earlier lower-right pile-up on the curved cylinder). Note: only the `2 mm` 1D flat-wall host model is run and recorded in [summary.json](summary.json); the `1 mm` case is represented by the archived GPU `suction_evening_roll_1mm_080_with` record (`first_off_s = 0.6487 s`) and the Stokes-RT dispersion calculation below.
   - **Eliminated causes:** Turning off ALL fluid-fluid `jump` and `diffusion` (even for `p_i + p_j >= 0` pairs, whose fraction is `0.000` through `0.30 s`) gives the **identical** release time (`0.7220` vs `0.7226 s`). Turning off `density_reset` too gives `0.7259 s` (`+0.5%`). Turning off `particle_shifting` as well still detaches at `0.806 s`.
   - **True second-stage cause:** **Surface-tension-free Rayleigh-Taylor (RT) + WCSPH tensile softening-spring instability** on the sparse outermost row (`20%` filled at 2 mm, `41%` at 1 mm). Exact Stokes-flow RT dispersion at `sigma = 0` (`h = 2.41 mm`, `nu = 0.002 m²/s`) gives **`s_max = 1.8981 s⁻¹`** (`tau_RT = 0.5268 s`, `lambda_max = 7.139 mm`, `3.776x` amplification by `0.70 s`, `10.726x` by `1.25 s`). Worse, under real hanging suction (`p ~ -18 Pa`), Wendland C2 `-W'(r)` peaks at `r = 0.5 h = 0.75 dp` — **inside** the initial row spacing `1.0 dp` — so any outward perturbation enters a softening-spring regime (`d|F_pull|/dz < 0`) and clumps laterally into pendant drops (`z_std`: `0.05 -> 0.32 -> 1.09 -> 1.87 mm`, `p_min -> -452 Pa`) that tear free.

3. **Part A3 — Definitive Cure Verdict & Decision 0033 §7 Fast-Wheel Case Spec:**
   - **Definitive verdict:** Un-cohesive, surface-tension-free WCSPH **cannot** hold a `0.013 g` hanging inverted Moffatt film past `~0.7–0.8 s` without artificial normal viscosity (`monaghan_central`'s `2.5x K_nn`) or artificial cohesion/surface tension. The scientifically sound resolution of Decision 0033 §1 & §7 is the **"explained" path**: quantify film-suction sensitivity at FZG centrifugal accelerations (`490–780 g` at OP-11, `9–13 g` at OP-03).
   - **Exact Decision 0033 §7 fast-wheel spec:** Compact smooth-cylinder sump-dipping `SceneCase` (`R = 50 mm`, `L = 14 mm`, housing `160 × 140 × 30 mm`, immersion `15 mm`, FVA3 oil at 40 °C, zero gear-geometry extensions required) at `OP-11` (`omega = 350 rad/s`, `624.4 g`, `t = 0.050 s`) and `OP-03` (`omega = 46.5 rad/s`, `11.0 g`, `t = 0.250 s`) at `dp = 2 mm` (`0.3–0.8 min` on A2000 `listless_float4`) and `1 mm` (`5.1–12.3 min`, combined housing+cylinder wall map `~0.49 GiB` = `0.387 GiB` housing + `0.104 GiB` cylinder, still `< 1 GiB`; `0.380 GiB` in [summary.json](summary.json) is housing-only), judged against pre-committed `torque < 5%` and `oil carried < 10%` gates. For Round 8 planning, note that `suction_evening` currently lives on open PR #314 (not on `main`), whereas `wall_pressure_non_negative` and `monaghan_central` are on `main`.

4. **Part B — `tank_h40` Cause-2 Zero-Dynamic-Regression Cure Ranking:**
   - **Why A89 constant `beta_min = 0.05` failed:** Applying `beta = max(beta_lim, 0.05)` to both approaching (`du > 0`) and receding (`du < 0`) pairs injects a global artificial shear viscosity `nu_art ~ (beta c0 h) / 10` equal to **`12.8x` physical oil viscosity in `ring_2mm`** (`added_P_diss / P_visc = 8.375` -> `+7.37%` drag regression) and **`20.5x` in `splash_4mm`** (`added_P_diss / P_visc = 19.38` -> `+15.41%` torque regression), while still leaving `tank_h40` `20x` weaker than `confirm_no_corner_no_lim` (`beta = 1.0`, `2.85 mm/s`).
   - **Clean scale separation:** In `tank_h40` (`confirm_no_corner_no_lim`, `t = 1.50 s`), `99%` of pairs have relative Mach number **`|v_rel| / c0 < 5.68e-5`** (max `3.47e-4`), whereas `splash_4mm` near-disk pairs sit at p90–max `5.24e-3..7.47e-2` and `ring_2mm` Stokes boundary-layer pairs at p90–max `4.83e-2..5.75e-2` (**`100–1,000x` higher**).
   - **Ranked Round 8 A2000 card candidates (Galilean-invariant, 0 extra memory reads, ~4 FLOPs/pair):**
     - **#1 Primary:** `beta = max(beta_lim, 1.0 / (1 + (|v_rel| / (c0 * 2e-4))^4))` -> **`mean_beta = 0.9995`** in `tank_h40` (matching `confirm`'s `2.85 mm/s`), **`47.3x` lower** artificial dissipation in `splash_4mm` (projected torque shift **`+0.33%`** vs `±5%` limit), and **`12,537x` lower** in `ring_2mm` (projected drag shift **`+0.0006%`** vs `±2%` limit).
     - **#2 Conservative fallback:** `beta = max(beta_lim, 0.5 / (1 + (|v_rel| / (c0 * 2e-4))^4))` -> `mean_beta = 0.4998` in `tank_h40` (`10x` stronger than A89's `0.05`), **`95.3x` lower** in `splash_4mm` (projected `+0.16%`), **`26,009x` lower** in `ring_2mm` (projected `+0.0003%`).

![2D spatial particle slices for 4 mm film_thin, 1 mm film_roll, tank_h40 mid-z plane, and pair-wise Mach separation](slices_film_second_cause.png)

---

## Part A: Thin-Film Second Detachment Cause & Decision 0033 §7 Spec

### A1. 4 mm `film_thin` 3D Cylindrical Causal Ablations & Force Budget

Exact-formula 3D cylindrical CPU simulations (`dp = 4 mm`, `N = 768`, `dt = 1.485e-4 s`, `8,417` steps) vs archived GPU runs:

| case | `first_off_s` | `theta_off` | `W @ 0.6 s` (N) | `max d @ 0.6 s` (mm) | `W_end` (N) | diagnosis |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Archived GPU `thin_080_without` | `0.7921` | `-86..-83°` | `0.07077` | — | `0.09039` | locked baseline |
| Archived GPU `thin_080_with` | `0.8109` | `-86..-57°` | `0.07114` | — | `0.07191` | `1.024x` shift |
| Archived GPU `thin_central` | `None` | — | `0.06515` | — | `0.11111` | survives; piles up |
| CPU `morris_locked` | `0.8130` | `-60.0°` | `0.07323` | `4.229` | `0.09251` | matches GPU `+2.6%` |
| CPU `suction_evening` | `0.8476` | `-60.4°` | `0.07363` | `4.037` | `0.06762` | `1.043x` (matches GPU `1.02–1.06x`) |
| CPU `morris_no_reset` | `0.8135` | `-60.0°` | `0.07324` | `4.225` | `0.09255` | reset has `0.06%` effect |
| CPU `morris_no_gt` (`g_r` only) | `0.9355` | `-50.3°` | `0.03353` | `3.290` | `0.04297` | no pile-up, still detaches via suction decay |
| CPU `morris_2x_L_t` (tangential) | `1.1513` | `-59.3°` | `0.05399` | `2.911` | `0.07437` | cuts pile-up; `+42%` hold |
| CPU `morris_2p5x_L_n` (normal) | `0.9557` | `-68.6°` | `0.07340` | `3.493` | `0.09863` | does not stop pile-up; slows radial creep |
| CPU `monaghan_central` | `None` | — | `0.06755` | `2.821` | `0.11629` | matches GPU survival & pile-up |

Selected 30-degree sector force budgets (`m/s²`, `drho` in `kg/(m³·s)`) for `morris_locked` at pre-release `t = 0.78 s` (full 12-sector × 3-time budgets for all three forms in [summary.json](summary.json)):

| sector | count | `mean_d` (mm) | `max_d` (mm) | `mean_p` (Pa) | `g_r` | `wp_r` | `wt_r` | `wv_r` | `g_t` | `wt_t` | `wv_t` | `dr_motion` | `dr_jump` | `dr_diff` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `-75°` (bottom) | 88 | 3.827 | 8.894 | -36.30 | +9.373 | -5.427 | -3.167 | -0.531 | -2.536 | +0.320 | +1.825 | +3.103 | -2.739 | -0.394 |
| `-45°` (pile-up) | 90 | **3.984** | **10.148** | -27.45 | +6.981 | -3.813 | -2.245 | -0.378 | -6.679 | +0.958 | +5.315 | -24.251 | +19.952 | +3.754 |
| `-15°` (rising) | 75 | 2.276 | 3.191 | -6.53 | +2.474 | -1.393 | -1.116 | +0.004 | -9.380 | +2.078 | +7.419 | -0.466 | -0.655 | -0.204 |
| `+15°` (rising) | 68 | 1.941 | 2.126 | +4.92 | -2.483 | +1.156 | +1.174 | +0.076 | -9.377 | +2.365 | +7.107 | +5.426 | -6.526 | -1.308 |
| `+75°` (top) | 54 | 1.609 | 1.789 | +18.45 | -9.361 | +4.553 | +4.517 | +0.099 | -2.549 | +0.729 | +1.849 | +5.241 | -9.329 | -1.699 |

### A2. 1–2 mm Second-Stage Detachment (`0.58–0.74 s` with `suction_evening`)

1D flat-wall host model at `dp = 2 mm` extended to `1.25 s`:

| variant | `first_off_s` | `z_mean @ 0.60 s` | `z_std @ 0.60 s` | `z_max @ 0.60 s` | `p_min @ 0.60 s` | `frac(p_i+p_j >= 0)` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `locked` | `0.2255` | — | — | — | — | — |
| `suction_evening` (`p_i+p_j < 0`) | `0.7226` | `3.905 mm` | `1.089 mm` | `7.068 mm` | `-451.6 Pa` | `0.0662` (`0.000` @ 0.30 s) |
| `all_jump_diff_off` | `0.7220` | `3.904 mm` | `1.089 mm` | `7.081 mm` | `-462.0 Pa` | `0.0682` (`0.000` @ 0.30 s) |
| `all_jump_diff_reset_off` | `0.7259` | `3.892 mm` | `1.063 mm` | `7.002 mm` | `-468.5 Pa` | `0.0654` (`0.000` @ 0.30 s) |
| `all_j_d_r_shift_off` | `0.8064` | `3.731 mm` | `0.644 mm` | `5.643 mm` | `-39.6 Pa` | `0.0000` |

Exact Stokes-flow Rayleigh-Taylor dispersion (`h = 2.408 mm`, `nu = 0.002 m²/s`):
- **`sigma = 0` (current solver):** `s_max = 1.8981 s⁻¹`, `tau_RT = 0.5268 s`, `lambda_max = 7.139 mm`, amplification `3.123x` at `0.60 s`, `3.776x` at `0.70 s`, `10.726x` at `1.25 s`.
- **Real FVA3 oil (`sigma = 0.0305 N/m`, `l_cap = 1.874 mm`, `lambda_c = 11.777 mm`):** `s_max = 0.7297 s⁻¹`, `tau_RT = 1.3705 s`, amplification `2.489x` at `1.25 s`.

### A3. Exact Decision 0033 §7 Small Fast-Wheel Case Spec

Compact smooth-cylinder sump-dipping `SceneCase` (uses existing `WallShape::Cylinder` + `WallShape::Outside` `exact_wall_map` — zero gear extensions needed):
- **Housing:** `[0.160, 0.140, 0.030] m`; **Cylinder:** centre `[0.080, 0.070, 0.015] m`, `R = 0.050 m`, `L = 0.014 m` (matching FZG face width), immersion `e = 0.015 m` (`h_oil = 0.035 m`, fluid volume `0.15766 L`).
- **Fluid (FVA3 @ 40 °C):** `rho = 864 kg/m³`, `nu = 95e-6 m²/s`, `mu = 0.08208 Pa·s`.
- **Pre-committed Decision 0033 §7 gates:** Compare locked `SCHEME.json` (with `wall_map_corner_convex_only`) vs `+suction_evening` vs `+wall_pressure_non_negative`: **`|Δtorque| < 5%`** and **`|Δoil_carried| < 10%`** (where `oil_carried` is mean fluid mass fraction above shaft axis `y > 0.070 m` over `[average_from_s, end_time_s]`).
- **Round 8 branch & wall-map notes:** `suction_evening` currently lives on open PR #314 (not on `main`), whereas `wall_pressure_non_negative` and `monaghan_central` are on `main`. The `map GB` column below (`0.380` at `1 mm`) is housing-only as recorded in [summary.json](summary.json); the combined housing+cylinder wall-map size at `1 mm` is `~0.49 GiB` (`0.387 GiB` housing + `0.104 GiB` cylinder, still `< 1 GiB`).

| point | FZG match | `omega` (rad/s) | `v_tip` (m/s) | `a_c / g` | `c0` (m/s) | `t_end` / `ramp` / `avg` (s) | `dp` | `N` | `dt` (µs) | steps | map GB | A2000 `listless_float4` |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `fast_wheel_op11` | OP-11 (`490–780 g`) | 350.0 | 17.50 | **624.4 g** | 175.0 | `0.050 / 0.010 / 0.030` | 2 mm | 19,707 | 4.286 | 11,667 | 0.062 | **0.5–0.8 min** |
| `fast_wheel_op11` | OP-11 (`490–780 g`) | 350.0 | 17.50 | **624.4 g** | 175.0 | `0.050 / 0.010 / 0.030` | 1 mm | 157,658 | 2.143 | 23,334 | 0.380 | **7.7–12.3 min** |
| `fast_wheel_op03` | OP-03 (`9–13 g`) | 46.5 | 2.33 | **11.0 g** | 23.25 | `0.250 / 0.025 / 0.150` | 2 mm | 19,707 | 32.258 | 7,750 | 0.062 | **0.3–0.5 min** |
| `fast_wheel_op03` | OP-03 (`9–13 g`) | 46.5 | 2.33 | **11.0 g** | 23.25 | `0.250 / 0.025 / 0.150` | 1 mm | 157,658 | 16.129 | 15,500 | 0.380 | **5.1–8.1 min** |

---

## Part B: `tank_h40` Cause-2 Zero-Dynamic-Regression Cure Analysis

Pair-wise relative Mach number `|v_rel| / c0` distributions across archived states:

| state | pairs | `c0` (m/s) | `|v_rel|/c0` p50 | p90 | p99 | max | frac `< 2e-4` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `tank_h40` `confirm` (`t = 1.50 s`) | 758,758 | 14.0 | `4.71e-6` | `2.36e-5` | `5.68e-5` | `3.47e-4` | **0.99992** |
| `tank_h40` `beta005` (`t = 1.10 s`) | 745,131 | 14.0 | `5.34e-5` | `1.16e-4` | `2.37e-4` | `7.80e-4` | **0.98250** |
| `tank_h40` `no_cp3` (`t = 1.10 s`) | 748,029 | 14.0 | `1.65e-4` | `3.70e-4` | `6.63e-4` | `2.11e-3` | 0.61477 |
| `splash_4mm` near-disk (`t = 0.15 s`) | 338,115 | 80.0 | `6.07e-4` | `5.24e-3` | `2.11e-2` | `7.47e-2` | 0.18065 |
| `ring_2mm` Stokes BL (`t = 14 ms`) | 406,804 | 100.0 | `1.09e-5` | `4.83e-2` | `5.75e-2` | `5.75e-2` | 0.62920 |

Exact pair energy-dissipation ratio `added_P_diss / P_visc` across candidate laws (where `P_diss = sum(beta * c0 * |W'| * du^2)` and `P_visc = sum((2 nu / r) * |W'| * |v_rel|^2)`):

| candidate | `tank_h40` confirm `mean_beta` | `tank_h40` `beta005` `mean_beta` | `splash_4mm` `added_P_diss/P_visc` | `ring_2mm` `added_P_diss/P_visc` | projected `splash` / `ring` shift |
| --- | ---: | ---: | ---: | ---: | --- |
| A89 `const 0.05 (all)` (failed) | 0.0500 | 0.0500 | `19.379` | `8.375` | `+15.41%` / `+7.37%` (measured) |
| B1 `const 0.05 (du > 0)` | 0.0339 | 0.0244 | `6.365` | `0.297` | `+5.06%` / `+0.26%` (halves tank damping!) |
| **#1 `B2: 1.0 / (1 + (Ma/2e-4)^4)`** | **0.9995** | **0.9580** | **`0.410` (`47.3x` lower)** | **`0.00067` (`12,537x` lower)** | **`+0.33%` / `+0.0006%`** |
| **#2 `B2: 0.5 / (1 + (Ma/2e-4)^4)`** | **0.4998** | **0.4790** | **`0.203` (`95.3x` lower)** | **`0.00032` (`26,009x` lower)** | **`+0.16%` / `+0.0003%`** |
| `B2: 1.0 / (1 + (Ma/3e-4)^4)` | 0.9999 | 0.9865 | `0.978` (`19.8x` lower) | `0.00321` (`2,609x` lower) | `+0.78%` / `+0.0028%` |
| `B3: abs 1.0 / (1 + (Ma_abs/5e-4)^4)` | 0.9999 | 0.9968 | `0.529` (`36.6x` lower) | `0.01580` (`530x` lower) | non-Galilean-invariant |

### Recommended Round 8 RTX A2000 Card Test
1. **Part B (`tank_h40` Cause 2):** Implement opt-in Galilean-invariant low-Mach quartic gate `beta_low = beta_0 / (1 + (|v_rel| / (c0 * Ma_cut))^4)` paired with `wall_map_corner_convex_only = true`, testing `#1` `(beta_0 = 1.0, Ma_cut = 2e-4)` first (and `#2` `(0.5, 2e-4)` if needed) on 5-order `tank_h40`, `rest_edges_4mm`, `ring_2mm`, `splash_4mm`, and `mixed_2mm`.
2. **Part A (Decision 0033 §7):** Build and run `fast_wheel_op11` and `fast_wheel_op03` (`2 mm` and `1 mm`, ~14–22 min total on one A2000 with `listless_float4`) comparing locked vs `+suction_evening` vs `+wall_pressure_non_negative` to close the thin-film foundation gate on the "explained" path.

## Reproducibility

```sh
python3 validation/runs/M1-118/film_second_cause/test_analyse.py
python3 validation/runs/M1-118/film_second_cause/analyse.py --render-slices
```
