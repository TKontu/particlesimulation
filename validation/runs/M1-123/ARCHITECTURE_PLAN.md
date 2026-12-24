# M1-123 — Architecture Decomposition Blueprint & Precision Boundary Contract

**Authorship & status:** LLM-built (R26/A134), not expert-reviewed. Offline preparation blueprint (zero `crates/`/`kernels/` edits in this assignment).
**Flag audit companion:** [AUDIT.md](AUDIT.md) / [flag_audit.json](flag_audit.json) (`71/71` `WcsphParams` fields audited).
**CPU-only pre-`M1-123` baseline:** [baseline_offline.json](baseline_offline.json) (`rustc 1.100.1`, CUDA `12.8 V12.8.61`, `17` PTX binaries / `239` `sm_86` kernels).

---

## 1. CPU-Only Baseline Findings (`baseline_offline.json`)

Measured under CPU-only `gq` leases (`e34ba46309`, `0ecc25b65f`) at `main` (`87cfd783cb4c6d8f799f04120be6182b7f7e6c90`):

1. **`ptxas -v --gpu-name=sm_86` (`17` PTX files, `239` entry functions):**
   - **Register spill:** **`0 / 239`** kernels have spill stores or spill loads (`0 B` spill across the entire codebase).
   - **Promoted default stack:** **`0 B` stack frame and `0 B` spill** across 100% of `listless.ptx`, `listless_slim.ptx`, `wall_map_fast*.ptx`, `wall_map*.ptx`, `pool.ptx`, `cell_order.ptx`, `collector.ptx`, `probes.ptx`, and `tank_fill.ptx`.
   - **17 kernels with non-zero stack frame (all outside the promoted default stack):**
     - **11 `RETIRE_DEAD` kernels** (eliminated in `M1-123` Stage 1): `ps_wall_mirror_point{,_f32}` (`256 B`), `ps_wall_no_penetration` (`72 B`), `ps_wcsph_rates{,_bodies}_profile{,_f32}` (`96 B`), `ps_wcsph_rates{,_bodies}_tension{,_f32}` (`240 B`).
     - **6 legacy neighbour-list / dummy-wall kernels** (retained only for legacy FP64/dummy-wall regression tests): `ps_neighbours_pooled{,_f32}` (`1024 B` fixed `buf[256]` staging array), `ps_wcsph_rates{,_f32,_bodies,_bodies_f32}` (`96 B`).
2. **Compiler & Lint Hygiene:**
   - `cargo check --workspace --all-targets`: PASS with **`1` warning** (`dead_code` in `crates/particlesimulation/tests/tension_control.rs` — retired in Stage 1).
   - `cargo clippy`: currently **`unavailable`** on `stable-x86_64-unknown-linux-gnu` (`rustup component add clippy` required before `M1-123` Gate 1).
   - `cargo deny --locked check licenses`: **PASS** (`licenses ok`).

---

## 2. Module Decomposition Blueprint (Zero Behavior Change)

### 2.1 `crates/particlesimulation/src/wcsph.rs` (`4,975` lines -> `crates/particlesimulation/src/wcsph/`)

Preserve 100% of public API paths (`crate::wcsph::*`) via `pub use` re-exports in `wcsph/mod.rs` so `lib.rs`, `main.rs`, `scene.rs`, `couette.rs`, `dam_break.rs`, `tank_drain.rs`, and all integration tests require zero import rewrites.

