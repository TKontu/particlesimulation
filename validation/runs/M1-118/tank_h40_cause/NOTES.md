# M1-118 `tank_h40` Still-Water Motion: Offline First-Principles Root-Cause Diagnosis

**Authorship & status:** LLM-built (R26/A88), not expert-reviewed. Zero solver edits (`crates/`, `kernels/`), zero GPU runs, 100 % offline analysis of all 19 archived `tank_h40` runs under `/work/particlesimulation-data/validation/runs/M1-118/{option_switches,still_water}/` plus exact evaluation of `kernels/wall_map.cu:221-244` and `kernels/wcsph.cu`.

**Reproducibility:** `python3 validation/runs/M1-118/tank_h40_cause/analyse.py --render-slices` reproduces [summary.json](summary.json) (`SHA-256: 6c0c1547a7c46a762cead7da9d5ae6d425d074463e286f0b444f5b1ef0aa148c`, byte-identical across consecutive runs) and [slices_tank_h40_cause.png](slices_tank_h40_cause.png). Offline unit tests: [test_analyse.py](test_analyse.py).

## Executive Summary

Both causes keeping `tank_h40` (`50 × 50 × 100 mm` water column, `dp = 2.5 mm`, `16 000` particles, `1.5 s`, damped to `1.0 s`, limit `fastest_mm_s <= 9.90454 mm/s`) above its rest limit are isolated quantitatively:

1. **Primary cause (`84.3–323.9 mm/s` mean after `1.0 s` across 5 memory orders; `64.7–376.9 mm/s` across 3 `still_water` locked orders): `wall_map_corner_exact_normal` fires on CONCAVE tank edges and 3-wall corners, where `grad d` is 90° discontinuous.**
   - On a **convex** outer box edge (`collector_tank` in [M1-106](../../M1-106/NOTES.md)), `d = sqrt(x^2 + y^2)` has a smooth normal `n_exact = (x, y)/r`, and `|G|` is weak (`0.52 G_flat` at 2-wall edge, `0.26 G_flat` at 3-wall corner).
   - On a **concave** inner tank edge/corner (`WallShape::Outside` in `tank_h40`), `d = min(x, y, z)` has a **90° discontinuous gradient** across the bisector `x = y` (and `x = y = z`), while `-G/|G|` is already the smooth force-balancing bisector (`cos_theta = 0.712` at 2-wall edge, `0.585` at 3-wall corner).
   - Activating `corner_exact_normal` (`cos_theta < 0.98`, `push < 0`) simultaneously **amplifies** the nearest-wall push by `1.97x` (2-wall edge) to **`2.93x`** (3-wall corner) and **zeros out** the pressure support from the other 1–2 walls, creating a **`330.7–418.2 m/s^2`** unbalanced kick at `p = 981 Pa` (`t = 0`) that drives bottom-corner particles to **`322.7 mm/s` by `t = 7.5 ms`** in all 6 locked/`with_corner_push` runs. Across `state_0001..state_0009` of `still_with_corner_push_{3..7}`, **`82.89 %`** (`746 / 900`) of top-20 fastest particles sit in concave corners/edges.
   - **Minimal cure (zero extra map memory, exact geometric theorem):** By half-space inclusion (`Ω ⊂ H` convex vs `H ⊂ Ω` concave), **`w.s < S_flat(w.d / h)`** strictly separates convex from concave corners, where `S_flat(q) = 0.5 * s^6 * (7 - 9s + 3s^2)`, `s = 1 - q/2` (exact closed-form 3D Wendland C2 integral). Adding `w.s < R(0.95) * s_flat` blocks **100 %** of concave probes (`S/S_flat = 1.29–2.26`) while preserving **100 %** of firing convex probes (`S/S_flat = 0.17–0.55`, M1-106 `collector_tank`).

