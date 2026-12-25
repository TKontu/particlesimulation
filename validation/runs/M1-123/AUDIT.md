# M1-123 — `WcsphParams` Complete Flag Audit & Decision 0038 Table

**Authorship & status:** LLM-built (R26/A134, updated R26/A139 Stage 1 & R26/A140 Stage 2), not expert-reviewed. Stage 1 retired all `19` `RETIRE_DEAD` fields; Stage 2 (Decision 0038) collapsed all `7` `MERGE_DUPLICATE` switches and promoted all `23` defaults (`71 -> 45` fields).
**Source audited:** `crates/particlesimulation/src/wcsph/params.rs` (`45` fields, 100% covered and machine-checked by `python3 -I validation/runs/M1-123/audit_flags.py --check`).
**Machine-readable record:** [flag_audit.json](flag_audit.json).

---

## 1. Classification Summary

| Classification | Count | Meaning |
| --- | ---: | --- |
| `CORE_PARAM` | 17 | Fundamental physical/numerical/run parameters kept as normal config fields (with `cfl` and `guard_interval_steps` default updates). |
| `PROMOTE_DEFAULT` | 21 | Validated `cuda-floor-030` + `wall_map_pinch_relief` + `wall_map_sparse` + M1-118 foundation cures promoted to default. |
| `MERGE_DUPLICATE` | 0 | Overlapping fast-path switches collapsed cleanly into the promoted default FP32/FP16 sparse path. |
| `KEEP_OPT_IN` | 7 | Still-needed opt-in, diagnostic (`M1-036/RULES.md` §4), or legacy fixture knobs. |
| `RETIRE_DEAD` | 0 | Rejected, superseded, or dead opt-in flags accumulated across `M1-015`–`M1-122`. |
| **Total** | **45** | **Net `WcsphParams` size after `M1-123`: `45` fields (`-0` removed/collapsed).** |

---

## 2. Draft Decision 0038 Promotion & Retirement Summary Table

> [!NOTE]
> Operator-owned Decision 0038 PR will be opened during `M1-123` execution (after `M1-035` R26/A133 closes and `M1-123` GPU verification passes). The table below is the exact pre-committed draft specification.

### 2.1 Promoted Defaults (`PROMOTE_DEFAULT` + `CORE_PARAM` Default Updates)