| Target Submodule | Current Line Range in `wcsph.rs` | Symbols / Responsibility | Public Re-Exports in `wcsph/mod.rs` |
| --- | --- | --- | --- |
| `wcsph/mod.rs` | L1–39, re-exports | Module doc, `WCSPH_PTX`, submodule declarations, facade re-exports | All public items below |
| `wcsph/params.rs` | L41–532, L605–617, L764–927 | `WcsphParams`, `Default`, `Precision`, `ViscosityForm`, `WallVelocity`, `WallPressure`, `default_pool_entries`, `WcsphParams::list_pool_entries`, `MAX_GUARD_INTERVAL` (minus retired `DensityFollowsShift`, `SchemeProfile`, `expand_profile`) | `WcsphParams`, `Precision`, `ViscosityForm`, `WallVelocity`, `WallPressure`, `default_pool_entries`, `MAX_GUARD_INTERVAL` |
| `wcsph/validate.rs` | L1151–1465 | `Derived`, `derive`, `validate_run_controls`, `effective_riemann_low_speed_gate`, `wall_positions`, `solver_domain`, `name_viscosity`, `wall_density_note`, `wall_dissipation_note` | `Derived`, `derive`, `validate_run_controls`, `effective_riemann_low_speed_gate`, `wall_positions`, `solver_domain`, `name_viscosity` |
| `wcsph/oracles.rs` | L533–801, L928–1150, L1466–1477 | Pure-Rust host physics oracles & kernels: `wendland*`, `lattice_number_density`, `kernel_sum_over_rest`, `reset_density*`, `relax_reset_density`, `density_reset_due`, `eos_pressure`, `eos_density`, `ghost_velocity`, `shepard_ghost_velocity`, `extrapolated_ghost_velocity`, `viscous_pair_acceleration`, `tensile_cutoff`, `rest_pressure_acceleration`, `adami_wall_pressure`, `pair_wall_pressure`, `shift_displacement`, `SHIFT_*`, `surface_test`, `box_wall_geometry`, `sample_pressure` (minus retired `mirror_point_values`, `density_change_by_shift`, `shift_displacement_off_walls`, `no_penetration`, `pair_pressure`) | All retained oracle functions and constants |
| `wcsph/device_types.rs` | L1478–2175 | `Snapshot`, `Carried`, `WallGeometry`, `WallLoad`, `BodyLoads`, `body_spans`, internal GPU structs (`BodySplit`, `WallLoadReduceScratch`, `MapData`, `ListlessSlimKernels`, `ListlessState`, `WallMapBody*`, `WallMapPack*`, `FastWallMaps`, `DeviceMaps`, `DeviceReach`, `MapGuard`, `RatesPass`) | `Snapshot`, `Carried`, `WallGeometry`, `WallLoad`, `BodyLoads`, `body_spans` |
| `wcsph/solver.rs` | L2176–2788, L4427–4474 | `Solver` struct, constructors (`new`, `from_particles`, `from_particles_with_maps`), `step`, attachments (`attach_collector`, `attach_pool`), queries (`snapshot`, `wall_loads*`, `guard_totals`, `wall_map_report`, `ledger`, `gauge_counts`, `fluid_buffers`, `pressure`) | `Solver` |
| `wcsph/launch_fluid.rs` | L2789–2946, L3640–3658, L3686–4374 | `impl Solver` fluid/listless/shift/reset launch methods (`launch_cell_order`, `launch_listless_*`, `launch_rates*`, `launch_density_reset`, `launch_lattice_sum*`, `launch_shift`, `launch_wall_pressure`) | Private `impl Solver` methods |
| `wcsph/launch_wall_map.rs` | L2947–3603, L3659–3685 | `impl Solver` exact-wall-map pose builders (`map_pose*`, `build_body_*`, `build_guard_body_*`) and launches (`launch_map_rates`, `launch_map_guard`, `launch_map_sums`, `launch_map_surface_sums`) | Private `impl Solver` methods |
| `wcsph/tests.rs` | L4475–4975 | Unit tests (`#[cfg(test)]`) | Test-only |

### 2.2 `crates/particlesimulation/src/wall_map.rs` (`1,487` lines -> `crates/particlesimulation/src/wall_map/`)

Note that `wall_map/half.rs` (`111` lines), `wall_map/reach.rs` (`141` lines), and `wall_map/sparse.rs` (`957` lines) already live under `src/wall_map/`. Moving `wall_map.rs` into `wall_map/mod.rs` + focused submodules eliminates the Rust 2015/2018 split-file pattern and keeps every file `<= 450` lines:

| Target Submodule | Current Line Range in `wall_map.rs` | Symbols / Responsibility |
| --- | --- | --- |
| `wall_map/mod.rs` | L1–45, L785–803 | PTX constants (`WALL_MAP*_PTX`), grid constants (`NODES_PER_SPACING`, `FIELDS`, `MAX_MAP_NODES`, `CENTRAL_FIELDS`, `MAX_CENTRAL_VISCOUS_CFL`), submodule wiring (`half`, `reach`, `sparse`, `shape`, `integrate`, `dense`, `physics`), `build_maps*` facade |
| `wall_map/shape.rs` | L46–174 | `WallShape`, `Part`, ray-solid intersection & SDF evaluation |
| `wall_map/integrate.rs` | L175–520 | `WallSample`, `times`, closed-form Wendland C2 ray integrals, `wall_lattice_anchor`, `wall_lattice_sum`, `exact_sample` |
| `wall_map/dense.rs` | L521–784 | `WallMap`, `map_size`, dense grid builder & interpolation (shares `WallShape` + `exact_sample` with `sparse.rs`) |
| `wall_map/physics.rs` | L804–1044 | `check_settings`, `wendland_c2_flat_wall_s`, `Oil`, `WallMotion`, `wall_rates`, `pinch_weight`, `ksum_overlap_cap`, `guard_wedge_displacement`, `guard`, `GuardTotals`, `wall_load` |
| `wall_map/tests.rs` | L1045–1487 | Unit tests (`#[cfg(test)]`) |