2. **Secondary cause (`17.46–18.91 mm/s` mean after `1.0 s`, `15.69–22.70 mm/s` at `1.5 s` with `wall_map_corner_exact_normal = false`): `riemann_dissipation_limiter = true` collapses low-speed acoustic damping by `1,700x–3,100x` in low-viscosity water (`mu = 0.001 Pa s`).**
   - With `corner_exact_normal = false`, bottom corners become the **quietest** region in the tank (`max = 1.59–3.47 mm/s`, `rms = 0.85–1.28 mm/s`), and free surface / meniscus stay below `9.9 mm/s` (`max = 5.42–9.68 mm/s`). The `15.7–22.7 mm/s` peaks occur across the **interior bulk, side faces, and bottom face** with low neighbor velocity correlation (`0.22–0.30`) and melted lattice spacing (`nn1/dp` drops from `1.000` to `0.49–0.57`).
   - Crucially, the partial archived run `still_water/m1_099` (`t_end = 1.2498 s`, **FP64, NO density reset, NO density diffusion, NO guard, WITH inward damping, symmetric wall shift**) exhibits the **exact same `18.97 mm/s` late mean** and the **exact same `2.2x–2.8x` RMS jump at `t = 1.0 s`** when global damping (`20 s^-1`) turns off (`1.01 -> 2.49 mm/s` in `m1_099`; `1.08–1.27 -> 2.77–2.99 mm/s` in all 6 `without_corner_push` runs).
   - Exact interior SPH force-budget evaluation on archived states shows that at `v_rms ~ 1–2.8 mm/s`, the Zhang limiter (`beta = min(3 max(du, 0)/c0, 1)`) yields `gamma_rlim = 0.39–1.13 s^-1` plus water viscosity `gamma_visc = 0.33–0.39 s^-1` (total `0.72–1.52 s^-1`), compared to **`gamma_rfull = 2,220–2,611 s^-1`** (`1,719x–3,095x` stronger) with `beta = 1`. This reproduces the exact bulk lattice/background-pressure disorder instability documented in [M1-001](../../M1-001/NOTES.md) (`30–50 mm/s` with limiter vs `0.0326 mm/s` with `beta = 1`) and explains why [M1-100](../../M1-100/NOTES.md) `still_sym` (`riemann_dissipation_limiter = false`) rested at `0.14 mm/s` interior (`0.08 mm/s` RMS, `4.07 mm/s` overall).
   - **Minimal diagnostic & cure:** (a) Confirm in one ~3 min A2000 run (`locked` minus `corner_exact_normal`, with `riemann_dissipation_limiter = false`), then (b) if the limiter must remain on globally for dynamic cases, evaluate a small linear floor `beta_min` (e.g. `0.02–0.05`, giving `gamma ~ 25–125 s^-1`, 20–50x below `beta = 1`) across the small set without loosening any limit.

![M1-118 tank_h40 still-water root-cause anatomy: (a) 2D side-wall slice of still_with_corner_push_6 at t=1.50 s showing 315.8 mm/s concave corner plume; (b) 2D mid-tank slice of still_without_corner_push_3 at t=1.50 s showing bulk particle-scale disorder and top-1 locations across all 5 memory orders plus m1_099; (c) log-scale speed history showing t=7.5 ms corner jump and t=1.0 s damping-shutoff jump; (d) exact S/S_flat(d) separation of concave vs convex 90-degree corners](slices_tank_h40_cause.png)

---

## 1. Complete Inventory of All 19 Archived `tank_h40` Runs

Basis: all 19 archived runs under `/work/particlesimulation-data/validation/runs/M1-118/{option_switches,still_water}/`, `16 000` fluid particles each, `history.csv` (201 samples for complete `1.5 s` runs; 167 samples to `t = 1.2498 s` for partial `still_water/m1_099`, which timed out at `900 s` without writing `result.json`), and `state_*.bin` (`10` states for complete runs, `7` states for `m1_099`). Input SHA-256 digests are recorded in [summary.json](summary.json).

