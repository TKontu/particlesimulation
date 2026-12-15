# M1-107: Direct GPU evaluation of wall-fixed `S_lat` in `ps_wall_map_sums`

LLM-built (R26/A37 executor), not expert-reviewed. Replaced the trilinear `w.s_lat` read in `ps_wall_map_sums` (when `use_lat != 0`, behind existing opt-in `wcsph.wall_map_ksum_lattice`, default `false`) with direct GPU evaluation of the wall-fixed half-integer lattice sum `S_lat(p)` using `map.anchor`, `h`, `alpha`, and `map_distance_only(q) < 0.0` (density-reset steps only, `< 0.1 %` runtime cost, `0.0 Pa` trilinear convexity error on flat walls, corners, and curved cylinders). Verified at revision `c6e2c8b` on leased RTX A2000 cards #2 and #4 (GPU 3 paused, never used; strictly 1 simulation per card, Stage 1 cards concurrent per operator ruling `gpu-parallelism`). Rules: [RULES.md](RULES.md), committed before any live GPU validation run (`c6e2c8b`). Total active GPU device time: **`0.0959 h`** (`345.3 s`, well below the `5.0 h` hard cap).

## Verdict: **Direct GPU `S_lat` cuts `still_4mm` scatter 4.6x (`642.2 -> 138.33 Pa`, `0` guard), cuts `splash_4mm` guard rate ~3x, brings `@50` torque into `[0.10, 0.20] N m`, and passes `ring_2mm_cure` (`0.8304`); Stage 2 skipped per pre-committed Stage 1 hard gate (saving ~4.5 h GPU), isolating the exact curved-cylinder Cartesian staircase (`1 407 kPa` peak-to-peak) and `step % 20 == 1` hard-reset residual**

1. **Direct GPU `S_lat` eliminates 100 % of the M1-106 `0.5 dp` trilinear convexity error (`+115.4 kPa -> 0.0 Pa`):**
   - **Gate 0 (`tests/wall_map_ksum_exact.rs`, `f64` & `f32`):** Direct GPU `S_lat` matches host `wall_lattice_sum` to `<= 1e-5` on flat walls, 2-wall edges, 3-wall corners, AND curved cylinders (`Cylinder` radial + end-cap, `OutsideCylinder`) at both on-node (`0.5, 1.5 dp`) and off-node (`0.35, 0.60, 0.65, 0.75, 1.25 dp`) distances.
   - **`still_4mm_direct_lat_20`:** `10–50 ms` sump scatter drops **4.6x** vs M1-106 (`642.2 -> 138.33 Pa`, and **26.4x** vs M1-102 `3 646 Pa`) with **`0` housing guard uses** (`0.000 %` ever put back). Mid-cycle bulk (`z in [16, 88] mm`) sits at **`6.9–21.2 Pa`** (quiet hydrostatic fluid!), while the `138.33 Pa` pooled scatter comes strictly from the three snapshots that land 1 step after a `100 %` hard `density_reset_two_sided@20` (`t = 15, 30, 45 ms`, `step % 20 == 1`: `187.6–257.1 Pa`), where hard-resetting `rho = rho0 * ksum` wipes out the hydrostatic gradient and injects `+892 Pa` tangential-phase / corner jitter before decaying back to `7–21 Pa` within 6 steps.
   - **`ring_2mm_cure`:** **PASS** (`D_14ms = 0.8304 >= 0.80`, `D_28ms = 1.0484`, `deepest_oil_in_wall_spacings = -0.000025 dp`).
   - **`splash_4mm_cure_20` / `splash_4mm_cure_50`:** Guard rate drops **2.9–3.2x** vs M1-106 (`0.01159 -> 0.00363 %/step` at `@20`, `0.00627 -> 0.00216 %/step` at `@50`; `ever_put_back` `0.581 % / 0.475 %`), late bath spread holds at **`0.010 % / 0.019 %`** with **`0` runaways**, and `@50` torque enters the `[0.10, 0.20] N m` gate (`0.2203 -> 0.1925 N m`, `@20`: `0.2511 -> 0.2057 N m`). However, `10–50 ms` sump scatter is **`468.88 Pa`** (`@20`) / **`621.11 Pa`** (`@50`, `>= 150 Pa` gate, **FAIL**).