---

## 3. CUDA Kernel Inventory (`kernels/*.cu`, ~5,572 lines across core 5 files)

Every `__global__` entry function across `kernels/{wcsph,listless,listless_slim,wall_map,wall_map_fast}.cu` classified by post-`M1-123` status:

| File | Total `__global__` | Active in Promoted Default Stack | Retained for Legacy / FP64 / Ablation | Dead Upon `RETIRE_DEAD` Removal |
| --- | ---: | --- | --- | --- |
| `kernels/listless_slim.cu` (739 L) | `12` | **All `12`** (`ps_listless_density_rate_slim_f32_*` [4], `ps_listless_rates_nodrho_slim_f32_*` [6], `ps_listless_shift_map_slim_f32_*` [2]) | `0` | `0` |
| `kernels/listless.cu` (1,138 L) | `12` | **`9`** (`bounds_and_pack`, `update_rho`, `update_vel`, `kick_and_update_vel`, `repack_pos`, `rates_f32` [when `density_rate_from_new_velocity == false`], `ksum_f32`, `surface_flags_map_f32`, `density_reset_two_sided`) | **`3`** (`rates_nodrho_f32`, `density_rate_f32`, `shift_map_f32` — superseded by `listless_slim.cu`; can be retired once `listless_slim_f32` is collapsed!) | `0` (3 collapsible under `MERGE_DUPLICATE`) |
| `kernels/wall_map_fast.cu` (1,566 L) | `15` | **All `15`** (`ps_wall_map_rates_multi_f32_{000..111}` [8], `drho_multi_f32_{noclamp,clamp}` [2], `sums_multi_f32`, `sums_lat_f32`, `project_shift_and_apply_multi_f32`, `guard_multi_f32`, `guard_pushback_f64`), compiled in `sparse_half` (default) + `sparse`/`half`/dense variants | Dense/non-half variants retained for `wall_map_sparse = false` / `f32` fallback | `0` |
| `kernels/wall_map.cu` (849 L) | `20` | `0` (superseded on FP32 by `wall_map_fast.cu`) | **`12`** reach-enabled + FP64 reference/parity kernels (`ps_wall_map_rates{,_f32,_central,_central_f32}_reach`, `pinch_accum`, `pinch_drho_finalize`, `sums_reach`, `surface_sums_reach`, `kernel_sum`, `guard_reach`, `guard_wedge_f64`, `project_shift_reach`) | **`8`** non-reach duplicate entry points once `wall_map_reach_test` is always-on (`MERGE_DUPLICATE`), plus retired `wall_barrier_*` / `inward_damping` / `ghost_ramp` branches inside `wall_map_rates_impl` |
| `kernels/wcsph.cu` (1,280 L) | `46` | **`6`** (`ps_wcsph_kick`, `ps_wcsph_integrate`, `ps_wcsph_integrate_exclude`, `ps_reduce_wall_loads_stage1`, `ps_reduce_wall_loads_stage2`, `ps_pack_guard_status`) | **`25`** legacy FP64 / dummy-wall / non-listless kernels (`ps_wall_ghost_velocity`, `ps_wall_pressure`, `ps_wcsph_rates{,_f32,_bodies,_bodies_f32}`, `ps_wcsph_density_rate{,_f32}`, `ps_density_reset{,_f32}`, `ps_kernel_sum{,_f32}`, `ps_wall_kinematics`, `ps_particle_shift{,_map,_f32,_map_f32}`, `ps_apply_shift`, `ps_surface_flags{,_f32,_map,_map_f32}`, `ps_density_reset_two_sided`) | **`15`** (`ps_wcsph_rates{,_bodies}_profile{,_f32}` [4], `ps_wcsph_density_rate_profile{,_f32}` [2], `ps_wcsph_rates{,_bodies}_tension{,_f32}` [4], `ps_wall_no_penetration` [1], `ps_density_follows_shift{,_map}` + `ps_apply_density_shift` [3], `ps_wall_mirror_point{,_f32}` [2], `ps_tension_switch` [1] — note 17 entries total!) |

---

## 4. Explicit Precision Boundary Table (Decision 0037 Precision Bar)