| Run | Status | `t_end` [s] | States | Mean fastest `>1.0 s` [mm/s] | Max `>1.0 s` [mm/s] | End fastest [mm/s] | Pre-`1.0 s` RMS [mm/s] | End RMS [mm/s] | Worst `p` err [%] | Top-20 in corner/edge |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `option_switches/still_with_corner_push_3` | complete | 1.5000 | 10 | 111.23 | 483.33 | 43.56 | 4.88 | 3.43 | 1.659 | 139 / 180 |
| `option_switches/still_with_corner_push_4` | complete | 1.5000 | 10 | 319.59 | 621.26 | 70.75 | 2.26 | 3.83 | 1.709 | 160 / 180 |
| `option_switches/still_with_corner_push_5` | complete | 1.5000 | 10 | 207.76 | 512.92 | 139.72 | 4.70 | 3.41 | 1.576 | 148 / 180 |
| `option_switches/still_with_corner_push_6` | complete | 1.5000 | 10 | 323.91 | 702.49 | 315.81 | 3.81 | 5.00 | 2.003 | 167 / 180 |
| `option_switches/still_with_corner_push_7` | complete | 1.5000 | 10 | 84.31 | 330.49 | 73.45 | 1.58 | 3.71 | 1.707 | 132 / 180 |
| `option_switches/still_without_corner_push_3` | complete | 1.5000 | 10 | 17.46 | 24.35 | 22.70 | 1.22 | 2.81 | 1.614 | 53 / 180 |
| `option_switches/still_without_corner_push_4` | complete | 1.5000 | 10 | 17.76 | 32.21 | 22.03 | 1.15 | 2.77 | 1.659 | 45 / 180 |
| `option_switches/still_without_corner_push_5` | complete | 1.5000 | 10 | 18.91 | 33.70 | 17.05 | 1.08 | 2.99 | 1.614 | 45 / 180 |
| `option_switches/still_without_corner_push_6` | complete | 1.5000 | 10 | 18.17 | 29.92 | 16.24 | 1.22 | 2.84 | 1.477 | 51 / 180 |
| `option_switches/still_without_corner_push_7` | complete | 1.5000 | 10 | 17.95 | 29.81 | 15.69 | 1.16 | 2.92 | 1.530 | 52 / 180 |
| `still_water/locked` | complete | 1.5000 | 10 | 376.95 | 594.63 | 295.45 | 5.01 | 5.25 | 1.735 | 158 / 180 |
| `still_water/locked_order_1` | complete | 1.5000 | 10 | 339.90 | 754.41 | 288.03 | 4.27 | 4.93 | 1.920 | 164 / 180 |
| `still_water/locked_order_2` | complete | 1.5000 | 10 | 64.72 | 197.66 | 30.91 | 2.17 | 3.20 | 1.607 | 112 / 180 |
| `still_water/locked_without_corner_push` | complete | 1.5000 | 10 | 18.14 | 33.85 | 21.42 | 1.27 | 2.88 | 1.530 | 46 / 180 |
| `still_water/locked_without_density_reset` | complete | 1.5000 | 10 | 58.99 | 193.74 | 135.26 | 2.50 | 3.41 | 0.768 | 124 / 180 |
| `still_water/locked_without_density_diffusion` | complete | 1.5000 | 10 | 70.04 | 423.60 | 50.60 | 1.35 | 3.38 | 1.912 | 130 / 180 |
| `still_water/locked_with_inward_damping` | complete | 1.5000 | 10 | 142.08 | 623.71 | 412.93 | 2.22 | 5.48 | 1.708 | 128 / 180 |
| `still_water/locked_with_m1_099_shift` | complete | 1.5000 | 10 | 61.58 | 148.23 | 32.16 | 1.84 | 3.50 | 1.698 | 116 / 180 |
| `still_water/m1_099` | **partial** | 1.2498 | 7 | 18.97 | 25.84 | 14.49 | 1.01 | 2.49 | n/a | 38 / 120 |

All recorded `late_mean_fastest_mm_s` and `end_fastest_mm_s` values match [still_water/table.md](../still_water/table.md) and [option_switches/table.md](../option_switches/table.md) to the displayed decimal place.

---

## 2. Part 1 — Exact Mechanism of Primary Cause (`wall_map_corner_exact_normal`, `84–324 mm/s`)

### 2.1 Empirical signature in the archived runs

