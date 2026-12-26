//! Solver parameters, enums, and defaults for WCSPH.
use std::f64::consts::PI;

use serde::{Deserialize, Serialize};

fn is_zero(v: &u32) -> bool { *v == 0 }
fn is_false(v: &bool) -> bool { !*v }

/// Liquid, solver and run controls of a case (`"wcsph"` block). Every field has a default.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, default)]
pub struct WcsphParams {
    /// Smoothing length h = h_ratio * spacing; the Wendland C2 support is 2h.
    pub h_ratio: f64,
    /// c0 = sound_speed_factor * sqrt(2 g H) (H = fill height: maximum expected free-fall speed).
    pub sound_speed_factor: f64,
    /// Dynamic viscosity [Pa s].
    pub viscosity_pa_s: f64,
    /// Gravity magnitude [m/s^2], acting along -z.
    pub gravity_m_s2: f64,
    /// Number of dummy wall particle layers (bottom and four sides); must cover the support 2h.
    pub wall_layers: u32,
    /// Courant number for the acoustic/advective limit dt <= cfl * h / (c0 + u_max), u_max = 0.1 c0.
    pub cfl: f64,
    /// Velocity relaxation time tau [s]: u *= exp(-dt/tau) while t < damping_end_s. 0 switches it off.
    pub damping_time_s: f64,
    pub damping_end_s: f64,
    /// Settled time: simulated end time [s].
    pub end_time_s: f64,
    /// Depth fractions of H at which pressure is sampled (tank centre column).
    pub sample_depth_fractions: Vec<f64>,
    /// Spurious-velocity threshold as a fraction of sqrt(g H), stated before the run.
    pub residual_velocity_fraction: f64,
    /// Relative pressure tolerance against rho0 g d.
    pub pressure_tolerance: f64,
    pub max_neighbours: u32,
    /// Neighbour-list layout (decision 0011, M1-024). Absent or null: one pool shared by all particles, of
    /// [`default_pool_entries`] entries per particle, if `max_neighbours` <= 256; the stored list (`max_neighbours`
    /// slots per particle) above that. 0: the stored list. k >= 1: a pool of k entries per particle (walls and empty
    /// slots included), so k must cover the mean list length; a build that needs more is an error, not a truncation.
    /// Both layouts hold the same lists in the same order, so particle states are bit-identical. Timing, memory and the
    /// layout's own fields differ in the run record, and probe sums (atomic, unordered) may differ in the last digit.
    pub neighbour_pool_entries: Option<u32>,
    /// Zhang et al. low-dissipation limiter on the Riemann pressure dissipation (false: full
    /// acoustic dissipation, beta = 1; see kernels/wcsph.cu and validation/runs/M1-001/NOTES.md).
    pub riemann_dissipation_limiter: bool,
    /// Opt-in low-speed fluid-fluid Riemann dissipation floor `beta_min` in `[0, 1]` (M1-118; default `0.5` per Decision 0038):
    /// when `riemann_dissipation_limiter` is `true`, clamps fluid-fluid `beta = max(beta_min, min(3 * max(du, 0) / c0, 1))`
    /// in `kernels/wcsph.cu` and `kernels/listless.cu` while leaving `kernels/wall_map.cu` untouched.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_rates_once`].
    pub riemann_dissipation_min_beta: f64,
    /// Dimensionless gravity-velocity cutoff coefficient `c_v >= 0` on `riemann_dissipation_min_beta` (M1-118; default `0.018` per Decision 0038):
    /// computes `v_g = sqrt(|g| * h)` on the host; when `v_g > 0`, sets `v_cut = c_v * v_g` and `inv_vcut2 = 1 / v_cut^2`;
    /// when `v_g == 0` (zero-gravity cases such as `ring_2mm`, `couette_050`, `jet_032`), sets `beta_low_eff = 0` and
    /// `inv_vcut2 = 0` (exact zero added dissipation). Refused if `> 0.0` unless
    /// `riemann_dissipation_limiter && riemann_dissipation_min_beta > 0.0`. Production callers: [`validate_run_controls`],
    /// [`effective_riemann_low_speed_gate`], [`Solver::launch_rates_once`].
    pub riemann_dissipation_gravity_cut: f64,
    /// Dimensionless Froude-to-Mach floor coefficient `k_g >= 0` on `riemann_dissipation_min_beta` (M1-118; default `40.0` per Decision 0038):
    /// computes `v_g = sqrt(|g| * h)` on the host and caps `beta_low_eff = min(beta_min, k_g * v_g / c0)` (which is `0.0`
    /// when `v_g == 0.0` and scales inversely with `c0` across water vs oil cases).
    /// Refused if `> 0.0` unless `riemann_dissipation_limiter && riemann_dissipation_min_beta > 0.0`.
    /// Production callers: [`validate_run_controls`], [`effective_riemann_low_speed_gate`], [`Solver::launch_rates_once`].
    pub riemann_dissipation_froude_scale: f64,
    /// Opt-in shear-clean limiter on fluid-fluid Riemann pressure dissipation (`M1-127`, Rank 1 cure
    /// for shear-dilatancy "Bagnold repulsion" & artificial Prandtl eddy viscosity).
    /// `none` (default, omitted from JSON): exact existing `listless_slim.cu` behavior (`0 ULP` unchanged).
    /// `balsara` (`C1a`): multiplies fluid-fluid approaching Riemann `beta` by symmetric pairwise
    /// Balsara switch `0.5 * (f_Bi + f_Bj)` with `f_B = |div v| / (|div v| + |curl v| + 0.001 * c_0 / h)`.
    /// Lifecycle: promote winning variant or remove under `M1-127` Step 2/3.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_rates_once`].
    #[serde(default, skip_serializing_if = "RiemannShearLimiter::is_none")]
    pub riemann_shear_limiter: RiemannShearLimiter,
    /// No-slip ghost velocity rule at dummy wall particles (see [`WallVelocity`]). `mirror` keeps the
    /// M1-001 rule. Remove the option when the SDF ghost wall model (geometry_architecture.md)
    /// replaces dummy particles.
    pub wall_velocity: WallVelocity,
    /// Viscous pair force (see [`ViscosityForm`]). `monaghan_central` together with `exact_wall_map` is an opt-in (M1-118, decision 0033): it keeps angular momentum, so the
    /// torque of a steady shear comes out right; the walls then hold a second table ([`WallMap::central`]), and `viscous_cfl` above 0.05 is refused. Remove the choice at
    /// the map, with the form that lost, when validation/runs/M1-118/central_viscosity has said kept or rejected and the whole small set has judged the form kept.
    pub viscosity_form: ViscosityForm,
    /// Viscous time-step coefficient: dt <= viscous_cfl h² ρ0 / μ (0.125 for M1-001 Morris).
    pub viscous_cfl: f64,
    /// Initialise density hydrostatically (rho = rho0 + rho0 g (H - z) / c0^2) instead of rho0.
    pub hydrostatic_init: bool,
    /// Wall pressure extrapolation with the prescribed wall acceleration, p_w = p_i + ρ_i (g − a_w)·(r_w − r_i)
    /// (Adami et al. 2012; M1-002 residual). Default off keeps M1-001/M1-002 unchanged. `exact_wall_map` always has this term, on or off. Removed with the
    /// dummy-particle wall model (SDF ghost walls, geometry_architecture.md).
    pub wall_acceleration_pressure: bool,
    /// Arithmetic of the per-step particle maths (M1-007, [`Precision`]). Default `f64` keeps every earlier
    /// case and record reproducible. Remove the option (keep only `f32`) once FP32 has passed the hydrostatic,
    /// Couette and collector comparisons at the next resolution in use (0.5 mm, M1-006) and a decision makes it
    /// the default.
    pub precision: Precision,
    /// Guard readback interval N [steps] (M1-007): the non-finite count, maximum speed and neighbour-overflow
    /// flag accumulate on the device and are read (and enforced) every N steps, on every step that records
    /// wall loads and on the last step. 1 = every step (the earlier behaviour). A fault is detected at most
    /// N - 1 steps late; the run still stops with an error.
    pub guard_interval_steps: u32,
    /// δ-SPH density diffusion coefficient δ (Molteni & Colagrossi 2009, hydrostatic part removed; fluid pairs
    /// only; M1-012). 0 (default) keeps every earlier case unchanged. Remove the option, or make it the default,
    /// when a recorded scheme decision (M1-012 proposal) settles the density treatment.
    pub density_diffusion_delta: f64,
    /// Particle shifting coefficient A (Lind et al. 2012: dr = -A h |u| dt grad C, tensile term, free-surface
    /// treatment as Sun et al. 2017; kernels/wcsph.cu `ps_particle_shift`; M1-015). 0 (default) is off and keeps
    /// every earlier case unchanged. Remove the option, or make it the default, when a recorded scheme decision
    /// (M1-015 proposal) settles particle regularisation.
    pub particle_shifting: f64,
    /// Outer-step particle shifting cadence (M1-115 Lever 2A; default `3` per Decision 0038): run shifting every `M` steps
    /// (`(steps_done + 1) % M == 0`) with `dt_shift = M * dt` and unchanged `max_shift = 0.05 * dp`,
    /// while keeping `pool.save_step_start` and `wall_map_guard` every step. Production callers:
    /// [`Solver::step`], [`Solver::launch_shift`], [`validate_run_controls`].
    pub shift_interval_steps: u32,
    /// Exact-normal wall-tangent shifting at exact-wall maps (M1-103; default `true` per Decision 0038): computes raw shift,
    /// then projects out the component along each body's exact unit distance gradient
    /// `n = R * grad d_map / |grad d_map|` wherever `d_map < 2h / dp` and `|grad d_map| > 1e-12`.
    /// Needs `particle_shifting > 0` and `exact_wall_map`. Production callers: [`Solver::launch_shift`], [`validate_run_controls`].
    pub shift_wall_tangent_exact_normal: bool,
    /// Optional wall-distance cutoff in particle spacings (`dp`) for `shift_wall_tangent_exact_normal`
    /// (`M1-127` `C1_shift`; default `None`, omitted from JSON when `None`, `0 ULP` unchanged).
    /// When `None`, projects out the wall-normal shift component across the full kernel support `2h / dp`
    /// (exact existing behavior). When `Some(d_cut)` (e.g. `0.75`), restricts tangent-only projection
    /// strictly to `d < d_cut * dp` so depleted `Layer-0` heals once shear-dilatancy is removed.
    /// Needs `shift_wall_tangent_exact_normal`.
    /// Lifecycle: promote or remove under `M1-127` Step 2/3.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_shift`].
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub shift_wall_tangent_within_spacings: Option<f64>,
    /// Speed guard: a run stops when max |u| > speed_guard_fraction × c0 (0.1 default, the weakly compressible
    /// assumption behind c0). The dam break also uses it as u_max in the acoustic time step. Raising it trades
    /// compressibility error (Ma² ~ fraction²) for not stopping on a legitimate fast jet (M1-015 diagnosis).
    /// Remove the option (keep 0.1) if no recorded scheme decision adopts another value.
    pub speed_guard_fraction: f64,
    /// Wall pressure model at dummy wall particles (M1-016, see [`WallPressure`]). `pair` (default) keeps every
    /// earlier case unchanged. Remove the option, or make `adami` the default, when a recorded scheme decision
    /// (M1-016 proposal) settles the wall model.
    pub wall_pressure: WallPressure,
    /// Tensile control at walls (M1-016): wall pressures are floored at 0 (no wall suction), as DualSPHysics mDBC
    /// keeps boundary density >= rho0 (English et al. 2022). Default off; removal condition as `wall_pressure`.
    pub wall_pressure_non_negative: bool,
    /// Tensile control in the fluid (M1-017): negative-pressure cut-off p_floor <= 0 [Pa]. When set, both pair
    /// pressures in the Riemann momentum flux are clipped at p_floor ([`tensile_cutoff`]); the density equation
    /// and the EOS keep the raw pressures. None (default) is off and keeps every earlier case unchanged. Remove the
    /// option, or make it the default, when a recorded scheme decision (M1-017 proposal) settles tensile control.
    pub tensile_pressure_floor_pa: Option<f64>,
    /// Update order (M1-060, decision 0013): the density rate is computed after the velocity update, from the new
    /// velocity, in a second pass over the neighbours; positions, densities and pressures are those of the step start.
    /// Off, both rates come from the old state, which is forward Euler for sound waves and makes them grow. Reference:
    /// SPHinXsys (commit 64d6069f), without its half steps (validation/runs/M1-060/NOTES.md). Default off keeps every
    /// earlier case unchanged. Remove the option, or make it the only order, when a recorded scheme decision (M1-032)
    /// settles the time integration.
    pub density_rate_from_new_velocity: bool,
    /// Density reset (M1-064, decision 0013): at the start of step 0, N, 2 N, .. the density of every liquid particle becomes the larger
    /// of the kernel sum over the particle positions, walls included, and the rest density ([`reset_density`], `ps_density_reset`);
    /// in between it follows its rate. Reference: the free-surface density summation of SPHinXsys (commit 64d6069f), which does it
    /// once per advection step 0.25 h / U; N is that over the time step, with U the fastest speed expected (here fixed, there found
    /// anew each time). Suction lasts at most N steps where there is little liquid, and liquid crowded into a wall gets pressure.
    /// 0 (default) is off and keeps every earlier case unchanged. Remove the option, or make it the default, when a recorded scheme
    /// decision (M1-032) settles the density treatment; remove it too if M1-035 runs on another rule.
    pub density_reset_interval_steps: u32,
    /// Marrone-gated two-sided density reset (M1-096; default `true` per Decision 0038): when `density_reset_interval_steps > 0`, particles outside the
    /// Marrone et al. (2010) `2h` free-surface band reset to `rho0 * S` (clamped below at `eos_density(tensile_pressure_floor_pa, rho0, c0)`
    /// when `tensile_pressure_floor_pa` is set), while particles inside the `2h` band keep one-sided `max(rho0 * S, rho0)`.
    /// Refused when `density_reset_interval_steps == 0`.
    /// Production callers: [`Solver::launch_density_reset`], [`validate_run_controls`].
    pub density_reset_two_sided: bool,
    /// Relaxation factor `beta` in `(0.0, 1.0]` for density reset (M1-108; default `0.02` per Decision 0038): blends
    /// `rho <- (1.0 - beta) * rho + beta * rho_target` inside `density_reset` (`ps_density_reset`,
    /// `ps_wall_map_kernel_sum`, and `ps_density_reset_two_sided`), damping the `step % N == 1`
    /// hydrostatic-wipeout acoustic impulse while keeping drift control active.
    /// Refused when `< 1.0` while `density_reset_interval_steps == 0`.
    /// Production callers: [`Solver::launch_density_reset`], [`Solver::launch_lattice_sum`], [`validate_run_controls`].
    pub density_reset_relaxation: f64,
    /// Dissipation at walls (M1-056; default `true` per Decision 0038): for wall pairs the dissipation part of p* (and its limiter) sees only the motion along the
    /// wall's normal ([`wall_approach_speed`]), so a wall that slides past the liquid neither pushes nor drags it by that term;
    /// sliding is left to the viscosity. Needs `riemann_dissipation_limiter` and wall normals.
    pub wall_dissipation_normal_only: bool,
    /// Walls without wall particles (M1-080, Decision 0017; default `true` per Decision 0038): pressure, friction and density rate of a wall are read from one map per body
    /// ([`crate::wall_map`], `kernels/wall_map_fast.cu` on FP32, `kernels/wall_map.cu` on FP64) instead of summed over wall particles.
    /// Always uses the bit-identical block-reach test (`ReachMap`); on `precision == Precision::F32` always uses the listless slim FP32 + multi-body FP32/FP16 fast path.
    pub exact_wall_map: bool,
    /// Guard at the wall map (M1-087; default `true` per Decision 0038), a backstop: after each step liquid behind the surface of a body goes back to the surface and loses
    /// the part of its velocity relative to the wall that points into it ([`crate::wall_map::guard`]). Every use is counted and its impulse is in the load on
    /// that body ([`Solver::wall_map_guard_report`]). Needs `exact_wall_map`.
    pub wall_map_guard: bool,
    /// Store and build exact-wall maps in block-sparse `4 x 4 x 4` node bricks around the surface band (M1-116 Phase 1; default `true` per Decision 0038):
    /// eliminates dense bounding-box allocation on host and device via a `u32` brick table with two constant sentinel bricks (brick 0 = far outside,
    /// brick 1 = deep inside) plus allocated narrow-band bricks. Bit-identical to dense `WallMap` at every in-reach node. Needs `exact_wall_map`.
    /// Production callers: [`crate::wall_map::check_settings`], [`crate::wall_map::build_maps_with_sparse`], [`crate::scene::SceneCase::build_wall_maps`],
    /// [`DeviceMaps::new`], [`FastWallMaps::new`], [`Solver::wall_map_report`].
    pub wall_map_sparse: bool,
    /// Discrete-lattice-consistent wall kernel sum `S_lat` for `ksum` / density reset on exact-wall maps (M1-103; default `true` per Decision 0038):
    /// feeds field 13 (`S_lat`) into wall-map sums when called from `launch_lattice_sum`, while keeping continuous `w.s`
    /// untouched for wall-map rates and shift `Gamma`. Needs `exact_wall_map`.
    /// Production callers: [`Solver::launch_lattice_sum`], [`crate::wall_map::WallMap::build`], [`crate::wall_map::check_settings`].
    pub wall_map_ksum_lattice: bool,
    /// Exact-normal wall pressure at sharp convex edges/corners on exact-wall maps (M1-106 / M1-118; default `true` per Decision 0038):
    /// strictly where `cos_theta = (-w.g · n_exact) / |w.g| < 0.98`, `w.s < 0.95 * S_flat(w.d / reach)` (convex-only gate, collapsed per Decision 0038),
    /// and the wall is pushing outward (`push < 0`), aligns the pressure-push direction along `n_exact = R * grad d_map / |grad d_map|` with magnitude restoration
    /// `1 / max(cos_theta, 0.5)` (capped at `2.0x`), keeping viscous drag untouched and Newton's 3rd law exact on `loads`.
    /// Needs `exact_wall_map`. Production callers: [`Solver::launch_map_rates`], [`crate::wall_map::check_settings`].
    pub wall_map_corner_exact_normal: bool,
    /// Sub-`dp` multi-body pinch relief for exact-wall maps (M1-121 / M1-122, Decision 0035; default `true` per Decision 0038):
    /// (1) consistent floored-wall Riemann cavitation jump in continuity (`pw_eff` includes `tensile_pressure_floor_pa`),
    /// (2) opposing-wall pinch gate `w_pinch = clamp((1 - |sum G_b|/sum |G_b| - 0.35)/0.30, 0, 1)` (identically 0 for <= 1 body and 90-deg corners)
    ///     blending out two-wall crush `D_crush` into net-gradient flux + acoustic relaxation and blending mirrored positive wall pressure `b_p`,
    /// (3) multi-body `ksum` solid-overlap cap so rigid-body overlap alone cannot push `ksum > 1.0`,
    /// (4) simultaneous 2-body `wall_map_guard` wedge pushback, and gentle density relaxation for isolated airborne droplets (`ksum < 0.50`).
    /// Needs `exact_wall_map`.
    /// Production callers: [`crate::wall_map::check_settings`], [`crate::wall_map::wall_rates`], [`DeviceMaps::new`], [`Solver::step`],
    /// [`Solver::launch_map_rates`], [`Solver::launch_map_guard`], [`Solver::launch_map_sums`], [`Solver::launch_lattice_sum`].
    pub wall_map_pinch_relief: bool,
    /// Opt-in `ksum`-gated wall suction & sparse-droplet Riemann cap (`M1-127` `C2_ksum_splash_gate`; default `false`,
    /// omitted from JSON when `false`, `0 ULP` unchanged).
    /// Requires `exact_wall_map && precision == F32`. Uses `self.ksum` (refreshed every 10 steps, zero extra neighbor passes):
    /// (1) multiplies negative wall pressure (`a_p < 0`, `b_p < 0`) by `smoothstep(0.65, 0.85, ksum)` so sparse airborne
    /// droplets (`ksum <= 0.65`) feel zero `-200 kPa` artificial suction while dense submerged fluid (`ksum >= 0.85`) keeps full cohesion;
    /// (2) for `ksum < 0.75` and approaching `u_in > 0`, smoothly blends wall Riemann pressure `p_riem` toward stagnation
    /// `0.5 * rho * u_in^2` via `smoothstep(0.0, 0.75, ksum)`.
    /// Lifecycle: promote or remove under `M1-127` Step 2/3.
    /// Production callers: [`validate_run_controls`], [`Solver::step`], [`Solver::launch_map_rates`].
    #[serde(default, skip_serializing_if = "is_false")]
    pub wall_map_ksum_splash_gate: bool,
    /// Opt-in high-`Re_d` Reichardt smooth turbulent wall stress (`M1-127` `C3a`; default `false`,
    /// omitted from JSON when `false`, `0 ULP` unchanged).
    /// Requires `exact_wall_map && precision == F32 && viscosity_pa_s > 0.0`. Inside `wall_map_rates_multi_f32_impl`
    /// (`0` extra buffers, `0` extra passes), computes `Re_d = u_t * max(d, 0.5 * dp) * rho / mu`.
    /// For `Re_d <= 130`, leaves `mu_eff = mu` (`0 ULP` unchanged on laminar cases); for `Re_d > 130`, scales `mu_eff`
    /// by Reichardt's smooth wall law normalized continuously at `Re_d = 130` and capped at `20.0 * mu`.
    /// Lifecycle: promote or remove under `M1-127` Step 2/3.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_map_rates`].
    #[serde(default, skip_serializing_if = "is_false")]
    pub wall_map_turbulent_wall_stress: bool,
    /// Opt-in zero-extra-pass pairwise Smagorinsky SPS-LES eddy viscosity (`M1-127` `C3b`; default `false`,
    /// omitted from JSON when `false`, `0 ULP` unchanged).
    /// Requires `exact_wall_map && precision == F32 && density_rate_from_new_velocity && viscosity_pa_s > 0.0`
    /// and `riemann_shear_limiter == None`. Adds symmetric pairwise `mu_t = min(rbar * (0.12 * dp)^2 * |dv| / r, 20 * mu)`
    /// in Pass-1 `listless_slim.cu` strictly when `rbar * |dv| * r > 130 * mu` (`0 ULP` unchanged on laminar pairs).
    /// Lifecycle: promote or remove under `M1-127` Step 2/3.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_rates_once`].
    #[serde(default, skip_serializing_if = "is_false")]
    pub sps_les_smagorinsky: bool,
    /// Look every this many steps how far the order of the particles in memory is lost, and put them in cell order if it is (M1-115, decision 0032), see
    /// [`crate::cell_order`]; 0 = off. The first step after a start or a resume does it, and the count begins there. A particle keeps its id and its values, so only the order of sums changes: rounding,
    /// not physics. Only for cases with a particle pool. Not part of the case a saved state belongs to: a run may go on with another interval. Absent
    /// (0, default) keeps every earlier case unchanged. Production callers: [`Solver::step`], [`Solver::attach_pool`]. Remove the option, or make one
    /// interval the only one, when the check in validation/runs/M1-115/cell_order has said kept or rejected.
    #[serde(skip_serializing_if = "is_zero")]
    pub reorder_every: u32,
}

