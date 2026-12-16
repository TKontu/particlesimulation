# M1-108: Rotationally invariant cylindrical-local `S_lat` and opt-in `density_reset_relaxation`, validated through 1.0 s 2 mm splash

LLM-built (R26/A38 executor), not expert-reviewed. Implemented (1) rotationally invariant local cylindrical `S_lat(p)` for `WallShape::Cylinder` and `WallShape::OutsideCylinder` in `wall_lattice_sum` and `ps_wall_map_sums` (when `use_lat != 0`, behind existing opt-in `wcsph.wall_map_ksum_lattice`, default `false`; `Box`/`Outside` unchanged from M1-107), eliminating `100 %` of the `1 407.3 kPa` curved-disk azimuthal voxel staircase (`0.0 Pa`), and (2) opt-in `wcsph.density_reset_relaxation` (`beta in (0, 1]`, default `1.0`, omitted from JSON when `1.0`, refused if `< 1.0` with `density_reset_interval_steps == 0`), blending `rho <- (1 - beta) * rho + beta * rho_target` across all three GPU density-reset kernels (`ps_density_reset`, `ps_wall_map_kernel_sum`, `ps_density_reset_two_sided`). Verified at revision `ea3f4bd` on leased RTX A2000 cards #2 and #4 (GPU 3 paused, never used; strictly 1 simulation per card, Stage 1 and Stage 2 cards concurrent per operator ruling `gpu-parallelism`). Rules: [RULES.md](RULES.md), committed before any live GPU validation run (`ea3f4bd`). Total active GPU device time: **`7.113 h`** (`0.135 h` Stage 1 + `6.980 h` Stage 2; see dated note in `RULES.md`).

## Verdict: **Stage 1 PASSES 3/3 gates; Stage 2 `splash_2mm_cure_1s` CURES BOTH M1-101 1.0 s blockers (bath spread `3.01 % -> 0.622 %`, guard growth `1.294x -> 1.068x`) and clears 7 / 8 M1-035 1.0 s gates (sole marginal miss: `guard_ever_put_back = 1.055 %` vs `<= 1.0 %`, +189 particles out of 344 068); `splash_2mm_exact_corner_030s` clears 8 / 8 at 0.30 s**

