# M1-123 — `WcsphParams` Complete Flag Audit & Draft Decision 0038 Table

**Authorship & status:** LLM-built (R26/A134), not expert-reviewed. Offline preparation package (zero GPU, zero `crates/`/`kernels/` edits).
**Source audited:** `crates/particlesimulation/src/wcsph.rs` (`71` fields, 100% covered and machine-checked by `python3 -I validation/runs/M1-123/audit_flags.py --check`).
**Machine-readable record:** [flag_audit.json](flag_audit.json).

---

## 1. Classification Summary

| Classification | Count | Meaning |
| --- | ---: | --- |
| `CORE_PARAM` | 17 | Fundamental physical/numerical/run parameters kept as normal config fields (with `cfl` and `guard_interval_steps` default updates). |
| `PROMOTE_DEFAULT` | 21 | Validated `cuda-floor-030` + `wall_map_pinch_relief` + `wall_map_sparse` + M1-118 foundation cures promoted to default. |
| `MERGE_DUPLICATE` | 7 | Overlapping fast-path switches collapsed cleanly into the promoted default FP32/FP16 sparse path. |
| `KEEP_OPT_IN` | 7 | Still-needed opt-in, diagnostic (`M1-036/RULES.md` §4), or legacy fixture knobs. |
| `RETIRE_DEAD` | 19 | Rejected, superseded, or dead opt-in flags accumulated across `M1-015`–`M1-122`. |
| **Total** | **71** | **Net `WcsphParams` size after `M1-123`: `45` fields (`-26` removed/collapsed).** |

---

## 2. Draft Decision 0038 Promotion & Retirement Summary Table

> [!NOTE]
> Operator-owned Decision 0038 PR will be opened during `M1-123` execution (after `M1-035` R26/A133 closes and `M1-123` GPU verification passes). The table below is the exact pre-committed draft specification.

### 2.1 Promoted Defaults (`PROMOTE_DEFAULT` + `CORE_PARAM` Default Updates)

| Field | Line | Current Default | Proposed Default | Origin | Legacy Fixture / Opt-Out Note |
| --- | ---: | --- | --- | --- | --- |
| `cfl` | L53 | `0.25` | `0.41` | M1-001 / M1-115 | Legacy FP64/M1-035 locked fixtures explicitly set cfl = 0.25 in JSON. |
| `riemann_dissipation_limiter` | L75 | `false` | `true` | M1-001 | Legacy M1-001/M1-002 cases explicitly set false if testing full acoustic dissipation. |
| `riemann_dissipation_min_beta` | L83 | `0.0` | `0.5` | M1-118 | Validated in M1-115 Stage 2a (39 passing checks, tank_h40 3/3) and M1-122 FZG C-PT. |
| `riemann_dissipation_gravity_cut` | L101 | `0.0` | `0.018` | M1-118 | Validated in M1-115 Stage 2a and M1-122 FZG C-PT. |
| `riemann_dissipation_froude_scale` | L109 | `0.0` | `40.0` | M1-118 | Validated in M1-115 Stage 2a and M1-122 FZG C-PT. |
| `precision` | L130 | `Precision::F64` | `Precision::F32` | M1-007 / M1-115 | Keep Precision::F64 variant opt-in for FP64 reference/parity regression tests. |
| `guard_interval_steps` | L135 | `1` | `50` | M1-007 / M1-115 | Step-exact host/GPU unit tests keep explicit guard_interval_steps = 1 if needed. |
| `density_diffusion_delta` | L139 | `0.0` | `0.1` | M1-012 | Legacy dam-break/hydrostatic tests without delta-SPH explicitly set 0.0. |
| `particle_shifting` | L144 | `0.0` | `2.0` | M1-015 | Legacy unit tests checking unshifted motion explicitly set 0.0. |
| `shift_interval_steps` | L151 | `1` | `3` | M1-115 | Tests checking single-step shift parity set shift_interval_steps = 1. |
| `shift_wall_tangent_exact_normal` | L217 | `false` | `true` | M1-103 | Becomes the sole wall-shift rule once legacy modes are retired. |
| `tensile_pressure_floor_pa` | L234 | `None` | `Some(-100_000.0)` | M1-017 / M1-035 | ring_2mm keeps explicit own_option 0.0; legacy tests set null if needed. |
| `density_rate_from_new_velocity` | L247 | `false` | `true` | M1-060 | ring_2mm keeps explicit own_option false; legacy Euler tests set false. |
| `density_reset_interval_steps` | L255 | `0` | `100` | M1-064 / M1-108 | Tests requiring no density reset explicitly set 0. |
| `density_reset_two_sided` | L263 | `false` | `true` | M1-096 | Validated in M1-035, M1-115, and M1-122. |
| `density_reset_relaxation` | L273 | `1.0` | `0.02` | M1-108 | Validated in M1-108, M1-035, M1-115, and M1-122. |
| `wall_dissipation_normal_only` | L345 | `false` | `true` | M1-056 | Standard in locked scheme and cuda-floor-030. |
| `exact_wall_map` | L356 | `false` | `true` | M1-080 | Legacy dummy-wall tests and tank_drain cases explicitly set exact_wall_map = false. |
| `wall_map_guard` | L362 | `false` | `true` | M1-087 | Standard in locked scheme, cuda-floor-030, and M1-122. |
| `wall_map_sparse` | L378 | `false` | `true` | M1-116 | Unlocks 1.0-1.5 mm cases on RTX A2000 12 GB; keep opt-out false for dense parity tests. |
| `wall_map_ksum_lattice` | L392 | `false` | `true` | M1-103 | Standard in locked scheme and cuda-floor-030. |
| `wall_map_corner_exact_normal` | L401 | `false` | `true` | M1-106 / M1-118 | Validated on rest_edges_4mm and collector_tank. |
| `wall_map_pinch_relief` | L428 | `false` | `true` | M1-121 / M1-122 | 0 ULP change on single walls >= 0.45 dp; 5/5 FZG C-PT cases pass 9/9 health gates. |

