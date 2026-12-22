# Cause of `splash_4mm` +13.2% torque rise, 25x scatter collapse, and film end-of-run survival under `monaghan_central` (M1-118 step 3, R26/A83)

LLM-built (R26/A83 executor), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md)
(committed at `51a6afa` before any GPU run). Follow-up to
[central_set_result](../central_set_result/NOTES.md) (exit 11 `cannot be told`).
All numbers are reproduced deterministically by [analyse.py](analyse.py) in
[summary.json](summary.json) (5/5 unit tests pass in [test_analyse.py](test_analyse.py)).

## Executive summary

Both `cannot be told` results of `central_set` are now quantitatively explained:

1. **Part 1 — `splash_4mm` +13.2% torque rise (`+14.49%` spike-free) and 25x scatter collapse:**
   - **Why torque rises above the +7.6% desk-study bound:** Direct evaluation of the exact
     `morris` and `monaghan_central` wall-map viscous torque formulas on the *same* archived
     `0.15 s` particle states matches the GPU solver's recorded torque to within **0.11%**
     (`morris`) and **1.13%** (`monaghan_central`). The direct formula jump at fixed particle state
     is **+26.90%**, NOT +7.6%, and is **partially offset by negative (self-limiting) flow
     feedback of -12.48%**, giving a net viscous shift of **+14.42%**:
     - **+5.68%** from restoring the missing angular-momentum term (`-4 mu omega x G / rho`),
       within the `shear_torque` desk-study bound (`<= +7.6%`);
     - **+1.75%** from taking the friction moment at the particle centre (`r_n`) rather than the
       wall surface (`r_surf`);
     - **+14.34%** from the **first-layer `5 K_tt / L` excess on an under-resolved boundary
       layer**: at `d = 0.25..0.50 dp`, `5 K_tt / L = 1.441..1.222`. In a resolved 3-layer linear
       shear flow (`couette_050`), that first-layer excess cancels against the `-15%..-85%`
       deficit at `d = 1.0..2.5 dp`. In `splash_4mm` (`dp = 4 mm`), the rim boundary layer is ~1
       spacing thick and nearly all slip (`~4.8 m/s`) sits in `d < 0.75 dp`, so no cancellation
       occurs;
     - **+5.12%** from **`dp/2` wall-map trilinear grid interpolation convexity bias**: `K_tt(d)`
       is steeper/more convex than `L(d)`, so linear interpolation on the `2 mm` grid overestimates
       `K_tt` by up to `+15.3%` at `d = 0.75 dp` vs `+6.1%` for `L`.
     - **-12.48% negative flow feedback**: stronger rim drag accelerates rim oil slightly more
       (`mean_vt_rim`: `2.72 -> 2.78 m/s`) and sheds more particles off the rim (`near_rim`:
       `589.3 -> 513.7`, `-12.8%`; `near_end`: `1079.2 -> 1167.0`, `+8.1%`).
   - **Why memory-order scatter collapses 25x (`1.228% -> 0.055%`):**
     - The entire `2.26%` bimodal split in `morris` (`without_1,2,5` at `0.1414 N m` vs
       `without_3,4,6` at `0.1446 N m`, also seen in `drift_draws`) comes from **one single sampled
       step (`t = 0.12749 s`, step 9350, 1 of 73 samples in `[0.10, 0.15]`)**: a single-step
       `wall_map_guard` / corner-impact spike (`|F| ~ 9.3 N`, `M_z = 0.373..0.393 N m` vs baseline
       `0.1418 N m`) lands on the sampled 50th step in `without_3,4,6` and misses it by 1 step in
       `without_1,2,5`.
     - Excluding that single aliased sample, all 6 `morris` runs collapse to
       `0.14136 ± 0.00003 N m` (**CV = `0.022%`**, tighter than `monaghan_central`'s `0.055%`),
       and the true spike-free torque shift is **+14.49%** (95% CI **+14.42% to +14.55%**).
     - `monaghan_central` has zero such spikes in `[0.10, 0.15]` and **3.0x smaller** disk
       `wall_map_guard` torque impulse (`0.000086` vs `0.000262 N m s`), consistent with its
       `5 K_nn / L = 2.1..3.3x` stronger normal wall damping slowing approaching particles before
       hard wall penetration.

2. **Part 2 — `film_thin` and `film_roll` end-of-run survival (controlled RTX A2000 ablation):**
   - **Pre-committed ablation verdict: `viscosity_form_alone` (zero `dt` effect).**
   - **`film_thin` control (`dt` identical at `1.485e-4 s`, acoustic-limited):**
     `film_thin_morris_cfl005` reproduces `film_thin_without` **bit-for-bit** (`first_off = 0.7921 s`,
     `101` thrown off, `88` lost, speed-guard stop at `1.1062 s`). Under `monaghan_central`,
     `5 K_nn / L = 2.3..2.6x` normal wall damping at `d ~ 0.35..0.50 dp` prevents the single-layer
     film from detaching (`0` thrown off, `0` lost, `max_speed = 0.127 m/s`). The `+130.8%` torque
     error is **not** created by `monaghan_central`: both forms exhibit the same rising-side
     weight-moment pile-up (`W_mom` climbs from `0.045` to `0.073` by `0.63 s` in `morris` and
     `0.090` by `1.10 s` even after losing 88 particles); `monaghan_central` merely survives into
     the `1.0..1.25 s` averaging window to record it.
   - **`film_roll` `dt` ablation (`dt` reduced from `1.856e-5 s` to `1.406e-5 s`, matching
     `film_roll_with`):** `film_roll_morris_cfl005` detaches at `t_off = 0.4308 s` vs `0.4304 s`
     for `film_roll_without` (**+0.10%**, `dt_log_delay_fraction = 0.0013`) and stops on the
     `3.0 m/s` speed guard at `0.7699 s` vs `0.7713 s` (**-0.18%**). Smaller `dt` accounts for
     **0.1%** of the `2.16x` detachment delay (`0.4304 s -> 0.9303 s`); **99.9%** is the
     `monaghan_central` viscosity form (stronger normal wall damping + bulk/dilatational viscosity
     slowing suction-driven detachment).
   - **Why `film_roll_with` reaches `1.25 s`:** Once drops detach at `0.9303 s`, they accelerate in
     nearly undamped free fall at **`dv/dt = 9.36 m/s^2` (`95.4%` of `g`)**, vs `9.60 m/s^2`
     (`97.8%` of `g`) in `morris`. Adding `morris`'s fall time to the speed guard (`0.3409 s`)
     projects a speed-guard stop at **`1.271 s`** — just `0.02 s` past `t_end = 1.25 s`.
     `film_roll_with` (`max_speed = 2.506 m/s` at `1.25 s`) simply ran out of simulation time before
     hitting `3.0 m/s`.

---

## Part 1: `splash_4mm` detailed evidence (archived data, zero GPU)

### 1.1 Torque time history and single-sample aliasing spike (`t = 0.12749 s`)

| window (s) | `morris` mean (N m) | `morris` CV | `central` mean (N m) | `central` CV | shift (95% CI) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `0.005..0.020` | 0.02519 | 0.000% | 0.02525 | 0.000% | +0.27% (+0.27 to +0.27%) |
| `0.020..0.050` | 0.05273 | 0.000% | 0.05506 | 0.000% | +4.40% (+4.40 to +4.40%) |
| `0.050..0.080` | 0.10084 | 0.000% | 0.11159 | 0.000% | +10.66% (+10.66 to +10.66%) |
| `0.080..0.100` | 0.15455 | 0.020% | 0.17604 | 0.013% | +13.90% (+13.88 to +13.92%) |
| `0.100..0.110` | 0.13883 | 0.015% | 0.16454 | 0.043% | +18.52% (+18.46 to +18.58%) |
| `0.110..0.120` | 0.14243 | 0.026% | 0.16534 | 0.142% | +16.08% (+15.91 to +16.26%) |
| `0.120..0.130` | 0.15099 | **6.145%** | 0.16132 | 0.075% | +6.84% (+0.39 to +13.29%) |
| `0.130..0.140` | 0.14170 | 0.038% | 0.15724 | 0.117% | +10.96% (+10.82 to +11.10%) |
| `0.140..0.150` | 0.14143 | 0.077% | 0.16038 | 0.198% | +13.40% (+13.16 to +13.63%) |
| **Ramp `0.005..0.100`** | **0.08484** | **0.008%** | **0.09348** | **0.005%** | **+10.17% (+10.16 to +10.18%)** |
| **Steady `0.100..0.150`** | **0.14297** | **1.228%** | **0.16177** | **0.055%** | **+13.15% (+11.86 to +14.44%)** |
| **Steady excl. `0.12749 s`** | **0.14136** | **0.022%** | **0.16184** | **0.052%** | **+14.49% (+14.42 to +14.55%)** |

At `t = 0.127486 s` (step 9350), `without_3`, `without_4`, and `without_6` record a single-sample
force/torque spike (`|F| = 9.31..9.72 N`, `M_z = 0.3726..0.3932 N m`), whereas `without_1`,
`without_2`, and `without_5` record normal values (`|F| = 0.20..0.31 N`, `M_z = 0.1417..0.1419 N m`).
Averaged over 73 steady samples, `+0.232 N m / 73 = +0.00318 N m` (`+2.25%`), reproducing the
bimodal split exactly.

### 1.2 Flow-field differences at `0.05, 0.10, 0.15 s` (6-order averages)

| metric | `0.05 s` (`morris` / `central`) | `0.10 s` (`morris` / `central`) | `0.15 s` (`morris` / `central`) |
| --- | ---: | ---: | ---: |
| `near_total` (`dist < 2h`) | 1462 / 1464 | 1762 / 1812 | 2151.7 / 2187.5 |
| `near_rim` | 596 / 594 | 606 / 621 | 589.3 / **513.7** (-12.8%) |
| `near_end` | 424 / 420 | 694 / 730 | 1079.2 / **1167.0** (+8.1%) |
| `rim_angular_cover` | 0.333 / 0.333 | 0.694 / 0.750 | 1.000 / 1.000 |
| `rim_film_thick_mm` (`y > 76 mm`) | 2.64 / 2.69 | 3.31 / 3.66 | 5.40 / **7.03** (+30.1%) |
| `mean_vt_rim` (m/s) | 0.431 / 0.456 | 1.499 / 1.640 | 2.719 / 2.777 |
| `wall_shear_rate` (`s^-1`, inner `0.75 dp`) | 1570 / 1522 | 2658 / 2480 | 2318 / 2222 (-4.1%) |
| `bath_y_p95_mm` (`x < 50 mm`) | 73.81 / 73.80 | 72.76 / 72.70 | 71.02 / 71.78 |
| `close_to_wall` (`d < 0.25 dp`) | 12.0 / 18.0 | 43.0 / 28.7 | 36.5 / **22.5** (-38.4%) |
| `airborne` (`y > 140 mm`) | 0 / 0 | 118 / 130 | 659.8 / 630.2 |

Oil collected at the window is `0.00 mL` in all 12 runs (`outside_the_bath_at_end = 0.00 mL`).
Disk `wall_map_guard` uses rise slightly (`713.0 -> 840.8`), while disk guard torque impulse drops
3.0x (`0.000262 -> 0.000086 N m s`).

![Mid-plane 2D particle slices of splash_4mm at t = 0.15 s: locked morris (left) vs monaghan_central (right)](slices_splash_compare.png)

### 1.3 Direct formula change vs flow feedback on archived `0.15 s` states

Grid-interpolated wall-map evaluation (`step = dp/2 = 2 mm`) matches recorded torque at `t = 0.150 s`
to **+0.11%** (`0.13917` vs `0.13901 N m` for `without_1`) and **-1.13%** (`0.15924` vs `0.16106 N m`
for `with_1`). Relative to `T_morris(state_without) = 0.13917 N m`:

| component | contribution |
| --- | ---: |
| 1. Missing angular-momentum term (`-4 mu omega x G / rho`) | **+5.68%** |
| 2. Friction moment arm (`r_n` vs `r_surf`) | **+1.75%** |
| 3. Exact-ray first-layer `5 K_tt / L` excess (under-resolved rim BL) | **+14.34%** |
| 4. `dp/2` grid trilinear interpolation convexity bias (`K_tt` vs `L`) | **+5.12%** |
| **Direct formula shift total (fixed `state_without`)** | **+26.90%** |
| **Flow-field feedback (`state_with` vs `state_without` under `central`)** | **-12.48%** |
| **Net viscous torque shift (`T_central(with)` vs `T_morris(without)`)** | **+14.42%** |

### 1.4 Flat-wall anisotropy and `dp/2` grid interpolation bias (`h = 1.5 dp`)

| `d / dp` | `5 K_tt / L` | `5 K_nn / L` | `K_nn / K_tt` | `L_lin / L_exact` | `Ktt_lin / Ktt_exact` |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.25 | 1.441 | 2.119 | 1.47 | 1.018 | 1.069 |
| 0.50 | 1.222 | 2.555 | 2.09 | 1.000 | 1.000 |
| 0.75 | 1.026 | 2.948 | 2.87 | 1.061 | 1.153 |
| 1.00 | 0.853 | 3.294 | 3.86 | 1.000 | 1.000 |
| 1.50 | 0.565 | 3.871 | 6.85 | 1.000 | 1.000 |
| 2.00 | 0.337 | 4.327 | 12.85 | 1.000 | 1.000 |

---

## Part 2: `film_thin` and `film_roll` ablation results (RTX A2000)

Controlled ablation ran on RTX A2000 GPU 2 (`gq` lease `6b5f14ab4a`, 12 m 8 s, 0.2 GB VRAM) with
the exact archived `central_set` binary (`2ca19a5dcc728768ce3f832c75f10c928419ae7c`,
`program` SHA-256 `4daaf953...`).

| run | form | `viscous_cfl` | `dt` (s) | steps | `t_end` (s) | `first_off` (s) | `thrown_off` / `lost` | `max_v` (m/s) | `dv/dt / g` | torque err |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `film_thin_without` | `morris` | 0.125 | `1.485e-4` | 7,449 | 1.1062 (guard) | 0.7921 | 101 / 88 | 2.997 | 0.990 | — |
| `film_thin_morris_cfl005` | `morris` | 0.05 | `1.485e-4` | 7,449 | 1.1062 (guard) | 0.7921 | 101 / 88 | 2.997 | 0.990 | — |
| `film_thin_with` | `central` | 0.05 | `1.485e-4` | 8,417 | 1.2500 (end) | none | 0 / 0 | 0.127 | — | +130.8% |
| `film_roll_without` | `morris` | 0.125 | `1.856e-5` | 41,550 | 0.7713 (guard) | 0.4304 | 12,647 / 10,719 | 2.992 | 0.978 | — |
| `film_roll_morris_cfl005` | `morris` | 0.05 | `1.406e-5` | 54,750 | 0.7699 (guard) | 0.4308 | 12,273 / 10,497 | 2.998 | 0.984 | — |
| `film_roll_with` | `central` | 0.05 | `1.406e-5` | 88,889 | 1.2500 (end) | 0.9303 | 795 / 678 | 2.506 | 0.954 | -11.85% |

![2D last-layer particle slices for film_thin (top) and film_roll (bottom) across morris default, morris viscous_cfl=0.05, and monaghan_central](slices_film_compare.png)

---

## Recommendations

1. **For `monaghan_central` adoption:**
   - The `+13.2%` (`+14.49%` spike-free) `splash_4mm` torque rise is **not a solver bug**, nor an
     unexplained flow instability. It is the direct, predictable consequence of `monaghan_central`'s
     anisotropic wall-friction tensor `5 K_tt / L = 1.22..1.44` (plus `+5.1%` `dp/2` grid
     interpolation bias) on a coarse, 1-spacing-thick boundary layer (`dp = 4 mm`), together with
     restoring the `+5.7%` missing angular momentum.
   - **Action before making `monaghan_central` default:**
     1. Fix `body_loads` torque averaging in `splash_4mm` (or accumulate step-averaged torque rather
        than instantaneous 50-step snapshots) so single-step guard spikes like `t = 0.12749 s` cannot
        create artificial `2.3%` bimodal scatter in `morris` or future runs.
     2. Check `splash` torque shift at finer resolution (`2 mm`, where the boundary layer spans
        2+ spacings and the first-layer `5 K_tt / L` excess partially cancels) or consider
        normalizing the wall-map tangential friction factor / improving `K_tt` interpolation near the
        wall if coarse-resolution wall drag accuracy is required.
     3. Accept that `monaghan_central` is physically superior in angular-momentum conservation and
        guard-impulse smoothness, and should be evaluated against an **experimental** or
        grid-converged torque reference rather than `morris` at `4 mm`.
2. **For `film_thin` and `film_roll` follow-up:**
   - Do **not** treat `monaghan_central` reaching `t = 1.25 s` as a cure for film detachment:
     `film_roll_with` still sheds oil at `0.930 s` and falls at `95.4% g` (projected guard stop
     `1.271 s`), and `film_thin`'s `+130.8%` torque error reflects single-layer rising-side oil
     pile-up already present under `morris`.
   - Keep the suction-collapse fix (`M1-118` step 4, density diffusion / Riemann pressure jump at
     free surfaces) as the true root-cause fix for film detachment.

## Raw outputs and reproducibility

- Archived `central_set` inputs (read-only):
  `/work/particlesimulation-data/validation/runs/M1-118/central_set/run1`
- Controlled ablation raw outputs:
  `/work/particlesimulation-data/validation/runs/M1-118/central_torque_cause/run1`
  - `film_thin_morris_cfl005/record.json`: SHA-256
    `e3d66c7d44c032f01dc42d126369875c74022b8d3d0428732b612020f3e36ea6`
  - `film_roll_morris_cfl005/record.json`: SHA-256
    `a922ab9a52bfc69d26d4c62f8a397b1eeb2c1b99640b9c781f3cbca9301d9143`
- Reproduce everything:
  ```sh
  python3 validation/runs/M1-118/central_torque_cause/test_analyse.py
  python3 validation/runs/M1-118/central_torque_cause/analyse.py --render-slices
  ```