1. **Stage 1 passes ALL 3 hard gates (`0.135 h` active GPU across A2000 #2 & #4):**
   - **`still_4mm_rel010_20`:** `10–50 ms` sump scatter drops **2.9x** vs M1-107 (`138.33 -> 47.05 Pa`, **77x** vs M1-102 `3 646 Pa`, `< 100 Pa` **PASS**) with **`0` housing guard uses**.
   - **`ring_2mm_cure`:** **`D_14ms = 0.9107`** (`>= 0.80` **PASS**, up from M1-107 `0.8304`, `deepest = -0.329419 dp`, **`0` guard uses**).
   - **`splash_4mm_cure_rel010_20` (winning Stage 1 pair: `@20`, `beta = 0.10`):** `10–50 ms` sump scatter drops **3.8x** vs M1-107 (`468.88 -> 124.24 Pa`, `< 150 Pa` **PASS**), **`0` runaways**, torque **`0.1534 N m`** (center of `[0.10, 0.20] N m` **PASS**), late bath spread **`0.005 %`** (`< 2.0 %` **PASS**), guard rate cut **7.1x** (`0.00363 -> 0.00051 %/step`, `0.161 %` ever). Ablations confirm BOTH cures are required together (`rel020_20`: `209.16 Pa`; `rel100_50`: `948.07 Pa`).
2. **Stage 2 `splash_2mm_cure_1s` (`1.0 s`, 344 068 particles, 146 667 steps, `rel010_20`):**
   - **Cures BOTH M1-101 1.0 s blockers decisively:**
     - Bath spread (worst over `0.15–1.0 s`): `3.01 %` (M1-101) -> **`0.622 %`** (`<= 2.0 %` **PASS**, 4.8x reduction; stays near `0.0 %` through `1.0 s`).
     - Guard late-window growth (`0.80–1.00 s` vs `0.40–0.60 s`): `1.294x` (M1-101) -> **`1.068x`** (`<= 1.20x` **PASS**; `collector_tank` flat at `0.00037–0.00046 %/step`, ~8x lower than M1-101's `0.00303 %/step` late window).
   - **Clears 7 / 8 M1-035 1.0 s gates (and 9 / 9 `splash_required` gates):** `0` runaways (`0.0 %`), solid-wall depth **`0.1637 dp`** (`<= 0.50 dp`), clumps **`1.018 / 1.098 %`** (`<= 5.0 %`, 1.7x better than M1-101), guard rate **`0.003995 %/step`** (`<= 0.10 %`), guard impulse **`0.1344 %`** (`<= 1.0 %`), torque **`0.1363 N m`**, window oil **`92.21 mL`** (+47 % vs M1-101 `62.65 mL`), bath false pressure **`-31.8 / 220.0 Pa`** (`10–50 ms`: **`-15.3 / 31.0 Pa`**).
   - **Sole marginal miss (NO-GO for final M1-035 sign-off until cleared):** `guard_ever_put_back = 1.055 %` (`3 629` distinct particles out of `344 068`, just `0.055 %` = `189` particles above `<= 1.0 %`), driven primarily by the rotating disk (`1 679 192` uses = `83.3 %` of total guard uses; `housing` `190 963` = `9.5 %`; `collector_tank` `146 057` = `7.2 %`) alongside +47 % higher circulated oil volume (`92.21 mL`).
3. **Stage 2 `splash_2mm_exact_corner_030s` (`0.30 s`, Cure 2 + Cure 2b alone, no density reset):**
   - **8 / 8 PASS at `0.30 s`:** `0` runaways, bath spread **`0.761 %`**, guard **`0.00280 %/step`**, ever put back **`0.1866 %`** (down from M1-100 `0.216 %`), guard growth **`0.895x`**, solid-wall depth **`0.127 dp`**, clumps **`1.050 / 1.083 %`**, torque **`0.1370 N m`**, window oil **`18.7 mL`**, bath false pressure **`-12.1 / 33.7 Pa`** (`10–50 ms`: **`-2.82 / 8.03 Pa`**).

seen: [summary.json](summary.json), [results.png](results.png), [slices_stage1_pressure.png](slices_stage1_pressure.png), [slices_2mm_1s.png](slices_2mm_1s.png), [slices_2mm_compare.png](slices_2mm_compare.png), [raw_sha256.txt](raw_sha256.txt).

![M1-108 Stage 1 and Stage 2 validation summary](results.png)

![M1-108 Stage 1 2D xy mid-plane pressure slices at t = 15 ms](slices_stage1_pressure.png)

![M1-108 Stage 2 splash_2mm_cure_1s 2D xy mid-plane speed slices at 0.15, 0.50, and 1.00 s](slices_2mm_1s.png)

![M1-108 Stage 2 comparison of splash_2mm_exact_corner_030s vs splash_2mm_cure_1s at t = 0.30 s](slices_2mm_compare.png)

## 1. Stage 1 Gate Summary (`ea3f4bd`, RTX A2000 #2 & #4)

| Gate | Run | Measured | Hard Gate Limit | Verdict | GPU time |
| --- | --- | --- | --- | --- | ---: |
| 1 | `still_4mm_rel010_20` | `10–50 ms` sump `-30.7 / 47.05 Pa`, housing guard **`0`** (`0.0 %` ever) | `< 100 Pa` and `0` housing guard | **PASS** | `49.0 s` |
| 2 | `ring_2mm_cure` | **`D_14ms = 0.9107`** (`D_28ms = 1.1189`, deepest `-0.3294 dp`, `0` guard) | `D >= 0.80` | **PASS** | `33.0 s` |
| 3a | `splash_4mm_cure_rel010_20` (**winner**) | `10–50 ms` sump `-26.0 / 124.24 Pa`, `0` runaways, torque **`0.1534 N m`**, bath spread **`0.005 %`**, guard **`0.00051 %/step`** (`0.161 %` ever) | `< 150 Pa`, `0` runaways, `[0.10, 0.20] N m`, `< 2.0 %` | **PASS** | `131.3 s` |
| 3b | `splash_4mm_cure_rel020_20` | `10–50 ms` sump `-35.6 / 209.16 Pa`, `0` runaways, torque `0.1691 N m`, bath spread `0.006 %`, guard `0.00199 %/step` (`0.284 %` ever) | same | FAIL (scatter) | `136.2 s` |
| 3c | `splash_4mm_cure_rel100_50` | `10–50 ms` sump `+49.4 / 948.07 Pa`, `0` runaways, torque `0.2073 N m`, bath spread `0.023 %`, guard `0.00382 %/step` (`0.518 %` ever) | same | FAIL (scatter/torque) | `135.6 s` |

## 2. Stage 2 M1-035 `1.0 s` Gate Table (`ea3f4bd`, RTX A2000 #2 & #4)

| M1-035 2 mm Splash Gate | M1-101 (`1.0 s`) | M1-108 `splash_2mm_cure_1s` (`1.0 s`) | M1-108 `exact_corner` (`0.30 s`) | Limit | `1.0 s` Status |
| --- | --- | --- | --- | --- | --- |
| Bath spread (worst) | `3.01 %` (MISS) | **`0.622 %`** (last `-0.107 %`) | `0.761 %` | `<= 2.0 %` | **PASS** |
| Guard growth (late/ref) | `1.294x` (MISS) | **`1.068x`** (`0.80–1.00` vs `0.40–0.60 s`) | `0.895x` | `<= 1.20x` | **PASS** |
| Guard ever put back | `0.989 %` | **`1.055 %`** (`3 629 / 344 068`) | `0.1866 %` | `<= 1.0 %` | **MISS** (+0.055 %) |
| Guard uses / step | `0.00456 %` | **`0.003995 %`** | `0.002797 %` | `<= 0.10 %` | **PASS** |
| Guard impulse share | `0.0842 %` | **`0.1344 %`** | `0.0652 %` | `<= 1.0 %` | **PASS** |
| Solid-wall depth (max) | `0.174 dp` | **`0.1637 dp`** | `0.127 dp` | `<= 0.50 dp` | **PASS** |
| Clumps near disk (max) | `1.885 %` | **`1.098 %`** (mean `1.018 %`) | `1.083 %` | `<= 5.0 %` | **PASS** |
| Excluded runaways | `0` (`0.0 %`) | **`0`** (`0.0 %`) | `0` (`0.0 %`) | `<= 1.0 %` | **PASS** |
| Torque (info) | `0.1162 N m` | **`0.1363 N m`** | `0.1370 N m` | `[0.10, 0.20] N m` | PASS |
| Window oil (info) | `62.65 mL` | **`92.21 mL`** | `18.7 mL` | `> 0` | PASS |
| Bath false pressure (info) | `-7.5 / 45.6 Pa` | `-31.8 / 220.0 Pa` (`10–50 ms`: `-15.3 / 31.0 Pa`) | `-12.1 / 33.7 Pa` | info | PASS |

## 3. Implementation & Gate 0 Verification

- **Cylindrical-local `S_lat(p)` (`crates/particlesimulation/src/wall_map.rs`, `wcsph.rs`, `kernels/wall_map.cu`):**
  - Added `WallShape::cylindrical_params(&self) -> (i32, f64, f64, f64, f64, f64)` (`0 = Box/Outside`, `1 = Cylinder`, `2 = OutsideCylinder`; `hl = -1.0` when infinite/unused).
  - Updated `wall_lattice_sum` and `ps_wall_map_sums` (`use_lat != 0`) to evaluate `Cylinder`/`OutsideCylinder` in the particle's local cylindrical frame rotated to `theta = 0` (`p' = (r_p, 0, z_p)`, radial `qx = R + (ix + 0.5) * dp`, tangential `qy = iy * dp`, axial `qz = anc_z + (iz + 0.5) * dp`, exact analytic interior test, zero texture reads inside the loop). `Box`/`Outside` and `use_lat == 0` are untouched.
- **Opt-in `wcsph.density_reset_relaxation` (`crates/particlesimulation/src/wcsph.rs`, `kernels/wcsph.cu`, `kernels/wall_map.cu`):**
  - Added `pub density_reset_relaxation: f64` (default `1.0`, omitted from JSON when `1.0`, validated finite in `(0, 1]`, refused if `< 1.0` when `density_reset_interval_steps == 0`) and `relax_reset_density` host oracle.
  - Wired into `ps_density_reset` (`f64`/`f32`), `ps_wall_map_kernel_sum`, and `ps_density_reset_two_sided` (`beta == 1.0` sets `rho[i] = target` directly for bit-identical backwards compatibility).
- **Gate 0 (`ea3f4bd`):** Extended `crates/particlesimulation/tests/wall_map_ksum_exact.rs` with `host_cylindrical_slat_azimuthal_invariance`, `host_density_reset_relaxation_defaults_validation_and_oracle`, `gpu_cylindrical_slat_azimuthal_invariance_and_rim_match` (`f64`/`f32`, `<= 1e-12` host / `<= 1e-5` GPU across `theta = 0..75 deg` plus radial/end-cap/90° rim), and `gpu_density_reset_relaxation_blend_oracle` (`f64`/`f32` across all 3 reset kernels). `cargo test --workspace`, `cargo deny --locked check licenses`, and `cargo test --workspace --features gpu` (leased A2000) all passed with zero edits under `crates/` or `kernels/` afterward.

## 4. Proposed Next Step (LLM-built, planner decides)

- `splash_2mm_cure_1s` is now **0.055 %** (`189` particles out of `344 068`) away from **8 / 8 M1-035 `1.0 s` clearance**, with `83.3 %` of guard events occurring on the rotating disk and `0.00098 %/step` during `0.00–0.10 s` (vs `0.00016 %/step` without reset). A targeted follow-up (e.g. `density_reset_relaxation = 0.05` at `@20` or `@50`, or skipping `density_reset` during the first 100 ms ramp / enabling `wall_map_inward_damping` on the disk) should bring `ever_put_back` comfortably below `0.85 %` while keeping bath spread `< 0.7 %` and guard growth `~1.05x`.

## 5. Cost & Reproducibility

- **Device time:** **`7.113 h`** active GPU time (`0.135 h` Stage 1 + `6.980 h` Stage 2) across RTX A2000 #2 & #4.
- **Raw outputs (not in git):** `235` files in `/work/particlesimulation/.agent-runs/R26/M1-108-out`, all listed with SHA-256 in [raw_sha256.txt](raw_sha256.txt).
- **Reproducibility:** `python3 validation/runs/M1-108/analyse.py /work/particlesimulation/.agent-runs/R26/M1-108-out` run twice produced byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.