/// Shear-clean limiter on fluid-fluid Riemann pressure dissipation (`M1-127` `C1_shear_clean_riemann`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum RiemannShearLimiter {
    /// Existing fluid-fluid Riemann dissipation (`0 ULP` unchanged).
    #[default]
    None,
    /// `C1a`: symmetric pairwise Balsara switch `0.5 * (f_Bi + f_Bj)` on approaching fluid-fluid Riemann `beta`.
    Balsara,
}

impl RiemannShearLimiter {
    pub fn is_none(&self) -> bool { matches!(self, Self::None) }
}

/// Wall pressure model at dummy wall particles (M1-016).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum WallPressure {
    /// Per pair p_w = p_i + rho_i (g - a_w).(r_w - r_i), rho_w = rho_i (SPHinXsys Riemann wall; M1-001 rule).
    #[default]
    Pair,
    /// Per wall particle, Adami et al. 2012 eq. 27 ([`adami_wall_pressure`], `ps_wall_pressure`):
    /// Shepard mean of fluid pressures plus the hydrostatic term; rho_w = rho0 + p_w / c0^2.
    Adami,
}

/// Arithmetic of the particle maths in the rates and neighbour kernels (kernels/wcsph.cu, neighbours.cu).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Precision {
    /// Everything in FP64 (the M1-001..M1-005 path).
    F64,
    /// Pair maths and per-particle sums in FP32; stored state, pair separations, density offsets, the
    /// integrator and the wall-load sums stay FP64.
    F32,
}

