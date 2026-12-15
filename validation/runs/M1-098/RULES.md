# M1-098: rules, fixed before any GPU run

LLM-built (R26/A28 executor), not expert-reviewed. A later change needs a dated note at the end. Diagnostic study only; zero changes under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock`. No flow is compared with a measurement.

Question: on `exact_wall_map` + `wall_map_guard`, what physically or numerically pushes oil particles across `d = 0` on the rotating disk (where 96.0 % of all M1-097 guard uses occurred) and on the stationary flat-plate jet (M1-087 / M1-094), and which single solver change (or pair) should M1-099 implement?

## Known when this was written (not blind)

- **M1-097 (2 mm splash, 0.30 s, `exact_wall_map` + `wall_map_guard`, full shifting, mirror wall velocity):** solid walls stay inside `0.5 dp` (`0.140 dp` disk, `0.000 dp` housing, `0.298 dp` solid tank walls; `0.991 dp` tank reading is oil passing through the open collector window hole), 43 % faster, 9x fewer runaways, **but the guard misses 2 of 4 backstop limits**: `1.77 %` ever put back (`<= 1 %`) and `1.45x` growth (`<= 1.2x`), with **96.0 % of all guard uses on the rotating disk** (`9.98M` uses, `226.8 / step`, `mean_moved = 0.00030 dp`, max `17 318` on one particle).
- **M1-097 (4 mm splash baseline, 0.15 s, `11 000` steps):** `274 700` total guard uses (100 % on disk), `0.0602 %/step`, `0.894 %` ever put back (`371 / 41 510`), `0.982 %` impulse share (`71.2 %` disk-only), `0.0729 dp` deepest on disk, clumps `0.158 / 0.117 %`, torque `0.2009 N m`, dipped rim `55.2 / 57.2 %`.
- **M1-087 and M1-094 (flat-plate jet, 0.96 s, stationary wall, no corners, `wall_pressure_non_negative: true`, `tensile_pressure_floor_pa: 0.0`):** across all three shifting regimes (full shift M1-087, no shift M1-092, inward-clipped shift M1-094), velocity-driven drift in the zero-pressure outer film still crosses the plate (`550` / `1606` / `745` behind plate without guard; `2.06x` / `2.13x` / `2.26x` guard growth).
- **Code inspection (`kernels/wall_map.cu`):**
  1. Centripetal wall acceleration on the rotating disk rim is `a_w = omega x (omega x r)` (`|a_w| = omega^2 R = 883 m/s^2` radially inward), so `g - a_w` points radially outward (`~90 g`) while `(r_w - r_i)` points radially inward into the disk. With `wall_pressure_non_negative: false`, the mean wall pressure `p_m = p_i + rho (g - a_w).(r_w - r_i)` is shifted negative by ~2–5 kPa on the rim even at `p_i = 0`, creating centrifugal wall suction.
  2. With `riemann_dissipation_limiter: true`, `beta = min(3 max(du, 0) / c, 1)` suppresses wall-normal Riemann damping quadratically for slow inward approaches (`v_n ~ 0.05–0.5 m/s` at `c = 100 m/s` gives `beta ~ 0.003–0.03`).
  3. Full particle shifting (`particle_shifting: 2.0`) can push particles inward across `d = 0` after velocity integration.

## Premises, checked on host before any GPU run

1. **Ablation and replay cases validate on unmodified library: true.** Checked with `m1098-watch check` on host:
   - All five 4 mm ablations (`A1_tangent_shift`, `A2_no_wall_suction`, `A3_tangent_plus_no_suction`, `A4_no_shifting`, `A5_unlimited_riemann`; `0.15 s`, `11 000` steps, `135.4 MiB` maps) pass `SceneCase::validate`, `validate_run_controls`, and `map_size`. Note: `A5_unlimited_riemann` also sets `wall_dissipation_normal_only: false` because `validate_run_controls` requires `riemann_dissipation_limiter` when `wall_dissipation_normal_only` is true; `kernels/wall_map.cu` never reads `wall_dissipation_normal_only` (it always applies dissipation along `-G/|G|`), so this changes zero physics on `exact_wall_map`.
   - `both_2mm` (`846.5 MiB` maps) passes validation, and `SavedState::open` + `check` passes on M1-097's saved state `full.state_0000036670.bin` (`step = 36 670`, `t = 0.250023 s`, `dt = 6.81818e-6 s`).
   - `jet_diag_90ms.json` (`0.09 s` M1-087 flat-plate jet with `exact_wall_map` + `wall_map_guard`) passes `validate_run_controls`.
2. **Stored M1-097, M1-087, and M1-094 raw data are readable: true.** Zero changes under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock`.