- **Immediate `t = 0` takeoff:** At the very first saved non-zero state (`state_0001.bin`, `t = 7.48 ms`), every single `still_with_corner_push_{3..7}` and `still_water/locked` run already peaks at **`322.745 mm/s`** at the identical bottom 3-wall corner location **`(3.12, 3.12, 1.64) mm`** (`~1.25 dp, 1.25 dp, 0.65 dp`), compared to `17.27 mm/s` without `corner_exact_normal`.
- **Spatial concentration:** Across all `9` non-zero states (`state_0001..state_0009`) of the `5` `still_with_corner_push_{3..7}` runs (`900` top-20 particle samples), **`82.89 %`** (`746 / 900`) lie in the three concave corner/edge zones (`bottom_corner`: `358`, `vertical_edge`: `210`, `bottom_edge`: `178`).
- **Why memory order moves the late mean `5.82x` (`64.7–376.9 mm/s`):** At a symmetric concave corner (`x = y = z`), `d = min(x, y, z)` has an exact tie across the 3 walls. Single-precision (`f32`) pair-summation order breaks the tie differently in each memory order, randomly selecting which wall normal `n_exact` fires first and whether a bottom-corner vortex locks into a sustained `300–700 mm/s` burst (`locked`, `locked_order_1`, `still_with_corner_push_{4,6}`) or stays in intermittent edge bursts (`locked_order_2`, `still_with_corner_push_{3,7}`). All 4 `still_water` single-option ablations that kept `corner_exact_normal = true` (`59.0–142.1 mm/s`) fall inside this same chaotic corner-burst band.

### 2.2 Exact kernel evaluation (`kernels/wall_map.cu:221-244`) on concave vs convex 90° corners

In `wall_map_rates_impl<R>` (`kernels/wall_map.cu:221-244`), whenever `corner_exact_normal && size > 0 && push < 0`:
1. `n_exact = R * grad(d_map) / |grad(d_map)|`, `cos_theta = -(w.g · n_exact) / |w.g|`.
2. If `cos_theta < 0.98`, `pg` replaces `w.g` with `(-|w.g| / max(cos_theta, 0.5)) * n_exact`.

Exact 3D Wendland C2 ray integration (`h = 1.5 dp`, `dp = 2.5 mm`, hydrostatic bottom pressure `p = 981 Pa`, `rho = 1000 kg/m^3`, `a_wall = push * pg`) gives:

| Probe (`dp` units) | `d / dp` | `S` | `S_flat(d)` | `S / S_flat` | `|G| / G_flat` | `cos_theta` | `inv_cos` | `a_wall(off)` [m/s²] | `a_wall(on)` [m/s²] | `|Delta a|` [m/s²] | Fires? | Fires w/ `S < 0.95 S_flat`? |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | :---: | :---: |
| Concave 2-wall `(0.50, 0.51, 0)` | 0.50 | 0.4577 | 0.2651 | **1.726** | 1.034 | 0.7118 | 1.405 | `(238.5, 235.4, 0)` | `(470.8, 0.0, 0)` | **330.7** | yes | **NO** |
| Concave 2-wall `(0.51, 0.50, 0)` | 0.50 | 0.4577 | 0.2651 | **1.726** | 1.034 | 0.7117 | 1.405 | `(235.4, 238.5, 0)` | `(0.0, 470.9, 0)` | **330.8** | yes | **NO** |
| Concave 3-wall `(0.50, 0.51, 0.52)` | 0.50 | 0.5981 | 0.2651 | **2.256** | 0.930 | 0.5847 | 1.710 | `(176.2, 174.0, 171.8)` | `(515.5, 0.0, 0.0)` | **418.2** | yes | **NO** |
| Concave 2-wall `(0.50, 1.00, 0)` | 0.50 | 0.3414 | 0.2651 | **1.288** | 0.986 | 0.9063 | 1.103 | `(289.8, 135.1, 0)` | `(352.7, 0.0, 0)` | **149.1** | yes | **NO** |
| Convex 2-wall `(0.354, 0.354, 0)` | 0.50 | 0.1076 | 0.2651 | **0.406** | 0.515 | 1.0000 | 1.000 | `(114.6, 114.6, 0)` | `(114.6, 114.6, 0)` | 0.0 | no | no |
| Convex 2-wall `(0.50, 0.10, 0)` | 0.51 | 0.1185 | 0.2611 | **0.454** | 0.556 | 0.9112 | 1.098 | `(145.4, 104.3, 0)` | `(192.6, 38.5, 0)` | 80.9 | yes | **YES** |
| Convex 2-wall `(0.50, -0.10, 0)` | 0.50 | 0.1466 | 0.2651 | **0.553** | 0.638 | 0.8638 | 1.158 | `(178.4, 104.0, 0)` | `(239.2, 0.0, 0)` | 120.4 | yes | **YES** |
| Convex 3-wall `(0.289, 0.289, 0.289)` | 0.50 | 0.0460 | 0.2651 | **0.174** | 0.257 | 1.0000 | 1.000 | `(46.8, 46.8, 46.8)` | `(46.8, 46.8, 46.8)` | 0.0 | no | no |