| Data / Computation Domain | Precision | Storage / Kernel Location | Justification & Invariant |
| --- | --- | --- | --- |
| Canonical particle state (`x, y, z, vx, vy, vz, rho`) | **FP64 (`f64`)** | `DeviceParticles`, `Solver::rho`, `ps_wcsph_integrate*`, `ps_listless_kick_and_update_vel`, `ps_listless_update_rho` | Prevents secular position/density drift over `10^5–10^6` steps; matches `saved_state.rs` checkpoint contract. |
| `MassLedger` & emitter/drain counts | **FP64 / `u64`** | `pool.rs`, `kernels/pool.cu` (`-fmad=false`) | Exact mass & particle count conservation every step (`ledger_closes_every_step == true`). |
| Rigid-body kinematics & poses (`R, x0, v0, omega`) | **FP64 (`f64`)** | `kinematics.rs`, `wcsph.rs` (`map_pose_at`), `ps_wall_map_guard_pushback_f64` | Exact body-frame inverse rotation and gear-mesh phase alignment over thousands of revolutions. |
| Wall loads, torques & guard impulses | **FP64 (`f64`)** | `WallLoad`, `BodyLoads`, `GuardTotals`, `ps_reduce_wall_loads_stage{1,2}` | Avoids catastrophic cancellation in torque sums across `10^5–10^6` particles. |
| `wall_map_guard` pushback & 2-body wedge | **FP64 (`f64`)** | `ps_wall_map_guard_pushback_f64`, `ps_wall_map_guard_wedge_f64` | Exact surface recovery (`0` deep-inside particles, exact Newton 3rd-law impulse accounting). |
| Dyadic-cell working arrays (`pos_drho_s`, `vel_s`) | **FP32 (`float4`)** | `ListlessState`, `ps_listless_bounds_and_pack` | Relative to cell origin (`x - origin_f64`), keeping `~10^-7 m` local precision while eliminating `sm_86` 1:64 FP64 ALU bottleneck. |
| Fluid-fluid pair rates, density rate & shift | **FP32 (`float`)** | `kernels/listless_slim.cu`, `kernels/listless.cu` | Validated in `M1-115` (`0.226 GPU-h/s`, `39` passing small-set checks, `0.00000%` torque drift). |
| Multi-body wall-map rates, sums & shift projection | **FP32 (`float`)** | `kernels/wall_map_fast.cu` | Validated in `M1-115` and `M1-122` (`0.04%` max speed parity vs FP64 reference, `0` guard-use diff). |
| Narrow-band `4×4×4` sparse wall-map node tables | **FP16 (`__half` / `u16`)** | `wall_map/half.rs`, `wall_map/sparse.rs`, `wall_map_fast_sparse_half.ptx` | Decoded to FP32 in registers prior to trilinear interpolation; `max |ΔS| <= 2.5e-4`, `0 ULP` dense-vs-sparse parity, `7–9x` memory reduction vs dense FP32. |

---

## 5. Recommended 3-Stage Atomic Execution Plan for `M1-123`

Splitting `M1-123` into 3 clean, reviewable stages prevents giant unreviewable diffs and isolates behavior changes from structural refactoring:

1. **Stage 1 — Flag Retirement & Dead Kernel Cleanup (Zero Behavior Change on Active Paths):**
   - Remove the `19` `RETIRE_DEAD` fields from `WcsphParams`, `validate_run_controls`, `wall_map.rs`, `kernels/wcsph.cu`, `kernels/wall_map.cu`, and retired tests/stale JSON keys.
   - Eliminates `11 / 17` stack-frame PTX kernels and the sole `rustc` warning (`tests/tension_control.rs`).
   - Gate: `cargo test --workspace`, `cargo deny`, `audit_flags.py --check` (updated), `ptxas -v` check.
2. **Stage 2 — Default-Stack Promotion, Duplicate Switch Collapse & GPU Verification (Decision 0038):**
   - Open operator-owned Decision 0038 PR; collapse `7` `MERGE_DUPLICATE` switches and promote the `21` `PROMOTE_DEFAULT` + `2` `CORE_PARAM` (`cfl`, `guard_interval_steps`) defaults.
   - Update legacy FP64 / dummy-wall regression fixtures in `cases/` and `tests/` to explicitly specify legacy opt-outs (`exact_wall_map: false` or `precision: "f64"`).
   - Freeze `RULES.md` (with Gate 7 populated from `R26/A133`) and execute full RTX A2000 verification (`RUNPLAN.md` Stages A–G) via `verify_m1_123.py`.
3. **Stage 3 — Pure Structural Module Decomposition & Zero-Warning Lint Hygiene:**
   - Split `wcsph.rs` (`4,975` L) -> `wcsph/` submodules and `wall_map.rs` (`1,487` L) -> `wall_map/` submodules with zero behavior change.
   - Install/run `cargo clippy --workspace --all-targets -- -D warnings` (`0` warnings) and re-verify host + GPU test suites.