### 2.2 Collapsed Duplicate Fast-Path Switches (`MERGE_DUPLICATE`)

| Field | Line | Current Default | Folded Into | `src`/`tests`/`kernels` Files |
| --- | ---: | --- | --- | --- |
| `shift_single_precision` | L158 | `false` | folded into precision == Precision::F32 | `2` / `11` / `1` |
| `listless_float4` | L166 | `false` | folded into default FP32 exact_wall_map path | `3` / `9` / `1` |
| `wall_map_fast_f32` | L177 | `false` | folded into default FP32 exact_wall_map path | `3` / `6` / `1` |
| `listless_slim_f32` | L189 | `false` | folded into default FP32 exact_wall_map path | `2` / `4` / `1` |
| `wall_map_half` | L369 | `false` | folded into default FP32 exact_wall_map path (f16 storage) | `6` / `8` / `1` |
| `wall_map_corner_convex_only` | L410 | `false` | folded into wall_map_corner_exact_normal | `3` / `7` / `0` |
| `wall_map_reach_test` | L416 | `false` | always-on for exact_wall_map | `6` / `11` / `1` |

### 2.3 Retired Dead / Superseded Flags (`RETIRE_DEAD`)

| Field | Line | Origin | `src`/`tests`/`kernels`/`cases` Files | Exact Key References to Clean Up |
| --- | ---: | --- | --- | --- |
| `riemann_dissipation_low_mach_cut` | L91 | M1-118 | `2` / `1` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:510,513`; `crates/particlesimulation/src/wcsph.rs:91,97,834,1345,1347,1350,...(+3)`; `crates/particlesimulation/tests/gpu_tank_h40_cure.rs:18,24,29,34,39,52,...(+12)` |
| `no_shift_at_walls` | L195 | M1-072 | `2` / `10` / `1` / `2` | `crates/particlesimulation/src/wall_map.rs:1278`; `crates/particlesimulation/src/wcsph.rs:195,198,205,213,495,753,...(+6)`; `kernels/wcsph.cu:704`; `cases/couette/film_roll.json:36`; `cases/couette/film_thin.json:36` (+3 more in `flag_audit.json`) |
| `shift_tangent_at_walls` | L202 | M1-094 | `2` / `6` / `1` / `2` | `crates/particlesimulation/src/wall_map.rs:810`; `crates/particlesimulation/src/wcsph.rs:202,206,213,851,1229,1230,...(+3)`; `kernels/wcsph.cu:708`; `cases/couette/film_roll.json:40`; `cases/couette/film_thin.json:40` (+3 more in `flag_audit.json`) |
| `shift_wall_tangent_symmetric` | L209 | M1-099 | `2` / `5` / `1` / `2` | `crates/particlesimulation/src/wall_map.rs:811`; `crates/particlesimulation/src/wcsph.rs:209,214,852,1231,1232,1233,1237,4174`; `kernels/wcsph.cu:710`; `cases/couette/film_roll.json:42`; `cases/couette/film_thin.json:42` (+3 more in `flag_audit.json`) |
| `wall_density_prescribed_velocity` | L240 | M1-047 | `3` / `5` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:542,587`; `crates/particlesimulation/src/wall_map.rs:851,905,1279,1285,1286`; `crates/particlesimulation/src/wcsph.rs:240,293,296,302,320,492,...(+17)`; `crates/particlesimulation/tests/gpu_jet_vdens_hybrid.rs:42,66,69,74,80,90,...(+9)`; `crates/particlesimulation/tests/gpu_wall_density.rs:1,103,104,139,175` (+1 more in `flag_audit.json`) |
| `density_reset_two_sided_below_ksum` | L283 | M1-118 | `2` / `1` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:536,558,564`; `crates/particlesimulation/src/wcsph.rs:283,863,975,1319,1321,1324,3729,3775`; `crates/particlesimulation/tests/gpu_jet_vdens_hybrid.rs:3,12,25,28,29,46,...(+9)` |
| `no_suction_below_kernel_sum` | L292 | M1-068 | `2` / `7` / `0` / `0` | `crates/particlesimulation/src/wall_map.rs:853,1278`; `crates/particlesimulation/src/wcsph.rs:292,494,864,1329,1330,1332,...(+11)`; `crates/particlesimulation/tests/floor_by_kernel_sum.rs:1,46,47,49,50,92`; `crates/particlesimulation/tests/gpu_listless_float4.rs:51,59,60,373,449`; `crates/particlesimulation/tests/gpu_listless_slim.rs:7,295,319` |
| `wall_density_ghost_within_spacings` | L298 | M1-055 | `3` / `3` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:535,549,553,556,561`; `crates/particlesimulation/src/wall_map.rs:900,1285,1286`; `crates/particlesimulation/src/wcsph.rs:298,308,312,493,865,1020,...(+11)`; `crates/particlesimulation/tests/gpu_jet_vdens_hybrid.rs:2,7,22,43,48,66,...(+9)`; `crates/particlesimulation/tests/gpu_wall_density.rs:176` (+1 more in `flag_audit.json`) |
| `wall_density_ghost_ramp_spacings` | L306 | M1-118 | `3` / `1` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:535,551,562`; `crates/particlesimulation/src/wall_map.rs:901`; `crates/particlesimulation/src/wcsph.rs:300,306,866,1267,1269,1272,2988,3184`; `crates/particlesimulation/tests/gpu_jet_vdens_hybrid.rs:23,32,33,44,49,54,...(+9)` |
| `wall_density_ghost_impact_mach` | L316 | M1-118 | `3` / `1` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:535,554,563`; `crates/particlesimulation/src/wall_map.rs:904`; `crates/particlesimulation/src/wcsph.rs:308,316,867,1274,1276,1279,3073,3185`; `crates/particlesimulation/tests/gpu_jet_vdens_hybrid.rs:24,36,37,45,50,55,...(+9)` |
| `wall_barrier_spacings` | L324 | M1-118 | `3` / `1` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:580,592,601`; `crates/particlesimulation/src/wall_map.rs:906`; `crates/particlesimulation/src/wcsph.rs:318,324,326,331,336,868,...(+8)`; `crates/particlesimulation/tests/gpu_wall_map.rs:21,26,33,35,36,38,...(+5)` |
| `wall_barrier_stiffness` | L329 | M1-118 | `3` / `1` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:580,594,602`; `crates/particlesimulation/src/wall_map.rs:911`; `crates/particlesimulation/src/wcsph.rs:329,869,1288,1290,1293,3074,3187`; `crates/particlesimulation/tests/gpu_wall_map.rs:22,26,37,38,44,45,514` |
| `wall_barrier_exponent` | L334 | M1-118 | `3` / `1` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:580,596,603`; `crates/particlesimulation/src/wall_map.rs:911`; `crates/particlesimulation/src/wcsph.rs:334,870,1295,1297,1300,3075,3188`; `crates/particlesimulation/tests/gpu_wall_map.rs:23,26,39,40,44,45,515` |
| `wall_barrier_damping` | L339 | M1-118 | `3` / `1` / `0` / `0` | `crates/particlesimulation/src/saved_state.rs:581,598,604`; `crates/particlesimulation/src/wall_map.rs:912,913`; `crates/particlesimulation/src/wcsph.rs:339,871,1302,1304,1307,3076,3189`; `crates/particlesimulation/tests/gpu_wall_map.rs:24,26,41,42,44,45,...(+3)` |
| `wall_no_penetration` | L350 | M1-069 | `4` / `3` / `0` / `0` | `crates/particlesimulation/src/dam_break.rs:420`; `crates/particlesimulation/src/scene.rs:309,342,654,817`; `crates/particlesimulation/src/wall_map.rs:827,1287`; `crates/particlesimulation/tests/gpu_listless_float4.rs:62`; `crates/particlesimulation/tests/gpu_no_penetration.rs:1,53,177,188` (+1 more in `flag_audit.json`) |
| `wall_map_inward_damping` | L385 | M1-099 | `2` / `3` / `0` / `2` | `crates/particlesimulation/src/wall_map.rs:814,888`; `crates/particlesimulation/src/wcsph.rs:385,878,3067,3156`; `cases/couette/film_roll.json:47`; `cases/couette/film_thin.json:47`; `crates/particlesimulation/tests/gpu_wall_map_pinch.rs:52` (+2 more in `flag_audit.json`) |
| `scheme_profile` | L433 | M1-074 | `4` / `4` / `1` / `0` | `crates/particlesimulation/src/case.rs:289`; `crates/particlesimulation/src/scene.rs:310,654`; `crates/particlesimulation/src/wall_map.rs:825,1290`; `kernels/wcsph.cu:890`; `crates/particlesimulation/tests/gpu_mirror_point.rs:163,178` (+2 more in `flag_audit.json`) |
| `tension_control` | L440 | M1-078 | `3` / `2` / `0` / `0` | `crates/particlesimulation/src/scene.rs:804,813,1080,1081`; `crates/particlesimulation/src/wall_map.rs:826,1289`; `crates/particlesimulation/src/wcsph.rs:440,516,885,1250,1370,2285,...(+9)`; `crates/particlesimulation/tests/gpu_listless_float4.rs:61`; `crates/particlesimulation/tests/tension_control.rs:1,58,59,60,62,64,...(+8)` |
| `density_follows_shift` | L445 | M1-083 | `1` / `6` / `1` / `2` | `crates/particlesimulation/src/wcsph.rs:155,445,886,1224,1225,1238,...(+4)`; `kernels/wcsph.cu:822`; `cases/couette/film_roll.json:30`; `cases/couette/film_thin.json:30`; `crates/particlesimulation/tests/density_follows_shift.rs:1,54,56,57,59,62,108` (+2 more in `flag_audit.json`) |

---

## 3. Complete 71-Field Inventory

| # | Field | Type | Current Default | Class | Proposed Default | Files (`src`/`tst`/`cu`/`case`/`ss`/`run`) | Rationale |
| ---: | --- | --- | --- | --- | --- | --- | --- |
| 1 | `h_ratio` | `f64` | `1.5` | `CORE_PARAM` | `1.5` | `8/3/0/35/1/26` | Fundamental smoothing-length ratio h / dp (Wendland C2 support 2h). |
| 2 | `sound_speed_factor` | `f64` | `10.0` | `CORE_PARAM` | `10.0` | `1/0/0/1/0/2` | Fundamental WCSPH artificial sound-speed multiplier c0 / sqrt(2 g H). |
| 3 | `viscosity_pa_s` | `f64` | `1.0e-3` | `CORE_PARAM` | `1.0e-3` | `9/28/0/38/2/15` | Fundamental physical liquid dynamic viscosity [Pa s]. |
| 4 | `gravity_m_s2` | `f64` | `9.81` | `CORE_PARAM` | `9.81` | `8/9/0/33/4/9` | Fundamental physical gravity magnitude along -z [m/s^2]. |
| 5 | `wall_layers` | `u32` | `3` | `CORE_PARAM` | `3` | `7/3/0/35/1/9` | Dummy wall layer count; still validated by legacy dummy-wall cases and SceneCase::validate. |
| 6 | `cfl` | `f64` | `0.25` | `CORE_PARAM` | `0.41` | `9/8/0/35/3/49` | Acoustic/advective Courant number; promoted default 0.25 -> 0.41 per M1-115 cuda-floor-030. |
| 7 | `damping_time_s` | `f64` | `0.05` | `CORE_PARAM` | `0.05` | `3/26/0/38/2/6` | Initial velocity-relaxation time constant tau [s] (0 = off). |
| 8 | `damping_end_s` | `f64` | `1.0` | `CORE_PARAM` | `1.0` | `2/1/0/20/1/4` | Simulation time [s] at which initial velocity relaxation ends. |
| 9 | `end_time_s` | `f64` | `1.5` | `CORE_PARAM` | `1.5` | `9/20/0/38/5/93` | Target simulated physical end time [s]. |
| 10 | `sample_depth_fractions` | `Vec<f64>` | `vec![0.25, 0.5, 0.75]` | `CORE_PARAM` | `vec![0.25, 0.5, 0.75]` | `2/0/0/1/0/6` | Hydrostatic tank pressure sampling depth fractions. |
| 11 | `residual_velocity_fraction` | `f64` | `0.01` | `CORE_PARAM` | `0.01` | `1/0/0/1/0/2` | Hydrostatic tank acceptance threshold on residual velocity / sqrt(g H). |
| 12 | `pressure_tolerance` | `f64` | `0.02` | `CORE_PARAM` | `0.02` | `2/0/0/1/0/2` | Hydrostatic tank acceptance relative pressure error tolerance. |
| 13 | `max_neighbours` | `u32` | `192` | `CORE_PARAM` | `192` | `4/15/0/38/2/17` | Per-particle neighbour cap for legacy stored/pooled neighbour lists. |
| 14 | `neighbour_pool_entries` | `Option<u32>` | `None` | `KEEP_OPT_IN` | `None` | `3/7/0/0/0/5` | Pool sizing override for legacy/dummy-wall and FP64 neighbour-list paths. |
| 15 | `riemann_dissipation_limiter` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `4/27/0/33/1/21` | Zhang et al. low-dissipation Riemann limiter; core part of locked scheme and cuda-floor-030. |
| 16 | `riemann_dissipation_min_beta` | `f64` | `0.0` | `PROMOTE_DEFAULT` | `0.5` | `2/4/0/0/2/39` | Fluid-fluid low-speed Riemann dissipation floor beta_min (paired with gravity_cut & froude_scale). |
| 17 | `riemann_dissipation_low_mach_cut` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `2/1/0/0/0/9` | Superseded by riemann_dissipation_gravity_cut + froude_scale (zero-gravity safe); 0 uses in cases/small_set. |
| 18 | `riemann_dissipation_gravity_cut` | `f64` | `0.0` | `PROMOTE_DEFAULT` | `0.018` | `2/4/0/0/2/23` | Dimensionless gravity-velocity cutoff c_v; zero-gravity safe (ring_2mm, couette_050). |
| 19 | `riemann_dissipation_froude_scale` | `f64` | `0.0` | `PROMOTE_DEFAULT` | `40.0` | `2/4/0/0/2/23` | Dimensionless Froude-to-Mach floor cap k_g scaling inversely with c0 across water/oil. |
| 20 | `wall_velocity` | `WallVelocity` | `WallVelocity::Mirror` | `KEEP_OPT_IN` | `WallVelocity::Mirror` | `7/11/0/11/3/5` | Dummy-wall ghost velocity rule needed by legacy cases/couette fixtures. |
| 21 | `viscosity_form` | `ViscosityForm` | `ViscosityForm::Morris` | `KEEP_OPT_IN` | `ViscosityForm::Morris` | `10/9/1/11/3/39` | Active diagnostic/ablation choice (MonaghanCentral required by M1-036 RULES.md §4 & couette). |
| 22 | `viscous_cfl` | `f64` | `0.125` | `CORE_PARAM` | `0.125` | `9/9/0/11/0/42` | Viscous time-step coefficient (<= 0.05 enforced for MonaghanCentral on wall maps). |
| 23 | `hydrostatic_init` | `bool` | `true` | `CORE_PARAM` | `true` | `6/14/0/37/3/9` | Initialise liquid density hydrostatically vs uniform rho0. |
| 24 | `wall_acceleration_pressure` | `bool` | `false` | `KEEP_OPT_IN` | `false` | `3/4/0/10/0/8` | Legacy dummy-wall Adami acceleration term (always active on exact_wall_map). |
| 25 | `precision` | `Precision` | `Precision::F64` | `PROMOTE_DEFAULT` | `Precision::F32` | `12/35/3/8/6/57` | Promote FP32 hot-loop math (with FP64 canonical state/ledgers/kinematics) to default. |
| 26 | `guard_interval_steps` | `u32` | `1` | `CORE_PARAM` | `50` | `8/11/0/28/2/7` | Device guard readback cadence [steps]; promoted default 1 -> 50 per cuda-floor-030. |
| 27 | `density_diffusion_delta` | `f64` | `0.0` | `PROMOTE_DEFAULT` | `0.1` | `2/16/0/18/0/12` | Molteni & Colagrossi delta-SPH density diffusion coefficient; standard in locked scheme. |
| 28 | `particle_shifting` | `f64` | `0.0` | `PROMOTE_DEFAULT` | `2.0` | `4/29/0/12/1/13` | Lind et al. / Sun et al. particle shifting coefficient A; standard in locked scheme. |
| 29 | `shift_interval_steps` | `u32` | `1` | `PROMOTE_DEFAULT` | `3` | `2/5/0/0/2/22` | Outer-step shifting cadence M = 3 (Lever 2A); validated in cuda-floor-030. |
| 30 | `shift_single_precision` | `bool` | `false` | `MERGE_DUPLICATE` | `folded into precision == Precision::F32` | `2/11/1/0/2/79` | Redundant with precision = F32; FP32 runs always use FP32 shift pair sums (FP64 cap/surface). |
| 31 | `listless_float4` | `bool` | `false` | `MERGE_DUPLICATE` | `folded into default FP32 exact_wall_map path` | `3/9/1/0/2/107` | Overlaps with listless_slim_f32; collapse into single default listless FP32 path. |
| 32 | `wall_map_fast_f32` | `bool` | `false` | `MERGE_DUPLICATE` | `folded into default FP32 exact_wall_map path` | `3/6/1/0/2/21` | Multi-body FP32 wall_map_fast.cu supersedes per-body wall_map.cu FP32 launches. |
| 33 | `listless_slim_f32` | `bool` | `false` | `MERGE_DUPLICATE` | `folded into default FP32 exact_wall_map path` | `2/4/1/0/2/17` | Warp-AABB compacted slim kernels supersede baseline listless pair loops (0 B spill). |
| 34 | `no_shift_at_walls` | `bool` | `false` | `RETIRE_DEAD` | `REMOVED` | `2/10/1/2/0/4` | Superseded by shift_wall_tangent_exact_normal (M1-103); false in M1-035/SCHEME.json. |
| 35 | `shift_tangent_at_walls` | `bool` | `false` | `RETIRE_DEAD` | `REMOVED` | `2/6/1/2/0/3` | Inward-only G-normal shift projection superseded by shift_wall_tangent_exact_normal (M1-103). |
| 36 | `shift_wall_tangent_symmetric` | `bool` | `false` | `RETIRE_DEAD` | `REMOVED` | `2/5/1/2/0/8` | Symmetric G-normal shift projection superseded by shift_wall_tangent_exact_normal (M1-103). |
| 37 | `shift_wall_tangent_exact_normal` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `2/10/1/2/0/19` | Exact-normal wall-tangent shift projection; supersedes all other wall-shift modes. |
| 38 | `speed_guard_fraction` | `f64` | `0.1` | `CORE_PARAM` | `0.1` | `3/20/0/4/2/21` | Weakly compressible speed guard threshold max |u| / c0. |
| 39 | `wall_pressure` | `WallPressure` | `WallPressure::Pair` | `KEEP_OPT_IN` | `WallPressure::Pair` | `3/8/0/13/0/4` | Dummy-wall pressure model (Pair vs Adami) needed by legacy cases/ fixtures. |
| 40 | `wall_pressure_non_negative` | `bool` | `false` | `KEEP_OPT_IN` | `false` | `3/13/0/11/4/42` | Actively used by ring_2mm (small_set) and M1-036 RULES.md §4 --no-wall-suction diagnostic. |
| 41 | `tensile_pressure_floor_pa` | `Option<f64>` | `None` | `PROMOTE_DEFAULT` | `Some(-100_000.0)` | `3/16/1/6/2/24` | Fluid tensile pressure floor (-100 kPa); validated across M1-035, M1-115, and M1-122. |
| 42 | `wall_density_prescribed_velocity` | `bool` | `false` | `RETIRE_DEAD` | `REMOVED` | `3/5/0/0/0/31` | Rejected wall continuity-velocity experiment; 0 uses in cases/ and small_set/. |
| 43 | `density_rate_from_new_velocity` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `2/21/1/2/2/12` | Symplectic two-pass update order (density rate from updated velocity, Decision 0013). |
| 44 | `density_reset_interval_steps` | `u32` | `0` | `PROMOTE_DEFAULT` | `100` | `3/13/0/2/1/23` | Periodic density reset cadence (every 100 steps); standard in locked scheme. |
| 45 | `density_reset_two_sided` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `2/7/2/2/0/21` | Marrone-gated two-sided density reset outside the 2h free-surface band. |
| 46 | `density_reset_relaxation` | `f64` | `1.0` | `PROMOTE_DEFAULT` | `0.02` | `1/4/0/2/1/15` | Relaxation factor beta = 0.02 damping hydrostatic-wipeout acoustic impulse. |
| 47 | `density_reset_two_sided_below_ksum` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `2/1/0/0/0/21` | Rejected M1-118 jet_032 threshold experiment; not in cuda-floor-030, 0 uses in cases/small_set. |
| 48 | `no_suction_below_kernel_sum` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `2/7/0/0/0/12` | Superseded by tensile_pressure_floor_pa + density_reset_two_sided + wall_map_pinch_relief. |
| 49 | `wall_density_ghost_within_spacings` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `3/3/0/0/0/17` | Companion to retired wall_density_prescribed_velocity; 0 uses in cases/small_set. |
| 50 | `wall_density_ghost_ramp_spacings` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `3/1/0/0/0/9` | Rejected M1-118 C2c ramp experiment on top of wall_density_prescribed_velocity. |
| 51 | `wall_density_ghost_impact_mach` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `3/1/0/0/0/11` | Rejected M1-118 C2c impact-Mach gate on top of wall_density_ghost_within_spacings. |
| 52 | `wall_barrier_spacings` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `3/1/0/0/0/5` | Rejected M1-118 B3_B1 barrier; superseded by M1-122 steric contact barrier in wall_map_pinch_relief. |
| 53 | `wall_barrier_stiffness` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `3/1/0/0/0/5` | Companion stiffness parameter to retired wall_barrier_spacings. |
| 54 | `wall_barrier_exponent` | `u32` | `2` | `RETIRE_DEAD` | `REMOVED` | `3/1/0/0/0/5` | Companion exponent parameter to retired wall_barrier_spacings. |
| 55 | `wall_barrier_damping` | `f64` | `0.0` | `RETIRE_DEAD` | `REMOVED` | `3/1/0/0/0/5` | Companion damping parameter to retired wall_barrier_spacings. |
| 56 | `wall_dissipation_normal_only` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `3/7/0/2/0/13` | Wall Riemann dissipation acts along wall normal only, preventing spurious sliding drag. |
| 57 | `wall_no_penetration` | `bool` | `false` | `RETIRE_DEAD` | `REMOVED` | `4/3/0/0/0/2` | Dummy-wall mirror-velocity backstop superseded by wall_map_guard (incompatible with listless_float4). |
| 58 | `exact_wall_map` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `11/20/2/2/1/53` | Exact-wall map boundaries without dummy wall particles; core production wall model. |
| 59 | `wall_map_guard` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `10/13/1/2/4/116` | Exact-wall map surface backstop with impulse/load accounting. |
| 60 | `wall_map_half` | `bool` | `false` | `MERGE_DUPLICATE` | `folded into default FP32 exact_wall_map path (f16 storage)` | `6/8/1/0/3/66` | IEEE f16 wall-map storage validated in M1-115 and M1-116 (7-9x compression with sparse). |
| 61 | `wall_map_sparse` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `8/1/0/0/0/9` | Block-sparse 4x4x4 exact-wall map storage; 0 ULP bit-identical to dense, 2.4-4.6x smaller. |
| 62 | `wall_map_inward_damping` | `bool` | `false` | `RETIRE_DEAD` | `REMOVED` | `2/3/0/2/0/11` | Rejected M1-099 wall-only inward Riemann damping; false in M1-035/SCHEME.json and cuda-floor-030. |
| 63 | `wall_map_ksum_lattice` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `2/8/0/2/0/13` | Discrete-lattice-consistent wall kernel sum S_lat for ksum/density reset. |
| 64 | `wall_map_corner_exact_normal` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `3/8/0/2/1/25` | Exact-normal wall pressure at sharp convex edges/corners (absorbs convex-only gate). |
| 65 | `wall_map_corner_convex_only` | `bool` | `false` | `MERGE_DUPLICATE` | `folded into wall_map_corner_exact_normal` | `3/7/0/0/2/72` | Half-space convexity gate fixes concave inner corners (rest_edges_4mm) with zero cost. |
| 66 | `wall_map_reach_test` | `bool` | `false` | `MERGE_DUPLICATE` | `always-on for exact_wall_map` | `6/11/1/0/3/86` | 0 ULP bit-identical block-reach skip bitmap; no physics reason to ever disable. |
| 67 | `wall_map_pinch_relief` | `bool` | `false` | `PROMOTE_DEFAULT` | `true` | `2/2/0/0/0/8` | Decision 0035 sub-dp multi-body pinch relief + M1-122 trailing-flank suction cure. |
| 68 | `scheme_profile` | `Option<SchemeProfile>` | `None` | `RETIRE_DEAD` | `REMOVED` | `4/4/1/0/0/2` | Completed M1-074 DualsphysicsLike comparison profile; 0 uses in cases/ and small_set/. |
| 69 | `tension_control` | `bool` | `false` | `RETIRE_DEAD` | `REMOVED` | `3/2/0/0/0/2` | Rejected non-conservative delta-plus tension switch (incompatible with listless_float4). |
| 70 | `density_follows_shift` | `DensityFollowsShift` | `DensityFollowsShift::None` | `RETIRE_DEAD` | `REMOVED` | `1/6/1/2/0/10` | Rejected M1-083 experiment (incompatible with shift_single_precision, shift_interval_steps>1, listless_float4). |
| 71 | `reorder_every` | `u32` | `0` | `KEEP_OPT_IN` | `0` | `6/2/0/0/3/41` | Periodic cell-order reorder for circulation-pool cases (refused on closed-housing cases). |

---

## 4. Precision Boundary Summary (Cross-Ref `ARCHITECTURE_PLAN.md`)

- **FP64 (`double`) — Mandatory Canonical & Conservation Boundaries:** particle positions `(x, y, z)`, velocities `(vx, vy, vz)`, density `rho`, `MassLedger` accounting, rigid-body kinematics/poses (`RotatingBody`), wall-load/torque reductions (`BodyLoads`, `WallLoad`), guard impulse totals (`GuardTotals`), and `wall_map_guard` pushback (`ps_wall_map_guard_pushback_f64`).
- **FP32 (`float`) — Validated Hot Compute & Working Arrays:** dyadic-cell packed working arrays (`pos_drho_s`, `vel_s`), fluid-fluid pair loops (`listless_slim.cu`, `listless.cu`), multi-body wall-map rates/sums/shift projection (`wall_map_fast.cu`), and fluid shift pair sums (`precision == Precision::F32`).
- **FP16 (`__half` / `u16`) — Validated Storage Compression:** narrow-band block-sparse `4×4×4` wall-map node tables (`wall_map_fast_sparse_half.ptx`, `wall_map_sparse_half.ptx`) decoded to FP32 in registers before trilinear interpolation (`max |ΔS| <= 2.5e-4`, `0` ULP dense vs sparse).