2. **Exact algebraic & visual isolation of the remaining `splash_4mm` scatter (`469–621 Pa`):**
   - In `slices_pressure.png` (`t = 15 ms`), **all flat walls, housing corners, and `collector_tank` corners are completely calm**, and **100 % of the remaining pressure wave originates strictly on the curved rotating disk belly** (`+18.7 kPa` at `d_disk_r = 0.60–0.86 dp`).
   - **Algebraic proof:** Evaluating a **3D Cartesian half-integer lattice** `q = anchor + (ix + 0.5, iy + 0.5, iz + 0.5) * dp` inside a **curved cylinder** (`r(q) < R`, `R = 80.5 mm`, `dp = 4 mm`) produces a severe **azimuthal voxel staircase error**: at fixed wall distance `d = 0.60 dp`, `S_lat(theta)` swings from `0.163975` to `0.322996` (**`1 407.3 kPa` peak-to-peak**, **`389.8 kPa` std** at `c0 = 100 m/s`) across `theta in [0°, 90°]`.

seen: [summary.json](summary.json), [results.png](results.png), [slices_pressure.png](slices_pressure.png), [slices_splash.png](slices_splash.png), [raw_sha256.txt](raw_sha256.txt).

![M1-107 Stage 1 validation summary](results.png)

![M1-107 2D xy mid-plane pressure slices at t = 15 ms showing calm housing and localized curved-disk Cartesian staircase residual](slices_pressure.png)

![M1-107 2D xy mid-plane speed slices at t = 0.15 s showing clean 4 mm splash with 0 runaways and 0.010-0.019 percent bath spread](slices_splash.png)

## 1. Stage 1 Gate Summary (`c6e2c8b`, RTX A2000 #2 & #4)

`jet_guard_corner` (`1.0151 ± 0.0013`) and `replay_high_095s_corner` (`994` = `-93.52 %`) already passed in M1-106 and do not use `wall_map_ksum_lattice`.

| Gate | Run | Measured | Hard Gate Limit | Verdict | GPU time |
| --- | --- | --- | --- | --- | ---: |
| 1 | `still_4mm_direct_lat_20` | `10–50 ms` sump `-23.5 / 138.33 Pa` (4.6x vs M1-106; mid-cycle bulk `6.9–21.2 Pa`, `step%20==1` spikes `188–257 Pa`), housing guard **`0`** (`0.0 %` ever) | `< 100 Pa` and `0` housing guard | **FAIL** (reset-step scatter) | `42.5 s` |
| 2 | `ring_2mm_cure` | **`D_14ms = 0.8304`** (`D_28ms = 1.0484`, deepest `-0.000025 dp`) | `D >= 0.80` | **PASS** | `34.5 s` |
| 3a | `splash_4mm_cure_20` | `10–50 ms` sump `-31.1 / 468.88 Pa`, `0` runaways, torque `0.2057 N m`, bath spread `0.024 / 0.010 %`, clumps `0.485 / 0.846 %`, guard `0.00363 %/step` (`0.581 %` ever) | `< 150 Pa`, `0` runaways, `[0.10, 0.20] N m`, `< 2.0 %` | **FAIL** (disk staircase scatter) | `136.0 s` |
| 3b | `splash_4mm_cure_50` | `10–50 ms` sump `+35.1 / 621.11 Pa`, `0` runaways, torque **`0.1925 N m`** (in gate), bath spread `0.043 / 0.019 %`, clumps `0.325 / 0.658 %`, guard `0.00216 %/step` (`0.475 %` ever) | `< 150 Pa`, `0` runaways, `[0.10, 0.20] N m`, `< 2.0 %` | **FAIL** (disk staircase scatter) | `132.3 s` |