## Spatial region definitions on the rotating disk

Cylinder centre `c = (0.134, y_c, 0.052)` (`y_c = 0.1384 m` at 2 mm, `0.1364 m` at 4 mm), radius `R = 0.0805 m`, half-length `H = 0.0125 m`, spacing `dp`. For any particle at `(x, y, z)`, let `r = hypot(x - c_x, y - c_y)`, `dz = |z - c_z|`, `s_rim = |r - R|`, `s_face = |dz - H|`. Mutually exclusive regions:

- **(c) `edge` (sharp rim-face edges/corners):** `s_rim <= 1.0 dp` AND `s_face <= 1.0 dp`.
- **(d) `hub_other` (hub/shaft or other):** not in `edge` AND `r < 0.02 m` (note: the M1-097 disk is a plain cylinder without a shaft).
- **(b) `rim` (outer cylindrical rim):** not in `edge` or `hub_other`, AND `s_rim <= s_face`.
- **(a) `face` (flat side faces):** not in `edge` or `hub_other`, AND `s_face < s_rim`.

## Diagnostic runs and measurements

### 1. Spatial and state diagnosis of M1-097 disk crossings + jet check

- **2 mm replay (`replay2mm`, 5 ms / 735 steps from M1-097 `full.state_0000036670.bin` at `0.25002 s`):**
  - On every step (`735` steps), detect every particle `i` whose `guard_state` touched count increased (`touched_1[i] > touched_0[i]`). Log region `(a)/(b)/(c)/(d)`, azimuth `theta`, pre-step pressure `p_0` (`p < -500 Pa`, `p < 0`, `|p| < 500 Pa`, `p > 500 Pa`), exact distance `d_exact(x_0)`, map distance `d_map(x_0, t_0)`, and inward normal velocity `v_n0 = (v_0 - v_w) . n_inward`.
  - On the first `150` steps (`~1.02 ms`, `~35 000` disk crossing events), also call `rates_preview` (`a_0`) and `shift_preview` (`delta_r_shift`) before `step()` to measure the exact step-to-step inward displacement budget along `n_inward = -grad(d_map) / |grad(d_map)|`:
    - `dv_in = (v_kick - v_w) . n_inward * dt / dp`, where `v_kick = v_0 + a_0 * dt` (exact velocity integration).
    - `ds_in = delta_r_shift . n_inward / dp` (particle shifting).
    - `drot_in = d_map(x_0, t_0) - d_map(x_0, t_1)` (disk rotation + map-grid interpolation across Cartesian cells).
    - Map geometry error `d_map(x_0, t_0) - d_exact(x_0) / dp`.
- **Flat-plate jet check:**
  - Inspect stored M1-087 (`watch_jet_on_map`) and M1-094 (`jet_map_tangent`) states (`t = 0.10..0.96 s`) for pressure and inward-velocity distributions of particles crossing `x > 3.31 m`.
  - Run `jetdiag` (`jet_diag_90ms.json`, `0.00–0.09 s`, ~3–4 min on A2000; sampling every 5th step from `0.040 s` after impact) to measure the exact `dv_in` vs `ds_in` crossing budget on the stationary flat plate (no corners, `wall_pressure_non_negative: true`).

### 2. Controlled 4 mm splash ablations (0.15 s each, `11 000` steps, RTX A2000)

Baseline: stored M1-097 `both_4mm` (`exact_wall_map: true`, `wall_map_guard: true`, `particle_shifting: 2.0`, `shift_tangent_at_walls: false`, `wall_pressure_non_negative: false`, `riemann_dissipation_limiter: true`).

| run | change from M1-097 4 mm baseline | mechanism tested |
| --- | --- | --- |
| `A1_tangent_shift` | `shift_tangent_at_walls: true` | inward wall-normal shifting |
| `A2_no_wall_suction` | `wall_pressure_non_negative: true` | negative wall pressure `p_w < 0` (incl. centrifugal suction) |
| `A3_tangent_plus_no_suction` | `shift_tangent_at_walls: true`, `wall_pressure_non_negative: true` | shifting + wall suction combined |
| `A4_no_shifting` | `particle_shifting: 0.0` | all shifting removed |
| `A5_unlimited_riemann` | `riemann_dissipation_limiter: false` (+ `wall_dissipation_normal_only: false`) | quadratic `beta` suppression of wall-normal Riemann damping |