**Three coupled failure modes at concave corners:**
1. **Loss of orthogonal wall support:** Replacing `w.g` with `n_exact = (1, 0, 0)` drops `a_wall,y` (and `a_wall,z` at a 3-wall corner) from `~174–235 m/s^2` to **`0.0 m/s^2`**, leaving fluid pressure unbalanced into the other wall(s).
2. **Nearest-axis over-amplification:** Multiplying `|w.g|` by `inv_cos = 1/cos_theta` boosts `a_wall,x` by **`1.97x`** at a 2-wall concave edge (`238.5 -> 470.8 m/s^2`) and **`2.93x`** at a 3-wall concave corner (`176.2 -> 515.5 m/s^2`).
3. **Non-conservative 90° flip across the medial bisector:** Crossing `x = y` by `0.01 dp` flips `a_wall(on)` discontinuously from `(470.8, 0)` to `(0, 470.9) m/s^2`, creating a non-conservative corner pump that injects kinetic energy every time a particle oscillates across `x = y`, `x = z`, or `y = z`.

### 2.3 Minimal cure for Cause 1 (preserving M1-106 `collector_tank`)

Notice from the table that a naive `|G| < G_flat(d)` test would **fail** at the concave 3-wall corner (`|G|/G_flat = 0.930 < 1` because the 3-wall union subtracts overlap). In contrast, **`w.s < S_flat(w.d / h)`** is an **exact geometric theorem**:
- For any point `p` at distance `d > 0` from the surface `∂Ω` with tangent half-space `H`:
  - Locally **convex** solid (`Ω ⊂ H`, e.g. `collector_tank` outer edges): `S = ∫_Ω W dV < ∫_H W dV = S_flat(d)` (`S / S_flat <= 0.55`).
  - Locally **concave** solid (`H ⊂ Ω`, e.g. `tank_h40` inner edges/corners): `S = ∫_Ω W dV > ∫_H W dV = S_flat(d)` (`S / S_flat >= 1.29`).
- For 3D Wendland C2, `S_flat(d / h)` has the exact closed-form polynomial (verified to `< 1e-15` against 64-point Gauss-Legendre quadrature in `test_analyse.py`):
  $$S_{\text{flat}}(d/h) = \tfrac{1}{2} s^6 \left(7 - 9s + 3s^2\right), \quad s = 1 - \frac{d}{2h} = 1 - \frac{w.d}{\text{reach}}.$$
- Adding `w.s < R(0.95) * s_flat` inside `if (corner_exact_normal && ...)` in `kernels/wall_map.cu` requires **zero extra map memory**, **zero new kernel parameters**, and **zero per-shape branching**, while blocking 100 % of concave corners (`1.29–2.26`) and preserving 100 % of convex corners (`0.17–0.55`).

---

## 3. Part 2 — Exact Mechanism of Secondary Cause (`15.7–22.7 mm/s` Residual Motion)

### 3.1 Spatial anatomy: bulk particle-scale disorder, NOT corners or meniscus