/// Upper bound on `guard_interval_steps` (bounds the detection latency).
pub const MAX_GUARD_INTERVAL: u32 = 10_000;

/// Viscous pair force form. Both approximate μ∇²u for divergence-free flow.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ViscosityForm {
    /// Morris et al. (1997): 2 μ V_j (dW/dr)/r (u_i − u_j)/ρ_i. Non-central, so pair forces do not
    /// conserve angular momentum and wall torques carry μ ∂u/∂n instead of the shear stress.
    Morris,
    /// Monaghan (2005) central form: 2(d+2) μ V_j (dW/dr)/r ((u_i − u_j)·e) e/ρ_i, d = 3.
    MonaghanCentral,
}

/// Ghost velocity at a wall particle j seen by fluid particle i (v_w = wall velocity at j).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum WallVelocity {
    /// Per pair 2 v_w − u_i ([`ghost_velocity`]; M1-001 rule for stationary walls).
    Mirror,
    /// Per wall particle 2 v_w − ũ, ũ = Shepard mean of fluid neighbours ([`shepard_ghost_velocity`]).
    Shepard,
    /// Per pair linear extrapolation through the surface, v_w − (d_j/d_i)(u_i − v_w)
    /// ([`extrapolated_ghost_velocity`]); needs wall normals and depths.
    Extrapolated,
}