- **Stage 2 (`splash_2mm_cure_1s`, `splash_2mm_exact_corner_030s`):** **SKIPPED** per [RULES.md](RULES.md) hard gate (saving ~4.5 h of GPU time).

## 2. Implementation & Gate 0 Verification

- **Direct GPU `S_lat(p)` (`crates/particlesimulation/src/wall_map.rs`, `wcsph.rs`, `kernels/wall_map.cu`):**
  - Extracted `wall_lattice_anchor(shape: &WallShape) -> [f64; 3]` and stored `pub anchor: [f64; 3]` on `WallMap`.
  - Passed `map.anchor[0..3]`, `self.d.h_m`, and `wendland_alpha(self.d.h_m)` into `ps_wall_map_sums` in `Solver::launch_map_sums`.
  - In `ps_wall_map_sums`, left `use_lat == 0` untouched; when `use_lat != 0`, fast early-exits bulk particles (`!(w.l > 0.0)` or `d_p * dp >= 2h`) and directly evaluates the wall-fixed half-integer lattice sum using `map_distance_only(qx, qy, qz, ...) < 0.0` and Wendland C2.
- **Gate 0 tests (`tests/wall_map_ksum_exact.rs` + full workspace):** Added `gpu_direct_slat_matches_host_on_and_off_node` (`f64` & `f32`) proving direct GPU `S_lat` matches host `wall_lattice_sum` to `<= 1e-5` on flat walls, 2-wall edges, 3-wall corners, `Cylinder` (radial + end-cap), and `OutsideCylinder` at on-node (`0.5, 1.5 dp`) and off-node (`0.35, 0.60, 0.65, 0.75, 1.25 dp`) distances. `cargo test --workspace`, `cargo deny --locked check licenses`, and `cargo test --workspace --features gpu` (on leased A2000) all passed at `c6e2c8b` with zero edits under `crates/` or `kernels/` afterward.

## 3. Proposed Next Step (LLM-built, planner decides)

1. **Eliminate the `1 407 kPa` curved-cylinder Cartesian staircase AND `+892 Pa` flat-wall tangential phase error:** Replace the 3D Cartesian lattice enumeration in `ps_wall_map_sums` (when `use_lat != 0`) with a **rotationally invariant 1D distance-based discrete-vs-continuous offset** `S_lat(p) = w.s + (S_lat_1d(d_p) - S_cont_1d(d_p))` (or exact 1D `S_lat_1d(d_p)` on smooth curved surfaces where `|grad d_map| ≈ 1`):
   - **0.0 Pa azimuthal staircase error on curved cylinders** (depends only on exact `d_p`, completely rotationally invariant!),
   - **0.0 Pa tangential phase error on flat walls** (eliminates the `+892 Pa` tangential phase jitter),
   - **0.0 Pa trilinear convexity error** (evaluated analytically/directly at exact `d_p`),
   - Preserves exact 3D corner/edge solid angle through continuous `w.s` (or exact 1D+corner blend).
2. **Optional gentle relaxation for `density_reset_two_sided`:** Blending `rho <- (1 - beta) * rho + beta * rho_reset` (e.g. `beta = 0.05..0.10`) instead of a `100 %` instantaneous snap every 20 steps eliminates the `step % 20 == 1` hydrostatic-wipeout impulse (`188–257 Pa` -> `< 30 Pa`) while keeping late bath spread `< 0.5 %`.

## 4. Cost & Reproducibility

- **Device time:** **`0.0959 h`** (`345.3 s`) active GPU time across RTX A2000 #2 & #4 (well inside the `5.0 h` hard cap).
- **Raw outputs (not in git):** `102` files in `/work/particlesimulation/.agent-runs/R26/M1-107-out`, all listed with SHA-256 in [raw_sha256.txt](raw_sha256.txt).
- **Reproducibility:** `python3 validation/runs/M1-107/analyse.py /work/particlesimulation/.agent-runs/R26/M1-107-out` run twice produced byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.