At the final state (`t = 1.50 s` for `still_without_corner_push_{3..7}` and `locked_without_corner_push`; `t = 1.20 s` for partial `still_water/m1_099`), breaking all `16 000` particles into 8 geometric zones (`2 dp` bands) shows:

| Zone | `without_corner_push_3` max / rms [mm/s] | `without_corner_push_4` max / rms [mm/s] | `without_corner_push_5` max / rms [mm/s] | `without_corner_push_6` max / rms [mm/s] | `without_corner_push_7` max / rms [mm/s] | `m1_099` (`t=1.20 s`) max / rms [mm/s] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `interior` (~9 275 ptcl) | **22.70** / 2.85 | 16.90 / 2.87 | 14.40 / 3.11 | **16.24** / 2.95 | **15.69** / 3.07 | **20.36** / 2.35 |
| `side_face` (~4 650 ptcl) | 9.88 / 2.81 | 18.37 / 2.58 | **17.05** / 2.93 | 14.66 / 2.76 | 10.59 / 2.73 | 17.97 / 2.68 |
| `bottom_face` (~530 ptcl) | 10.02 / 2.56 | 12.26 / 2.78 | 8.38 / 2.37 | 7.74 / 2.37 | 8.41 / 2.67 | 16.11 / 4.98 |
| `vertical_edge` (~600 ptcl) | 11.61 / 2.67 | 19.05 / 2.11 | 8.97 / 2.23 | 10.02 / 2.19 | 12.09 / 2.42 | 4.28 / 1.44 |
| `bottom_edge` (~268 ptcl) | 3.56 / 1.39 | **22.03** / 2.56 | 8.29 / 1.82 | 6.76 / 1.64 | 5.10 / 1.69 | 5.14 / 1.72 |
| `free_surface` (~410 ptcl) | 8.29 / 3.13 | 7.29 / 3.08 | 7.97 / 3.02 | 7.46 / 3.13 | 6.95 / 3.02 | 5.42 / 2.57 |
| `fs_wall_meniscus` (~227 ptcl) | 7.33 / 3.17 | 9.15 / 3.33 | 8.36 / 3.32 | 8.22 / 3.15 | 9.68 / 3.14 | 5.49 / 2.27 |
| `bottom_corner` (~36 ptcl) | 2.44 / 0.95 | 2.27 / 1.06 | 2.64 / 0.93 | 2.07 / 0.89 | 3.47 / 1.28 | 1.59 / 0.85 |

Key observations:
- **Bottom corners are the quietest zone** (`max = 1.59–3.47 mm/s`), and **free surface / meniscus never exceed `9.9 mm/s`**.
- **The interior bulk alone exceeds `9.9 mm/s` in every run** (`14.40–22.70 mm/s`, `rms = 2.35–3.11 mm/s` — `30x–39x` higher than `M1-100 still_sym` interior RMS `0.08 mm/s`, max `0.14 mm/s`).
- **Lattice melting & particle-scale jitter:** In `still_without_corner_push_3` (`m1_099`), nearest-neighbor distance `nn1/dp` drops from `1.000` at `t = 0` to `0.569` (`0.488`) by `t = 1.5 s` (`1.2 s`), RMS displacement reaches `0.579 dp` (`0.378 dp`), and 6-nearest-neighbor velocity correlation is only `+0.258` (`+0.221`) — proving uncorrelated particle-scale disorder rather than coherent tank sloshing.

### 3.2 Complete option-elimination matrix (all 12 differences between `locked_without_corner_push` and `m1_099` ruled out)