impl Default for WcsphParams {
    fn default() -> Self {
        Self {
            h_ratio: 1.5,
            sound_speed_factor: 10.0,
            viscosity_pa_s: 1.0e-3,
            gravity_m_s2: 9.81,
            wall_layers: 3,
            cfl: 0.41,
            damping_time_s: 0.05,
            damping_end_s: 1.0,
            end_time_s: 1.5,
            sample_depth_fractions: vec![0.25, 0.5, 0.75],
            residual_velocity_fraction: 0.01,
            pressure_tolerance: 0.02,
            max_neighbours: 192,
            neighbour_pool_entries: None,
            hydrostatic_init: true,
            riemann_dissipation_limiter: true,
            riemann_dissipation_min_beta: 0.5,
            riemann_dissipation_gravity_cut: 0.018,
            riemann_dissipation_froude_scale: 40.0,
            riemann_shear_limiter: RiemannShearLimiter::None,
            wall_velocity: WallVelocity::Mirror,
            viscosity_form: ViscosityForm::Morris,
            viscous_cfl: 0.125,
            wall_acceleration_pressure: false,
            precision: Precision::F32,
            guard_interval_steps: 50,
            density_diffusion_delta: 0.1,
            particle_shifting: 2.0,
            shift_interval_steps: 3,
            shift_wall_tangent_exact_normal: true,
            shift_wall_tangent_within_spacings: None,
            speed_guard_fraction: 0.1,
            wall_pressure: WallPressure::Pair,
            wall_pressure_non_negative: false,
            tensile_pressure_floor_pa: Some(-100_000.0),
            density_rate_from_new_velocity: true,
            density_reset_interval_steps: 100,
            density_reset_two_sided: true,
            density_reset_relaxation: 0.02,
            wall_dissipation_normal_only: true,
            exact_wall_map: true,
            wall_map_guard: true,
            wall_map_sparse: true,
            wall_map_ksum_lattice: true,
            wall_map_corner_exact_normal: true,
            wall_map_pinch_relief: true,
            wall_map_ksum_splash_gate: false,
            wall_map_turbulent_wall_stress: false,
            sps_les_smagorinsky: false,
            reorder_every: 0,
        }
    }
}

