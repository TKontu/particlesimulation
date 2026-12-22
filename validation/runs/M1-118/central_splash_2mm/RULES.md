# Pre-Committed Rules — M1-118 `monaghan_central` Resolution Scaling on `splash_2mm` vs `splash_4mm` (R26/A98)

**LLM-built (R26/A98), not expert-reviewed.** Committed **before** any GPU runs. Zero edits under `crates/`, `kernels/`, or `validation/metrics/`. Zero limits loosened.

## Objective

Execute the #1 recommended follow-up of [PR #327 `central_torque_cause`](../central_torque_cause/NOTES.md) for [M1-118](../../../../backlog/items/M1-118.md) step 3 (`couette_050` steady-shear torque foundation gate under [decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md) §1 & §9): determine whether `monaghan_central`'s `+14.49%` spike-free disk torque increase on `splash_4mm` (diagnosed in PR #327 as `+14.34%` coarse-BL first-layer `5 K_tt/L` excess + `+5.12%` `dp/2` trilinear convexity bias at `dp = 4 mm`, vs `+5.68%` restored missing angular momentum) **shrinks at `dp = 2 mm`** on the exact M1-109 Leprince disk-splash geometry (`0.30 s` window) on one dedicated RTX A2000 12 GB (`gq` claim `gpu.a2000 cpu:2`, never paused GPU 3, never RTX 3090, queueing cleanly per Decision 0019).

## Controlled Case Configuration (`build_cases.py`, zero solver edits)

- **Base geometry & locked M1-109 cure stack:** exact Leprince disk-splash geometry from `validation/runs/M1-097/make_cases.py` (`both_4mm` and `both_2mm`) with the M1-109 winning `@100, beta = 0.02` settings:
  - `exact_wall_map = true`, `wall_map_guard = true`, `density_follows_shift = "none"`
  - `shift_wall_tangent_symmetric = false`, `shift_wall_tangent_exact_normal = true`
  - `wall_map_corner_exact_normal = true`, `wall_map_ksum_lattice = true`, `wall_map_inward_damping = false`
  - `density_reset_two_sided = true`, `density_reset_interval_steps = 100`, `density_reset_relaxation = 0.02`
- **M1-118 convex corner fix & M1-115 speed stack (shared by all 4 runs):**
  - `wall_map_corner_convex_only = true`
  - `reorder_every = 1000`, `wall_map_reach_test = true`, `shift_single_precision = true`, `listless_float4 = true`
  - `wall_map_half = false` (required by `wall_map.rs:791` for `monaghan_central`, shared across both `morris` and `monaghan_central` for apples-to-apples wall-map precision)
- **Four runs (`{4 mm, 2 mm} × {morris_locked, monaghan_central}`):**
  1. `splash_4mm_morris`: `dp = 4 mm`, `end_time_s = 0.15 s`, steady window `[0.10, 0.15] s`, `--save-every 0.01`, `viscosity_form = "morris"`, `viscous_cfl = 0.125`.
  2. `splash_4mm_central`: `dp = 4 mm`, `end_time_s = 0.15 s`, steady window `[0.10, 0.15] s`, `--save-every 0.01`, `viscosity_form = "monaghan_central"`, `viscous_cfl = 0.05`.
  3. `splash_2mm_morris`: `dp = 2 mm`, `end_time_s = 0.30 s`, windows `[0.10, 0.15] s` (4 mm-window parity) and `[0.20, 0.30] s` (2 mm developed splash), `--save-every 0.02`, `viscosity_form = "morris"`, `viscous_cfl = 0.125`.
  4. `splash_2mm_central`: `dp = 2 mm`, `end_time_s = 0.30 s`, windows `[0.10, 0.15] s` and `[0.20, 0.30] s`, `--save-every 0.02`, `viscosity_form = "monaghan_central"`, `viscous_cfl = 0.05`.
  - Verify `dt_s` equality between `morris` and `monaghan_central` at `2 mm` (`dt_cfl << dt_visc`) and report exact `dt_s` at `4 mm` as well.

## Metrics Definitions