| Run / Reference | Key difference vs `locked_without_corner_push` | `riemann_dissipation_limiter` | Result (`fastest` / interior RMS) | Eliminates |
| --- | --- | :---: | --- | --- |
| `option_switches/still_without_corner_push_{3..7}` (5 orders) | Locked minus `corner_exact_normal` | **`true`** | `17.46–18.91 mm/s` late mean (`15.69–22.70` end) / `2.85–3.11 mm/s` | Baseline for Cause 2 |
| `still_water/m1_099` (partial to `1.25 s`) | **FP64**, NO density reset, NO `ksum_lattice`, NO density diffusion, NO guard, NO tension floor, WITH inward damping, `shift_wall_tangent_symmetric` | **`true`** | **`18.97 mm/s`** late mean (`20.36` at `1.20 s`) / `2.35 mm/s` | Eliminates **all 12** differing options (reset, diffusion, f32, guard, tension floor, shift mode, inward damping) |
| [M1-099](../../M1-099/NOTES.md) `still_both` vs `still_both_neworder` (`0.50 s`) | `density_rate_from_new_velocity: false` vs `true` | **`true`** | `22.68` vs `23.01 mm/s` | Eliminates `density_rate_from_new_velocity` |
| [M1-100](../../M1-100/NOTES.md) `still_sym` (`0.50 s`) | Same `exact_wall_map` + `shift_wall_tangent_symmetric` | **`false`** (`beta = 1`) | **`4.07 mm/s`** overall (**`0.14 mm/s`** interior, **`0.08 mm/s`** RMS) | **Isolates `riemann_dissipation_limiter`** |
| [M1-001](../../M1-001/NOTES.md) wall-particle tank (`1.50 s`) | No shifting, dummy walls | **`false`** vs **`true`** | **`0.0326 mm/s`** (`beta=1`) vs **`30–50 mm/s`** (limiter) | Confirms same bulk instability independently of wall maps & shifting |

### 3.3 Exact interior SPH force & damping-rate budget (`kernels/wcsph.cu`)

Evaluating the exact fluid-fluid terms of `wcsph_rates_impl` on pure interior particles (`> 3.1 dp` from all walls and the free surface, so wall-map terms are identically zero) at `t = 0.0`, `t = 1.00 s` (just before `damping_end_s`), and `t = 1.50 s` (`1.20 s` for `m1_099`):

| Run & state | `v_rms` [mm/s] | `a_pres_rms` [m/s²] | `gamma_rlim` [s⁻¹] | `gamma_visc` [s⁻¹] | `gamma_total (limited)` [s⁻¹] | `gamma_rfull (beta=1)` [s⁻¹] | Ratio `full / limited` | `shift/dt` [mm/s] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `without_corner_push_3`, `t=0.00 s` | 0.00 | 0.1017 | 0.00 | 0.00 | 0.00 | 0.0 | n/a | 0.000 |
| `without_corner_push_3`, `t=1.00 s` | 1.05 | 0.5859 | 0.39 | 0.33 | **0.72** | **2 220.2** | **3 095x** | 0.018 |
| `without_corner_push_3`, `t=1.50 s` | 2.77 | 0.5393 | 0.99 | 0.37 | **1.36** | **2 497.1** | **1 841x** | 0.061 |
| `m1_099`, `t=0.00 s` | 0.00 | 0.1032 | 0.00 | 0.00 | 0.00 | 0.0 | n/a | 0.000 |
| `m1_099`, `t=1.00 s` | 0.85 | 0.0219 | 0.74 | 0.39 | **1.13** | **2 610.5** | **2 314x** | 0.020 |
| `m1_099`, `t=1.20 s` | 2.24 | 0.0650 | 1.13 | 0.38 | **1.52** | **2 608.8** | **1 719x** | 0.049 |