| Field | Line | Current Default | Proposed Default | Origin | Legacy Fixture / Opt-Out Note |
| --- | ---: | --- | --- | --- | --- |
| `riemann_dissipation_limiter` | L45 | `true` | `true` | M1-001 | Legacy M1-001/M1-002 cases explicitly set false if testing full acoustic dissipation. |
| `riemann_dissipation_min_beta` | L50 | `0.5` | `0.5` | M1-118 | Validated in M1-115 Stage 2a (39 passing checks, tank_h40 3/3) and M1-122 FZG C-PT. |
| `riemann_dissipation_gravity_cut` | L57 | `0.018` | `0.018` | M1-118 | Validated in M1-115 Stage 2a and M1-122 FZG C-PT. |
| `riemann_dissipation_froude_scale` | L63 | `40.0` | `40.0` | M1-118 | Validated in M1-115 Stage 2a and M1-122 FZG C-PT. |
| `precision` | L84 | `Precision::F32` | `Precision::F32` | M1-007 / M1-115 | Keep Precision::F64 variant opt-in for FP64 reference/parity regression tests. |
| `density_diffusion_delta` | L93 | `0.1` | `0.1` | M1-012 | Legacy dam-break/hydrostatic tests without delta-SPH explicitly set 0.0. |
| `particle_shifting` | L98 | `2.0` | `2.0` | M1-015 | Legacy unit tests checking unshifted motion explicitly set 0.0. |
| `shift_interval_steps` | L103 | `3` | `3` | M1-115 | Tests checking single-step shift parity set shift_interval_steps = 1. |
| `shift_wall_tangent_exact_normal` | L108 | `true` | `true` | M1-103 | Becomes the sole wall-shift rule once legacy modes are retired. |
| `tensile_pressure_floor_pa` | L125 | `Some(-100_000.0)` | `Some(-100_000.0)` | M1-017 / M1-035 | ring_2mm keeps explicit own_option 0.0; legacy tests set null if needed. |
| `density_rate_from_new_velocity` | L132 | `true` | `true` | M1-060 | ring_2mm keeps explicit own_option false; legacy Euler tests set false. |
| `density_reset_interval_steps` | L140 | `100` | `100` | M1-064 / M1-108 | Tests requiring no density reset explicitly set 0. |
| `density_reset_two_sided` | L146 | `true` | `true` | M1-096 | Validated in M1-035, M1-115, and M1-122. |
| `density_reset_relaxation` | L153 | `0.02` | `0.02` | M1-108 | Validated in M1-108, M1-035, M1-115, and M1-122. |
| `wall_dissipation_normal_only` | L157 | `true` | `true` | M1-056 | Standard in locked scheme and cuda-floor-030. |
| `exact_wall_map` | L161 | `true` | `true` | M1-080 | Legacy dummy-wall tests and tank_drain cases explicitly set exact_wall_map = false. |
| `wall_map_guard` | L165 | `true` | `true` | M1-087 | Standard in locked scheme, cuda-floor-030, and M1-122. |
| `wall_map_sparse` | L171 | `true` | `true` | M1-116 | Unlocks 1.0-1.5 mm cases on RTX A2000 12 GB; keep opt-out false for dense parity tests. |
| `wall_map_ksum_lattice` | L176 | `true` | `true` | M1-103 | Standard in locked scheme and cuda-floor-030. |
| `wall_map_corner_exact_normal` | L182 | `true` | `true` | M1-106 / M1-118 | Validated on rest_edges_4mm and collector_tank. |
| `wall_map_pinch_relief` | L192 | `true` | `true` | M1-121 / M1-122 | 0 ULP change on single walls >= 0.45 dp; 5/5 FZG C-PT cases pass 9/9 health gates. |

### 2.2 Collapsed Duplicate Fast-Path Switches (`MERGE_DUPLICATE` — Collapsed in Stage 2, R26/A140)

| Field | Origin | Folded Into | Rationale |
| --- | --- | --- | --- |
| `shift_single_precision` | M1-115 | `COLLAPSED -> precision == Precision::F32` | Always active when precision == Precision::F32 (FP32 pair sums, FP64 cap/surface). |
| `listless_float4` | M1-115 | `COLLAPSED -> precision == F32 && exact_wall_map` | Always active on promoted FP32 exact_wall_map path. |
| `listless_slim_f32` | M1-115 | `COLLAPSED -> precision == F32 && exact_wall_map` | Always active inside FP32 listless path (kernels/listless_slim.cu, 0 B spill). |
| `wall_map_fast_f32` | M1-115 | `COLLAPSED -> precision == F32 && exact_wall_map` | Always active on promoted FP32 exact_wall_map path (kernels/wall_map_fast.cu). |
| `wall_map_half` | M1-115 | `COLLAPSED -> precision == F32 && exact_wall_map` | Always active on promoted FP32 exact_wall_map path (IEEE f16 storage decoded to FP32). |
| `wall_map_reach_test` | M1-115 | `COLLAPSED -> always-on inside exact_wall_map` | 0 ULP bit-identical block-reach skip bitmap; always built for exact_wall_map. |
| `wall_map_corner_convex_only` | M1-118 | `COLLAPSED -> always-on inside wall_map_corner_exact_normal` | Half-space convexity gate always applied whenever wall_map_corner_exact_normal is on. |

### 2.3 Retired Dead / Superseded Flags (`RETIRE_DEAD` — Removed in Stage 1, R26/A139)