/// Pool entries per particle for a case that gives none (M1-024; caller: [`WcsphParams::list_pool_entries`]).
///
/// 1.05 n, rounded down, where n is the larger of two counts of neighbours within the support 2 h_ratio (in spacings):
/// - the full cubic lattice, counted within 1.01 times the support. The 1 % (3 % in density) keeps the count from
///   dropping at a ratio just below a lattice shell, where a slightly compressed fluid still reaches that shell;
/// - the sphere's volume 4/3 pi (2 h_ratio)^3, the mean of a disordered fluid.
///
/// At h_ratio 1.5: n = 122 (volume 113.1), so 128. The margin is 5 % over a fluid that fills the domain without any
/// surface or wall. Walls and empty slots count as particles but need few entries, so real cases use less: at most 88.0
/// in the bundled ones (validation/runs/M1-024). At most 256, the longest list a pool can hold.
pub fn default_pool_entries(h_ratio: f64) -> u32 {
    let cap = crate::neighbours::POOLED_MAX_NEIGHBOURS;
    let r = 2.0 * h_ratio;
    let volume = 4.0 / 3.0 * PI * r.powi(3);
    if !(r > 0.0 && volume < cap as f64) { return cap; } // also bounds the loop below; h_ratio itself is checked in `derive`
    let r2 = (1.01 * r).powi(2);
    let m = (1.01 * r).floor() as i32;
    let cube = || (-m..=m).flat_map(move |i| (-m..=m).map(move |j| i * i + j * j));
    let lattice = cube().map(|ij| (-m..=m).filter(|k| (ij + k * k) as f64 <= r2).count()).sum::<usize>() - 1;
    ((1.05 * volume.max(lattice as f64)) as u32).clamp(1, cap)
}