**Physical mechanism:**
1. In `wcsph_rates_impl`, the Zhang limiter sets `beta = min(3 max(u_L - u_R, 0)/c0, 1)`, making acoustic damping **quadratic** in velocity (`gamma_rlim ∝ v_rms`), with **zero linear damping as `v -> 0`**.
2. In `tank_h40` water (`mu = 0.001 Pa s`, `2,000x` less viscous than `rest_4mm` gear oil), physical laminar viscosity provides only `gamma_visc = 0.33–0.39 s^-1`. Thus total damping at `v_rms ~ 1 mm/s` is **`0.72–1.13 s^-1`** — **`1,719x–3,095x` weaker** than `beta = 1` (`2,220–2,611 s^-1`) and `~20x` weaker than the global relaxation `1/damping_time_s = 20 s^-1` active for `t <= 1.0 s`.
3. Because the SPH pressure gradient uses absolute background pressure `p* ≈ p_0 = rho_0 g (H - z)` (largest in the bottom quarter), any lattice disorder generates a non-conservative force `2 (p_0/rho_0) sum_j V_j grad W_ij != 0` (`a_pres_rms = 0.065 m/s^2` in `m1_099`, `0.54 m/s^2` with density reset in `without_corner_push_3`).
4. The instant global damping (`20 s^-1`) turns off at `t = 1.00 s`, total damping drops `~20x` to `~1 s^-1`, and **`end_rms` jumps `2.27x–2.77x` in all 7 runs** (`still_without_corner_push_{3..7}`: `2.31x, 2.41x, 2.77x, 2.33x, 2.52x`; `locked_without_corner_push`: `2.27x`; `m1_099`: `2.45x`), saturating where quadratic `gamma_rlim` (`~1.0–1.1 s^-1`) balances the disordered-lattice background-pressure forcing at `v_rms ~ 2.5–3.0 mm/s`, `max ~ 15.7–22.7 mm/s`. (Particle shifting is negligible here: `|dr_shift|/dt = 0.02–0.06 mm/s`, `< 2.5 %` of `v_rms`.)

---

## 4. Actionable Minimal Cure Designs for M1-118

No acceptance limit is loosened (`tank_h40` stays `fastest_mm_s <= 9.90454 mm/s` across 5 memory orders).

1. **Cure 1 (Primary — `wall_map_corner_exact_normal`, `84–324 mm/s`):**
   - In `kernels/wall_map.cu` (`wall_map_rates_impl<R>`, both `f64` and `f32`, plus host oracle `wall_rates` in `crates/particlesimulation/src/wall_map.rs`), gate the `corner_exact_normal` branch on the exact closed-form Wendland C2 half-space test:
     ```cuda
     const R s_rel = R(1) - fmin(fmax(w.d / (R)reach, R(0)), R(1));
     const R s_rel2 = s_rel * s_rel;
     const R s_flat = R(0.5) * s_rel2 * s_rel2 * s_rel2 * (R(7) - R(9) * s_rel + R(3) * s_rel2);
     if (corner_exact_normal && size > R(0) && push < R(0) && w.s < R(0.95) * s_flat) { ... }
     ```
   - **Expected effect:** Eliminates 100 % of concave-corner excitation in `tank_h40` and `rest_4mm` (where `S / S_flat = 1.29–2.26`), while keeping `collector_tank` convex-edge protection (`S / S_flat = 0.17–0.55`, `-93.5 %` guard cut in M1-106) and smooth-wall `jet_032` (`cos_theta = 1.0`) bit-identical.

2. **Cure 2 (Secondary — `15.7–22.7 mm/s` residual):**
   - **Step 2a (Single confirmatory GPU diagnostic, ~3 min on A2000, zero code change):** Run `tank_h40` with locked scheme minus `wall_map_corner_exact_normal` and with `riemann_dissipation_limiter: false`. Prediction from `M1-100 still_sym` and `gamma_rfull = 2,500 s^-1`: `fastest_mm_s < 5 mm/s` (`<< 9.9 mm/s`) in all 5 memory orders.
   - **Step 2b (Minimal opt-in fix if `riemann_dissipation_limiter: true` stays on globally):** Add an opt-in linear dissipation floor `beta_min` (e.g. `0.02–0.05`) in `wcsph_rates_impl`:
     `beta = fmin(fmax(R(3) * fmax(du, R(0)) / c0, beta_min), R(1))`
     At `beta_min = 0.02–0.05`, low-speed damping rises from `~1 s^-1` to `~25–125 s^-1` (stronger than the `20 s^-1` global damping, crushing bulk lattice disorder below `9.9 mm/s`) while staying `20x–50x` less dissipative than full `beta = 1`; validate across the full small set (`tank_h40`, `couette_050`, `splash_4mm`, `jet_032`, `dam_5mm`) before any default change.