For each run:
- **Raw disk torque (`torque_raw_nm`):** time-mean of `-torque_about_axis_nm` (positive opposing `+omega`) of body `disk` over the specified window (`[0.10, 0.15] s`, and `[0.20, 0.30] s` for `2 mm`) from `record.json` (`scene.body_loads.bodies[disk].series`).
- **Spike-free disk torque (`torque_spike_free_nm`):** iterative 3-sigma / robust-MAD outlier-filtered mean on the window samples to expose any PR #327-style single-sample guard aliasing: starting with all window samples, exclude any sample with `|T - median| > 3.0 * max(1.4826 * MAD, 1e-6)` (up to 5 iterations, stopping when no new samples are excluded). Record the number and timestamps of excluded spike samples alongside raw mean, spike-free mean, std, and CV.
- **Relative torque delta:** `delta_torque_pct = 100 * (T_central - T_morris) / T_morris`, reported for both raw and spike-free means at `4 mm` (`[0.10, 0.15] s`) and `2 mm` (`[0.10, 0.15] s` and `[0.20, 0.30] s`).
- **Window oil collected (`window_oil_ml`):** `scene.circulation.counted_m3 * 1e6` at `end_time_s`, plus `delta_window_oil_pct = 100 * (oil_central - oil_morris) / oil_morris`.
- **Health metrics (canonical M1-109 / M1-101 definitions):**
  - `early_stop`: `steps_done < steps` or `circulation.stopped is not None`.
  - `acceptance_pass`: `scene.acceptance.pass == true`.
  - `excluded_runaways_pct`: `100 * scene.circulation.excluded_oil.particles / initial_particles` (`<= 1.0%`).
  - `solid_wall_max_dp`: maximum penetration depth (in `dp`) of active oil inside `collector_tank` box excluding the open window mouth across saved states (`<= 0.50 dp`).
  - `clumps_near_disk_pct`: maximum over saved states (`t >= 0.10 s`) of the percentage of particles within `2 h` of the disk whose nearest neighbour is `< 0.5 dp` (`<= 5.0%`).
  - `bath_spread_worst_pct`: maximum over saved states (`t >= 0.10 s`) of `(p95(rho) - p5(rho)) / rho0 * 100` in the bath region (`0.012 < x < 0.250`, `0.008 < y < 0.052`) (`<= 2.0%`).
  - `wall_map_guard` 4 M1-109 backstop limits:
    - `uses_per_step_pct <= 0.10%`
    - `ever_put_back_pct <= 1.0%`
    - `impulse_pct <= 1.0%` (sum of per-group `|J_guard|` over sum of per-group `|J_wall|`)
    - `growth <= 1.20x` on `2 mm` (`0.25–0.30 s` vs `0.15–0.20 s`, with negligible late share `< 0.001%` counting as `0.0` / pass per M1-101).
- **Exact CPU Torque Decomposition (`4 mm` at `t = 0.15 s`; `2 mm` at `t = 0.14 s` and `0.30 s`):** mirror PR #327's `CylinderWallMap` direct-formula evaluation on the saved `morris` and `monaghan_central` PSSTATE snapshots to separate:
  1. Missing angular-momentum restoration (`-4 mu omega x G / rho`),
  2. Moment-arm shift (`r_n` vs `r_surf`),
  3. Exact-ray first-layer `5 K_tt / L` excess,
  4. `dp/2` trilinear grid interpolation convexity bias, and
  5. Flow-field feedback (`T_central(state_central) - T_central(state_morris)`).

## Staged Execution & Pre-Committed Gates

### Stage 1 — Host CPU Release Build + `--init-only` Preflight (All 4 Case JSONs)
- Commit `RULES.md` and harness before building so `code_revision` has no `-dirty` suffix.
- Build clean release binary via `gq run -c cpu:4 -- cargo build --release --locked --bin particlesimulation`.
- Confirm 4/4 `--init-only` pass with exit 0, `fluid_inside_bodies == 0`, and exact `N` (`~41.5k`–`43k` at `4 mm`, `~344k` at `2 mm`).

### Stage 2 — RTX A2000 Runs (`4 mm` Pair + `2 mm` Pair via `gq run -c "gpu.a2000 cpu:2"`)
- **Health Gate (all 4 runs):** `0` early stops, `acceptance.pass == true`, `excluded_runaways_pct <= 1.0%`, `solid_wall_max_dp <= 0.50 dp`, `clumps_near_disk_pct <= 5.0%`, `bath_spread_worst_pct <= 2.0%`, and all 4 M1-109 guard backstop limits (`uses/step <= 0.10%`, `ever_put_back <= 1.0%`, `impulse <= 1.0%`, `growth <= 1.20x` on `2 mm`).
- **Primary Resolution-Scaling Gate (`monaghan_central` vs `morris_locked`):**
  Let `ΔT_4mm` = spike-free `delta_torque_pct` at `4 mm` (`[0.10, 0.15] s`), `ΔT_2mm` = spike-free `delta_torque_pct` at `2 mm` (`[0.20, 0.30] s`), and `Δoil_2mm` = `delta_window_oil_pct` at `2 mm` (`0.30 s`):
  - **`shrinks_to_missing_moment_band`** (`pass`): all health gates pass AND `|ΔT_2mm| < |ΔT_4mm|` AND `0.0% <= ΔT_2mm <= +8.0%` (PR #304 / `+7.6%` restored missing-moment band) AND `|Δoil_2mm| < 15.0%`.
  - **`shrinks_partially`**: all health gates pass AND NOT `shrinks_to_missing_moment_band` AND `|ΔT_2mm| < |ΔT_4mm| - 2.0 pp` (clear resolution shrinkage confirming PR #327's coarse-BL mechanism, though still outside `[0%, +8.0%]` or with `|Δoil_2mm| >= 15.0%`).
  - **`persists_at_2mm`** (`fail`): all health gates pass AND NOT `shrinks_to_missing_moment_band` AND `|ΔT_2mm| >= |ΔT_4mm| - 2.0 pp`.
  - **`stage_failed`**: any run stops early or fails any required health or guard gate.