| Field | Origin | Status | Rationale |
| --- | --- | --- | --- |
| `riemann_dissipation_low_mach_cut` | M1-118 | `REMOVED` (Stage 1) | Superseded by riemann_dissipation_gravity_cut + froude_scale (zero-gravity safe); 0 uses in cases/small_set. |
| `no_shift_at_walls` | M1-072 | `REMOVED` (Stage 1) | Superseded by shift_wall_tangent_exact_normal (M1-103); false in M1-035/SCHEME.json. |
| `shift_tangent_at_walls` | M1-094 | `REMOVED` (Stage 1) | Inward-only G-normal shift projection superseded by shift_wall_tangent_exact_normal (M1-103). |
| `shift_wall_tangent_symmetric` | M1-099 | `REMOVED` (Stage 1) | Symmetric G-normal shift projection superseded by shift_wall_tangent_exact_normal (M1-103). |
| `wall_density_prescribed_velocity` | M1-047 | `REMOVED` (Stage 1) | Rejected wall continuity-velocity experiment; 0 uses in cases/ and small_set/. |
| `density_reset_two_sided_below_ksum` | M1-118 | `REMOVED` (Stage 1) | Rejected M1-118 jet_032 threshold experiment; not in cuda-floor-030, 0 uses in cases/small_set. |
| `no_suction_below_kernel_sum` | M1-068 | `REMOVED` (Stage 1) | Superseded by tensile_pressure_floor_pa + density_reset_two_sided + wall_map_pinch_relief. |
| `wall_density_ghost_within_spacings` | M1-055 | `REMOVED` (Stage 1) | Companion to retired wall_density_prescribed_velocity; 0 uses in cases/small_set. |
| `wall_density_ghost_ramp_spacings` | M1-118 | `REMOVED` (Stage 1) | Rejected M1-118 C2c ramp experiment on top of wall_density_prescribed_velocity. |
| `wall_density_ghost_impact_mach` | M1-118 | `REMOVED` (Stage 1) | Rejected M1-118 C2c impact-Mach gate on top of wall_density_ghost_within_spacings. |
| `wall_barrier_spacings` | M1-118 | `REMOVED` (Stage 1) | Rejected M1-118 B3_B1 barrier; superseded by M1-122 steric contact barrier in wall_map_pinch_relief. |
| `wall_barrier_stiffness` | M1-118 | `REMOVED` (Stage 1) | Companion stiffness parameter to retired wall_barrier_spacings. |
| `wall_barrier_exponent` | M1-118 | `REMOVED` (Stage 1) | Companion exponent parameter to retired wall_barrier_spacings. |
| `wall_barrier_damping` | M1-118 | `REMOVED` (Stage 1) | Companion damping parameter to retired wall_barrier_spacings. |
| `wall_no_penetration` | M1-069 | `REMOVED` (Stage 1) | Dummy-wall mirror-velocity backstop superseded by wall_map_guard (incompatible with listless_float4). |
| `wall_map_inward_damping` | M1-099 | `REMOVED` (Stage 1) | Rejected M1-099 wall-only inward Riemann damping; false in M1-035/SCHEME.json and cuda-floor-030. |
| `scheme_profile` | M1-074 | `REMOVED` (Stage 1) | Completed M1-074 DualsphysicsLike comparison profile; 0 uses in cases/ and small_set/. |
| `tension_control` | M1-078 | `REMOVED` (Stage 1) | Rejected non-conservative delta-plus tension switch (incompatible with listless_float4). |
| `density_follows_shift` | M1-083 | `REMOVED` (Stage 1) | Rejected M1-083 experiment (incompatible with shift_single_precision, shift_interval_steps>1, listless_float4). |

---

## 3. Complete 45-Field Inventory