impl WcsphParams {
    /// Legacy FP64 dummy-wall preset matching the pre-Decision-0038 defaults, for explicit opt-out
    /// in legacy unit/integration tests.
    pub fn legacy_f64_dummy_wall() -> Self {
        Self {
            cfl: 0.25,
            guard_interval_steps: 1,
            precision: Precision::F64,
            riemann_dissipation_limiter: false,
            riemann_dissipation_min_beta: 0.0,
            riemann_dissipation_gravity_cut: 0.0,
            riemann_dissipation_froude_scale: 0.0,
            density_diffusion_delta: 0.0,
            particle_shifting: 0.0,
            shift_interval_steps: 1,
            shift_wall_tangent_exact_normal: false,
            tensile_pressure_floor_pa: None,
            density_rate_from_new_velocity: false,
            density_reset_interval_steps: 0,
            density_reset_two_sided: false,
            density_reset_relaxation: 1.0,
            wall_dissipation_normal_only: false,
            exact_wall_map: false,
            wall_map_guard: false,
            wall_map_sparse: false,
            wall_map_ksum_lattice: false,
            wall_map_corner_exact_normal: false,
            wall_map_pinch_relief: false,
            ..Self::default()
        }
    }

    /// Whether this configuration uses the promoted FP32/FP16 exact-wall-map fast path
    /// (collapsed from `listless_float4`, `listless_slim_f32`, `wall_map_fast_f32`, `wall_map_half`
    /// per Decision 0038).
    pub(crate) fn use_fast_f32_wall_map(&self) -> bool {
        self.exact_wall_map && self.precision == Precision::F32
    }

    /// The neighbour-list layout this case runs on: Some(entries per particle) = pooled, None = stored (M1-024;
    /// production callers: [`Solver::from_particles`], the memory model in `tank_drain::run`).
    pub fn list_pool_entries(&self) -> Option<u32> {
        match self.neighbour_pool_entries {
            Some(0) => None,
            None if self.max_neighbours > crate::neighbours::POOLED_MAX_NEIGHBOURS => None,
            None => Some(default_pool_entries(self.h_ratio)),
            k => k,
        }
    }
}
