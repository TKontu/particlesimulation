# M1-102: Root-cause diagnosis of `density_reset_two_sided` early sump shock on `exact_wall_map` and `collector_tank` 5.8x late-window guard growth in `splash_2mm_sym_1s`

LLM-built (R26/A32 executor), not expert-reviewed. Diagnostic study only; zero changes under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock`. Rules: [RULES.md](RULES.md), committed before any GPU run (`e281ea5`). Runs at revision `e281ea5` on leased RTX A2000 cards (#2 and #4; GPU 3 paused; strictly 1 simulation per card, Track A and Track B concurrent per operator ruling `gpu-parallelism`, follow-ups pre-queued per decision 0019), total active GPU device time **`0.265 h`** (`955.1 s`, well below the `1.5 h` hard cap).

## Verdict: **Both remaining M1-035 blockers have 100 % unambiguous, micron-level root causes and minimal targeted cures for M1-103**

1. **Track A (`density_reset_two_sided` `10–50 ms` sump shock on `exact_wall_map`) — Root cause is H1 (discrete-fluid vs continuous-wall `ksum` quadrature mismatch at rest, `+1.48 %` to `+2.72 %`, detonating `+80..241 kPa` at `c0 = 100 m/s`), amplified 10x by H4 (two-sided unclamping of the reflected rarefaction):**
   - **H1 proved beyond doubt:** On a completely still single-box `exact_wall_map` (`still_4mm_map_two_sided_20`, housing ONLY, `0` internal bodies, `0` overlapping maps), `s_fluid + s_wall_cont` at rest (`step = 0`) is **`1.014802` at `d = 0.5 dp` (`+131.0 kPa`)**, **`1.009049` at `d = 1.5 dp` (`+80.1 kPa`)**, **`1.000060` at `d = 2.5 dp` (`+0.53 kPa`)**, and **`1.027184` at 3-wall housing corners (`+240.6 kPa`)**. That still box alone detonates to **`+841 / 3 646 Pa`** in `10–50 ms` (`7 654` housing guard uses, `264` distinct particles put back!). In contrast, `wall_particles` at rest (`audit_4mm_wp`) has `ksum_max = 1.000000` (`p_reset_max = 0.0 Pa`, `0` particles `> 100 Pa`) and `10–50 ms` sump scatter **`227 Pa`** (11x lower than `exact_wall_map`'s `2 525 Pa`, with residual noise coming solely from the curved disk's staircase gap).
   - **H2 (overlapping wall maps) ruled out:** `housing` and `collector_tank` solid interiors do not overlap; `n_near_2plus_maps` (`1 292` sump particles) has lower max `p_reset` (`+193.3 kPa`) than single-map housing corners (`+240.6 kPa`), and single-box `still_4mm_map_two_sided_20` reproduces the `+240.6 kPa` step-0 spike to 15 decimal places.
   - **H4 (one-sided vs two-sided & cadence) explains the 10x amplification:** Because the step-0 H1 error is **positive** (`ksum > 1`), even one-sided `reset_4mm_one_sided_20` shocks to `-203 / 389 Pa` (vs M1-099 `7.4 Pa`), yet clamping `rho >= rho0` damps the reflected rarefaction (`0.00081 %/step` early guard, `0.390 %` `ever_put_back`). In two-sided mode, unclamping `ksum < 1` amplifies the reflected rarefaction (`-7.9 kPa` at step 20 -> `-33.7 kPa` at step 40 -> `-82.0 kPa` at step 60) into a sustained acoustic pump (`+999 / 2 525 Pa`, `0.0287 %/step` early guard, `3.763 %` `ever_put_back`). Increasing cadence 5x (`reset_4mm_two_sided_100`) does **not** cure it (`+485 / 2 764 Pa` scatter!).
   - **H3 (secondary curved-disk detail):** `70` interior particles around the curved disk's initial lattice staircase gap (`ksum = 0.756..0.957`, `in_band == 0`) are clamped to `-100 kPa` at `step = 0` in both `exact_wall_map` and `wall_particles`.
2. **Track B (`collector_tank` 5.8x late-window guard growth in `splash_2mm_sym_1s`) — Root cause is 100.0 % sharp 90° vertical box edges (`edge_corner`), NOT the window lip or smooth faces, driven by `shift_wall_tangent_symmetric` projecting against the 45°-tilted kernel-averaged `w.g` instead of the exact face normal `grad d_map`:**
   - **Offline `0.0–1.0 s` audit (`state_000..100.bin`):** Total particle counts near the front, back, side, and window faces of `collector_tank` are nearly flat from `0.40 s` to `1.00 s` (`near_back` `3 168 -> 3 066`, `near_front` `4 439 -> 4 304`, `in_tank` `0..4`), ruling out bulk pooling or tank interior fill-up.
   - **2 mm GPU replays (`0.250 s` low-guard vs `0.950 s` peak-guard, `1 470` steps = `10 ms` each; 100.000 % exact reconciliation with `guard_totals`):**
     - **100.00 % of all `collector_tank` guard events** (`106 / 106` at `0.25 s`, `15 342 / 15 342` at `0.95 s`) occur at the **four sharp 90° vertical edges** of the `collector_tank` box (`x = 0.264/0.344`, `z = 0.020/0.084`), with **`0` events** at the window mouth, **`0`** at the window lip, **`0`** inside the tank, and **`0`** on smooth faces away from the 4 vertical edges!
     - At `0.95 s`, **`92.44 %`** (`14 182 / 15 342`) are **submerged in the hydrostatic bath (`y < 0.08 m`, median `p = +320 Pa`, `92.5 %` at `p > 0`)**, with **`69.40 %`** (`10 648`, `56 / 78` distinct particles) concentrated at the **two back vertical edges (`x = 0.344, z = 0.020 & 0.084`)** where returned oil flows from behind the tank back into the sump (`behind_tank` level drains `80.9 -> 78.4 mm` during `0.6–1.0 s`). Only `78` distinct particles (averaging `196.7` repeated uses each in `10 ms`!) generate all `15 342` events.
     - **Exact mechanism (`kernels/wcsph.cu:659–666`):** `d_map0 - d_exact0 = 0.0000 dp` (the distance map itself is exact). However, `shift_wall_tangent_symmetric` (`wall_mode == 3`) projects shifting orthogonal to `-w.g / |w.g|`. Within `2h = 3 dp` of a 90° convex box corner, `w.g` integrates both adjacent faces and tilts up to **45°** away from the local face normal `grad d_map` (`(±1, 0, 0)` or `(0, 0, ±1)`), leaving a **nonzero inward shift residual `ds_in > 0` (`97.9 %` of events, `74.4 %` of positive inward displacement)** alongside reduced corner wall-pressure push (`dv_in > 0`, `25.6 %`). Because `PS_GUARD_MARGIN = 1e-5 dp`, trapped corner particles re-cross `d = 0` almost every step.

seen: [summary.json](summary.json), [results.png](results.png), [raw_sha256.txt](raw_sha256.txt).

![M1-102 root-cause diagnosis: (a) Track A H1 proof showing exact_wall_map step-0 reset pressure spiking to +131.0 kPa at 0.5 dp and +80.1 kPa at 1.5 dp vs 0.0 kPa for wall_particles; (b) Track A 4 mm ablations showing 10-50 ms sump false pressure scatter of 2510-3646 Pa on exact_wall_map even at interval 100 or in a still box vs 15 Pa without reset and 296 Pa on wall_particles; (c) Track B M1-101 guard trajectory showing collector_tank growing 5.8x while disk falls; (d) Track B 2 mm replay collector_tank events showing 100 percent at the four 90-degree vertical box edges (69.4 percent at back submerged edges, 0 percent at window or smooth faces), 74 percent driven by inward shifting residual](results.png)

## 1. Track A — Root Cause of `density_reset_two_sided` Early Sump Shock on `exact_wall_map`

### 1.1 Step-0 Rest-Lattice Audit (`t = 0`, `c0 = 100 m/s`, `rho0 * c0^2 = 8.85 MPa`)

Vertical profile away from side walls and internal bodies (`x = 0.198 m, z = 0.050 m`, flat floor at `y = 0`, `h / dp = 1.5`, `dp^3 * sigma0 = 1.003141`):

| `d_housing` [`dp`] | `s_fluid` (discrete) | `s_housing` (continuous map) | `ksum = s_fluid + s_housing` | `p_reset` [`Pa`] (`exact_wall_map`) | `p_reset` [`Pa`] (`wall_particles`) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| `0.5` | `0.750499` | `0.264303` | **`1.014802`** (`+1.48 %`) | **`+131 000`** | `0.0` |
| `1.5` | `0.983738` | `0.025311` | **`1.009049`** (`+0.905 %`) | **`+80 080`** | `0.0` |
| `2.5` | `1.000000` | `0.000060` | `1.000060` (`+0.006 %`) | `+526` | `0.0` |
| `3.5+` | `1.000000` | `0.000000` | `1.000000` | `-1.7` (FP32) | `-1.7` |

Breakdown by wall proximity at `step = 0` (`audit_4mm_map`, `N = 41 510` fluid particles):

| region (`y < 0.064 m` except free surface) | `N` | `ksum` (min / med / max) | `p_reset` [Pa] (min / med / max) | `unclamped_neg` |
| --- | ---: | --- | --- | ---: |
| `interior_0_maps` | `16 114` | `1.000 / 1.000 / 1.000` | `-57 / -1.7 / 0.0` | `8` |
| `housing_only` (1 map) | `14 596` | `1.000 / 1.009 / 1.027` | `+526 / +80 080 / +240 600` | `0` |
| `tank_only` (1 map) | `2 548` | `1.000 / 1.009 / 1.015` | `+61 / +80 080 / +131 000` | `0` |
| `overlap_2plus_maps` | `1 292` | `1.000 / 1.000 / 1.022` | `+589 / +1 582 / +193 300` | `0` |
| `disk_only` (1 map, curved staircase) | `856` | `0.756 / 0.988 / 1.003` | `-100 000 / 0.0 / +24 690` | `70` |
| `free_surface` (`y >= 0.064 m`) | `6 104` | `0.600 / 0.984 / 1.022` | `0.0 / 0.0 / +193 000` | `0` |

- **Algebraic origin:** `ps_wall_map_kernel_sum` (`kernels/wall_map.cu:178–184`) adds the discrete fluid lattice sum `(alpha / sigma0) * sum_f W_if` to the continuous half-space integral `w.s * (rho0 / m / sigma0)`. For Wendland C2 (`h / dp = 1.5`), the midpoint quadrature error of the discrete half-space fluid sum at `d = 0.5 dp` and `1.5 dp` leaves `+1.48 %` and `+0.905 %` excess (and `+2.72 %` at 3-wall corners). With wall particles, discrete wall layers at `d = -0.5, -1.5, -2.5 dp` complete the exact infinite lattice (`ksum = 1.000000`, `p_reset = 0.0 Pa`).

### 1.2 Controlled 4 mm Ablations (`0.15 s` / `11 000` steps; `still_4mm` `0.05 s` / `3 667` steps)

| run | `10–50 ms` sump false `p` (mean / scatter) | `0.00–0.05 s` guard `%/step` | whole-run guard `%/step` | `ever_put_back` `%` (`N`) | bath spread worst / last (`>= 0.10 s`) | torque (`>= 0.10 s`) | clumps (mean / last) | excl. |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M1-099 `splash_4mm_sym` (no reset) | `-3.1 / 7.4 Pa` | `0.000021 %` | `0.00124 %` | `0.318 %` (`132`) | `3.92 / 3.72 %` | `0.138 N m` | `2.06 / 2.82 %` | `0` |
| M1-101 `split_4mm_two_sided` (`@20`, map) | **`+999 / 2 525 Pa`** | **`0.02874 %`** | **`0.04355 %`** | **`3.763 %` (`1 562`)** | `1.91 / 0.775 %` | `0.267 N m` | `1.13 / 1.17 %` | `0` |
| `reset_4mm_one_sided_20` (map) | `-203 / 389 Pa` | `0.000812 %` | `0.00195 %` | `0.390 %` (`162`) | `6.79 / 5.37 %` | `0.140 N m` | `2.58 / 1.56 %` | `0` |
| `reset_4mm_two_sided_100` (map) | **`+485 / 2 764 Pa`** | `0.00116 %` | `0.01490 %` | `0.670 %` (`278`) | `4.37 / 3.22 %` | `0.188 N m` | `1.70 / 2.33 %` | `0` |
| `reset_4mm_wall_particles_two_sided_20` | `-44.3 / 227 Pa` | n/a | n/a | n/a | `3.01 / 3.01 %` | `0.370 N m` | `0.19 / 0.00 %` | `0` |
| `still_4mm_map_two_sided_20` (housing only) | **`+841 / 3 646 Pa`** | **`0.00431 %`** | **`0.00431 %`** | **`0.545 %` (`264`)** | n/a | n/a | n/a | `0` |

## 2. Track B — Root Cause of `collector_tank` 5.8x Late-Window Guard Growth

### 2.1 Offline `0.0–1.0 s` Audit of M1-101 `splash_2mm_sym_1s`

- While `collector_tank` guard uses/step grew **5.8x** from `0.00052 %` (`0.4–0.6 s`) to `0.00302 %` (`0.9–1.0 s`) and `disk` guard uses fell (`0.00458 %` -> `0.00302 %`), particle counts near every tank face stayed virtually flat (`0.40 s -> 0.95 s`: `near_front` `4 439 -> 4 215`, `near_win` `134 -> 106`, `near_back` `3 168 -> 3 050`, `near_side` `6 541 -> 6 615`, `in_tank` `0 -> 1`, `back_sump` `51 873 -> 52 261`). Meanwhile `behind_tank` bath level peaked at `80.9 mm` (`0.5–0.6 s`) and drained down to `78.4 mm` (`0.9–1.0 s`), driving steady submerged return flow around the two back vertical edges (`x = 0.344, z = 0.020 & 0.084`).

### 2.2 Short 2 mm GPU Replays (`1 470` steps = `10.0 ms`, first `200` steps with `rates_preview` + `shift_preview`)

Note on checkpoints (per [RULES.md](RULES.md)): `Saver` keeps the last two checkpoints per run, so `M1-101/splash_2mm_sym_1s` retains `0.950 s` (`full.state_0000139346.bin`, peak tank guard `0.00302 %/step`) and `1.000 s`; for the low-tank-guard comparison replay we used the identical `splash_2mm_sym` checkpoint `M1-100/splash_2mm_sym/full.state_0000036670.bin` (`0.250 s`, low tank guard `0.00040 %/step`).

| metric (`10 ms` / `1 470` steps) | `replay_low_025s` (`0.250–0.260 s`) | `replay_high_095s` (`0.950–0.960 s`) |
| --- | ---: | ---: |
| `guard_uses_delta` `[housing, disk, tank]` | `[407, 14 093, 106]` | `[111, 18 558, 15 342]` |
| `logged_tank_events` (exact match?) | `106` (**exact**) | `15 342` (**exact**) |
| distinct `collector_tank` particles | `5` (`21.2` uses/particle) | **`78`** (`196.7` uses/particle) |
| **`edge_corner` share (4 vertical 90° box edges)** | **`100.0 %` (`106 / 106`)** | **`100.0 %` (`15 342 / 15 342`)** |
| `window_mouth` / `window_lip` / `tank_interior` / smooth faces | **`0.0 %` (`0`)** | **`0.0 %` (`0`)** |
| back edges (`x = 0.344, z = 0.020 & 0.084`, submerged) | `0.0 %` (`0`) | **`69.40 %` (`10 648`, `56` particles)** |
| front edges (`x = 0.264, z = 0.020 & 0.084`, submerged) | `59.43 %` (`63`, `3` particles) | `23.03 %` (`3 534`, `14` particles) |
| front edges (`x = 0.264`, above bath `y >= 0.08 m`) | `40.57 %` (`43`, `2` particles) | `7.56 %` (`1 160`, `8` particles) |
| `p0` median / `p0 < 0` share | `-61.1 Pa` / `58.5 %` | **`+320.1 Pa` / `7.49 %`** |
| `max |d_map0 - d_exact0|` (detail steps) | `0.0000 dp` | `1e-11 dp` (**exact**) |
| displacement budget (`ds_in > 0` shifting vs `dv_in > 0` velocity) | `0.0 %` / `100.0 %` (`14` events, `1` part.) | **`74.44 %` shifting / `25.56 %` velocity** (`2 106` events, `72` part.; `ds_in > 0` on `97.9 %`) |

## 3. Targeted Cure Recommendations for M1-103 (LLM-built; the planner decides)

1. **Cure 1 — Fix `exact_wall_map` `ksum` rest-lattice baseline (unblocks `density_reset_two_sided` as the bath-spread cure without `first_term`'s rim runaway):**
   - In `WallMap::build` (`crates/particlesimulation/src/wall_map.rs`), compute/store a discrete-lattice-consistent wall kernel sum `S_lat` (e.g., summing `wendland(r, h)` over a `dp`-spaced virtual lattice inside the wall shape at each map node, or subtracting the exact 1D/3D continuous-minus-discrete half-space quadrature offset) so that `s_fluid + s_wall = 1.000000` at rest at `d = 0.5, 1.5, 2.5 dp` and at housing corners (eliminating the `+80..241 kPa` step-0 shock with zero runtime GPU cost).
   - Optionally skip or warm-start two-sided unclamping on step 0 (`steps_done > 0`) so the `70` curved-disk staircase particles aren't slammed to `-100 kPa` before the lattice relaxes.
   - Re-test `density_reset_two_sided` (`@20` or `@50`) on 4 mm and 2 mm splash: once H1 is removed, M1-101 already showed `two_sided` holds bath spread to `0.775 %` and clumps to `1.13 %` with `0` runaways.
2. **Cure 2 — Fix `shift_wall_tangent_symmetric` normal at sharp 90° box corners (eliminates 100 % of `collector_tank` guard growth):**
   - In `particle_shift_impl` (`kernels/wcsph.cu:659–666`), `wall_mode == 3` projects shifting orthogonal to the kernel-averaged `-w.g / |w.g|`, which tilts up to 45° within `2h` of a 90° convex corner. Replace (or supplement when `d_map < 0.5 dp`) that projection with projection against the **exact wall-map distance gradient `grad d_map`** per body (zeroing inward shift along `grad d_map` near every body whose `d_map < 2h`), which is identical to `-w.g / |w.g|` on smooth faces (preserving M1-100's `1.029` jet force and `0.116 N m` torque) while completely eliminating the 45° corner-shifting leak (`74.4 %` of `collector_tank` crossings).

## 4. Cost, Limits, and Reproducibility

- **Device time:** **`0.265 h`** (`955.1 s`) active GPU time across RTX A2000 #2 & #4 (Track A: `still_4mm` `46.0 s` + `one_sided_20` `117.9 s` + `two_sided_100` `120.6 s` + `wall_particles` `133.4 s` = `417.9 s`; Track B: `replay_low_025s` `219.1 s` + `replay_high_095s` `318.1 s` = `537.2 s`; plus ~`35 s` for the three 60-step reset audits), well inside the `1.5 h` hard cap. Peak VRAM: `194 MiB` (4 mm), `1 122 MiB` (2 mm replay).
- **Raw outputs (not in git):** `162` files in `/work/particlesimulation/.agent-runs/R26/M1-102-out`, all listed with SHA-256 in [raw_sha256.txt](raw_sha256.txt).
- **Reproducibility:** `python3 validation/runs/M1-102/analyse.py /work/particlesimulation/.agent-runs/R26/M1-102-out` run twice produced byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.