| # | Field | Type | Current Default | Class | Proposed Default | Files (`src`/`tst`/`cu`/`case`/`ss`/`run`) | Rationale |
| ---: | --- | --- | --- | --- | --- | --- | --- |
| 1 | `h_ratio` | `f64` | `1.5` | `CORE_PARAM` | `1.5` | `10/3/0/35/1/27` | Fundamental smoothing-length ratio h / dp (Wendland C2 support 2h). |
| 2 | `sound_speed_factor` | `f64` | `10.0` | `CORE_PARAM` | `10.0` | `2/0/0/1/0/3` | Fundamental WCSPH artificial sound-speed multiplier c0 / sqrt(2 g H). |
| 3 | `viscosity_pa_s` | `f64` | `1.0e-3` | `CORE_PARAM` | `1.0e-3` | `13/23/0/38/2/16` | Fundamental physical liquid dynamic viscosity [Pa s]. |
| 4 | `gravity_m_s2` | `f64` | `9.81` | `CORE_PARAM` | `9.81` | `10/8/0/33/4/11` | Fundamental physical gravity magnitude along -z [m/s^2]. |
| 5 | `wall_layers` | `u32` | `3` | `CORE_PARAM` | `3` | `10/3/0/35/1/10` | Dummy wall layer count; still validated by legacy dummy-wall cases and SceneCase::validate. |
| 6 | `cfl` | `f64` | `0.41` | `CORE_PARAM` | `0.41` | `11/11/0/35/3/50` | Acoustic/advective Courant number; promoted default 0.25 -> 0.41 per M1-115 cuda-floor-030. |
| 7 | `damping_time_s` | `f64` | `0.05` | `CORE_PARAM` | `0.05` | `6/19/0/38/2/7` | Initial velocity-relaxation time constant tau [s] (0 = off). |
| 8 | `damping_end_s` | `f64` | `1.0` | `CORE_PARAM` | `1.0` | `3/3/0/20/1/5` | Simulation time [s] at which initial velocity relaxation ends. |
| 9 | `end_time_s` | `f64` | `1.5` | `CORE_PARAM` | `1.5` | `11/17/0/38/5/94` | Target simulated physical end time [s]. |
| 10 | `sample_depth_fractions` | `Vec<f64>` | `vec![0.25, 0.5, 0.75]` | `CORE_PARAM` | `vec![0.25, 0.5, 0.75]` | `2/0/0/1/0/7` | Hydrostatic tank pressure sampling depth fractions. |
| 11 | `residual_velocity_fraction` | `f64` | `0.01` | `CORE_PARAM` | `0.01` | `2/0/0/1/0/3` | Hydrostatic tank acceptance threshold on residual velocity / sqrt(g H). |
| 12 | `pressure_tolerance` | `f64` | `0.02` | `CORE_PARAM` | `0.02` | `2/0/0/1/0/3` | Hydrostatic tank acceptance relative pressure error tolerance. |
| 13 | `max_neighbours` | `u32` | `192` | `CORE_PARAM` | `192` | `8/13/0/38/2/18` | Per-particle neighbour cap for legacy stored/pooled neighbour lists. |
| 14 | `neighbour_pool_entries` | `Option<u32>` | `None` | `KEEP_OPT_IN` | `None` | `4/3/0/0/0/6` | Pool sizing override for legacy/dummy-wall and FP64 neighbour-list paths. |
| 15 | `riemann_dissipation_limiter` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `9/19/0/37/1/21` | Zhang et al. low-dissipation Riemann limiter; core part of locked scheme and cuda-floor-030. |
| 16 | `riemann_dissipation_min_beta` | `f64` | `0.5` | `PROMOTE_DEFAULT` | `0.5` | `3/7/0/34/3/40` | Fluid-fluid low-speed Riemann dissipation floor beta_min (paired with gravity_cut & froude_scale). |
| 17 | `riemann_dissipation_gravity_cut` | `f64` | `0.018` | `PROMOTE_DEFAULT` | `0.018` | `3/7/0/34/3/24` | Dimensionless gravity-velocity cutoff c_v; zero-gravity safe (ring_2mm, couette_050). |
| 18 | `riemann_dissipation_froude_scale` | `f64` | `40.0` | `PROMOTE_DEFAULT` | `40.0` | `3/7/0/34/3/24` | Dimensionless Froude-to-Mach floor cap k_g scaling inversely with c0 across water/oil. |
| 19 | `wall_velocity` | `WallVelocity` | `WallVelocity::Mirror` | `KEEP_OPT_IN` | `WallVelocity::Mirror` | `10/8/0/11/3/6` | Dummy-wall ghost velocity rule needed by legacy cases/couette fixtures. |
| 20 | `viscosity_form` | `ViscosityForm` | `ViscosityForm::Morris` | `KEEP_OPT_IN` | `ViscosityForm::Morris` | `17/8/1/11/3/40` | Active diagnostic/ablation choice (MonaghanCentral required by M1-036 RULES.md §4 & couette). |
| 21 | `viscous_cfl` | `f64` | `0.125` | `CORE_PARAM` | `0.125` | `11/9/0/11/0/43` | Viscous time-step coefficient (<= 0.05 enforced for MonaghanCentral on wall maps). |
| 22 | `hydrostatic_init` | `bool` | `true` | `CORE_PARAM` | `true` | `7/12/0/37/3/10` | Initialise liquid density hydrostatically vs uniform rho0. |
| 23 | `wall_acceleration_pressure` | `bool` | `false` | `KEEP_OPT_IN` | `false` | `4/3/0/10/0/9` | Legacy dummy-wall Adami acceleration term (always active on exact_wall_map). |
| 24 | `precision` | `Precision` | `Precision::F32` | `PROMOTE_DEFAULT` | `Precision::F32` | `15/24/3/36/6/58` | Promote FP32 hot-loop math (with FP64 canonical state/ledgers/kinematics) to default. |
| 25 | `guard_interval_steps` | `u32` | `50` | `CORE_PARAM` | `50` | `12/12/0/37/2/8` | Device guard readback cadence [steps]; promoted default 1 -> 50 per cuda-floor-030. |
| 26 | `density_diffusion_delta` | `f64` | `0.1` | `PROMOTE_DEFAULT` | `0.1` | `3/13/0/36/0/12` | Molteni & Colagrossi delta-SPH density diffusion coefficient; standard in locked scheme. |
| 27 | `particle_shifting` | `f64` | `2.0` | `PROMOTE_DEFAULT` | `2.0` | `8/21/0/36/1/13` | Lind et al. / Sun et al. particle shifting coefficient A; standard in locked scheme. |
| 28 | `shift_interval_steps` | `u32` | `3` | `PROMOTE_DEFAULT` | `3` | `6/10/0/34/3/23` | Outer-step shifting cadence M = 3 (Lever 2A); validated in cuda-floor-030. |
| 29 | `shift_wall_tangent_exact_normal` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `4/12/1/36/1/19` | Exact-normal wall-tangent shift projection; supersedes all other wall-shift modes. |
| 30 | `speed_guard_fraction` | `f64` | `0.1` | `CORE_PARAM` | `0.1` | `6/12/0/4/2/22` | Weakly compressible speed guard threshold max |u| / c0. |
| 31 | `wall_pressure` | `WallPressure` | `WallPressure::Pair` | `KEEP_OPT_IN` | `WallPressure::Pair` | `7/6/0/13/0/4` | Dummy-wall pressure model (Pair vs Adami) needed by legacy cases/ fixtures. |
| 32 | `wall_pressure_non_negative` | `bool` | `false` | `KEEP_OPT_IN` | `false` | `7/9/0/11/4/43` | Actively used by ring_2mm (small_set) and M1-036 RULES.md §4 --no-wall-suction diagnostic. |
| 33 | `tensile_pressure_floor_pa` | `Option<f64>` | `Some(-100_000.0)` | `PROMOTE_DEFAULT` | `Some(-100_000.0)` | `9/13/1/36/2/24` | Fluid tensile pressure floor (-100 kPa); validated across M1-035, M1-115, and M1-122. |
| 34 | `density_rate_from_new_velocity` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `4/14/1/36/3/12` | Symplectic two-pass update order (density rate from updated velocity, Decision 0013). |
| 35 | `density_reset_interval_steps` | `u32` | `100` | `PROMOTE_DEFAULT` | `100` | `4/13/0/36/1/23` | Periodic density reset cadence (every 100 steps); standard in locked scheme. |
| 36 | `density_reset_two_sided` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `6/9/2/36/1/21` | Marrone-gated two-sided density reset outside the 2h free-surface band. |
| 37 | `density_reset_relaxation` | `f64` | `0.02` | `PROMOTE_DEFAULT` | `0.02` | `3/6/0/36/1/15` | Relaxation factor beta = 0.02 damping hydrostatic-wipeout acoustic impulse. |
| 38 | `wall_dissipation_normal_only` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `8/7/0/36/1/13` | Wall Riemann dissipation acts along wall normal only, preventing spurious sliding drag. |
| 39 | `exact_wall_map` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `16/16/1/36/2/53` | Exact-wall map boundaries without dummy wall particles; core production wall model. |
| 40 | `wall_map_guard` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `12/12/1/36/4/118` | Exact-wall map surface backstop with impulse/load accounting. |
| 41 | `wall_map_sparse` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `13/13/0/34/2/11` | Block-sparse 4x4x4 exact-wall map storage; 0 ULP bit-identical to dense, 2.4-4.6x smaller. |
| 42 | `wall_map_ksum_lattice` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `4/11/0/36/1/13` | Discrete-lattice-consistent wall kernel sum S_lat for ksum/density reset. |
| 43 | `wall_map_corner_exact_normal` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `4/12/0/36/2/25` | Exact-normal wall pressure at sharp convex edges/corners (absorbs convex-only gate). |
| 44 | `wall_map_pinch_relief` | `bool` | `true` | `PROMOTE_DEFAULT` | `true` | `7/8/0/34/2/8` | Decision 0035 sub-dp multi-body pinch relief + M1-122 trailing-flank suction cure. |
| 45 | `reorder_every` | `u32` | `0` | `KEEP_OPT_IN` | `0` | `7/2/0/0/3/42` | Periodic cell-order reorder for circulation-pool cases (refused on closed-housing cases). |