Metrics reported for every ablation: completion (`0.15 s` or stop time), total guard uses, guard uses/step `%`, ever put back `%`, disk guard uses (and `%` change vs baseline), impulse share, clumps near disk (mean / last from 0.10 s), torque (mean from 0.10 s), dipped rim cover (mean / last), and solid-wall depth (both window-excluded solid tank + disk + housing, and legacy M1-064 `deepest()`).

## Decision table for M1-099 cure selection

| observed result | cure for M1-099 |
| --- | --- |
| `A5_unlimited_riemann` cuts disk guard uses `>= 70 %` AND 2 mm replay shows `dv_in` drives `>= 70 %` of inward crossing displacement (not concentrated at corners) | **(A) Wall-normal inward-velocity damping at `exact_wall_map`** (e.g. un-limited `beta = 1` for `du > 0` at the wall only, keeping `riemann_dissipation_limiter` on fluid-fluid pairs) |
| `A2_no_wall_suction` cuts disk guard uses `>= 70 %` AND crossings occur predominantly at `p < 0` suction states | **(B) Wall-pressure / suction clamp at `exact_wall_map`** (`wall_pressure_non_negative` or `p_w >= 0` on `exact_wall_map`) |
| `A1_tangent_shift` (and `A4_no_shifting`) cuts disk guard uses `>= 70 %` AND 2 mm replay shows `ds_in` drives `>= 70 %` of inward crossings | **(C) Wall-normal shifting fix** (force-preserving wall-normal shift treatment) |
| Crossings concentrate `>= 70 %` at sharp rim-face edges (`edge`) OR map-grid interpolation error (`drot_in` / `d_map - d_exact`) dominates `>= 70 %` AND none of A1–A5 cut disk guard uses `>= 70 %` | **(D) Semi-analytic walls** (decision 0017 item 4) |
| Two mechanisms each account for `> 25 %` of crossings and together explain `>= 70 %` (e.g. `A3` cuts `>= 70 %` while neither `A1` nor `A2` alone does, or suction + damping) | **(E) Specific combination** naming the exact two mechanisms and their measured shares |

## Forecast (written before any GPU run)

- **Disk crossings (2 mm replay and 4 mm ablations):** Most crossings occur on the outer cylindrical rim (`rim`) and flat side faces (`face`) rather than exclusively at sharp corners (`edge`), with negative or near-zero pressures (`p < 0` on a majority of events). Because centrifugal acceleration `omega^2 R ~ 883 m/s^2` makes `p_m = p_i + rho (g - a_w).(r_w - r_i)` strongly negative on the rim while `wall_pressure_non_negative` is `false`, `A2_no_wall_suction` is expected to cut disk guard uses substantially (likely 50–90 %), and `A1_tangent_shift` / `A5_unlimited_riemann` will show whether shifting or weak quadratic `beta` provides the remaining inward push (making **(B)** or **(E)** — wall suction clamp plus wall-normal damping — the leading candidates; **(D)** semi-analytic walls is unlikely unless edges dominate).
- **Flat-plate jet:** Already has `wall_pressure_non_negative: true` and `tensile_pressure_floor_pa: 0.0`, so wall suction cannot explain jet crossings; crossings there are expected to be driven by inward velocity `v_n * dt` in the zero-pressure outer film where quadratic `beta` gives negligible wall-normal damping (plus inward shifting in M1-087).

## Device time

Estimated ~0.25–0.35 h on leased RTX A2000 cards #2 and #4 (5 ablations at ~2 min each = ~10 min, 2 mm 5 ms replay ~3 min, jet 90 ms diagnostic ~4 min; parallel across cards #2 and #4 -> ~10 min wall time). Cap: 1.5 h.

## Notes added later

- **2026-12-15:** `jetdiag` at `0.09 s` (`detail_from_s = 0.040`, `detail_every = 5`) recorded only the 20 impact-step guard uses at `t = 0.041 s` (on a step not divisible by 5), because sustained film crossings on the M1-087 jet begin at `t = 0.11 s` (`guard.csv`). Extended `jetdiag` to `0.16 s` (`detail_from_s = 0.110`, `detail_every = 5`) to capture per-step film crossings directly.