---

## 4. Precision Boundary Summary (Cross-Ref `ARCHITECTURE_PLAN.md`)

- **FP64 (`double`) — Mandatory Canonical & Conservation Boundaries:** particle positions `(x, y, z)`, velocities `(vx, vy, vz)`, density `rho`, `MassLedger` accounting, rigid-body kinematics/poses (`RotatingBody`), wall-load/torque reductions (`BodyLoads`, `WallLoad`), guard impulse totals (`GuardTotals`), and `wall_map_guard` pushback (`ps_wall_map_guard_pushback_f64`).
- **FP32 (`float`) — Validated Hot Compute & Working Arrays:** dyadic-cell packed working arrays (`pos_drho_s`, `vel_s`), fluid-fluid pair loops (`listless_slim.cu`, `listless.cu`), multi-body wall-map rates/sums/shift projection (`wall_map_fast.cu`), and fluid shift pair sums (`precision == Precision::F32`).
- **FP16 (`__half` / `u16`) — Validated Storage Compression:** narrow-band block-sparse `4×4×4` wall-map node tables (`wall_map_fast_sparse_half.ptx`, `wall_map_sparse_half.ptx`) decoded to FP32 in registers before trilinear interpolation (`max |ΔS| <= 2.5e-4`, `0` ULP dense vs sparse).
