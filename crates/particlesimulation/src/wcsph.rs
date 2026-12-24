//! Riemann WCSPH on one CUDA device (M1-001): Wendland C2 kernel, linear equation of state,
//! continuity density, low-dissipation Riemann pressure flux, Morris viscosity, gravity,
//! stationary dummy-particle walls, fixed time step from acoustic/advective/viscous/body-force
//! criteria, optional velocity relaxation to reach rest. See kernels/wcsph.cu for the pair formulas
//! and validation/runs/M1-001/NOTES.md for what carries over from the SPHinXsys 2D dam break.
//!
//! [`Solver::step`] is extended by M1-002 with one prescribed rotating wall body (wall group 1,
//! [`crate::kinematics::RotatingBody`]), the moving-wall ghost velocity [`ghost_velocity`], an
//! optional periodic z axis and f64 wall loads per group; the CLI `run` path is its production
//! caller. Every step updates the moving walls, then rebuilds the M0-002 neighbour lists on the same
//! device buffers.
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

use cudarc::driver::{CudaFunction, CudaSlice, DevicePtr, DeviceRepr, LaunchArgs, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;

use crate::cell_order::{self, CellOrder};
use crate::collector::{Collector, DeviceCollector};
use crate::pool::{DevicePool, PoolLayout};
use crate::kinematics::RotatingBody;
use crate::wall_map::{reach::ReachMap, GuardTotals, WallMap, WALL_MAP_FAST_HALF_PTX, WALL_MAP_FAST_PTX, WALL_MAP_PTX};
use crate::neighbours::{Domain, NeighbourSearch, WallLists};
use crate::timing::Stage;
use crate::{DeviceParticles, FillPlan, Gpu, TankCase, BLOCK_SIZE};

pub const WCSPH_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wcsph.ptx"));

fn default_one() -> f64 { 1.0 }
fn is_one(v: &f64) -> bool { *v == 1.0 }
fn is_zero(v: &u32) -> bool { *v == 0 }
fn is_zero_f64(v: &f64) -> bool { *v == 0.0 }
fn default_wall_barrier_exponent() -> u32 { 2 }
fn is_default_wall_barrier_exponent(v: &u32) -> bool { *v == 2 }
fn default_shift_interval_steps() -> u32 { 1 }
fn is_one_u32(v: &u32) -> bool { *v == 1 }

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
    /// Opt-in low-speed fluid-fluid Riemann dissipation floor `beta_min` in `[0, 1]` (M1-118):
    /// when `riemann_dissipation_limiter` is `true`, clamps fluid-fluid `beta = max(beta_min, min(3 * max(du, 0) / c0, 1))`
    /// in `kernels/wcsph.cu` and `kernels/listless.cu` while leaving `kernels/wall_map.cu` untouched.
    /// Default `0.0` leaves baseline behavior unchanged. Production callers: [`validate_run_controls`],
    /// [`Solver::launch_rates_once`]. Removal condition: once promoted into the locked scheme after full
    /// small-set verification (or removed if rejected).
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub riemann_dissipation_min_beta: f64,
    /// Opt-in Galilean-invariant low-Mach quartic gate `Ma_cut` in `[0, 1]` on `riemann_dissipation_min_beta` (M1-118):
    /// when `> 0.0`, modulates fluid-fluid `beta_low = beta_min / (1 + (|v_rel| / (c0 * Ma_cut))^4)` (with `q2 > 1e8`
    /// overflow guard -> `0`) before `beta = max(beta_limiter, beta_low)` in `kernels/wcsph.cu` and `kernels/listless.cu`
    /// while leaving `kernels/wall_map.cu` untouched. Default `0.0` keeps constant `beta_min` (and leaves `beta_min == 0`
    /// baseline bit-identical). Production callers: [`validate_run_controls`], [`Solver::launch_rates_once`].
    /// Removal condition: remove or promote once M1-118 settles the locked scheme.
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub riemann_dissipation_low_mach_cut: f64,
    /// Opt-in dimensionless gravity-velocity cutoff coefficient `c_v >= 0` on `riemann_dissipation_min_beta` (M1-118):
    /// computes `v_g = sqrt(|g| * h)` on the host; when `v_g > 0`, sets `v_cut = c_v * v_g` and `inv_vcut2 = 1 / v_cut^2`;
    /// when `v_g == 0` (zero-gravity cases such as `ring_2mm`, `couette_050`, `jet_032`), sets `beta_low_eff = 0` and
    /// `inv_vcut2 = 0` (exact zero added dissipation). Default `0.0` (off; omitted from JSON). Refused if `> 0.0` unless
    /// `riemann_dissipation_limiter && riemann_dissipation_min_beta > 0.0`; mutually exclusive with
    /// `riemann_dissipation_low_mach_cut > 0.0`. Production callers: [`validate_run_controls`],
    /// [`effective_riemann_low_speed_gate`], [`Solver::launch_rates_once`].
    /// Removal condition: remove or promote once M1-118 settles the locked scheme.
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub riemann_dissipation_gravity_cut: f64,
    /// Opt-in dimensionless Froude-to-Mach floor coefficient `k_g >= 0` on `riemann_dissipation_min_beta` (M1-118):
    /// computes `v_g = sqrt(|g| * h)` on the host and caps `beta_low_eff = min(beta_min, k_g * v_g / c0)` (which is `0.0`
    /// when `v_g == 0.0` and scales inversely with `c0` across water vs oil cases). Default `0.0` (off; omitted from JSON).
    /// Refused if `> 0.0` unless `riemann_dissipation_limiter && riemann_dissipation_min_beta > 0.0`.
    /// Production callers: [`validate_run_controls`], [`effective_riemann_low_speed_gate`], [`Solver::launch_rates_once`].
    /// Removal condition: remove or promote once M1-118 settles the locked scheme.
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub riemann_dissipation_froude_scale: f64,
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
    /// Outer-step particle shifting cadence (M1-115 Lever 2A): run shifting every `M` steps
    /// (`(steps_done + 1) % M == 0`) with `dt_shift = M * dt` and unchanged `max_shift = 0.05 * dp`,
    /// while keeping `pool.save_step_start` and `wall_map_guard` every step. Default `1` (omitted
    /// from serialized JSON when `1`, preserving existing `case_hash` values). Production callers:
    /// [`Solver::step`], [`Solver::launch_shift`], [`validate_run_controls`].
    #[serde(default = "default_shift_interval_steps", skip_serializing_if = "is_one_u32")]
    pub shift_interval_steps: u32,
    /// The pair sums of the particle shift in single precision (M1-115, milestone 2 of decision 0033; `ps_particle_shift_f32`, `ps_particle_shift_map_f32`). Differences of
    /// positions, the surface test, the wall rules, the projection at walls and the cap stay in double precision (kernels/wcsph.cu says why). It changes every shift by its
    /// rounding (validation/runs/M1-115/shift_f32/HOST_STUDY.md), so it is part of the case: a saved state goes on only with the setting it was made with. Needs
    /// `particle_shifting` and `precision` f32; refused with `density_follows_shift`. Default off. Production callers: [`Solver::from_particles_with_maps`], [`validate_run_controls`].
    /// Remove the option, and make single precision the only form at `precision` f32 or drop it, when validation/runs/M1-115/shift_f32 has said kept or rejected.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub shift_single_precision: bool,
    /// Cell-sorted dyadic-cell `float4` working arrays and tiled warp-per-cell shared-memory 27-cell listless traversal
    /// (M1-115 Tier-1 Step 2; `kernels/listless.cu`). Deletes the pooled neighbour list and eliminates FP64/`D2F` inside
    /// fluid-fluid pair loops while keeping canonical state (`x, y, z, vx, vy, vz, rho`) in `f64` on device. Changes rounding
    /// by ~1e-6, so it is part of the case hash for saved-state resume. Requires `exact_wall_map`, `wall_map_reach_test`,
    /// `shift_single_precision`, and `precision = "f32"`. Default off. Production callers: [`Solver::from_particles_with_maps`],
    /// [`Solver::step`], [`validate_run_controls`]. Remove or promote once kept after full small-set verification.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub listless_float4: bool,
    /// Clean multi-body FP32 exact-wall map kernels in `kernels/wall_map_fast.cu` (M1-115 CUDA
    /// kernel-floor sprint Lane 1): eliminates SM_86's 1:64 FP64 ALU floor and per-body launch/DRAM
    /// overhead by reading L2-hot sorted `pos_drho_s` with single-pass `grid_place_f32` and
    /// separable-lerp distance interpolation. Default `false` (omitted from JSON when `false`;
    /// included in `case_hash` when `true`). Requires `listless_float4 = true`.
    /// Production callers: [`validate_run_controls`], [`DeviceMaps::new`],
    /// [`Solver::launch_map_rates`], [`Solver::launch_map_guard`], [`Solver::launch_map_sums`],
    /// [`Solver::launch_shift`], [`Solver::step`].
    /// Lifecycle: remove once promoted into `listless_float4`.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_fast_f32: bool,
    /// Warp-AABB compacted & algebraically slimmed 27-cell fluid pair kernels in
    /// `kernels/listless_slim.cu` (M1-115 CUDA kernel-floor sprint Lane 2): applies warp-level
    /// `[bmin, bmax]` `__ballot_sync` shared-memory tile compaction, deferred `sm_vel` loads,
    /// and algebraic factoring of `second_density_rate`, `fluid_rates` (`density_rate_from_new_velocity`),
    /// and `shift`. Default `false` (omitted from JSON when `false`; included in `case_hash` when `true`).
    /// Requires `listless_float4 = true`. When `density_rate_from_new_velocity == false`, Pass-1 rates
    /// cleanly retain `ps_listless_rates_f32` from `kernels/listless.cu`.
    /// Production callers: [`validate_run_controls`], [`ListlessState::new`],
    /// [`Solver::launch_rates_once`], [`Solver::launch_shift`].
    /// Lifecycle: remove once promoted into `listless_float4`.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub listless_slim_f32: bool,
    /// No shifting next to a wall (M1-072, after the mode NoBound of DualSPHysics 5.4): a liquid particle with a fixed or moving wall particle
    /// within 2h is not shifted; all other liquid is shifted as before ([`shift_displacement_off_walls`], `ps_particle_shift`). Shifting moves a
    /// particle and leaves its velocity, so beside a wall it can hold a particle in place while suction goes on adding speed (M1-068). Refused without
    /// `particle_shifting`. Default off keeps every earlier case unchanged. Remove the option, or make it the only form, when a recorded scheme
    /// decision (M1-032, decision 0013) settles particle regularisation; remove it too if M1-035 runs on another rule.
    pub no_shift_at_walls: bool,
    /// Normal-projected shifting at exact-wall maps (M1-094): within 2h of a wall (`S > 0` and `|G| > 1e-12 / h`), remove only the inward
    /// wall-normal component of the shift (where `n = -G / |G|` points from wall into fluid and `dot(delta_r, n) < 0`), keeping tangential and
    /// outward-normal shifting unchanged (`ps_particle_shift_map`). Needs `particle_shifting` and `exact_wall_map`; refused with `no_shift_at_walls`.
    /// Default off keeps every earlier case unchanged. Remove the option, or make it the default, when a recorded scheme decision (M1-032) settles
    /// particle regularisation at walls.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub shift_tangent_at_walls: bool,
    /// Symmetric tangential shifting at exact-wall maps (M1-099): within 2h of a wall (`S > 0` and `|G| > 1e-12 / h`), remove the entire
    /// wall-normal component of the shift along `n = -G / |G|` (both inward push and outward ratchet), keeping tangential shifting active
    /// (`ps_particle_shift_map`, `wall_mode == 3`). Needs `particle_shifting` and `exact_wall_map`; refused with `no_shift_at_walls` or
    /// `shift_tangent_at_walls`. Production callers: [`Solver::launch_shift`], [`validate_run_controls`].
    /// Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub shift_wall_tangent_symmetric: bool,
    /// Exact-normal wall-tangent shifting at exact-wall maps (M1-103): computes raw shift with `wall_mode = 0` in
    /// `ps_particle_shift_map`, then projects out the component along each body's exact unit distance gradient
    /// `n = R * grad d_map / |grad d_map|` wherever `d_map < 2h / dp` and `|grad d_map| > 1e-12` (`ps_wall_map_project_shift`).
    /// Needs `particle_shifting > 0` and `exact_wall_map`; mutually exclusive with `no_shift_at_walls`, `shift_tangent_at_walls`,
    /// and `shift_wall_tangent_symmetric`. Production callers: [`Solver::launch_shift`], [`validate_run_controls`].
    /// Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub shift_wall_tangent_exact_normal: bool,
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
    /// Density rate at walls (M1-047): wall pairs use the wall's prescribed velocity v_w instead of the ghost velocity,
    /// so a particle nearing a wall gains density as fast as the spacing closes ([`wall_density_velocity`]). Forces and
    /// wall loads keep the ghost velocity, u* keeps its pressure jump. Default off keeps every earlier case unchanged.
    /// Remove the option, or make it the default, when a recorded scheme decision (M1-032, decision 0012) settles the
    /// wall treatment.
    pub wall_density_prescribed_velocity: bool,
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
    /// Marrone-gated two-sided density reset (M1-096): when `density_reset_interval_steps > 0`, particles outside the
    /// Marrone et al. (2010) `2h` free-surface band reset to `rho0 * S` (clamped below at `eos_density(tensile_pressure_floor_pa, rho0, c0)`
    /// when `tensile_pressure_floor_pa` is set), while particles inside the `2h` band keep one-sided `max(rho0 * S, rho0)`.
    /// Default `false` leaves all existing runs bit-identical. Refused when `density_reset_interval_steps == 0`.
    /// Production callers: [`Solver::launch_density_reset`], [`validate_run_controls`].
    /// Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub density_reset_two_sided: bool,
    /// Relaxation factor `beta` in `(0.0, 1.0]` for density reset (M1-108): blends
    /// `rho <- (1.0 - beta) * rho + beta * rho_target` inside `density_reset` (`ps_density_reset`,
    /// `ps_wall_map_kernel_sum`, and `ps_density_reset_two_sided`), damping the `step % N == 1`
    /// hydrostatic-wipeout acoustic impulse while keeping drift control active.
    /// Default `1.0` sets `rho = rho_target` identically (omitted from JSON when `1.0` so earlier
    /// records keep their text). Refused when `< 1.0` while `density_reset_interval_steps == 0`.
    /// Production callers: [`Solver::launch_density_reset`], [`Solver::launch_lattice_sum`], [`validate_run_controls`].
    /// Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
    #[serde(default = "default_one", skip_serializing_if = "is_one")]
    pub density_reset_relaxation: f64,
    /// Kernel-sum threshold `tau` in `(0, 1)` below which `density_reset_two_sided` allows negative-pressure targets
    /// (`target < rho0`) outside the Marrone `2h` free-surface band (M1-118): when `> 0`, interior particles with
    /// `tau <= ksum < 1` keep one-sided `max(rho0, rho0 * ksum) = rho0`, preventing normal `-0.5%..-1.5%` disordered-lattice
    /// fluctuations in sheared films (e.g. `jet_032` outer wings) from injecting `-500 Pa` sawtooth kicks while still
    /// collapsing folded surface-oil voids (`ksum < tau`, e.g. `fall_4mm` / `splash_4mm`). Default `0.0` (off) keeps all
    /// existing runs bit-identical. Refused unless `density_reset_two_sided` is on.
    /// Production callers: [`Solver::launch_density_reset`], [`validate_run_controls`].
    /// Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub density_reset_two_sided_below_ksum: f64,
    /// No suction only where there is little liquid (M1-068): the two floors at 0, [`Self::wall_pressure_non_negative`] and
    /// [`Self::tensile_pressure_floor_pa`], act only on liquid particles whose kernel sum over its value on a full lattice, walls included
    /// ([`kernel_sum_over_rest`], `ps_kernel_sum`), is below this value; found anew in every step. A wall pair goes by its liquid particle.
    /// The density is not changed. On the rest lattice at h_ratio 1.5: straight edge 0.5626, flat surface 0.7505, free film one layer thick
    /// 0.5010. A form of our own (decision 0013, item 4: the reference's form, the density reset, was tested first); the idea is shared by SPHinXsys
    /// (reset to rest density) and DualSPHysics (wall particles off where the sum is small). 0 (default) is off and keeps every earlier
    /// case unchanged; > 0 is refused beside either floor for all. Remove the option, or make it the default, when a recorded scheme
    /// decision (M1-032) settles tensile control; remove it too if M1-035 runs on another rule.
    pub no_suction_below_kernel_sum: f64,
    /// Exception to `wall_density_prescribed_velocity` (M1-055): a wall pair closer than this many particle spacings and
    /// still closing keeps the ghost velocity in the density rate, so liquid drifting into a wall builds up pressure sooner
    /// ([`wall_density_velocity_near`]). 0 (default) is off and keeps every earlier case unchanged; > 0 is refused without
    /// `wall_density_prescribed_velocity`. Remove the option together with that one, or earlier if a recorded decision
    /// adds a wall model that stops liquid at the wall plane.
    pub wall_density_ghost_within_spacings: f64,
    /// Opt-in symmetric inner linear ramp distance [spacings] on `exact_wall_map` (M1-118 `C2c`): inside
    /// `w.d < wall_density_ghost_ramp_spacings * dp`, blends the wall density-rate factor symmetrically from `1` at the
    /// ramp edge to `2` at the surface (`ramp = clamp(1 - w.d / wall_vramp, 0, 1)`) with zero `into`-sign ratchet.
    /// Default `0.0` (off; omitted from JSON). Refused unless `wall_density_prescribed_velocity && exact_wall_map`.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_map_rates`], [`crate::wall_map::wall_rates`].
    /// Removal condition: remove or promote once M1-118 settles the locked wall-pressure scheme.
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub wall_density_ghost_ramp_spacings: f64,
    /// Opt-in inward-Mach threshold in `[0, 1]` on `exact_wall_map` (M1-118 `C2c`): inside
    /// `w.d < wall_density_ghost_within_spacings * dp`, replaces `into > 0` with `u_in > wall_density_ghost_impact_mach * c0`
    /// (`u_in = size > 0 ? into / size : 0`), separating gentle stagnation layers (`jet_032`) from high-speed rim impacts
    /// (`splash_4mm`) and eliminating closed-annulus acoustic ratcheting (`ring_2mm`).
    /// Default `0.0` (off; omitted from JSON; bit-identical to `into > 0`). Refused if `> 0.0` unless
    /// `wall_density_ghost_within_spacings > 0.0 && exact_wall_map`.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_map_rates`], [`crate::wall_map::wall_rates`].
    /// Removal condition: remove or promote once M1-118 settles the locked wall-pressure scheme.
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub wall_density_ghost_impact_mach: f64,
    /// Opt-in momentum-only short-range wall barrier reach [spacings] on `exact_wall_map` (M1-118 `B3_B1`):
    /// active strictly for `w.d < wall_barrier_spacings * dp` (`<= 0.48 dp`, so exact `0.0` at hydrostatic rest `0.50 dp`),
    /// leaving `drho/dt` untouched and preserving exact Newton 3rd-law load conservation.
    /// Default `0.0` (off; omitted from JSON). Refused unless `exact_wall_map && wall_density_prescribed_velocity`.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_map_rates`], [`crate::wall_map::wall_rates`].
    /// Removal condition: remove or promote once M1-118 settles the locked wall-pressure scheme.
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub wall_barrier_spacings: f64,
    /// Opt-in dimensionless stiffness `k` for `B3_B1` momentum-only wall barrier (`dp_bar = k * rho0 * c0^2 * s^p`).
    /// Default `0.0` (off; omitted from JSON). Refused if `> 0.0 && wall_barrier_spacings == 0.0`.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_map_rates`], [`crate::wall_map::wall_rates`].
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub wall_barrier_stiffness: f64,
    /// Opt-in power-law exponent `p` (`2` or `3`) for `B3_B1` momentum-only wall barrier.
    /// Default `2` (omitted from JSON when `2`). Refused if `!= 2 && wall_barrier_spacings == 0.0`.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_map_rates`], [`crate::wall_map::wall_rates`].
    #[serde(default = "default_wall_barrier_exponent", skip_serializing_if = "is_default_wall_barrier_exponent")]
    pub wall_barrier_exponent: u32,
    /// Opt-in approaching-only normal damping `beta_b` for `B3_B1` wall barrier (`+ beta_b * rho_i * c0 * max(u_in, 0) * s^2`).
    /// Default `0.0` (off; omitted from JSON). Refused if `> 0.0 && wall_barrier_spacings == 0.0`.
    /// Production callers: [`validate_run_controls`], [`Solver::launch_map_rates`], [`crate::wall_map::wall_rates`].
    #[serde(default, skip_serializing_if = "is_zero_f64")]
    pub wall_barrier_damping: f64,
    /// Dissipation at walls (M1-056): for wall pairs the dissipation part of p* (and its limiter) sees only the motion along the
    /// wall's normal ([`wall_approach_speed`]), so a wall that slides past the liquid neither pushes nor drags it by that term;
    /// sliding is left to the viscosity. Needs `riemann_dissipation_limiter` and wall normals (couette; scene without gears).
    /// Default off keeps every earlier case unchanged. Remove the option, or make it the default, when a recorded scheme decision
    /// (M1-032, decision 0012) settles the wall treatment; remove it too if the limiter is dropped.
    pub wall_dissipation_normal_only: bool,
    /// No-penetration correction (M1-069, after DualSPHysics 5.4): liquid nearer than a quarter spacing to a wall surface and still closing gets its
    /// velocity along the wall's normal mirrored relative to the wall ([`no_penetration`]). Its impulse, moment and energy are reported beside the wall
    /// loads ([`Solver::no_penetration_totals`]). Needs wall normals and depths (tank, dam break, couette, scene without gears). Default off keeps every
    /// earlier case unchanged. Remove the option, or make it the default, when a recorded scheme decision (M1-032, decision 0013) settles the wall treatment.
    pub wall_no_penetration: bool,
    /// Walls without wall particles (M1-080, decision 0016 item 4): pressure, friction and density rate of a wall are read from one map per body
    /// ([`crate::wall_map`], kernels/wall_map.cu) instead of summed over wall particles. Served by the plain tank, the dam break, couette and scenes without
    /// gears; a setting it cannot serve is refused ([`crate::wall_map::check_settings`]). Default off keeps every earlier case unchanged. Remove the option, or
    /// make it the only wall model, when the splash case has been run with it and a recorded scheme decision (M1-032) settles the wall treatment.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub exact_wall_map: bool,
    /// Guard at the wall map (M1-087, decision 0016 item 5), a backstop: after each step liquid behind the surface of a body goes back to the surface and loses
    /// the part of its velocity relative to the wall that points into it ([`crate::wall_map::guard`]). Every use is counted and its impulse is in the load on
    /// that body ([`Solver::wall_map_guard_report`]). Needs `exact_wall_map`. Default off. Remove it with the map, or when a splash run shows that the map keeps
    /// the liquid out alone (M1-032).
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_guard: bool,
    /// Store the numbers of the wall maps as IEEE half floats on the device (M1-115 step 4, decision 0032): half the memory of the maps, rounded to nearest even on
    /// the host before the upload ([`crate::wall_map::half`]). It changes the walls by the rounding (at most 2.5e-4 in S, validation/runs/M1-115/f16_read_accuracy),
    /// so it is part of the case: a saved state goes on only with the setting it was made with. Needs `exact_wall_map`; a map with a value beyond 65504 is
    /// refused. Default off. Production callers: [`DeviceMaps::new`], [`crate::wall_map::check_settings`]. Remove the option, and make half floats the only
    /// storage or drop them, when validation/runs/M1-115/half_map has said kept or rejected.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_half: bool,
    /// Store and build exact-wall maps in block-sparse `4 x 4 x 4` node bricks around the surface band (M1-116 Phase 1, opt-in `wcsph.wall_map_sparse`):
    /// eliminates dense bounding-box allocation on host and device via a `u32` brick table with two constant sentinel bricks (brick 0 = far outside,
    /// brick 1 = deep inside) plus allocated narrow-band bricks. Bit-identical to dense `WallMap` at every in-reach node. Needs `exact_wall_map`.
    /// Default `false` (omitted from JSON; keeps all existing runs and case hashes bit-identical).
    /// Production callers: [`crate::wall_map::check_settings`], [`crate::wall_map::build_maps_with_sparse`], [`crate::scene::SceneCase::build_wall_maps`],
    /// [`DeviceMaps::new`], [`FastWallMaps::new`], [`Solver::wall_map_report`].
    /// Lifecycle: promoted or folded into the default wall-map path in M1-123.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_sparse: bool,
    /// Wall-only inward Riemann damping at exact-wall maps (M1-099): when `riemann_dissipation_limiter` is `true`, use full acoustic
    /// dissipation (`beta = 1`) for inward wall approach (`du > 0`) and zero (`beta = 0`) for outward motion (`du <= 0`) in
    /// `ps_wall_map_rates`, leaving fluid-fluid pairs unchanged. Needs `exact_wall_map`. Production callers: [`Solver::launch_map_rates`],
    /// [`crate::wall_map::wall_rates`], [`crate::wall_map::check_settings`].
    /// Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_inward_damping: bool,
    /// Discrete-lattice-consistent wall kernel sum `S_lat` for `ksum` / density reset on exact-wall maps (M1-103):
    /// feeds field 13 (`S_lat`) into `ps_wall_map_sums` when called from `launch_lattice_sum`, while keeping continuous `w.s`
    /// untouched for `ps_wall_map_rates` and `ps_particle_shift_map` `Gamma`. Needs `exact_wall_map`.
    /// Production callers: [`Solver::launch_lattice_sum`], [`crate::wall_map::WallMap::build`], [`crate::wall_map::check_settings`].
    /// Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_ksum_lattice: bool,
    /// Opt-in exact-normal wall pressure at sharp convex edges/corners on exact-wall maps (M1-106):
    /// in `ps_wall_map_rates`, strictly where `cos_theta = (-w.g · n_exact) / |w.g| < 0.98` (sharp edges/corners only;
    /// zero change on smooth flat walls, jet, or rotating disk rim) and the wall is pushing outward (`push < 0`),
    /// aligns the pressure-push direction along `n_exact = R * grad d_map / |grad d_map|` with magnitude restoration
    /// `1 / max(cos_theta, 0.5)` (capped at `2.0x`), keeping viscous drag untouched and Newton's 3rd law exact on `loads`.
    /// Needs `exact_wall_map`. Production callers: [`Solver::launch_map_rates`], [`crate::wall_map::check_settings`].
    /// Lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_corner_exact_normal: bool,
    /// Opt-in half-space convexity gate on `wall_map_corner_exact_normal` (M1-118):
    /// in `ps_wall_map_rates`, skips the exact-normal corner replacement unless `w.s < 0.95 * S_flat(w.d / reach)`
    /// (exact closed-form 3D Wendland C2 flat half-space integral), blocking concave inner corners (`S > S_flat`)
    /// while preserving convex outer corners (`S < S_flat`, e.g. M1-106 `collector_tank`) with zero extra map memory.
    /// Needs `exact_wall_map` and `wall_map_corner_exact_normal`. Default `false`.
    /// Production callers: [`crate::wall_map::check_settings`], [`Solver::launch_map_rates`].
    /// Removal condition: once promoted into the locked scheme after full small-set verification (or removed if rejected).
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_corner_convex_only: bool,
    /// Skip reads of the wall map that cannot change any number (M1-115, decision 0032): a byte per block of cells, built from the finished map, tells the
    /// five map kernels where they would do nothing ([`crate::wall_map::reach`]). Every result is the same bit for bit, so it is no part of the case a saved
    /// state belongs to. Needs `exact_wall_map`. Default off. Production callers: [`DeviceMaps::new`], [`crate::wall_map::check_settings`].
    /// Remove the option, and make the test the only way or drop it, when validation/runs/M1-115/reach_test has said kept or rejected.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_reach_test: bool,
    /// Opt-in sub-`dp` multi-body pinch relief for exact-wall maps (M1-121, proposed Decision 0035):
    /// (1) consistent floored-wall Riemann cavitation jump in continuity (`pw_eff` includes `tensile_pressure_floor_pa`),
    /// (2) opposing-wall pinch gate `w_pinch = clamp((1 - |sum G_b|/sum |G_b| - 0.35)/0.30, 0, 1)` (identically 0 for <= 1 body and 90-deg corners)
    ///     blending out two-wall crush `D_crush` into net-gradient flux + acoustic relaxation and blending mirrored positive wall pressure `b_p`,
    /// (3) multi-body `ksum` solid-overlap cap so rigid-body overlap alone cannot push `ksum > 1.0`,
    /// (4) simultaneous 2-body `wall_map_guard` wedge pushback, and gentle density relaxation for isolated airborne droplets (`ksum < 0.50`).
    /// Needs `exact_wall_map`. Default `false` (0 ULP change when off).
    /// Production callers: [`crate::wall_map::check_settings`], [`crate::wall_map::wall_rates`], [`DeviceMaps::new`], [`Solver::step`],
    /// [`Solver::launch_map_rates`], [`Solver::launch_map_guard`], [`Solver::launch_map_sums`], [`Solver::launch_lattice_sum`].
    /// Removal condition: once promoted into the locked scheme after M1-036 / target_casing_srb validation (or removed if rejected).
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub wall_map_pinch_relief: bool,
    /// A whole scheme under one name (M1-074, decision 0013), see [`SchemeProfile`]. The case file gives the name alone: [`expand_profile`] fills in every
    /// term, and a case that also gives one of them another value is refused. Absent (default) leaves every case as it is. Remove it, or make it the
    /// default, when the splash runs of M1-074 and a recorded scheme decision (M1-032) have settled the scheme.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub scheme_profile: Option<SchemeProfile>,
    /// Tension control of delta-plus SPH (M1-078, decisions 0013 and 0016; Sun, Colagrossi, Marrone, Antuono, Zhang 2018): a liquid particle under suction
    /// that is not in the free-surface region ([`surface_test`]) feels p_j - p_i from each oil and wall pair instead of p_j + p_i ([`pair_pressure`],
    /// `ps_tension_switch`). It does not conserve momentum pair by pair; what it takes away is reported on load steps ([`Solver::tension_totals`]). Refused with
    /// `scheme_profile`. Default off keeps every earlier case unchanged. Remove the option, or make it the default, when a recorded scheme decision (M1-032)
    /// settles tensile control; remove it too if M1-035 runs on another rule.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub tension_control: bool,
    /// The density follows the particle shifting (M1-083), see [`DensityFollowsShift`], [`density_change_by_shift`] and `ps_density_follows_shift`. Refused without
    /// `particle_shifting`. Absent (`none`, default) keeps every earlier case unchanged. Remove the option, or make one form the only one, when the splash case has
    /// been run with it and a recorded scheme decision (M1-032) settles particle regularisation.
    #[serde(skip_serializing_if = "DensityFollowsShift::is_none")]
    pub density_follows_shift: DensityFollowsShift,
    /// Look every this many steps how far the order of the particles in memory is lost, and put them in cell order if it is (M1-115, decision 0032), see
    /// [`crate::cell_order`]; 0 = off. The first step after a start or a resume does it, and the count begins there. A particle keeps its id and its values, so only the order of sums changes: rounding,
    /// not physics. Only for cases with a particle pool. Not part of the case a saved state belongs to: a run may go on with another interval. Absent
    /// (0, default) keeps every earlier case unchanged. Production callers: [`Solver::step`], [`Solver::attach_pool`]. Remove the option, or make one
    /// interval the only one, when the check in validation/runs/M1-115/cell_order has said kept or rejected.
    #[serde(skip_serializing_if = "is_zero")]
    pub reorder_every: u32,
}

/// Which density terms of the consistent delta-plus scheme go with the shift dr = du dt of a step (M1-083). Equations as printed in two independent
/// publications: Huang, Sun, Lyu, Colagrossi, Zhang 2025 (arXiv 2505.10215, JCP 535, eqs. 5, 11, 18) and Wu, Sun, Huang, Peng, Colagrossi 2025
/// (arXiv 2511.08700, eqs. 12 and 29), which take them from Sun et al. 2019 (CMAME 348; that paper could not be read). Density only: momentum left out.
/// Production callers: [`Solver::step`] and the run records (via [`WcsphParams`]).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum DensityFollowsShift {
    /// The shift moves particles and the density is not told (M1-015).
    #[default]
    None,
    /// - rho div(du) alone: the density follows the spacing. Departs from the published scheme.
    FirstTerm,
    /// - rho div(du) + div(rho du), as published.
    BothTerms,
}

impl DensityFollowsShift {
    pub fn is_none(&self) -> bool { *self == Self::None }
}

/// Named sets of terms that belong together (M1-074).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SchemeProfile {
    /// The terms of DualSPHysics 5.4 as it ran in M1-058: mean pressure without dissipation, density rate without pressure jump, density diffusion 0.1,
    /// laminar pair viscosity, walls by a mirror point in the liquid with no slip ([`mirror_point_values`]), no shifting, none of our safeguards. Ours stay
    /// the kernel sizes, the linear pressure law, the time step and the update order (density from the new velocity); every difference is listed in
    /// validation/runs/M1-074/NOTES.md. Needs wall normals and depths (tank, couette, scene without gears).
    DualsphysicsLike,
}

impl SchemeProfile {
    /// Every field the profile decides, as in a case file.
    pub fn settings(self) -> serde_json::Map<String, serde_json::Value> {
        let serde_json::Value::Object(m) = (match self {
            SchemeProfile::DualsphysicsLike => serde_json::json!({
                "riemann_dissipation_limiter": false, "density_diffusion_delta": 0.1, "viscosity_form": "morris", "particle_shifting": 0.0,
                "wall_pressure": "mirror_point", "wall_velocity": "mirror_point", "wall_acceleration_pressure": true, "wall_density_prescribed_velocity": true,
                "density_rate_from_new_velocity": true, "wall_density_ghost_within_spacings": 0.0, "wall_pressure_non_negative": false,
                "tensile_pressure_floor_pa": null, "density_reset_interval_steps": 0, "no_suction_below_kernel_sum": 0.0,
                "wall_dissipation_normal_only": false, "wall_no_penetration": false, "no_shift_at_walls": false}),
        }) else { unreachable!("an object") };
        m
    }
    /// `prm` with the profile switched on and its terms set (for programs; a case file goes through [`expand_profile`]).
    pub fn on(self, prm: &WcsphParams) -> WcsphParams {
        let mut v = serde_json::to_value(prm).expect("parameters as JSON");
        v.as_object_mut().expect("an object").extend(self.settings());
        WcsphParams { scheme_profile: Some(self), ..serde_json::from_value(v).expect("profile settings are parameters") }
    }
}

/// Equal as settings: 0 and 0.0 are the same number.
fn same_setting(a: &serde_json::Value, b: &serde_json::Value) -> bool { if let (Some(x), Some(y)) = (a.as_f64(), b.as_f64()) { x == y } else { a == b } }

/// Fill the terms of `scheme_profile` into the `wcsph` block of a case file; a term given with another value is an error. Nothing happens without
/// the key. Production caller: [`crate::case::CaseFile::parse`].
pub fn expand_profile(wcsph: &mut serde_json::Value) -> Result<(), String> {
    let Some(o) = wcsph.as_object_mut() else { return Ok(()) };
    let Some(name) = o.get("scheme_profile").filter(|v| !v.is_null()).cloned() else { return Ok(()) };
    let p: SchemeProfile = serde_json::from_value(name.clone()).map_err(|e| format!("wcsph.scheme_profile: {e}"))?;
    if o.get("tension_control") == Some(&true.into()) { return Err("wcsph.tension_control is not a term of scheme_profile; leave one of them out".into()); }
    for (k, v) in p.settings() {
        match o.get(&k) {
            Some(x) if !same_setting(x, &v) => return Err(format!("wcsph.scheme_profile = {name} sets {k} = {v}, but the case says {x}; leave {k} out")),
            _ => { o.insert(k, v); }
        }
    }
    Ok(())
}

/// Thresholds and scan length [spacings] of the surface test (M1-078; source: kernels/wcsph.cu, `surface_flag_impl`).
pub const SURFACE_LAMBDA_LO: f64 = 0.2;
pub const SURFACE_LAMBDA_HI: f64 = 0.75;
pub const SURFACE_SCAN: f64 = 1.33;

/// Host oracle of `ps_surface_flags`: the smallest eigenvalue of sum_j V_j grad W (x) (x_j - x_i) and whether particle i is a surface particle.
/// `nb`: (x_j - x_i, V_j) of its oil and wall neighbours. The device compares leading minors instead of an eigenvalue.
pub fn surface_test(nb: &[([f64; 3], f64)], h: f64, dp: f64) -> (f64, bool) {
    let len = |d: &[f64; 3]| (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
    let near: Vec<_> = nb.iter().filter(|(d, _)| len(d) < 2.0 * h && len(d) > 1e-12 * h).collect();
    let (mut m, mut g) = ([[0.0; 3]; 3], [0.0; 3]);
    for (d, v) in &near {
        let w = -v * wendland_dw(len(d), h) / len(d);
        for a in 0..3 { g[a] += w * d[a]; for b in 0..3 { m[a][b] += w * d[a] * d[b]; } }
    }
    // Eigenvalues of a symmetric 3 x 3 matrix from its invariants.
    let det = |m: &[[f64; 3]; 3]| m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
    let q = (m[0][0] + m[1][1] + m[2][2]) / 3.0;
    let dev: [[f64; 3]; 3] = std::array::from_fn(|a| std::array::from_fn(|b| m[a][b] - if a == b { q } else { 0.0 }));
    let s = (dev.iter().flatten().map(|v| v * v).sum::<f64>() / 6.0).sqrt();
    let lambda = if s == 0.0 { q } else { q + 2.0 * s * ((det(&dev) / (2.0 * s * s * s)).clamp(-1.0, 1.0).acos() / 3.0 + 2.0 * PI / 3.0).cos() };
    if lambda < SURFACE_LAMBDA_LO { return (lambda, true); }
    if lambda > SURFACE_LAMBDA_HI { return (lambda, false); }
    // n = -M^-1 g by Cramer's rule, made a unit vector.
    let dm = det(&m);
    let n: [f64; 3] = std::array::from_fn(|c| -det(&std::array::from_fn(|a| std::array::from_fn(|b| if b == c { g[a] } else { m[a][b] }))) / dm);
    let (l, big) = (len(&n), SURFACE_SCAN * dp);
    let seen = near.iter().any(|(d, _)| {
        let along = (0..3).map(|k| d[k] * n[k] / l).sum::<f64>();
        if len(d) <= 2f64.sqrt() * big { along >= 0.5f64.sqrt() * len(d) } else { len(&std::array::from_fn(|k| d[k] - big * n[k] / l)) <= big }
    });
    (lambda, !seen)
}

/// Mean pressure p* of a pair in the momentum flux without dissipation, 2 p* = p_i + p_j weighted by density; for a `switched` particle i (M1-078) 2 (p* - p_i),
/// which is p_j - p_i.
pub fn pair_pressure(p_i: f64, p_j: f64, rho_i: f64, rho_j: f64, switched: bool) -> f64 {
    (rho_j * p_i + rho_i * p_j) / (rho_i + rho_j) - if switched { p_i } else { 0.0 }
}

/// What the tension control did in one load step (M1-078). Pairs of switched and other particles do not push each other equally, so the liquid gets a net
/// force from its own pairs: the momentum error. The wall loads are the reaction to the force the liquid really got; `walls` is their change by the switch.
#[derive(Debug, Clone, Copy, Default, PartialEq, Serialize)]
pub struct TensionTotals {
    /// Particles on the p_j - p_i form.
    pub switched: u64,
    /// Net force of the oil pairs on the liquid [N], 0 without the switch, and its moment about the global origin [N m].
    pub oil_pairs_net: WallLoad,
    /// Sum of the sizes of that force over the particles [N].
    pub oil_pairs_size_n: f64,
    /// Load on the wall groups 0 (stationary) and 1 (all moving bodies) minus what the same pairs would give with p_j + p_i.
    pub walls: [WallLoad; 2],
}

/// Host oracle of the M1-017 negative-pressure cut-off: the pressure used in the momentum flux.
pub fn tensile_cutoff(p: f64, floor: Option<f64>) -> f64 {
    match floor { Some(f) if p < f => f, _ => p }
}

/// Host oracle of the Riemann pressure acceleration of fluid i at rest (u = 0, mu = 0, g = 0; fluid neighbours
/// only): a_i = sum_j 2 p*_ij V_j dW_ij e_ij / rho_i, p* = (rho_j p_i' + rho_i p_j')/(rho_i + rho_j), p' the
/// [`tensile_cutoff`] pressures. `nb`: (r_j - r_i, rho_j). Used by the M1-017 GPU parity test.
pub fn rest_pressure_acceleration(rho_i: f64, nb: &[([f64; 3], f64)], mass: f64, h: f64, rho0: f64, c0: f64, floor: Option<f64>) -> [f64; 3] {
    let pi = tensile_cutoff(eos_pressure(rho_i, rho0, c0), floor);
    let mut a = [0.0; 3];
    for &(d, rho_j) in nb {
        let r = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
        if r <= 1e-12 * h || r >= 2.0 * h { continue; }
        let pj = tensile_cutoff(eos_pressure(rho_j, rho0, c0), floor);
        let ps = (rho_j * pi + rho_i * pj) / (rho_i + rho_j);
        let f = 2.0 * ps * (mass / rho_j) * wendland_dw(r, h) / rho_i;
        for k in 0..3 { a[k] += f * d[k] / r; }
    }
    a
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
    /// Per wall particle from its mirror point in the liquid ([`mirror_point_values`]); only as part of [`SchemeProfile::DualsphysicsLike`].
    MirrorPoint,
}

/// A wall particle as [`mirror_point_values`] needs it: unit normal into the liquid, depth below the surface, prescribed velocity, gravity minus its acceleration.
#[derive(Debug, Clone, Copy)]
pub struct MirrorWall { pub normal: [f64; 3], pub depth: f64, pub velocity: [f64; 3], pub g_eff: [f64; 3] }

/// How the density at a mirror point was found.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum MirrorRule {
    /// No liquid within the support: the wall particle takes no part.
    Off,
    /// Kernel sum below 0.1: mean density, not below rest.
    Thin,
    /// The first-order matrix has no good inverse: mean density.
    Mean,
    /// Exact for a linear density field.
    FirstOrder,
}

/// Density and no-slip velocity of a wall particle from its mirror point.
#[derive(Debug, Clone, Copy)]
pub struct MirrorValues { pub density: f64, pub velocity: [f64; 3], pub rule: MirrorRule }

/// Host oracle of `ps_wall_mirror_point` (formulas, source and thresholds: kernels/wcsph.cu). `nb`: (r_f - m, u_f, rho_f) of the liquid around the mirror
/// point m = x_w + 2 depth normal. The matrix is inverted by cofactors here and by elimination on the device.
pub fn mirror_point_values(nb: &[([f64; 3], [f64; 3], f64)], mass: f64, h: f64, rho0: f64, c0: f64, w: &MirrorWall) -> MirrorValues {
    let dp = (mass / rho0).cbrt();
    let (mut m, mut b, mut u) = ([[0.0; 4]; 4], [0.0; 4], [0.0; 3]);
    for (d, v, rho) in nb {
        let r = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
        if r >= 2.0 * h { continue; }
        let (vol, slope) = (mass / rho, if r > 0.0 { wendland_dw(r, h) / r } else { 0.0 });
        let row = [wendland(r, h), slope * d[0], slope * d[1], slope * d[2]];
        for i in 0..4 {
            b[i] += mass * row[i];
            for k in 0..4 { m[i][k] += vol * row[i] * if k == 0 { 1.0 } else { d[k - 1] }; }
        }
        for k in 0..3 { u[k] += vol * row[0] * v[k]; }
    }
    let sum = m[0][0];
    if sum <= 0.0 { return MirrorValues { density: 0.0, velocity: w.velocity, rule: MirrorRule::Off }; }
    let minor = |i: usize, k: usize| -> f64 {
        let (r, c): (Vec<_>, Vec<_>) = ((0..4).filter(|&q| q != i).collect(), (0..4).filter(|&q| q != k).collect());
        let a = |p: usize, q: usize| m[r[p]][c[q]];
        a(0, 0) * (a(1, 1) * a(2, 2) - a(1, 2) * a(2, 1)) - a(0, 1) * (a(1, 0) * a(2, 2) - a(1, 2) * a(2, 0)) + a(0, 2) * (a(1, 0) * a(2, 1) - a(1, 1) * a(2, 0))
    };
    let sign = |i: usize| if i % 2 == 0 { 1.0 } else { -1.0 };
    let det: f64 = (0..4).map(|k| sign(k) * m[0][k] * minor(0, k)).sum();
    let norm = |f: &dyn Fn(usize, usize) -> f64| (0..4).map(|i| (0..4).map(|k| f(i, k).abs()).sum::<f64>()).fold(0.0, f64::max);
    let inverse = |i: usize, k: usize| sign(i + k) * minor(k, i) / det;
    let (rho_m, rule) = if sum < 0.1 { ((b[0] / sum).max(rho0), MirrorRule::Thin) }
        else if det.abs() >= 1e-3 && dp * dp * norm(&|i, k| m[i][k]) * norm(&inverse) <= 50.0 { ((0..4).map(|k| inverse(0, k) * b[k]).sum(), MirrorRule::FirstOrder) }
        else { (b[0] / sum, MirrorRule::Mean) };
    let dot = |a: [f64; 3]| a[0] * w.normal[0] + a[1] * w.normal[1] + a[2] * w.normal[2];
    let t: [f64; 3] = std::array::from_fn(|k| 2.0 * w.velocity[k] - u[k] / sum);
    let along = dot(t);
    MirrorValues { density: rho_m - 2.0 * w.depth * rho0 * dot(w.g_eff) / (c0 * c0), velocity: std::array::from_fn(|k| t[k] - along * w.normal[k]), rule }
}

/// Host oracle of `ps_wall_pressure` (Adami et al. 2012 eq. 27). `nb`: (W_wf, p_f, rho_f, r_w - r_f) of the fluid
/// neighbours of wall particle w; `g_eff` = g - a_w. No neighbour: 0. `non_negative` floors the result at 0.
pub fn adami_wall_pressure(nb: &[(f64, f64, f64, [f64; 3])], g_eff: [f64; 3], non_negative: bool) -> f64 {
    let (mut sp, mut sw) = (0.0, 0.0);
    for &(w, p, rho, d) in nb {
        if w <= 0.0 { continue; }
        sp += w * p + w * rho * (g_eff[0] * d[0] + g_eff[1] * d[1] + g_eff[2] * d[2]);
        sw += w;
    }
    let p = if sw > 0.0 { sp / sw } else { 0.0 };
    if non_negative && p < 0.0 { 0.0 } else { p }
}

/// Wall pressure seen by fluid i in `pair` mode: p_i + rho_i g_eff.(r_w - r_i), floored at 0 if `non_negative`.
pub fn pair_wall_pressure(p_i: f64, rho_i: f64, g_eff: [f64; 3], r_wi: [f64; 3], non_negative: bool) -> f64 {
    let p = p_i + rho_i * (g_eff[0] * r_wi[0] + g_eff[1] * r_wi[1] + g_eff[2] * r_wi[2]);
    if non_negative && p < 0.0 { 0.0 } else { p }
}

/// Free-surface thresholds of particle shifting on the kernel completeness Gamma (bulk ~1): below
/// `SHIFT_SURFACE_LO` no shift; below `SHIFT_SURFACE_HI` the normal component is removed.
pub const SHIFT_SURFACE_LO: f64 = 0.4;
pub const SHIFT_SURFACE_HI: f64 = 0.9;
/// Cap on one step's shift, as a fraction of the particle spacing.
pub const SHIFT_MAX_FRACTION: f64 = 0.05;

/// One particle's shift (host oracle of `ps_particle_shift`): `nb` = (r_j - r_i, V_j) for neighbours within 2h,
/// `v_i` = V_i, `u` = |u_i|. Returns (dr, Gamma).
pub fn shift_displacement(nb: &[([f64; 3], f64)], v_i: f64, u: f64, h: f64, dp: f64, coef: f64, dt: f64) -> ([f64; 3], f64) {
    let alpha = wendland_alpha(h);
    let w_dp = wendland(dp, h);
    let mut gam = v_i * alpha;
    let (mut gg, mut gc) = ([0.0; 3], [0.0; 3]);
    for (d, vj) in nb {
        let r = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
        if r <= 1e-12 * h || r >= 2.0 * h { continue; }
        let w = wendland(r, h);
        gam += vj * w;
        let g = -vj * wendland_dw(r, h) / r;
        let t = 1.0 + 0.2 * (w / w_dp).powi(4);
        for k in 0..3 { gg[k] += g * d[k]; gc[k] += g * t * d[k]; }
    }
    if gam < SHIFT_SURFACE_LO { return ([0.0; 3], gam); }
    let dd = coef * h * u * dt;
    let mut e: [f64; 3] = std::array::from_fn(|k| -dd * gc[k]);
    if gam < SHIFT_SURFACE_HI {
        let gn = (gg[0] * gg[0] + gg[1] * gg[1] + gg[2] * gg[2]).sqrt();
        if gn == 0.0 { return ([0.0; 3], gam); }
        let n: [f64; 3] = std::array::from_fn(|k| -gg[k] / gn);
        let d = (0..3).map(|k| e[k] * n[k]).sum::<f64>();
        for k in 0..3 { e[k] -= d * n[k]; }
    }
    let m = (e[0] * e[0] + e[1] * e[1] + e[2] * e[2]).sqrt();
    let cap = SHIFT_MAX_FRACTION * dp;
    if m > cap { for v in &mut e { *v *= cap / m; } }
    (e, gam)
}

/// Density change of one particle by the shifts of a step (host oracle of `ps_density_follows_shift`). `rho_i`, `s_i`: density and shift of the particle; `oil`:
/// (r_j - r_i, s_j, rho_j); `walls`: r_j - r_i of the wall particles, all at the positions before the shift; `wall_g`: what walls without wall particles add to
/// the sum of V_j grad_i W_ij (the G of a wall map, else 0).
///   first term   - rho_i sum_j V_j (s_j - s_i).grad_i W_ij            oil and walls, a wall has no shift
///   second term  + sum_j V_j (rho_i s_i + rho_j s_j).grad_i W_ij      oil only: the density of a wall particle has no meaning
pub fn density_change_by_shift(form: DensityFollowsShift, rho_i: f64, s_i: [f64; 3], oil: &[([f64; 3], [f64; 3], f64)], walls: &[[f64; 3]], wall_g: [f64; 3], mass: f64, wall_volume: f64, h: f64) -> f64 {
    if form.is_none() { return 0.0; }
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    let grad = |d: [f64; 3], v: f64| { // V_j grad_i W_ij
        let r = dot(d, d).sqrt();
        if r <= 1e-12 * h || r >= 2.0 * h { [0.0; 3] } else { d.map(|c| -v * wendland_dw(r, h) / r * c) }
    };
    let mut change = rho_i * dot(s_i, wall_g);
    for d in walls { change += rho_i * dot(s_i, grad(*d, wall_volume)); }
    for (d, s_j, rho_j) in oil {
        let g = grad(*d, mass / rho_j);
        change -= rho_i * dot(std::array::from_fn(|k| s_j[k] - s_i[k]), g);
        if form == DensityFollowsShift::BothTerms { change += dot(std::array::from_fn(|k| rho_i * s_i[k] + rho_j * s_j[k]), g); }
    }
    change
}

/// [`shift_displacement`] with `no_shift_at_walls` on: exactly none with a wall particle of any kind within 2h. `walls`: r_j - r_i of the wall particles,
/// `oil`: (r_j - r_i, V_j) of the liquid neighbours; the other arguments as there.
#[allow(clippy::too_many_arguments)]
pub fn shift_displacement_off_walls(oil: &[([f64; 3], f64)], walls: &[[f64; 3]], v_i: f64, u: f64, h: f64, dp: f64, coef: f64, dt: f64) -> [f64; 3] {
    let near = |d: &[f64; 3]| (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt() < 2.0 * h;
    if walls.iter().any(near) { [0.0; 3] } else { shift_displacement(oil, v_i, u, h, dp, coef, dt).0 }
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

/// Viscous acceleration of i from one pair (kernels/wcsph.cu `ps_wcsph_rates`, verification).
/// `e` = unit vector from i to j, `dw` = dW/dr at r, `vj` = V_j.
pub fn viscous_pair_acceleration(form: ViscosityForm, mu: f64, vj: f64, rho_i: f64, dw: f64, r: f64, u_ij: [f64; 3], e: [f64; 3]) -> [f64; 3] {
    let fv = 2.0 * mu * vj * dw / (r * rho_i);
    match form {
        ViscosityForm::Morris => std::array::from_fn(|k| fv * u_ij[k]),
        ViscosityForm::MonaghanCentral => {
            let c = 5.0 * fv * (0..3).map(|k| u_ij[k] * e[k]).sum::<f64>();
            std::array::from_fn(|k| c * e[k])
        }
    }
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
    /// Per wall particle, across its normal, 2 v_w − u at its mirror point ([`mirror_point_values`]); only as part of [`SchemeProfile::DualsphysicsLike`].
    MirrorPoint,
}

impl Default for WcsphParams {
    fn default() -> Self {
        Self {
            h_ratio: 1.5,
            sound_speed_factor: 10.0,
            viscosity_pa_s: 1.0e-3,
            gravity_m_s2: 9.81,
            wall_layers: 3,
            cfl: 0.25,
            damping_time_s: 0.05,
            damping_end_s: 1.0,
            end_time_s: 1.5,
            sample_depth_fractions: vec![0.25, 0.5, 0.75],
            residual_velocity_fraction: 0.01,
            pressure_tolerance: 0.02,
            max_neighbours: 192,
            neighbour_pool_entries: None,
            hydrostatic_init: true,
            riemann_dissipation_limiter: false,
            riemann_dissipation_min_beta: 0.0,
            riemann_dissipation_low_mach_cut: 0.0,
            riemann_dissipation_gravity_cut: 0.0,
            riemann_dissipation_froude_scale: 0.0,
            wall_velocity: WallVelocity::Mirror,
            viscosity_form: ViscosityForm::Morris,
            viscous_cfl: 0.125,
            wall_acceleration_pressure: false,
            precision: Precision::F64,
            guard_interval_steps: 1,
            density_diffusion_delta: 0.0,
            particle_shifting: 0.0,
            shift_interval_steps: 1,
            shift_single_precision: false,
            listless_float4: false,
            wall_map_fast_f32: false,
            listless_slim_f32: false,
            no_shift_at_walls: false,
            shift_tangent_at_walls: false,
            shift_wall_tangent_symmetric: false,
            shift_wall_tangent_exact_normal: false,
            speed_guard_fraction: 0.1,
            wall_pressure: WallPressure::Pair,
            wall_pressure_non_negative: false,
            tensile_pressure_floor_pa: None,
            wall_density_prescribed_velocity: false,
            density_rate_from_new_velocity: false,
            density_reset_interval_steps: 0,
            density_reset_two_sided: false,
            density_reset_relaxation: 1.0,
            density_reset_two_sided_below_ksum: 0.0,
            no_suction_below_kernel_sum: 0.0,
            wall_density_ghost_within_spacings: 0.0,
            wall_density_ghost_ramp_spacings: 0.0,
            wall_density_ghost_impact_mach: 0.0,
            wall_barrier_spacings: 0.0,
            wall_barrier_stiffness: 0.0,
            wall_barrier_exponent: 2,
            wall_barrier_damping: 0.0,
            wall_dissipation_normal_only: false,
            wall_no_penetration: false,
            exact_wall_map: false,
            wall_map_guard: false,
            wall_map_half: false,
            wall_map_sparse: false,
            wall_map_inward_damping: false,
            wall_map_ksum_lattice: false,
            wall_map_corner_exact_normal: false,
            wall_map_corner_convex_only: false,
            wall_map_reach_test: false,
            wall_map_pinch_relief: false,
            scheme_profile: None,
            tension_control: false,
            density_follows_shift: DensityFollowsShift::None,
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

/// Wendland C2 normalisation in 3D for support 2h: alpha = 21 / (16 pi h^3).
pub fn wendland_alpha(h: f64) -> f64 { 21.0 / (16.0 * PI * h.powi(3)) }

/// W(r, h), Wendland C2, 3D, support 2h (same as the device kernel).
pub fn wendland(r: f64, h: f64) -> f64 {
    let q = r / h;
    if q >= 2.0 { return 0.0; }
    let t = 1.0 - 0.5 * q;
    wendland_alpha(h) * t.powi(4) * (2.0 * q + 1.0)
}

/// dW/dr, identical to `wendland_dw` in kernels/wcsph.cu.
pub fn wendland_dw(r: f64, h: f64) -> f64 {
    let q = r / h;
    if q >= 2.0 { return 0.0; }
    let t = 1.0 - 0.5 * q;
    wendland_alpha(h) / h * (-5.0 * q) * t.powi(3)
}

/// Kernel sum of a full cubic lattice of spacing `dp`, the particle itself included [1/m^3]: the number density that stands for rest
/// density in [`reset_density`]. About 1 / dp^3, not exactly.
pub fn lattice_number_density(dp: f64, h: f64) -> f64 {
    let m = (2.0 * h / dp).floor() as i32 + 1;
    let line = || -m..=m;
    line().flat_map(|i| line().flat_map(move |j| line().map(move |k| ((i * i + j * j + k * k) as f64).sqrt() * dp))).map(|r| wendland(r, h)).sum()
}

/// Kernel sum of one liquid particle over its value on a full lattice (host oracle of `ps_kernel_sum`, M1-068; also that of the density
/// reset, M1-064): (W(0) + sum_f W + sum_w W V_w rho0 / m) / sigma0, sigma0 = [`lattice_number_density`] at the liquid's own spacing
/// (m / rho0)^(1/3). `fluid`, `walls`: distances to the other liquid and to the wall particles.
pub fn kernel_sum_over_rest(fluid: &[f64], walls: &[f64], mass: f64, v_wall: f64, h: f64, rho0: f64) -> f64 {
    let sum = |d: &[f64]| d.iter().map(|r| wendland(*r, h)).sum::<f64>();
    (wendland(0.0, h) + sum(fluid) + sum(walls) * v_wall * rho0 / mass) / lattice_number_density((mass / rho0).cbrt(), h)
}

/// Density of one liquid particle after a reset (host oracle of `ps_density_reset`, M1-064): max(rho0, rho0 times [`kernel_sum_over_rest`]).
pub fn reset_density(fluid: &[f64], walls: &[f64], mass: f64, v_wall: f64, h: f64, rho0: f64) -> f64 {
    (rho0 * kernel_sum_over_rest(fluid, walls, mass, v_wall, h, rho0)).max(rho0)
}

/// Density of one liquid particle after a Marrone-gated two-sided reset (host oracle of `ps_density_reset_two_sided`, M1-096):
/// inside the Marrone `2h` free-surface band keeps one-sided `max(rho0, rho0 * s)`; outside it uses two-sided `rho0 * s`,
/// clamped below at `eos_density(floor, rho0, c0)` when `tensile_pressure_floor_pa` is set.
/// Production caller: host/GPU parity oracle for [`Solver::launch_density_reset`] (`tests/density_reset.rs`).
pub fn reset_density_two_sided(s: f64, in_surface_band: bool, rho0: f64, c0: f64, tensile_pressure_floor_pa: Option<f64>) -> f64 {
    reset_density_two_sided_below(s, in_surface_band, 0.0, rho0, c0, tensile_pressure_floor_pa)
}

/// Host oracle of `ps_density_reset_two_sided` with optional `density_reset_two_sided_below_ksum` deadband (M1-118):
/// negative-pressure targets (`target < rho0`) are applied only when `!in_surface_band` AND (`below_ksum <= 0.0 || s < below_ksum`).
/// Production caller: host/GPU parity oracle for [`Solver::launch_density_reset`] (`tests/gpu_jet_vdens_hybrid.rs`).
pub fn reset_density_two_sided_below(s: f64, in_surface_band: bool, below_ksum: f64, rho0: f64, c0: f64, tensile_pressure_floor_pa: Option<f64>) -> f64 {
    let raw = rho0 * s;
    let allow_neg = !in_surface_band && (below_ksum <= 0.0 || s < below_ksum);
    if !allow_neg {
        raw.max(rho0)
    } else {
        match tensile_pressure_floor_pa {
            Some(floor) => raw.max(eos_density(floor, rho0, c0)),
            None => raw,
        }
    }
}

/// Blend current density `rho` toward reset target `rho_target` with relaxation factor `beta` in `(0, 1]` (M1-108).
/// When `beta == 1.0`, returns `rho_target` identically for bit-identical backwards compatibility.
/// Production caller: host/GPU parity oracle for [`Solver::launch_density_reset`] (`tests/wall_map_ksum_exact.rs`).
pub fn relax_reset_density(rho: f64, rho_target: f64, beta: f64) -> f64 {
    if beta == 1.0 { rho_target } else { (1.0 - beta) * rho + beta * rho_target }
}

/// Whether the step after `steps_done` steps starts with a density reset. It depends on the step count alone, so a run continued from
/// a saved state needs nothing more.
pub fn density_reset_due(interval_steps: u32, steps_done: u64) -> bool { interval_steps > 0 && steps_done % interval_steps as u64 == 0 }

/// Linear (Tait gamma = 1) equation of state, zero background pressure.
pub fn eos_pressure(rho: f64, rho0: f64, c0: f64) -> f64 { c0 * c0 * (rho - rho0) }
pub fn eos_density(p: f64, rho0: f64, c0: f64) -> f64 { rho0 + p / (c0 * c0) }

/// No-slip ghost velocity a fluid particle with velocity `u_i` sees at a wall particle moving with
/// `v_w`: u_ghost = 2 v_w − u_i (the mean of the pair is the wall velocity). With v_w = 0 this is the
/// M1-001 stationary rule −u_i. Mirrors the wall branch of `ps_wcsph_rates` in kernels/wcsph.cu.
pub fn ghost_velocity(u_i: [f64; 3], v_w: [f64; 3]) -> [f64; 3] {
    std::array::from_fn(|d| 2.0 * v_w[d] - u_i[d])
}

/// Velocity a wall particle has in the density rate (M1-047): the prescribed v_w if `prescribed`
/// ([`WcsphParams::wall_density_prescribed_velocity`]), else the ghost velocity `u_ghost` that the forces use.
pub fn wall_density_velocity(prescribed: bool, v_w: [f64; 3], u_ghost: [f64; 3]) -> [f64; 3] {
    if prescribed { v_w } else { u_ghost }
}

/// [`wall_density_velocity`] with the M1-055 exception: the pair keeps `u_ghost` if it is closer than `near` [m] and closing,
/// (u_i - v_w).e > 0 with e from the fluid to the wall particle. `near` = [`WcsphParams::wall_density_ghost_within_spacings`]
/// times the spacing; 0 is the M1-047 rule. Mirrors the wall branch of `wcsph_rates_impl`.
pub fn wall_density_velocity_near(prescribed: bool, near: f64, u_i: [f64; 3], v_w: [f64; 3], u_ghost: [f64; 3], r_ij: [f64; 3]) -> [f64; 3] {
    let r = (r_ij[0] * r_ij[0] + r_ij[1] * r_ij[1] + r_ij[2] * r_ij[2]).sqrt();
    let dot = |u: [f64; 3]| (0..3).map(|k| u[k] * r_ij[k] / r).sum::<f64>();
    wall_density_velocity(prescribed && !(r < near && dot(u_i) > dot(v_w)), v_w, u_ghost)
}

/// Density rate fluid i gains from one wall pair, pair wall pressure (host oracle of `ps_wcsph_rates`): 2 rho_i V_w (u_L - u*)(-dW/dr),
/// u* = (u_L + u_R)/2 + dP/(2 rho c0). `u_w`: [`wall_density_velocity`]; `r_ij` = r_w - r_i; `dp_jump` = dP [Pa], 0 unless the wall pressure is floored.
#[allow(clippy::too_many_arguments)]
pub fn wall_pair_density_rate(rho_i: f64, u_i: [f64; 3], u_w: [f64; 3], r_ij: [f64; 3], v_wall: f64, h: f64, c0: f64, dp_jump: f64) -> f64 {
    let r = (r_ij[0] * r_ij[0] + r_ij[1] * r_ij[1] + r_ij[2] * r_ij[2]).sqrt();
    let dot = |u: [f64; 3]| (0..3).map(|k| u[k] * r_ij[k] / r).sum::<f64>();
    let (ul, ur) = (dot(u_i), dot(u_w));
    let ustar = 0.5 * (ul + ur) + 0.5 * dp_jump / (rho_i * c0);
    2.0 * rho_i * v_wall * (ul - ustar) * -wendland_dw(r, h)
}

/// Addition to a run record's `wall_model` text: empty unless the density rate uses the prescribed wall velocity.
pub fn wall_density_note(prm: &WcsphParams) -> &'static str {
    if prm.scheme_profile.is_some() {
        return "; NOT USED for pressure, density and ghost velocity: scheme_profile = dualsphysics_like takes them per wall particle from a mirror point in the liquid (mirror_point_values), the density rate uses v_w, and no pair has Riemann dissipation or a pressure jump";
    }
    match (prm.wall_density_prescribed_velocity, prm.wall_density_ghost_within_spacings > 0.0) {
        (false, _) => "",
        (true, false) => "; density rate only: wall pairs use the prescribed wall velocity v_w, not the ghost velocity",
        (true, true) => "; density rate only: wall pairs use the prescribed wall velocity v_w, not the ghost velocity, except closing pairs within wall_density_ghost_within_spacings",
    }
}

/// Approach speed du of a wall pair in the dissipation part of p* (M1-056): (u_i - u_ghost).e, or with the wall's unit normal `n`
/// into the liquid ([`WcsphParams::wall_dissipation_normal_only`]) ((u_i - u_ghost).n)(n.e). `e`: unit vector from i to the wall particle.
pub fn wall_approach_speed(n: Option<[f64; 3]>, u_i: [f64; 3], u_ghost: [f64; 3], e: [f64; 3]) -> f64 {
    let rel: [f64; 3] = std::array::from_fn(|k| u_i[k] - u_ghost[k]);
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    match n { Some(n) => dot(rel, n) * dot(n, e), None => dot(rel, e) }
}

/// Acceleration of liquid i by the dissipation part of p* of one wall pair with the limiter (host oracle of `ps_wcsph_rates`):
/// beta c0 du V_w dW/dr e, beta = min(3 max(du, 0) / c0, 1). `du`: [`wall_approach_speed`]; `r_ij` = r_w - r_i; rho_w = rho_i.
pub fn wall_dissipation_acceleration(du: f64, r_ij: [f64; 3], v_wall: f64, h: f64, c0: f64) -> [f64; 3] {
    let r = (r_ij[0] * r_ij[0] + r_ij[1] * r_ij[1] + r_ij[2] * r_ij[2]).sqrt();
    let f = (3.0 * du.max(0.0) / c0).min(1.0) * c0 * du * v_wall * wendland_dw(r, h) / r;
    r_ij.map(|d| f * d)
}

/// Addition to a run record's `wall_model` text: empty unless the dissipation at walls sees only the normal motion.
pub fn wall_dissipation_note(prm: &WcsphParams) -> &'static str {
    if prm.wall_dissipation_normal_only { "; dissipation part of p* of wall pairs: only the motion along the wall normal" } else { "" }
}

/// One wall particle as the no-penetration correction (M1-069) sees it from a liquid particle: `r` = r_i - r_j, unit normal into the liquid,
/// depth below the surface, velocity.
#[derive(Debug, Clone, Copy)]
pub struct NearWall { pub r: [f64; 3], pub normal: [f64; 3], pub depth: f64, pub velocity: [f64; 3] }

/// Host oracle of `ps_wall_no_penetration` (rule and source: kernels/wcsph.cu): the acceleration the step applies instead of `a`, and the
/// wall particles whose face was mirrored, in order (none: `a` unchanged). Of equally near ones the first in `walls` counts.
pub fn no_penetration(u: [f64; 3], a: [f64; 3], dt: f64, dp: f64, walls: &[NearWall]) -> ([f64; 3], Vec<usize>) {
    let dot = |p: [f64; 3], q: [f64; 3]| p[0] * q[0] + p[1] * q[1] + p[2] * q[2];
    let (mut v, mut rest, mut faces) = (u, a, Vec::<usize>::new());
    while faces.len() < 3 {
        let closing = |w: &NearWall| dot(std::array::from_fn(|k| v[k] - w.velocity[k]), w.normal);
        let hit = walls.iter().enumerate().filter(|(_, w)| w.depth < 0.875 * dp && dot(w.r, w.r) <= (1.25 * dp).powi(2) && dot(w.r, w.normal) < 1.5 * w.depth
            && closing(w) < 0.0 && faces.iter().all(|&f| dot(walls[f].normal, w.normal) <= 0.9)).min_by(|p, q| dot(p.1.r, p.1.r).total_cmp(&dot(q.1.r, q.1.r)));
        let Some((j, w)) = hit else { break };
        let (s, an) = (2.0 * closing(w), dot(rest, w.normal));
        for k in 0..3 { v[k] -= s * w.normal[k]; rest[k] -= an * w.normal[k]; }
        faces.push(j);
    }
    (if faces.is_empty() { a } else { std::array::from_fn(|k| (v[k] - u[k]) / dt + rest[k]) }, faces)
}

/// Sums of the no-penetration correction on one wall group since the start, each against the same steps without it: they come on top of
/// the wall loads, which hold the pair forces only.
#[derive(Debug, Clone, Copy, Default, PartialEq, Serialize)]
pub struct NoPenetrationTotals {
    /// Mirrored faces (a particle in an edge counts once per face).
    pub corrections: u64,
    /// Impulse on the wall [N s] and its moment about the global origin [N m s], taken at the liquid particle.
    pub impulse_n_s: [f64; 3],
    pub moment_origin_nm_s: [f64; 3],
    /// Kinetic energy given to the liquid [J].
    pub energy_j: f64,
}

/// Puts the viscosity form into the `solver` text of a run record, which names the default one (M1-118). Callers: the records of couette.rs, film.rs and the tank in main.rs.
pub fn name_viscosity(record: &mut serde_json::Value, prm: &WcsphParams) {
    if prm.viscosity_form == ViscosityForm::MonaghanCentral {
        record["solver"] = record["solver"].as_str().unwrap_or_default().replace("Morris viscosity", "central viscosity (monaghan_central)").into();
    }
}

/// Addition to a run record's `wall_model` text: empty unless the no-penetration correction is on.
pub fn no_penetration_note(prm: &WcsphParams) -> &'static str {
    if prm.wall_no_penetration { "; no-penetration correction: liquid closing within a quarter spacing of the surface gets its normal velocity mirrored relative to the wall; its impulse is not in the wall loads but beside them" } else { "" }
}

/// Unit normals into the liquid and depths of the wall particles around the box [0, size] (infinite: no wall along that axis). Beside an edge
/// or corner both point to the nearest liquid, along the diagonal.
pub fn box_wall_geometry(walls: &[[f64; 3]], size: [f64; 3]) -> (Vec<[f64; 3]>, Vec<f64>) {
    walls.iter().map(|p| {
        let to: [f64; 3] = std::array::from_fn(|d| p[d].clamp(0.0, size[d]) - p[d]);
        let l = to.iter().map(|v| v * v).sum::<f64>().sqrt();
        (to.map(|v| v / l), l)
    }).unzip()
}

/// Per-wall-particle variant (Adami et al. 2012): u_ghost = 2 v_w − ũ with ũ the W-weighted mean of
/// the fluid neighbour velocities (`(W_i, u_i)` pairs); without fluid neighbours the wall velocity.
/// Mirrors `ps_wall_ghost_velocity` in kernels/wcsph.cu.
pub fn shepard_ghost_velocity(neighbours: &[(f64, [f64; 3])], v_w: [f64; 3]) -> [f64; 3] {
    let sw: f64 = neighbours.iter().map(|n| n.0).sum();
    if sw <= 0.0 { return v_w; }
    let mean: [f64; 3] = std::array::from_fn(|d| neighbours.iter().map(|n| n.0 * n.1[d]).sum::<f64>() / sw);
    ghost_velocity(mean, v_w)
}

/// Morris et al. (1997) extrapolated ghost velocity: v_w − (d_j / max(d_i, d_floor)) (u_i − v_w), with
/// d_j the wall particle's depth below the surface and d_i = (r_i − r_j)·n_j − d_j the fluid particle's
/// height above the local tangent plane (n_j: unit normal into the fluid). Mirrors wall_mode 2 of
/// `ps_wcsph_rates`. A linear velocity profile u = v_w + γ·(height) is continued exactly.
pub fn extrapolated_ghost_velocity(u_i: [f64; 3], v_w: [f64; 3], r_i: [f64; 3], r_j: [f64; 3], n_j: [f64; 3], d_j: f64, d_floor: f64) -> [f64; 3] {
    let di = (0..3).map(|k| (r_i[k] - r_j[k]) * n_j[k]).sum::<f64>() - d_j;
    let ratio = d_j / di.max(d_floor);
    std::array::from_fn(|k| v_w[k] - ratio * (u_i[k] - v_w[k]))
}

/// Derived constants for one case.
#[derive(Debug, Clone, Copy, Serialize)]
pub struct Derived {
    pub h_m: f64,
    pub support_m: f64,
    pub c0_m_s: f64,
    pub particle_mass_kg: f64,
    pub wall_volume_m3: f64,
    pub dt_s: f64,
    pub dt_acoustic_s: f64,
    pub dt_viscous_s: f64,
    pub dt_body_force_s: f64,
    pub steps: u64,
    pub depth_m: f64,
    pub pressure_scale_pa: f64,
    pub residual_velocity_threshold_m_s: f64,
}

pub fn derive(case: &TankCase, prm: &WcsphParams) -> Result<Derived, String> {
    for (n, v) in [("h_ratio", prm.h_ratio), ("sound_speed_factor", prm.sound_speed_factor), ("gravity_m_s2", prm.gravity_m_s2),
                   ("cfl", prm.cfl), ("end_time_s", prm.end_time_s)] {
        if !(v.is_finite() && v > 0.0) { return Err(format!("wcsph.{n} must be finite and > 0 (got {v})")); }
    }
    validate_run_controls(prm)?;
    if !(prm.viscosity_pa_s >= 0.0 && prm.damping_time_s >= 0.0) {
        return Err("wcsph.viscosity_pa_s and damping_time_s must be >= 0".into());
    }
    let dp = case.spacing_m;
    let h = prm.h_ratio * dp;
    let support = 2.0 * h;
    if (prm.wall_layers as f64) * dp < support - 1e-12 {
        return Err(format!("wcsph.wall_layers = {} covers {} m < support 2h = {support} m; add layers", prm.wall_layers, prm.wall_layers as f64 * dp));
    }
    let depth = case.fill_height_m;
    let g = prm.gravity_m_s2;
    let c0 = prm.sound_speed_factor * (2.0 * g * depth).sqrt();
    let rho0 = case.density_kg_m3;
    let u_max = 0.1 * c0;
    let dt_acoustic = prm.cfl * h / (c0 + u_max);
    let dt_viscous = if prm.viscosity_pa_s > 0.0 { prm.viscous_cfl * h * h * rho0 / prm.viscosity_pa_s } else { f64::INFINITY };
    let dt_body = 0.25 * (h / g).sqrt();
    let dt = dt_acoustic.min(dt_viscous).min(dt_body);
    let steps = (prm.end_time_s / dt).ceil() as u64;
    Ok(Derived {
        h_m: h,
        support_m: support,
        c0_m_s: c0,
        particle_mass_kg: rho0 * dp.powi(3),
        wall_volume_m3: dp.powi(3),
        dt_s: prm.end_time_s / steps as f64,
        dt_acoustic_s: dt_acoustic,
        dt_viscous_s: dt_viscous,
        dt_body_force_s: dt_body,
        steps,
        depth_m: depth,
        pressure_scale_pa: rho0 * g * depth,
        residual_velocity_threshold_m_s: prm.residual_velocity_fraction * (g * depth).sqrt(),
    })
}

/// Checks the M1-007 run controls (guard interval).
pub fn validate_run_controls(prm: &WcsphParams) -> Result<(), String> {
    if prm.guard_interval_steps == 0 || prm.guard_interval_steps > MAX_GUARD_INTERVAL {
        return Err(format!("wcsph.guard_interval_steps must be in 1..={MAX_GUARD_INTERVAL} (got {})", prm.guard_interval_steps));
    }
    if !(prm.particle_shifting.is_finite() && prm.particle_shifting >= 0.0) {
        return Err(format!("wcsph.particle_shifting must be >= 0 (got {})", prm.particle_shifting));
    }
    if prm.shift_interval_steps == 0 {
        return Err("wcsph.shift_interval_steps must be >= 1 (got 0)".into());
    }
    if prm.shift_interval_steps > 1 {
        if prm.particle_shifting == 0.0 {
            return Err("wcsph.shift_interval_steps > 1 needs particle_shifting > 0".into());
        }
        if !prm.density_follows_shift.is_none() {
            return Err("wcsph.shift_interval_steps > 1 cannot be combined with density_follows_shift".into());
        }
    }
    if prm.no_shift_at_walls && prm.particle_shifting == 0.0 { return Err("wcsph.no_shift_at_walls needs particle_shifting (there is no shift to leave out)".into()); }
    if prm.shift_tangent_at_walls && prm.particle_shifting == 0.0 { return Err("wcsph.shift_tangent_at_walls needs particle_shifting (there is no shift to project)".into()); }
    if prm.shift_tangent_at_walls && prm.no_shift_at_walls { return Err("wcsph.shift_tangent_at_walls and no_shift_at_walls are mutually exclusive".into()); }
    if prm.shift_wall_tangent_symmetric && prm.particle_shifting == 0.0 { return Err("wcsph.shift_wall_tangent_symmetric needs particle_shifting (there is no shift to project)".into()); }
    if prm.shift_wall_tangent_symmetric && prm.no_shift_at_walls { return Err("wcsph.shift_wall_tangent_symmetric and no_shift_at_walls are mutually exclusive".into()); }
    if prm.shift_wall_tangent_symmetric && prm.shift_tangent_at_walls { return Err("wcsph.shift_wall_tangent_symmetric and shift_tangent_at_walls are mutually exclusive".into()); }
    if prm.shift_wall_tangent_exact_normal && prm.particle_shifting == 0.0 { return Err("wcsph.shift_wall_tangent_exact_normal needs particle_shifting (there is no shift to project)".into()); }
    if prm.shift_wall_tangent_exact_normal && prm.no_shift_at_walls { return Err("wcsph.shift_wall_tangent_exact_normal and no_shift_at_walls are mutually exclusive".into()); }
    if prm.shift_wall_tangent_exact_normal && prm.shift_tangent_at_walls { return Err("wcsph.shift_wall_tangent_exact_normal and shift_tangent_at_walls are mutually exclusive".into()); }
    if prm.shift_wall_tangent_exact_normal && prm.shift_wall_tangent_symmetric { return Err("wcsph.shift_wall_tangent_exact_normal and shift_wall_tangent_symmetric are mutually exclusive".into()); }
    if !prm.density_follows_shift.is_none() && prm.particle_shifting == 0.0 { return Err("wcsph.density_follows_shift needs particle_shifting (there is no shift to follow)".into()); }
    if prm.shift_single_precision {
        if prm.particle_shifting == 0.0 { return Err("wcsph.shift_single_precision needs particle_shifting (there is no shift to calculate)".into()); }
        if prm.precision != Precision::F32 { return Err("wcsph.shift_single_precision needs precision f32 (with f64 everything is asked for in double precision)".into()); }
        if !prm.density_follows_shift.is_none() { return Err("wcsph.shift_single_precision cannot be combined with density_follows_shift: no GPU test covers the pair (M1-115)".into()); }
    }
    if prm.listless_float4 {
        if !prm.exact_wall_map { return Err("wcsph.listless_float4 needs exact_wall_map = true (no wall particles)".into()); }
        if !prm.wall_map_reach_test { return Err("wcsph.listless_float4 needs wall_map_reach_test = true".into()); }
        if !prm.shift_single_precision { return Err("wcsph.listless_float4 needs shift_single_precision = true".into()); }
        if prm.precision != Precision::F32 { return Err("wcsph.listless_float4 needs precision f32".into()); }
        if !prm.density_follows_shift.is_none() { return Err("wcsph.listless_float4 cannot be combined with density_follows_shift".into()); }
        if prm.tension_control { return Err("wcsph.listless_float4 cannot be combined with tension_control".into()); }
        if prm.wall_no_penetration { return Err("wcsph.listless_float4 cannot be combined with wall_no_penetration".into()); }
    }
    if prm.wall_map_fast_f32 && !prm.listless_float4 {
        return Err("wcsph.wall_map_fast_f32 needs listless_float4 = true".into());
    }
    if prm.listless_slim_f32 && !prm.listless_float4 {
        return Err("wcsph.listless_slim_f32 needs listless_float4 = true".into());
    }
    if !(prm.speed_guard_fraction > 0.0 && prm.speed_guard_fraction <= 0.3) {
        return Err(format!("wcsph.speed_guard_fraction must be in (0, 0.3] (got {})", prm.speed_guard_fraction));
    }
    let near = prm.wall_density_ghost_within_spacings;
    if !(near.is_finite() && near >= 0.0) { return Err(format!("wcsph.wall_density_ghost_within_spacings must be finite and >= 0 (got {near})")); }
    if near > 0.0 && !prm.wall_density_prescribed_velocity {
        return Err("wcsph.wall_density_ghost_within_spacings needs wall_density_prescribed_velocity (without it every wall pair already uses the ghost velocity)".into());
    }
    let ramp = prm.wall_density_ghost_ramp_spacings;
    if !(ramp.is_finite() && ramp >= 0.0) {
        return Err(format!("wcsph.wall_density_ghost_ramp_spacings must be finite and >= 0 (got {ramp})"));
    }
    if ramp > 0.0 && !(prm.wall_density_prescribed_velocity && prm.exact_wall_map) {
        return Err("wcsph.wall_density_ghost_ramp_spacings needs wall_density_prescribed_velocity and exact_wall_map".into());
    }
    let vmach = prm.wall_density_ghost_impact_mach;
    if !(vmach.is_finite() && (0.0..=1.0).contains(&vmach)) {
        return Err(format!("wcsph.wall_density_ghost_impact_mach must be finite and in [0, 1] (got {vmach})"));
    }
    if vmach > 0.0 && !(near > 0.0 && prm.exact_wall_map) {
        return Err("wcsph.wall_density_ghost_impact_mach > 0 needs wall_density_ghost_within_spacings > 0 and exact_wall_map".into());
    }
    let bar_r = prm.wall_barrier_spacings;
    if !(bar_r.is_finite() && (0.0..=0.48).contains(&bar_r)) {
        return Err(format!("wcsph.wall_barrier_spacings must be finite and in [0, 0.48] (got {bar_r})"));
    }
    if bar_r > 0.0 && !(prm.exact_wall_map && prm.wall_density_prescribed_velocity) {
        return Err("wcsph.wall_barrier_spacings > 0 needs exact_wall_map and wall_density_prescribed_velocity".into());
    }
    let bar_k = prm.wall_barrier_stiffness;
    if !(bar_k.is_finite() && bar_k >= 0.0) {
        return Err(format!("wcsph.wall_barrier_stiffness must be finite and >= 0 (got {bar_k})"));
    }
    if bar_k > 0.0 && bar_r == 0.0 {
        return Err("wcsph.wall_barrier_stiffness > 0 needs wall_barrier_spacings > 0".into());
    }
    let bar_p = prm.wall_barrier_exponent;
    if bar_p != 2 && bar_p != 3 {
        return Err(format!("wcsph.wall_barrier_exponent must be 2 or 3 (got {bar_p})"));
    }
    if bar_p != 2 && bar_r == 0.0 {
        return Err("wcsph.wall_barrier_exponent != 2 needs wall_barrier_spacings > 0".into());
    }
    let bar_damp = prm.wall_barrier_damping;
    if !(bar_damp.is_finite() && bar_damp >= 0.0) {
        return Err(format!("wcsph.wall_barrier_damping must be finite and >= 0 (got {bar_damp})"));
    }
    if bar_damp > 0.0 && bar_r == 0.0 {
        return Err("wcsph.wall_barrier_damping > 0 needs wall_barrier_spacings > 0".into());
    }
    if prm.density_reset_two_sided && prm.density_reset_interval_steps == 0 {
        return Err("wcsph.density_reset_two_sided needs density_reset_interval_steps > 0".into());
    }
    let beta = prm.density_reset_relaxation;
    if !(beta.is_finite() && beta > 0.0 && beta <= 1.0) {
        return Err(format!("wcsph.density_reset_relaxation must be finite and in (0, 1] (got {beta})"));
    }
    if beta < 1.0 && prm.density_reset_interval_steps == 0 {
        return Err("wcsph.density_reset_relaxation < 1.0 needs density_reset_interval_steps > 0".into());
    }
    let below_ksum = prm.density_reset_two_sided_below_ksum;
    if !(below_ksum.is_finite() && (0.0..1.0).contains(&below_ksum)) {
        return Err(format!("wcsph.density_reset_two_sided_below_ksum must be 0 (off) or in (0, 1) (got {below_ksum})"));
    }
    if below_ksum > 0.0 && !prm.density_reset_two_sided {
        return Err("wcsph.density_reset_two_sided_below_ksum needs density_reset_two_sided".into());
    }
    if let Some(f) = prm.tensile_pressure_floor_pa {
        if !(f.is_finite() && f <= 0.0) { return Err(format!("wcsph.tensile_pressure_floor_pa must be finite and <= 0 (got {f})")); }
    }
    let below = prm.no_suction_below_kernel_sum;
    if !(below.is_finite() && below >= 0.0) { return Err(format!("wcsph.no_suction_below_kernel_sum must be finite and >= 0 (got {below})")); }
    if below > 0.0 && (prm.wall_pressure_non_negative || prm.tensile_pressure_floor_pa.is_some()) {
        return Err("wcsph.no_suction_below_kernel_sum needs wall_pressure_non_negative and tensile_pressure_floor_pa off (they floor every particle)".into());
    }
    // Without the limiter a sliding wall does not push, and the missing drag would hide that the oil itself is far too viscous (M1-051).
    if prm.wall_dissipation_normal_only && !prm.riemann_dissipation_limiter {
        return Err("wcsph.wall_dissipation_normal_only needs riemann_dissipation_limiter".into());
    }
    let bmin = prm.riemann_dissipation_min_beta;
    if !(bmin.is_finite() && (0.0..=1.0).contains(&bmin)) {
        return Err(format!("wcsph.riemann_dissipation_min_beta must be finite and in [0, 1] (got {bmin})"));
    }
    if bmin > 0.0 && !prm.riemann_dissipation_limiter {
        return Err("wcsph.riemann_dissipation_min_beta > 0 needs riemann_dissipation_limiter (without it beta is already 1)".into());
    }
    let lmc = prm.riemann_dissipation_low_mach_cut;
    if !(lmc.is_finite() && (0.0..=1.0).contains(&lmc)) {
        return Err(format!("wcsph.riemann_dissipation_low_mach_cut must be finite and in [0, 1] (got {lmc})"));
    }
    if lmc > 0.0 && !(prm.riemann_dissipation_limiter && bmin > 0.0) {
        return Err("wcsph.riemann_dissipation_low_mach_cut > 0 needs riemann_dissipation_limiter and riemann_dissipation_min_beta > 0".into());
    }
    let gcut = prm.riemann_dissipation_gravity_cut;
    if !(gcut.is_finite() && gcut >= 0.0) {
        return Err(format!("wcsph.riemann_dissipation_gravity_cut must be finite and >= 0 (got {gcut})"));
    }
    if gcut > 0.0 && !(prm.riemann_dissipation_limiter && bmin > 0.0) {
        return Err("wcsph.riemann_dissipation_gravity_cut > 0 needs riemann_dissipation_limiter and riemann_dissipation_min_beta > 0".into());
    }
    if gcut > 0.0 && lmc > 0.0 {
        return Err("wcsph.riemann_dissipation_gravity_cut and riemann_dissipation_low_mach_cut are mutually exclusive".into());
    }
    let fscale = prm.riemann_dissipation_froude_scale;
    if !(fscale.is_finite() && fscale >= 0.0) {
        return Err(format!("wcsph.riemann_dissipation_froude_scale must be finite and >= 0 (got {fscale})"));
    }
    if fscale > 0.0 && !(prm.riemann_dissipation_limiter && bmin > 0.0) {
        return Err("wcsph.riemann_dissipation_froude_scale > 0 needs riemann_dissipation_limiter and riemann_dissipation_min_beta > 0".into());
    }
    crate::wall_map::check_settings(prm)?;
    if prm.tension_control && prm.scheme_profile.is_some() { return Err("wcsph.tension_control is not a term of scheme_profile; leave one of them out".into()); }
    match prm.scheme_profile {
        Some(p) => {
            let v = serde_json::to_value(prm).map_err(|e| e.to_string())?;
            if let Some((k, want)) = p.settings().iter().find(|(k, want)| !same_setting(&v[k.as_str()], want)) {
                return Err(format!("wcsph.scheme_profile sets {k} = {want}, but it is {}", v[k.as_str()]));
            }
        }
        None if prm.wall_pressure == WallPressure::MirrorPoint || prm.wall_velocity == WallVelocity::MirrorPoint => {
            return Err("wcsph.wall_pressure and wall_velocity = mirror_point come only with scheme_profile = dualsphysics_like".into());
        }
        None => {}
    }
    Ok(())
}

/// Pure host helper computing effective `(beta_low_eff, inv_vcut2)` for the low-speed fluid-fluid
/// Riemann dissipation gate (M1-118). Called from both the `listless_float4` and standard `wcsph.cu`
/// launch sites in [`Solver::launch_rates_once`].
///
/// - When both `riemann_dissipation_gravity_cut == 0.0` and `riemann_dissipation_froude_scale == 0.0`,
///   returns `(beta_min, 1 / (c0 * low_mach_cut)^2)` (or `(beta_min, 0.0)` when `low_mach_cut == 0.0`),
///   bit-identical to the prior Mach-only code.
/// - Gravity velocity scale `v_g = (|g| * h_m).sqrt()`.
/// - When `riemann_dissipation_gravity_cut > 0.0`:
///   - If `v_g > 0.0`: `v_cut = riemann_dissipation_gravity_cut * v_g`, `inv_vcut2 = 1.0 / (v_cut * v_cut)`.
///   - If `v_g == 0.0` (zero-gravity cases such as `ring_2mm`, `couette_050`, `jet_032`):
///     sets `beta_low_eff = 0.0` and `inv_vcut2 = 0.0` (exact zero added dissipation).
/// - When `riemann_dissipation_froude_scale > 0.0`:
///   caps `beta_low_eff = beta_low_eff.min(riemann_dissipation_froude_scale * v_g / c0_m_s)`
///   (which is `0.0` when `v_g == 0.0` and scales inversely with `c0_m_s`).
pub fn effective_riemann_low_speed_gate(
    prm: &WcsphParams,
    gravity: [f64; 3],
    h_m: f64,
    c0_m_s: f64,
) -> (f64, f64) {
    let mut beta_low = prm.riemann_dissipation_min_beta;
    let g_mag = (gravity[0] * gravity[0] + gravity[1] * gravity[1] + gravity[2] * gravity[2]).sqrt();
    let v_g = (g_mag * h_m).sqrt();

    if prm.riemann_dissipation_froude_scale > 0.0 {
        let cap = if c0_m_s > 0.0 {
            prm.riemann_dissipation_froude_scale * v_g / c0_m_s
        } else {
            0.0
        };
        beta_low = beta_low.min(cap);
    }

    let inv_vcut2 = if prm.riemann_dissipation_gravity_cut > 0.0 {
        if v_g > 0.0 {
            let v_cut = prm.riemann_dissipation_gravity_cut * v_g;
            1.0 / (v_cut * v_cut)
        } else {
            beta_low = 0.0;
            0.0
        }
    } else if prm.riemann_dissipation_low_mach_cut > 0.0 {
        let vc = c0_m_s * prm.riemann_dissipation_low_mach_cut;
        1.0 / (vc * vc)
    } else {
        0.0
    };

    (beta_low, inv_vcut2)
}

/// Dummy wall particles: `layers` lattice layers below the floor and outside the four side walls,
/// up to the tank height, on the fluid lattice (spacing dp, cell-centred). Top stays open.
pub fn wall_positions(case: &TankCase, layers: u32) -> Vec<[f64; 3]> {
    let dp = case.spacing_m;
    let plan_xy = |ext: f64| (ext / dp * (1.0 + 1e-9)).floor() as i64;
    let (nx, ny, nz) = (plan_xy(case.tank_length_x_m), plan_xy(case.tank_width_y_m), plan_xy(case.tank_height_m));
    let l = layers as i64;
    let mut v = Vec::new();
    for k in -l..nz {
        for j in -l..ny + l {
            for i in -l..nx + l {
                let inside = i >= 0 && i < nx && j >= 0 && j < ny && k >= 0;
                if !inside {
                    v.push([(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp]);
                }
            }
        }
    }
    v
}

/// Neighbour-grid domain covering fluid and wall particles.
pub fn solver_domain(case: &TankCase, layers: u32) -> Domain {
    let pad = layers as f64 * case.spacing_m;
    Domain { min: [-pad, -pad, -pad], max: [case.tank_length_x_m + pad, case.tank_width_y_m + pad, case.tank_height_m] }
}

/// Shepard-interpolated fluid pressure at `point` from host copies (verification only).
pub fn sample_pressure(point: [f64; 3], pos: &[[f64; 3]], p: &[f64], rho: &[f64], mass: f64, h: f64) -> Option<f64> {
    let (mut num, mut den) = (0.0, 0.0);
    for ((x, &pj), &rj) in pos.iter().zip(p).zip(rho) {
        let r = ((x[0] - point[0]).powi(2) + (x[1] - point[1]).powi(2) + (x[2] - point[2]).powi(2)).sqrt();
        let w = wendland(r, h) * mass / rj;
        num += pj * w;
        den += w;
    }
    (den > 0.0).then(|| num / den)
}

/// Host snapshot of the fluid state.
pub struct Snapshot {
    pub pos: Vec<[f64; 3]>,
    pub vel: Vec<[f64; 3]>,
    pub rho: Vec<f64>,
}

/// Device-resident solver state. Positions of fluid then wall particles share one SoA buffer set.
pub struct Solver {
    pub particles: DeviceParticles,
    pub n_fluid: u32,
    pub search: NeighbourSearch,
    /// Pool demand of the initial build [entries] (M1-022; 0 in the stored layout).
    initial_pool_demand: u64,
    pub prm: WcsphParams,
    pub d: Derived,
    rho0: f64,
    vx: CudaSlice<f64>,
    vy: CudaSlice<f64>,
    vz: CudaSlice<f64>,
    rho: CudaSlice<f64>,
    ax: CudaSlice<f64>,
    ay: CudaSlice<f64>,
    az: CudaSlice<f64>,
    drho: CudaSlice<f64>,
    max_u2: CudaSlice<u64>,
    non_finite: CudaSlice<u32>,
    /// M1-017: first particle over the speed guard since the last readback: [id, step], 0xffffffff = none.
    first_over: CudaSlice<u32>,
    /// The first exceeding particle (id, step) read at the guard readback that stopped the run.
    pub first_exceed: Option<(u32, u64)>,
    /// Per fluid particle: 1 once removed by the collector (M1-004), else 0. Removed particles are parked
    /// outside the neighbour grid and not advanced.
    removed: CudaSlice<u32>,
    /// Optional planar collector (M1-004), tested after every step while `collector.active`.
    pub collector: Option<DeviceCollector>,
    /// Optional particle pool with emitters, drains and the per-step ledger (M1-011). When present the fluid
    /// slots [0, n_fluid) are the pool: emission runs before the neighbour rebuild, drain and ledger after the
    /// integrator (and after the collector).
    pub pool: Option<DevicePool>,
    /// Particle state in cell order (M1-115); present with `prm.reorder_every` and a pool.
    pub cell_order: Option<CellOrder>,
    /// Wall particle velocity (index j - n_fluid), group (0 stationary, 1 moving body), rest positions.
    wvx: CudaSlice<f64>,
    wvy: CudaSlice<f64>,
    wvz: CudaSlice<f64>,
    wall_group: CudaSlice<u32>,
    wx0: CudaSlice<f64>,
    wy0: CudaSlice<f64>,
    wz0: CudaSlice<f64>,
    /// 12 * n_fluid per-fluid wall loads (written only when `record_loads`).
    wall_load: CudaSlice<f64>,
    /// Bounded O(blocks) GPU reduction scratch for `wall_loads` / `wall_loads_by_body` (M1-115 Priority #3, Opt 3E).
    wall_load_reduce: std::cell::RefCell<WallLoadReduceScratch>,
    /// Contiguous 24-word (192 B) packed guard/pool status buffer (M1-115 Priority #3, Opt 3E).
    guard_status: CudaSlice<u64>,
    /// Sums of the no-penetration correction, 8 per wall group (M1-069); present with the option.
    no_pen: Option<CudaSlice<f64>>,
    /// Walls without wall particles (M1-080).
    wall_maps: Option<DeviceMaps>,
    /// Cell-sorted dyadic-cell float4 listless traversal state (M1-115 Tier-1 Step 2); None when `listless_float4` is false.
    listless: Option<ListlessState>,
    /// True only for thin periodic-z `listless_float4` cases where `cell_z < cell_threshold`, so post-drift
    /// shifting re-sorts and re-packs at `x(t + dt)` instead of relying on the widened cell margin (M1-115 A112).
    listless_rehash_before_shift: bool,
    /// Per-body split of the moving-body loads (M1-018); present with two or more bodies.
    body_split: Option<BodySplit>,
    /// Wall normals into the fluid (current and rest; extrapolated mode, M1-056) and depths below the surface (extrapolated mode).
    wnx: CudaSlice<f64>,
    wny: CudaSlice<f64>,
    wnz: CudaSlice<f64>,
    wnx0: CudaSlice<f64>,
    wny0: CudaSlice<f64>,
    wnz0: CudaSlice<f64>,
    wdepth: CudaSlice<f64>,
    /// Per-wall ghost velocity (Shepard mode).
    gvx: CudaSlice<f64>,
    gvy: CudaSlice<f64>,
    gvz: CudaSlice<f64>,
    /// Prescribed wall-particle acceleration (group 1; zero for group 0).
    wax: CudaSlice<f64>,
    way: CudaSlice<f64>,
    waz: CudaSlice<f64>,
    f_ghost: CudaFunction,
    f_rates: CudaFunction,
    f_rates_bodies: CudaFunction,
    f_density_rate: CudaFunction,
    f_kick: CudaFunction,
    f_no_pen: CudaFunction,
    f_reset: CudaFunction,
    f_reset_two_sided: CudaFunction,
    f_sum: CudaFunction,
    /// Kernel sum over rest of each liquid particle, from the positions at the start of the step (M1-068; one entry if the option is off).
    ksum: CudaSlice<f64>,
    /// True once `ksum` has been populated at least once (M1-121: guards airborne-droplet density relaxation).
    ksum_valid: bool,
    /// M1-078 / M1-096: surface particles and particles on the p_j - p_i form (one entry each if the options are off); sums of the last load step.
    surface: CudaSlice<u32>,
    switched: CudaSlice<u32>,
    tension: CudaSlice<f64>,
    f_surface: CudaFunction,
    f_surface_map: CudaFunction,
    f_switch: CudaFunction,
    f_int: CudaFunction,
    f_int_exclude: CudaFunction,
    f_reduce_loads_s1: CudaFunction,
    f_reduce_loads_s2: CudaFunction,
    f_pack_guard_status: CudaFunction,
    f_kin: CudaFunction,
    f_shift: CudaFunction,
    f_apply_shift: CudaFunction,
    f_density_shift: CudaFunction,
    f_apply_density_shift: CudaFunction,
    f_wall_p: CudaFunction,
    f_mirror: CudaFunction,
    /// Per-wall pressure (Adami mode, M1-016), or density from the mirror point, 0 = switched off (M1-074).
    pw: CudaSlice<f64>,
    /// Prescribed motions of the moving wall groups: `bodies[k]` moves group k + 1 (empty: all walls
    /// stationary). M1-013: N bodies, one kinematics launch each over `body_spans[k]`.
    pub bodies: Vec<RotatingBody>,
    /// Wall index span [first, last + 1) holding each body's group (bounds the per-body launch; a case
    /// builder that appends bodies one after another makes the total work O(n_wall)).
    body_spans: Vec<(u32, u32)>,
    /// Periodic length along z (0 = not periodic).
    pub period_z: f64,
    /// When true, the next steps write per-fluid wall loads for [`Solver::wall_loads`].
    pub record_loads: bool,
    /// Gravity vector [m/s²]; `from_particles` sets (0, 0, −prm.gravity_m_s2) (M1-001 convention),
    /// a case may point it elsewhere (M1-003 gear sump: −y).
    pub gravity: [f64; 3],
    pub steps_done: u64,
    pub time_s: f64,
    /// Base time and step for resumed runs whose step size changed (`--allow-other-cfl`).
    /// Zero for fresh or same-dt runs, preserving exact `steps_done as f64 * dt` arithmetic.
    pub time_offset_s: f64,
    pub step_offset: u64,
    /// Per-stage timers (M1-007); written into the run record's `performance` block by the run loops.
    pub timers: crate::timing::StepTimers,
    /// Set by the run loop to force a guard readback on the next step (e.g. a history sample); cleared by `step`.
    pub force_guard: bool,
    /// Max |u| over the steps up to the last guard readback since the one before (see [`Solver::step`]).
    last_umax: f64,
}

/// What a step reads from the one before (M1-063; [`Solver::carried`]). The fluid buffers hold position, velocity and density.
pub struct Carried<'a> {
    pub fluid: [&'a mut CudaSlice<f64>; 7],
    pub removed: &'a mut CudaSlice<u32>,
    pub max_u2: &'a mut CudaSlice<u64>,
    pub non_finite: &'a mut CudaSlice<u32>,
    pub first_over: &'a mut CudaSlice<u32>,
    pub last_umax: &'a mut f64,
    pub pool: Option<&'a mut DevicePool>,
}

/// Per-wall-particle data beside positions: group (0 stationary, k >= 1 moved by body k - 1), unit normal
/// into the fluid at the rest pose and depth below the wall surface (both used by
/// [`WallVelocity::Extrapolated`], the normal also by [`WcsphParams::wall_dissipation_normal_only`]; zeros otherwise).
#[derive(Debug, Clone, Default)]
pub struct WallGeometry {
    pub groups: Vec<u32>,
    pub normals: Vec<[f64; 3]>,
    pub depths: Vec<f64>,
}

/// Summed fluid loads on one wall group: force [N] and moment about the global origin [N m] (f64).
#[derive(Debug, Clone, Copy, Default, PartialEq, Serialize)]
pub struct WallLoad {
    pub force_n: [f64; 3],
    pub moment_origin_nm: [f64; 3],
}

impl WallLoad {
    /// Moment about the axis through `o` along unit `a`: ((M_0 − o × F) · a).
    pub fn torque_about(&self, o: [f64; 3], a: [f64; 3]) -> f64 {
        let f = self.force_n;
        let oxf = [o[1] * f[2] - o[2] * f[1], o[2] * f[0] - o[0] * f[2], o[0] * f[1] - o[1] * f[0]];
        (0..3).map(|d| (self.moment_origin_nm[d] - oxf[d]) * a[d]).sum()
    }
}

/// Sums of the tension control on the device (PS_TENSION_SUMS in kernels/wcsph.cu): count, oil pairs force and moment, walls 0 and 1 force and moment, size.
const TENSION_SUMS: usize = 20;

/// Initial capacity (records) of the shared-contact list; it grows when a load step needs more.
const SHARED_CAP0: usize = 4096;

/// `body_owner` value of a fluid particle that loads several bodies (PS_SHARED in kernels/wcsph.cu).
const SHARED: u32 = u32::MAX;

/// Device buffers of the per-body load split (M1-018): 4 bytes per fluid particle plus 56 bytes per
/// (particle, body) contact of the particles that load several bodies at once.
struct BodySplit {
    owner: CudaSlice<u32>,
    count: CudaSlice<u32>,
    /// (fluid id, group) per record.
    key: CudaSlice<u32>,
    /// Force and moment about the global origin per record.
    load: CudaSlice<f64>,
    cap: usize,
    /// Records of the last load step.
    used: usize,
}

const WALL_LOAD_REDUCE_MAX_BLOCKS: u32 = 256;
const GUARD_STATUS_WORDS: usize = 24;

/// Bounded GPU reduction scratch for deterministic 2-stage `wall_loads` / `wall_loads_by_body` (M1-115 Priority #3, Opt 3E).
struct WallLoadReduceScratch {
    partial: CudaSlice<f64>,
    out: CudaSlice<f64>,
    n_blocks: u32,
}

/// The numbers of one map on the device: single precision, or half floats with [`WcsphParams::wall_map_half`]. Each form has its own module of kernels.
enum MapData { Single(CudaSlice<f32>), Half(CudaSlice<u16>) }

impl MapData {
    /// `half`: the map has been rounded ([`WallMap::round_to_half`]). The host then holds both forms of this one map until the upload is done.
    fn upload(s: &std::sync::Arc<cudarc::driver::CudaStream>, m: &WallMap, half: bool) -> Result<Self, DynErr> {
        let src: &[f32] = match &m.sparse {
            Some(sp) => &sp.data,
            None => &m.data,
        };
        Ok(if half { MapData::Half(s.clone_htod(&m.to_halves())?) } else { MapData::Single(s.clone_htod(src)?) })
    }
    fn bytes(&self) -> u64 { match self { MapData::Single(v) => v.num_bytes() as u64, MapData::Half(v) => v.num_bytes() as u64 } }
}

// SAFETY: passes on the argument of the slice inside, a device pointer in both forms; DeviceMaps::new loads the kernels that read this form.
unsafe impl<'a, 'b: 'a> PushKernelArg<&'b MapData> for cudarc::driver::LaunchArgs<'a> {
    fn arg(&mut self, d: &'b MapData) -> &mut Self { match d { MapData::Single(v) => self.arg(v), MapData::Half(v) => self.arg(v) } }
}

pub const LISTLESS_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/listless.ptx"));
pub const LISTLESS_SLIM_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/listless_slim.ptx"));

const LISTLESS_WARPS_PER_BLOCK: u32 = 4;
const LISTLESS_BLOCK_SIZE: u32 = 32 * LISTLESS_WARPS_PER_BLOCK;

fn ll_warp_cfg(n_fluid: u32, dims: [u32; 3]) -> LaunchConfig {
    let total_cells = (dims[0] as u64 * dims[1] as u64 * dims[2] as u64).min(u32::MAX as u64) as u32;
    let max_warps = n_fluid.min(total_cells).max(1);
    let blocks = max_warps.div_ceil(LISTLESS_WARPS_PER_BLOCK).min(4096).max(1);
    LaunchConfig { grid_dim: (blocks, 1, 1), block_dim: (LISTLESS_BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

/// Warp-AABB compacted & algebraically slimmed listless kernels (`kernels/listless_slim.cu`, opt-in `wcsph.listless_slim_f32`).
/// Loaded only when `listless_slim_f32` is true (`0` extra module loads or device memory when false).
struct ListlessSlimKernels {
    f_dr_d0_np: CudaFunction,
    f_dr_d0_pz: CudaFunction,
    f_dr_d1_np: CudaFunction,
    f_dr_d1_pz: CudaFunction,
    f_rates_m_v0_t0_np: CudaFunction,
    f_rates_m_v0_t0_pz: CudaFunction,
    f_rates_m_v1_t0_np: CudaFunction,
    f_rates_m_v1_t0_pz: CudaFunction,
    f_rates_gen_np: CudaFunction,
    f_rates_gen_pz: CudaFunction,
    f_shift_np: CudaFunction,
    f_shift_pz: CudaFunction,
}

impl ListlessSlimKernels {
    fn new(gpu: &Gpu) -> Result<Self, DynErr> {
        let m = gpu.ctx.load_module(Ptx::from_src(LISTLESS_SLIM_PTX))?;
        Ok(Self {
            f_dr_d0_np: m.load_function("ps_listless_density_rate_slim_f32_delta0_np")?,
            f_dr_d0_pz: m.load_function("ps_listless_density_rate_slim_f32_delta0_pz")?,
            f_dr_d1_np: m.load_function("ps_listless_density_rate_slim_f32_delta1_np")?,
            f_dr_d1_pz: m.load_function("ps_listless_density_rate_slim_f32_delta1_pz")?,
            f_rates_m_v0_t0_np: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v0_t0_np")?,
            f_rates_m_v0_t0_pz: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz")?,
            f_rates_m_v1_t0_np: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v1_t0_np")?,
            f_rates_m_v1_t0_pz: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz")?,
            f_rates_gen_np: m.load_function("ps_listless_rates_nodrho_slim_f32_gen_np")?,
            f_rates_gen_pz: m.load_function("ps_listless_rates_nodrho_slim_f32_gen_pz")?,
            f_shift_np: m.load_function("ps_listless_shift_map_slim_f32_np")?,
            f_shift_pz: m.load_function("ps_listless_shift_map_slim_f32_pz")?,
        })
    }
}

/// Cell-sorted dyadic-cell float4 working buffers and kernels (M1-115 Tier-1 Step 2).
/// Allocated only when `WcsphParams::listless_float4` is true (`0` bytes and `0` module loads when false).
struct ListlessState {
    pos_drho_s: CudaSlice<f32>,
    vel_vol_s: CudaSlice<f32>,
    nonempty_cells: CudaSlice<u32>,
    n_nonempty: CudaSlice<u32>,
    f_bounds_pack: CudaFunction,
    f_update_rho: CudaFunction,
    f_update_vel: CudaFunction,
    f_kick_update_vel: CudaFunction,
    f_repack_pos: CudaFunction,
    f_rates: CudaFunction,
    f_rates_nodrho: CudaFunction,
    f_density_rate: CudaFunction,
    f_shift_map: CudaFunction,
    f_ksum: CudaFunction,
    f_surface_map: CudaFunction,
    f_reset_two_sided: CudaFunction,
    slim: Option<ListlessSlimKernels>,
}

impl ListlessState {
    fn new(gpu: &Gpu, nf: usize, slim_on: bool) -> Result<Self, DynErr> {
        let s = &gpu.stream;
        let m = gpu.ctx.load_module(Ptx::from_src(LISTLESS_PTX))?;
        Ok(Self {
            pos_drho_s: s.alloc_zeros(4 * nf)?,
            vel_vol_s: s.alloc_zeros(4 * nf)?,
            nonempty_cells: s.alloc_zeros(nf)?,
            n_nonempty: s.alloc_zeros(1)?,
            f_bounds_pack: m.load_function("ps_listless_bounds_and_pack")?,
            f_update_rho: m.load_function("ps_listless_update_rho")?,
            f_update_vel: m.load_function("ps_listless_update_vel")?,
            f_kick_update_vel: m.load_function("ps_listless_kick_and_update_vel")?,
            f_repack_pos: m.load_function("ps_listless_repack_pos")?,
            f_rates: m.load_function("ps_listless_rates_f32")?,
            f_rates_nodrho: m.load_function("ps_listless_rates_nodrho_f32")?,
            f_density_rate: m.load_function("ps_listless_density_rate_f32")?,
            f_shift_map: m.load_function("ps_listless_shift_map_f32")?,
            f_ksum: m.load_function("ps_listless_ksum_f32")?,
            f_surface_map: m.load_function("ps_listless_surface_flags_map_f32")?,
            f_reset_two_sided: m.load_function("ps_listless_density_reset_two_sided")?,
            slim: if slim_on { Some(ListlessSlimKernels::new(gpu)?) } else { None },
        })
    }
}

const PS_MAX_WALL_BODIES: usize = 8;
const PS_GUARD_HIT_CAP: u32 = 4096;

/// By-value constant-memory body descriptor matching `WallMapBodyF32` in `kernels/wall_map_fast.cu`.
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct WallMapBodyF32 {
    map: u64,
    reach_bits: u64,
    central: u64,
    nx: u32, ny: u32, nz: u32,
    bnx: u32, bny: u32, bnz: u32,
    bshift: u32, group: u32,
    rel_ox: f32, rel_oy: f32, rel_oz: f32,
    mox: f32, moy: f32, moz: f32,
    inv_step: f32, dp: f32, inv_dp: f32, dp_over_step: f32,
    r00: f32, r01: f32, r02: f32,
    r10: f32, r11: f32, r12: f32,
    r20: f32, r21: f32, r22: f32,
    wx: f32, wy: f32, wz: f32,
    alx: f32, aly: f32, alz: f32,
    wall_vnear: f32, wall_vramp: f32, wall_bar_r: f32,
    pad0: f32, pad1: f32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct WallMapPackF32 {
    count: u32,
    pad0: u32,
    bodies: [WallMapBodyF32; PS_MAX_WALL_BODIES],
}

/// Companion FP64 pushback descriptor matching `WallMapGuardBody` in `kernels/wall_map_fast.cu`.
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct WallMapGuardBody {
    map: u64,
    ox: f64, oy: f64, oz: f64,
    mx: f64, my: f64, mz: f64,
    step: f64, dp: f64,
    r00: f64, r01: f64, r02: f64,
    r10: f64, r11: f64, r12: f64,
    r20: f64, r21: f64, r22: f64,
    wx: f64, wy: f64, wz: f64,
    nx: u32, ny: u32, nz: u32, group: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct WallMapGuardPack {
    count: u32,
    pad0: u32,
    bodies: [WallMapGuardBody; PS_MAX_WALL_BODIES],
}

/// Sparse (`-DPS_MAP_SPARSE`) by-value constant-memory body descriptor matching `WallMapBodyF32` in `kernels/wall_map_fast.cu`.
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct WallMapBodySparseF32 {
    map: u64,
    reach_bits: u64,
    central: u64,
    block_table: u64,
    nx: u32, ny: u32, nz: u32,
    tnx: u32, tny: u32,
    bnx: u32, bny: u32, bnz: u32,
    bshift: u32, group: u32,
    rel_ox: f32, rel_oy: f32, rel_oz: f32,
    mox: f32, moy: f32, moz: f32,
    inv_step: f32, dp: f32, inv_dp: f32, dp_over_step: f32,
    r00: f32, r01: f32, r02: f32,
    r10: f32, r11: f32, r12: f32,
    r20: f32, r21: f32, r22: f32,
    wx: f32, wy: f32, wz: f32,
    alx: f32, aly: f32, alz: f32,
    wall_vnear: f32, wall_vramp: f32, wall_bar_r: f32,
    pad0: f32, pad1: f32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct WallMapPackSparseF32 {
    count: u32,
    pad0: u32,
    bodies: [WallMapBodySparseF32; PS_MAX_WALL_BODIES],
}

/// Sparse (`-DPS_MAP_SPARSE`) companion FP64 pushback descriptor matching `WallMapGuardBody` / `WallMapGuardBodyRef`.
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct WallMapGuardBodySparse {
    map: u64,
    block_table: u64,
    ox: f64, oy: f64, oz: f64,
    mx: f64, my: f64, mz: f64,
    step: f64, dp: f64,
    r00: f64, r01: f64, r02: f64,
    r10: f64, r11: f64, r12: f64,
    r20: f64, r21: f64, r22: f64,
    wx: f64, wy: f64, wz: f64,
    nx: u32, ny: u32, nz: u32, group: u32,
    tnx: u32, tny: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct WallMapGuardPackSparse {
    count: u32,
    pad0: u32,
    bodies: [WallMapGuardBodySparse; PS_MAX_WALL_BODIES],
}

const _: () = assert!(std::mem::size_of::<WallMapBodyF32>() == 176);
const _: () = assert!(std::mem::size_of::<WallMapPackF32>() == 1416);
const _: () = assert!(std::mem::size_of::<WallMapGuardBody>() == 184);
const _: () = assert!(std::mem::size_of::<WallMapGuardPack>() == 1480);
const _: () = assert!(std::mem::size_of::<WallMapBodySparseF32>() == 192);
const _: () = assert!(std::mem::size_of::<WallMapPackSparseF32>() == 1544);
const _: () = assert!(std::mem::size_of::<WallMapGuardBodySparse>() == 200);
const _: () = assert!(std::mem::size_of::<WallMapGuardPackSparse>() == 1608);

// SAFETY: `#[repr(C)]` plain-old-data structs matching CUDA C++ layouts byte-for-byte with no hidden padding.
unsafe impl DeviceRepr for WallMapBodyF32 {}
unsafe impl DeviceRepr for WallMapPackF32 {}
unsafe impl DeviceRepr for WallMapGuardBody {}
unsafe impl DeviceRepr for WallMapGuardPack {}
unsafe impl DeviceRepr for WallMapBodySparseF32 {}
unsafe impl DeviceRepr for WallMapPackSparseF32 {}
unsafe impl DeviceRepr for WallMapGuardBodySparse {}
unsafe impl DeviceRepr for WallMapGuardPackSparse {}

/// Multi-body FP32 exact-wall map kernels (`kernels/wall_map_fast.cu`, opt-in `wcsph.wall_map_fast_f32`).
/// Loaded only when `wall_map_fast_f32` is true (`0` extra module loads or memory when false).
struct FastWallMaps {
    f_rates: [CudaFunction; 8], // index = (write_drho as usize) | ((record_loads as usize) << 1) | ((central as usize) << 2)
    f_drho_noclamp: CudaFunction,
    f_drho_clamp: CudaFunction,
    f_sums_multi: CudaFunction,
    f_sums_lat: CudaFunction,
    f_project_shift_apply: CudaFunction,
    f_guard_multi: CudaFunction,
    f_guard_pushback: CudaFunction,
    guard_hit_count: Option<CudaSlice<u32>>,
    guard_hit_indices: Option<CudaSlice<u32>>,
}

impl FastWallMaps {
    fn new(gpu: &Gpu, prm: &WcsphParams) -> Result<Self, DynErr> {
        let s = &gpu.stream;
        let ptx = match (prm.wall_map_sparse, prm.wall_map_half) {
            (false, false) => WALL_MAP_FAST_PTX,
            (false, true) => WALL_MAP_FAST_HALF_PTX,
            (true, false) => crate::wall_map::sparse::WALL_MAP_FAST_SPARSE_PTX,
            (true, true) => crate::wall_map::sparse::WALL_MAP_FAST_SPARSE_HALF_PTX,
        };
        let m = gpu.ctx.load_module(Ptx::from_src(ptx))?;
        let f_rates = [
            m.load_function("ps_wall_map_rates_multi_f32_000")?,
            m.load_function("ps_wall_map_rates_multi_f32_100")?,
            m.load_function("ps_wall_map_rates_multi_f32_010")?,
            m.load_function("ps_wall_map_rates_multi_f32_110")?,
            m.load_function("ps_wall_map_rates_multi_f32_001")?,
            m.load_function("ps_wall_map_rates_multi_f32_101")?,
            m.load_function("ps_wall_map_rates_multi_f32_011")?,
            m.load_function("ps_wall_map_rates_multi_f32_111")?,
        ];
        Ok(Self {
            f_rates,
            f_drho_noclamp: m.load_function("ps_wall_map_drho_multi_f32_noclamp")?,
            f_drho_clamp: m.load_function("ps_wall_map_drho_multi_f32_clamp")?,
            f_sums_multi: m.load_function("ps_wall_map_sums_multi_f32")?,
            f_sums_lat: m.load_function("ps_wall_map_sums_lat_f32")?,
            f_project_shift_apply: m.load_function("ps_wall_map_project_shift_and_apply_multi_f32")?,
            f_guard_multi: m.load_function("ps_wall_map_guard_multi_f32")?,
            f_guard_pushback: m.load_function("ps_wall_map_guard_pushback_f64")?,
            guard_hit_count: if prm.wall_map_guard { Some(s.alloc_zeros(1)?) } else { None },
            guard_hit_indices: if prm.wall_map_guard { Some(s.alloc_zeros(PS_GUARD_HIT_CAP as usize)?) } else { None },
        })
    }
}

/// The exact-wall maps on the device (M1-080); present with [`WcsphParams::exact_wall_map`].
struct DeviceMaps {
    /// The maps without their values, which lie in `data`.
    maps: Vec<WallMap>,
    data: Vec<MapData>,
    /// Per map the `u32` brick table when `wcsph.wall_map_sparse` is enabled; empty for dense maps.
    block_tables: Vec<CudaSlice<u32>>,
    /// Per map what its blocks hold; empty without [`WcsphParams::wall_map_reach_test`].
    reach: Vec<DeviceReach>,
    /// S and G of all bodies at the liquid, 4 rows (one entry if no option reads them).
    sums: CudaSlice<f64>,
    /// Per map the table of K (M1-118); empty without the central viscosity form.
    central: Vec<CudaSlice<f32>>,
    /// G (3) and R T R^T (6) of all bodies at the liquid, 9 rows (one entry unless density_reset_two_sided).
    surface_sums: CudaSlice<f64>,
    /// FP64 reference pinch-relief scratch (8 rows of n_fluid: G_vec, G_sum, Q_w, M_sum); allocated only when wall_map_pinch_relief && !wall_map_fast_f32.
    pinch_scratch: Option<CudaSlice<f64>>,
    f_pinch_accum: Option<CudaFunction>,
    f_pinch_drho_finalize: Option<CudaFunction>,
    f_guard_wedge: Option<CudaFunction>,
    f_rates: CudaFunction,
    f_sums: CudaFunction,
    f_surface_sums: CudaFunction,
    f_kernel_sum: CudaFunction,
    f_project_shift: CudaFunction,
    guard: Option<MapGuard>,
    fast: Option<FastWallMaps>,
}

/// One [`ReachMap`] on the device.
struct DeviceReach { bits: CudaSlice<u8>, dims: [u32; 3], shift: u32 }

impl DeviceReach {
    /// The last arguments of the kernels with `_reach` in their name.
    fn add<'a>(&'a self, b: &mut LaunchArgs<'a>) { b.arg(&self.bits).arg(&self.dims[0]).arg(&self.dims[1]).arg(&self.dims[2]).arg(&self.shift); }
}

/// Device state of the guard at the maps (M1-087); present with [`WcsphParams::wall_map_guard`].
struct MapGuard {
    f: CudaFunction,
    /// 9 per wall group since the start (kernels/wall_map.cu), 6 per group for the last step, uses per particle.
    totals: CudaSlice<f64>,
    now: CudaSlice<f64>,
    touched: CudaSlice<u32>,
}

impl DeviceMaps {
    fn new(gpu: &Gpu, mut maps: Vec<WallMap>, nf: usize, groups: usize, prm: &WcsphParams) -> Result<Self, DynErr> {
        // First of all, so that whatever is made from the maps below is made from the values the device reads.
        if prm.wall_map_half { for m in &mut maps { m.round_to_half()?; } }
        let s = &gpu.stream;
        let ptx = match (prm.wall_map_sparse, prm.wall_map_half) {
            (false, false) => WALL_MAP_PTX,
            (false, true) => crate::wall_map::half::WALL_MAP_HALF_PTX,
            (true, false) => crate::wall_map::sparse::WALL_MAP_SPARSE_PTX,
            (true, true) => crate::wall_map::sparse::WALL_MAP_SPARSE_HALF_PTX,
        };
        let module = gpu.ctx.load_module(Ptx::from_src(ptx))?;
        // The test needs the values of the maps, which are dropped from the host below.
        let reach = if prm.wall_map_reach_test {
            maps.iter().map(|m| { let r = ReachMap::build(m); Ok(DeviceReach { bits: s.clone_htod(&r.bits)?, dims: r.dims, shift: r.shift }) }).collect::<Result<Vec<_>, DynErr>>()?
        } else { Vec::new() };
        let kernel = |name: &str| module.load_function(&if reach.is_empty() { name.to_string() } else { format!("{name}_reach") });
        let mut data = Vec::with_capacity(maps.len());
        let mut block_tables = Vec::with_capacity(if prm.wall_map_sparse { maps.len() } else { 0 });
        let mut central = Vec::new();
        for m in &mut maps {
            data.push(MapData::upload(s, m, prm.wall_map_half)?);
            if let Some(mut sp) = m.sparse.take() {
                block_tables.push(s.clone_htod(&sp.block_table)?);
                if !sp.central.is_empty() {
                    central.push(s.clone_htod(&std::mem::take(&mut sp.central))?);
                }
            } else {
                m.data = Vec::new();
                let c = std::mem::take(&mut m.central);
                if !c.is_empty() {
                    central.push(s.clone_htod(&c)?);
                }
            }
        }
        let sums = prm.particle_shifting > 0.0 || prm.density_reset_interval_steps > 0 || prm.no_suction_below_kernel_sum > 0.0 || prm.wall_map_pinch_relief;
        let sums_rows = if prm.wall_map_pinch_relief { 5 } else { 4 };
        let ref_pinch = prm.wall_map_pinch_relief && !prm.wall_map_fast_f32;
        Ok(Self { maps, data, block_tables, sums: s.alloc_zeros(if sums { sums_rows * nf } else { 1 })?,
            surface_sums: s.alloc_zeros(if prm.density_reset_two_sided { 9 * nf } else { 1 })?,
            pinch_scratch: if ref_pinch { Some(s.alloc_zeros(8 * nf)?) } else { None },
            f_pinch_accum: if ref_pinch { Some(module.load_function("ps_wall_map_pinch_accum")?) } else { None },
            f_pinch_drho_finalize: if ref_pinch { Some(module.load_function("ps_wall_map_pinch_drho_finalize")?) } else { None },
            f_guard_wedge: if ref_pinch && prm.wall_map_guard { Some(module.load_function("ps_wall_map_guard_wedge_f64")?) } else { None },
            f_rates: kernel(match (prm.precision, prm.viscosity_form) {
                (Precision::F64, ViscosityForm::Morris) => "ps_wall_map_rates",
                (Precision::F32, ViscosityForm::Morris) => "ps_wall_map_rates_f32",
                (Precision::F64, ViscosityForm::MonaghanCentral) => "ps_wall_map_rates_central",
                (Precision::F32, ViscosityForm::MonaghanCentral) => "ps_wall_map_rates_central_f32",
            })?,
            f_sums: kernel("ps_wall_map_sums")?,
            f_surface_sums: kernel("ps_wall_map_surface_sums")?,
            f_kernel_sum: module.load_function("ps_wall_map_kernel_sum")?,
            f_project_shift: kernel("ps_wall_map_project_shift")?,
            guard: if prm.wall_map_guard {
                Some(MapGuard { f: kernel("ps_wall_map_guard")?, totals: s.alloc_zeros(9 * groups)?, now: s.alloc_zeros(6 * groups)?, touched: s.alloc_zeros(nf)? })
            } else { None },
            fast: if prm.wall_map_fast_f32 { Some(FastWallMaps::new(gpu, prm)?) } else { None },
            reach, central })
    }
}

/// Wall loads of one step: the totals of [`Solver::wall_loads`] and each moving body's own load.
#[derive(Debug, Clone, PartialEq)]
pub struct BodyLoads {
    pub stationary: WallLoad,
    /// All moving bodies together, summed as before M1-018.
    pub moving_total: WallLoad,
    /// `bodies[k]`: load on `Solver::bodies[k]` (wall group k + 1).
    pub bodies: Vec<WallLoad>,
}

/// Sums of the per-fluid load rows (12 x n: force and moment of the stationary, then of the moving walls).
#[allow(dead_code)]
fn load_totals(v: &[f64], n: usize) -> [WallLoad; 2] {
    let sum = |q: usize| -> f64 { v[q * n..(q + 1) * n].iter().sum() };
    let g = |b: usize| WallLoad { force_n: std::array::from_fn(|k| sum(6 * b + k)), moment_origin_nm: std::array::from_fn(|k| sum(6 * b + 3 + k)) };
    [g(0), g(1)]
}

fn add_load(l: &mut WallLoad, f: &WallLoad) {
    for k in 0..3 { l.force_n[k] += f.force_n[k]; l.moment_origin_nm[k] += f.moment_origin_nm[k]; }
}

/// Per-body sums (M1-018) in fluid-id order: a particle owned by one body gives it its moving-wall row of `v`, a
/// shared one its `(id, group)` records. The records arrive in arbitrary device order and are sorted first, so the
/// result does not depend on it.
#[allow(dead_code)]
fn split_by_body(v: &[f64], n: usize, owner: &[u32], key: &[u32], load: &[f64], n_bodies: usize) -> Vec<WallLoad> {
    let mut sums = vec![[0.0f64; 6]; n_bodies];
    let mut order: Vec<usize> = (0..key.len() / 2).collect();
    order.sort_unstable_by_key(|&r| (key[2 * r], key[2 * r + 1]));
    let mut rec = order.into_iter().peekable();
    for (i, &o) in owner.iter().enumerate().take(n) {
        if o == SHARED {
            while let Some(r) = rec.next_if(|&r| key[2 * r] as usize == i) {
                let s = &mut sums[key[2 * r + 1] as usize - 1];
                for q in 0..6 { s[q] += load[6 * r + q]; }
            }
        } else if o > 0 {
            let s = &mut sums[o as usize - 1];
            for q in 0..6 { s[q] += v[(6 + q) * n + i]; }
        }
    }
    sums.into_iter().map(|s| WallLoad { force_n: [s[0], s[1], s[2]], moment_origin_nm: [s[3], s[4], s[5]] }).collect()
}

/// Wall index span [first, last + 1) of each moving group k = 1..=n_bodies (empty span (0, 0) for a body without
/// walls). Errors on a group above `n_bodies` (M1-013; the M1-002 rule "group 1 needs a body" generalised).
pub fn body_spans(groups: &[u32], n_bodies: usize) -> Result<Vec<(u32, u32)>, String> {
    let mut spans = vec![(u32::MAX, 0u32); n_bodies];
    for (k, &g) in groups.iter().enumerate() {
        if g == 0 { continue; }
        let b = g as usize - 1;
        if b >= n_bodies { return Err(format!("wall group {g} particles need a body (have {n_bodies})")); }
        let s = &mut spans[b];
        s.0 = s.0.min(k as u32);
        s.1 = s.1.max(k as u32 + 1);
    }
    Ok(spans.into_iter().map(|s| if s.0 == u32::MAX { (0, 0) } else { s }).collect())
}

fn cfg(n: u32) -> LaunchConfig {
    LaunchConfig { grid_dim: (n.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

/// What one launch of the rates kernel writes.
#[derive(Clone, Copy, PartialEq)]
enum RatesPass {
    /// Accelerations, density rate and, on load steps, the wall loads.
    All,
    /// The same plus the per-body load split (M1-018).
    ByBody,
    /// The density rate only, from the velocities as they are now (M1-060).
    DensityRate,
}

type DynErr = Box<dyn std::error::Error>;

impl Solver {
    /// Fill the tank on the device (M0-001 kernel), append wall particles, allocate all state.
    pub fn new(gpu: &Gpu, case: &TankCase, plan: &FillPlan, prm: WcsphParams) -> Result<Self, DynErr> {
        let d = derive(case, &prm)?;
        let fluid = gpu.fill(plan, case.spacing_m)?;
        let pos = gpu.read_back(&fluid)?;
        drop(fluid);
        let plan_m = |ext: f64| (ext / case.spacing_m * (1.0 + 1e-9)).floor() * case.spacing_m; // as wall_positions
        let walls = if prm.exact_wall_map { Vec::new() } else { wall_positions(case, prm.wall_layers) };
        let total = plan.count as u64 + walls.len() as u64;
        if total > case.max_particles.min(u32::MAX as u64) {
            return Err(format!("fluid + wall particles = {total} exceed max_particles = {}", case.max_particles).into());
        }
        let rho0 = case.density_kg_m3;
        let g = prm.gravity_m_s2;
        let rho_init: Vec<f64> = pos.iter().map(|x| {
            if prm.hydrostatic_init { eos_density(rho0 * g * (d.depth_m - x[2]), rho0, d.c0_m_s) } else { rho0 }
        }).collect();
        let groups = vec![0u32; walls.len()];
        if prm.wall_velocity == WallVelocity::Extrapolated {
            return Err("wcsph.wall_velocity = extrapolated needs wall normals; the tank walls provide none (use mirror)".into());
        }
        let (normals, depths) = if prm.wall_no_penetration || prm.scheme_profile.is_some() { box_wall_geometry(&walls, [plan_m(case.tank_length_x_m), plan_m(case.tank_width_y_m), f64::INFINITY]) }
            else { (vec![[0.0; 3]; walls.len()], vec![0.0; walls.len()]) };
        let geo = WallGeometry { groups, normals, depths };
        // M1-080: the side walls go on above the rim of the tank, where no liquid of this case comes.
        let maps = if prm.exact_wall_map {
            let space = crate::wall_map::WallShape::Outside { lo: [0.0; 3], hi: [plan_m(case.tank_length_x_m), plan_m(case.tank_width_y_m), f64::INFINITY] };
            crate::wall_map::build_maps_with_sparse(&[(0, space)], case.spacing_m, d.h_m, prm.viscosity_form, prm.wall_map_sparse)?
        } else { Vec::new() };
        Self::from_particles_with_maps(gpu, &pos, &rho_init, &walls, &geo, solver_domain(case, prm.wall_layers), 0.0, &[], rho0, d, prm, maps)
    }

    /// General constructor: fluid positions and initial density, wall particles with their group
    /// (0 = stationary, k >= 1 = moved by `bodies[k - 1]`), normals and depths, neighbour-grid domain and optional z period
    /// (`period_z` > 0: positions must lie in [domain.min z, + period_z)). Wall positions are the
    /// bodies' rest poses at t = 0.
    #[allow(clippy::too_many_arguments)]
    pub fn from_particles(gpu: &Gpu, fluid: &[[f64; 3]], rho_init: &[f64], walls: &[[f64; 3]], wg: &WallGeometry,
                          domain: Domain, period_z: f64, bodies: &[RotatingBody], rho0: f64, d: Derived,
                          prm: WcsphParams) -> Result<Self, DynErr> {
        Self::from_particles_with_maps(gpu, fluid, rho_init, walls, wg, domain, period_z, bodies, rho0, d, prm, Vec::new())
    }

    /// [`Solver::from_particles`] with the exact-wall maps of the case (M1-080): with [`WcsphParams::exact_wall_map`] there must be maps and no wall
    /// particle, without it no map. A case that cannot give maps is refused here.
    #[allow(clippy::too_many_arguments)]
    pub fn from_particles_with_maps(gpu: &Gpu, fluid: &[[f64; 3]], rho_init: &[f64], walls: &[[f64; 3]], wg: &WallGeometry,
                          domain: Domain, period_z: f64, bodies: &[RotatingBody], rho0: f64, d: Derived,
                          prm: WcsphParams, maps: Vec<WallMap>) -> Result<Self, DynErr> {
        validate_run_controls(&prm)?;
        if prm.exact_wall_map == maps.is_empty() {
            return Err(if maps.is_empty() { "wcsph.exact_wall_map: this case gives no wall map (it is there for the plain tank, the dam break, couette and scenes without gears)" } else { "wall maps need wcsph.exact_wall_map" }.into());
        }
        if prm.exact_wall_map {
            if !walls.is_empty() { return Err("wcsph.exact_wall_map takes the place of all wall particles; this case has both".into()); }
            for m in &maps {
                if m.group as usize > bodies.len() { return Err(format!("wall map of group {} needs a body (have {})", m.group, bodies.len()).into()); }
                if period_z > 0.0 && m.dims[2] != 1 { return Err("wcsph.exact_wall_map: along a periodic axis the walls must not change".into()); }
                if m.is_sparse() != prm.wall_map_sparse { return Err("wall map storage (dense vs sparse) does not match wcsph.wall_map_sparse".into()); }
                if (prm.viscosity_form == ViscosityForm::MonaghanCentral) != m.has_central() { return Err("wall map built for the other viscosity form (wall_map::build_maps_for)".into()); }
                if (2.0 * d.h_m - d.support_m).abs() > 1e-12 * d.h_m || (m.spacing - d.wall_volume_m3.cbrt()).abs() > 1e-9 * m.spacing { return Err("wall map of another spacing".into()); }
            }
        }
        let groups = &wg.groups[..];
        if rho_init.len() != fluid.len() || groups.len() != walls.len() || wg.normals.len() != walls.len() || wg.depths.len() != walls.len() {
            return Err("from_particles: rho_init/fluid or wall geometry/walls length mismatch".into());
        }
        for (on, name) in [(prm.wall_dissipation_normal_only, "wall_dissipation_normal_only"), (prm.wall_no_penetration, "wall_no_penetration"), (prm.scheme_profile.is_some(), "scheme_profile")] {
            if on && wg.normals.iter().any(|n| ((n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt() - 1.0).abs() > 1e-9) {
                return Err(format!("wcsph.{name} needs a unit normal at every wall particle; this case gives none").into());
            }
        }
        if prm.scheme_profile.is_some() && !wg.depths.iter().all(|d| d.is_finite() && *d > 0.0) { return Err("wcsph.scheme_profile needs the depth of every wall particle below its surface; this case gives none".into()); }
        for b in bodies { b.validate()?; }
        let body_spans = body_spans(groups, bodies.len())?;
        let n_fluid = u32::try_from(fluid.len())?;
        let mut pos = fluid.to_vec();
        pos.extend_from_slice(walls);
        let particles = gpu.upload(&pos)?;
        let n = particles.count;
        let (mut search, listless_rehash_before_shift) = if prm.listless_float4 {
            let cell_threshold = d.support_m + 2.0 * prm.speed_guard_fraction * d.c0_m_s * d.dt_s;
            let cell_edge = crate::neighbours::dyadic_cell_f32(cell_threshold)?;
            let mut search = NeighbourSearch::new_listless(gpu, domain, d.support_m, cell_edge, prm.max_neighbours, n)?;
            if period_z > 0.0 { search.set_periodic_z(period_z)?; }
            let rehash = period_z > 0.0 && search.cell_z() < cell_threshold;
            (search, rehash)
        } else {
            let mut search = NeighbourSearch::with_layout(gpu, domain, d.support_m, prm.max_neighbours, n, prm.list_pool_entries())?;
            if period_z > 0.0 { search.set_periodic_z(period_z)?; }
            (search, false)
        };
        search.use_f32 = prm.precision == Precision::F32;
        search.defer_overflow_check = true; // enforced at every guard readback in `step`
        search.wall_lists = WallLists::FluidOnly(u32::try_from(fluid.len())?); // M1-014: wall kernels read fluid only
        search.update(gpu, &particles)?;
        search.check_overflow(gpu)?; // M1-010: the initial build is checked before any step runs (N > 1)
        // M1-022: kept apart from the step builds, which skip wall lists when no wall kernel reads them.
        let initial_pool_demand = search.pool_peak(gpu)?.0;
        search.reset_pool_peak(gpu)?;
        let mut timers = crate::timing::StepTimers::new(&gpu.ctx)?;
        timers.neighbour_lists = search.layout_report();
        let nf = fluid.len().max(1);
        let nw = walls.len().max(1);
        let s = &gpu.stream;
        let module = gpu.ctx.load_module(Ptx::from_src(WCSPH_PTX))?;
        let f32 = if prm.precision == Precision::F32 { "_f32" } else { "" };
        let form = if prm.scheme_profile.is_some() { "_profile" } else { "" }; // M1-074
        let rates_name = |f: &str| format!("{f}{}{f32}", if prm.tension_control { "_tension" } else { form }); // M1-078
        let flags = if prm.tension_control { nf } else { 1 };
        let surf_flags = if prm.tension_control || prm.density_reset_two_sided { nf } else { 1 };
        let rho = if !fluid.is_empty() { s.clone_htod(rho_init)? } else { s.alloc_zeros(1)? };
        let col = |k: usize| -> Vec<f64> { if walls.is_empty() { vec![0.0] } else { walls.iter().map(|p| p[k]).collect() } };
        let grp: Vec<u32> = if groups.is_empty() { vec![0] } else { groups.to_vec() };
        let ncol = |k: usize| -> Vec<f64> { if walls.is_empty() { vec![0.0] } else { wg.normals.iter().map(|p| p[k]).collect() } };
        let dep: Vec<f64> = if walls.is_empty() { vec![0.0] } else { wg.depths.clone() };
        Ok(Self {
            particles, n_fluid, search, d, rho0,
            vx: s.alloc_zeros(nf)?, vy: s.alloc_zeros(nf)?, vz: s.alloc_zeros(nf)?, rho,
            ax: s.alloc_zeros(nf)?, ay: s.alloc_zeros(nf)?, az: s.alloc_zeros(nf)?, drho: s.alloc_zeros(nf)?,
            max_u2: s.alloc_zeros(1)?, non_finite: s.alloc_zeros(1)?,
            first_over: s.clone_htod(&[u32::MAX, u32::MAX])?, first_exceed: None, removed: s.alloc_zeros(nf)?, collector: None, pool: None, cell_order: None,
            wvx: s.alloc_zeros(nw)?, wvy: s.alloc_zeros(nw)?, wvz: s.alloc_zeros(nw)?, wall_group: s.clone_htod(&grp)?,
            wx0: s.clone_htod(&col(0))?, wy0: s.clone_htod(&col(1))?, wz0: s.clone_htod(&col(2))?,
            wall_load: s.alloc_zeros(12 * nf)?,
            wall_load_reduce: {
                let n_blocks = n_fluid.div_ceil(BLOCK_SIZE).min(WALL_LOAD_REDUCE_MAX_BLOCKS).max(1);
                let n_slots = 2 + if bodies.len() > 1 { bodies.len() } else { 0 };
                std::cell::RefCell::new(WallLoadReduceScratch {
                    partial: s.alloc_zeros(n_blocks as usize * n_slots * 6)?,
                    out: s.alloc_zeros(n_slots * 6)?,
                    n_blocks,
                })
            },
            guard_status: s.alloc_zeros(GUARD_STATUS_WORDS)?,
            wall_maps: if maps.is_empty() { None } else { Some(DeviceMaps::new(gpu, maps, nf, bodies.len() + 1, &prm)?) },
            listless: if prm.listless_float4 { Some(ListlessState::new(gpu, nf, prm.listless_slim_f32)?) } else { None },
            listless_rehash_before_shift,
            no_pen: if prm.wall_no_penetration { Some(s.alloc_zeros(8 * (bodies.len() + 1))?) } else { None },
            body_split: if bodies.len() > 1 {
                Some(BodySplit { owner: s.alloc_zeros(nf)?, count: s.alloc_zeros(1)?, key: s.alloc_zeros(2 * SHARED_CAP0)?,
                    load: s.alloc_zeros(6 * SHARED_CAP0)?, cap: SHARED_CAP0, used: 0 })
            } else { None },
            wnx: s.clone_htod(&ncol(0))?, wny: s.clone_htod(&ncol(1))?, wnz: s.clone_htod(&ncol(2))?,
            wnx0: s.clone_htod(&ncol(0))?, wny0: s.clone_htod(&ncol(1))?, wnz0: s.clone_htod(&ncol(2))?, wdepth: s.clone_htod(&dep)?,
            gvx: s.alloc_zeros(nw)?, gvy: s.alloc_zeros(nw)?, gvz: s.alloc_zeros(nw)?,
            wax: s.alloc_zeros(nw)?, way: s.alloc_zeros(nw)?, waz: s.alloc_zeros(nw)?,
            f_ghost: module.load_function("ps_wall_ghost_velocity")?,
            f_rates: module.load_function(&rates_name("ps_wcsph_rates"))?,
            f_rates_bodies: module.load_function(&rates_name("ps_wcsph_rates_bodies"))?,
            f_density_rate: module.load_function(&format!("ps_wcsph_density_rate{form}{f32}"))?,
            f_no_pen: module.load_function("ps_wall_no_penetration")?,
            f_kick: module.load_function("ps_wcsph_kick")?,
            f_reset: module.load_function(match prm.precision { Precision::F64 => "ps_density_reset", Precision::F32 => "ps_density_reset_f32" })?,
            f_reset_two_sided: module.load_function("ps_density_reset_two_sided")?,
            f_sum: module.load_function(match prm.precision { Precision::F64 => "ps_kernel_sum", Precision::F32 => "ps_kernel_sum_f32" })?,
            ksum: s.alloc_zeros(if prm.no_suction_below_kernel_sum > 0.0 || prm.density_reset_two_sided || prm.wall_map_pinch_relief || (prm.exact_wall_map && prm.density_reset_interval_steps > 0) { nf } else { 1 })?,
            ksum_valid: false,
            surface: s.alloc_zeros(surf_flags)?, switched: s.alloc_zeros(flags)?, tension: s.alloc_zeros(TENSION_SUMS)?,
            f_surface: module.load_function(&format!("ps_surface_flags{f32}"))?,
            f_surface_map: module.load_function(&format!("ps_surface_flags_map{f32}"))?,
            f_switch: module.load_function("ps_tension_switch")?,
            f_int: module.load_function("ps_wcsph_integrate")?,
            f_int_exclude: module.load_function("ps_wcsph_integrate_exclude")?,
            f_reduce_loads_s1: module.load_function("ps_reduce_wall_loads_stage1")?,
            f_reduce_loads_s2: module.load_function("ps_reduce_wall_loads_stage2")?,
            f_pack_guard_status: module.load_function("ps_pack_guard_status")?,
            f_kin: module.load_function("ps_wall_kinematics")?,
            f_shift: module.load_function(match (prm.exact_wall_map, prm.shift_single_precision) {
                (true, false) => "ps_particle_shift_map",
                (false, false) => "ps_particle_shift",
                (true, true) => "ps_particle_shift_map_f32",
                (false, true) => "ps_particle_shift_f32",
            })?,
            f_apply_shift: module.load_function("ps_apply_shift")?,
            f_density_shift: module.load_function(if prm.exact_wall_map { "ps_density_follows_shift_map" } else { "ps_density_follows_shift" })?,
            f_apply_density_shift: module.load_function("ps_apply_density_shift")?,
            f_mirror: module.load_function(&format!("ps_wall_mirror_point{f32}"))?,
            f_wall_p: module.load_function("ps_wall_pressure")?, pw: s.alloc_zeros(nw)?,
            gravity: [0.0, 0.0, -prm.gravity_m_s2],
            bodies: bodies.to_vec(), body_spans, period_z, record_loads: false,
            prm, initial_pool_demand, steps_done: 0, time_s: 0.0, time_offset_s: 0.0, step_offset: 0,
            timers, force_guard: false, last_umax: 0.0,
        })
    }

    /// Attach a planar collector (inactive until `collector.active` is set). Captured particles are parked
    /// at x = domain max x + 1 m + i · 10 · support, outside the neighbour grid.
    pub fn attach_collector(&mut self, gpu: &Gpu, c: Collector, domain_max_x: f64) -> Result<(), DynErr> {
        // It keeps the step start and the parking place by slot, and they are not moved.
        if self.prm.reorder_every > 0 { return Err("wcsph.reorder_every does not go with a collector".into()); }
        self.collector = Some(DeviceCollector::new(gpu, c, self.n_fluid, domain_max_x + 1.0, 10.0 * self.d.support_m)?);
        Ok(())
    }

    /// Attach a particle pool (M1-011): the fluid slots become pool slots with the layout's removal flags (the
    /// caller placed inactive slots at their parking positions) and ids.
    pub fn attach_pool(&mut self, gpu: &Gpu, layout: &PoolLayout, mut pool: DevicePool) -> Result<(), DynErr> {
        if layout.removed.len() != self.n_fluid as usize || pool.capacity != self.n_fluid {
            return Err(format!("pool capacity {} must equal the solver's fluid slots {}", pool.capacity, self.n_fluid).into());
        }
        if self.n_fluid > 0 { gpu.stream.memcpy_htod(&layout.removed, &mut self.removed)?; }
        if self.prm.particle_shifting > 0.0 { pool.reserve_step_start(gpu)?; }
        if self.prm.reorder_every > 0 { self.cell_order = Some(CellOrder::new(gpu, self.particles.count, self.n_fluid)?); }
        self.pool = Some(pool);
        Ok(())
    }

    /// Particle ids of the fluid slots and their removal flags (pool runs; verification and frames).
    pub fn pool_ids(&self, gpu: &Gpu) -> Result<Option<(Vec<u64>, Vec<u32>)>, DynErr> {
        let Some(p) = &self.pool else { return Ok(None) };
        Ok(Some((gpu.stream.clone_dtoh(&p.ids)?, self.removed_flags(gpu)?)))
    }

    /// Active-particle counts in the pool's gauge boxes.
    pub fn gauge_counts(&mut self, gpu: &Gpu) -> Result<Vec<u64>, DynErr> {
        let p = self.pool.as_mut().ok_or("no pool attached")?;
        let q = &self.particles;
        p.gauge_counts(gpu, &q.x, &q.y, &q.z, &self.removed)
    }

    /// Ledger state of the pool (uses cached batched guard readback when on the same step, else one small readback).
    pub fn ledger(&self, gpu: &Gpu) -> Result<crate::pool::LedgerState, DynErr> {
        let p = self.pool.as_ref().ok_or("no pool attached")?;
        if let Some(cached) = p.cached_ledger(self.steps_done) {
            return Ok(cached);
        }
        p.ledger(gpu, self.collector.as_ref().map(|c| &c.captured))
    }

    /// Removal flags of the fluid particles (1 = removed by the collector).
    pub fn removed_flags(&self, gpu: &Gpu) -> Result<Vec<u32>, DynErr> {
        let mut v = gpu.stream.clone_dtoh(&self.removed)?;
        v.truncate(self.n_fluid as usize);
        Ok(v)
    }

    /// Number of wall particles (all groups).
    pub fn n_wall(&self) -> u32 { self.particles.count - self.n_fluid }

    /// Deterministic 2-stage GPU reduction of `wall_load` (+ optional `body_split`) downloading `<= 240 B` D2H.
    fn reduce_wall_loads_gpu(&self, gpu: &Gpu, with_body_split: bool) -> Result<Vec<f64>, DynErr> {
        let n_bodies_split: u32 = if with_body_split && self.body_split.is_some() {
            u32::try_from(self.bodies.len())?
        } else {
            0
        };
        let n_slots = 2 + n_bodies_split as usize;
        if self.n_fluid == 0 {
            return Ok(vec![0.0; n_slots * 6]);
        }
        let s = &gpu.stream;
        let mut scratch = self.wall_load_reduce.borrow_mut();
        let WallLoadReduceScratch { partial, out, n_blocks } = &mut *scratch;
        let n_blocks = *n_blocks;
        let null: u64 = 0;
        let cfg_s1 = LaunchConfig { grid_dim: (n_blocks, 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 };
        let cfg_s2 = LaunchConfig { grid_dim: (1, 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 };
        let (shared_used, has_split) = match &self.body_split {
            Some(b) if with_body_split => (u32::try_from(b.used)?, true),
            _ => (0u32, false),
        };
        // SAFETY: argument order/types match ps_reduce_wall_loads_stage1/stage2; partial holds >= n_blocks * n_slots * 6,
        // out holds >= n_slots * 6, wall_load holds 12 * n_fluid, owner holds n_fluid, shared_key/load hold shared_used records.
        unsafe {
            let mut b1 = s.launch_builder(&self.f_reduce_loads_s1);
            b1.arg(&self.wall_load);
            if has_split {
                let split = self.body_split.as_ref().expect("body_split");
                b1.arg(&split.owner);
            } else {
                b1.arg(&null);
            }
            b1.arg(&self.n_fluid).arg(&n_bodies_split).arg(&mut *partial);
            b1.launch(cfg_s1)?;

            let mut b2 = s.launch_builder(&self.f_reduce_loads_s2);
            b2.arg(&*partial).arg(&n_blocks).arg(&n_bodies_split);
            if has_split && shared_used > 0 {
                let split = self.body_split.as_ref().expect("body_split");
                b2.arg(&split.key).arg(&split.load);
            } else {
                b2.arg(&null).arg(&null);
            }
            b2.arg(&shared_used).arg(&mut *out);
            b2.launch(cfg_s2)?;
        }
        Ok(s.clone_dtoh(&out.slice(..n_slots * 6))?)
    }

    /// Fluid loads of the last step taken with `record_loads` set: [stationary, all moving bodies together].
    pub fn wall_loads(&self, gpu: &Gpu) -> Result<[WallLoad; 2], DynErr> {
        let out = self.reduce_wall_loads_gpu(gpu, false)?;
        let slot = |k: usize| WallLoad {
            force_n: [out[6 * k], out[6 * k + 1], out[6 * k + 2]],
            moment_origin_nm: [out[6 * k + 3], out[6 * k + 4], out[6 * k + 5]],
        };
        let mut l = [slot(0), slot(1)];
        for (g, f) in self.guard_loads(gpu)?.iter().enumerate() { add_load(&mut l[g.min(1)], f); }
        Ok(l)
    }

    /// As [`Solver::wall_loads`], plus the load on each moving body (M1-018). Production caller: `scene::run`.
    /// With one body its load is the moving total; with more the bodies add up to it to summation round-off.
    pub fn wall_loads_by_body(&self, gpu: &Gpu) -> Result<BodyLoads, DynErr> {
        let out = self.reduce_wall_loads_gpu(gpu, self.body_split.is_some())?;
        let slot = |k: usize| WallLoad {
            force_n: [out[6 * k], out[6 * k + 1], out[6 * k + 2]],
            moment_origin_nm: [out[6 * k + 3], out[6 * k + 4], out[6 * k + 5]],
        };
        let mut stationary = slot(0);
        let mut moving_total = slot(1);
        let mut bodies = if self.body_split.is_some() {
            (0..self.bodies.len()).map(|b| slot(2 + b)).collect()
        } else {
            vec![moving_total; self.bodies.len()]
        };
        for (g, f) in self.guard_loads(gpu)?.iter().enumerate() {
            if g == 0 { add_load(&mut stationary, f); } else { add_load(&mut moving_total, f); add_load(&mut bodies[g - 1], f); }
        }
        Ok(BodyLoads { stationary, moving_total, bodies })
    }

    /// Force and moment of the guard (M1-087) in the last step, per wall group; empty without it.
    fn guard_loads(&self, gpu: &Gpu) -> Result<Vec<WallLoad>, DynErr> {
        let Some(g) = self.wall_maps.as_ref().and_then(|m| m.guard.as_ref()) else { return Ok(Vec::new()) };
        Ok(gpu.stream.clone_dtoh(&g.now)?.chunks_exact(6).map(|q| WallLoad { force_n: [q[0], q[1], q[2]], moment_origin_nm: [q[3], q[4], q[5]] }).collect())
    }

    /// (particle, body) records of fluid particles loading several bodies in the last load step, and the list's
    /// capacity (None: fewer than two bodies). Production caller: `scene::run`, for the record.
    pub fn shared_contacts(&self) -> Option<(usize, usize)> { self.body_split.as_ref().map(|b| (b.used, b.cap)) }

    /// Velocity factor for the step starting at `self.time_s` (1.0 = relaxation off).
    pub fn damping_factor(&self) -> f64 {
        if self.prm.damping_time_s > 0.0 && self.time_s < self.prm.damping_end_s {
            (-self.d.dt_s / self.prm.damping_time_s).exp()
        } else {
            1.0
        }
    }

    /// Whether the step about to run reads the guard back: every `guard_interval_steps`, when loads are
    /// recorded or `force_guard` is set, and on the case's last step.
    pub fn guard_due(&self) -> bool {
        let k = self.steps_done + 1;
        self.force_guard || self.record_loads || k % self.prm.guard_interval_steps as u64 == 0 || k >= self.d.steps
    }

    /// Advance one step: moving-wall kinematics at the step start time t (pose and velocity of each
    /// moving wall group), neighbour rebuild on the live buffers, density reset if due ([`density_reset_due`]),
    /// kernel sums if `no_suction_below_kernel_sum` is on, rates, kick-drift (with
    /// `density_rate_from_new_velocity`: rates, kick, density rate again, density and drift). Returns max |u| over the fluid
    /// across the steps since the previous guard readback, read on the steps where [`Solver::guard_due`]
    /// holds; on other steps it returns the value of the last readback. With `guard_interval_steps` = 1 this is
    /// max |u| after every step (the earlier behaviour). Neighbour overflow, non-finite state and
    /// max |u| > 0.1 c0 are errors when read back (at most `guard_interval_steps` - 1 steps late). With a pool that takes runaways out
    /// (M1-081) the last one is replaced: they leave in their step, and more than 1 % of the initial oil is the error.
    pub fn step(&mut self, gpu: &Gpu) -> Result<f64, DynErr> {
        let n = self.n_fluid;
        if n == 0 { return Ok(0.0); }
        let s = gpu.stream.clone();
        let nw = self.n_wall();
        let guard = self.guard_due();
        self.force_guard = false;
        let reset = density_reset_due(self.prm.density_reset_interval_steps, self.steps_done);
        cell_order::check(self.prm.reorder_every, self.cell_order.is_some())?;
        let look = cell_order::look_due(self.prm.reorder_every, self.cell_order.as_ref().and_then(|c| c.last), self.steps_done);
        self.timers.begin(&s, guard, reset || look)?;
        for (bi, b) in self.bodies.iter().enumerate() {
            let (k0, k1) = self.body_spans[bi];
            if k1 <= k0 { continue; }
            let group = bi as u32 + 1;
            let t = self.time_s;
            let r = b.rotation_matrix(t);
            let o = b.origin_m;
            let w = b.angular_velocity(t);
            let al = b.angular_acceleration(t);
            let p = &mut self.particles;
            // SAFETY: argument order/types match ps_wall_kinematics; wall buffers hold n_wall entries,
            // positions hold n_fluid + n_wall; [k0, k1) lies within [0, n_wall).
            unsafe {
                let mut k = s.launch_builder(&self.f_kin);
                k.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.wvx).arg(&mut self.wvy).arg(&mut self.wvz)
                    .arg(&self.wx0).arg(&self.wy0).arg(&self.wz0).arg(&self.wall_group)
                    .arg(&mut self.wnx).arg(&mut self.wny).arg(&mut self.wnz).arg(&self.wnx0).arg(&self.wny0).arg(&self.wnz0)
                    .arg(&n).arg(&k0).arg(&k1).arg(&group);
                for row in &r { for v in row { k.arg(v); } }
                k.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&w[0]).arg(&w[1]).arg(&w[2])
                    .arg(&al[0]).arg(&al[1]).arg(&al[2]).arg(&mut self.wax).arg(&mut self.way).arg(&mut self.waz);
                k.launch(cfg(k1 - k0))?;
            }
        }
        if let Some(pool) = self.pool.as_mut() {
            let p = &mut self.particles;
            pool.emit(gpu, self.time_s, self.d.dt_s, &mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.rho, &mut self.removed)?;
        }
        self.timers.mark(&s, Stage::WallKinematics)?;
        // M1-014: wall lists only when a wall kernel (Shepard ghost velocity, Adami pressure) reads them this step.
        let wall_kernels = nw > 0 && (self.prm.wall_velocity == WallVelocity::Shepard || self.prm.wall_pressure == WallPressure::Adami);
        self.search.wall_lists = if wall_kernels { WallLists::FluidOnly(n) } else { WallLists::Skip(n) };
        self.search.build_time_s = self.time_s;
        self.search.sort_timed(gpu, &self.particles, Some(&mut self.timers))?;
        if look {
            let lost = self.cell_order.as_mut().map_or(Ok(false), |c| c.look(gpu, &self.search, n, &self.removed, self.steps_done))?;
            if lost { self.launch_cell_order(gpu)?; }
            self.timers.mark(&s, Stage::CellOrder)?;
        }
        self.search.list_timed(gpu, &self.particles, Some(&mut self.timers))?;
        self.launch_listless_bounds_and_pack(gpu, true)?;
        let c0 = self.d.c0_m_s;
        let (dt, damp) = (self.d.dt_s, self.damping_factor());
        // M1-064: on the new lists and before anything reads the density, so forces, loads and both rates of this step see the reset.
        if reset {
            self.launch_density_reset(gpu)?;
            self.launch_listless_update_rho(gpu)?;
            self.timers.mark(&s, Stage::DensityReset)?;
        }
        self.launch_kernel_sum(gpu)?; // M1-068: once per step, so both rate passes see the same sums
        if self.prm.wall_map_pinch_relief && !reset && self.prm.no_suction_below_kernel_sum == 0.0 && (!self.ksum_valid || self.steps_done % 10 == 0) {
            self.launch_lattice_sum_with_lat(gpu, false, false)?;
        }
        self.launch_tension_switch(gpu)?;
        self.launch_ghost_velocity(gpu)?;
        if self.prm.wall_pressure == WallPressure::Adami && nw > 0 { self.launch_wall_pressure(gpu)?; }
        self.launch_mirror_point(gpu)?;
        let collect = self.collector.as_ref().is_some_and(|c| c.active);
        if collect {
            let c = self.collector.as_mut().expect("collector");
            let p = &self.particles;
            let k = n as usize;
            s.memcpy_dtod(&p.x.slice(..k), &mut c.px.slice_mut(..k))?;
            s.memcpy_dtod(&p.y.slice(..k), &mut c.py.slice_mut(..k))?;
            s.memcpy_dtod(&p.z.slice(..k), &mut c.pz.slice_mut(..k))?;
        }
        if self.prm.particle_shifting > 0.0 {
            if let Some(pool) = self.pool.as_mut() {
                if !pool.is_step_start_saved() {
                    pool.save_step_start(gpu, &self.particles.x, &self.particles.y, &self.particles.z)?;
                }
            }
        }
        self.timers.mark(&s, Stage::RateInputs)?;
        self.launch_rates(gpu)?;
        self.launch_no_penetration(gpu)?;
        if self.no_pen.is_some() { self.timers.mark(&s, Stage::FluidRates)?; }
        // M1-060: kick first, then the density rate from the new velocity (and the ghost velocities that follow from it).
        let new_order = self.prm.density_rate_from_new_velocity;
        if new_order {
            if self.listless.is_some() {
                self.launch_listless_kick_and_update_vel(gpu, dt, damp)?;
            } else {
                // SAFETY: argument order/types match ps_wcsph_kick; all buffers hold >= n_fluid entries.
                unsafe {
                    let mut b = s.launch_builder(&self.f_kick);
                    b.arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&n).arg(&dt).arg(&damp).arg(&self.removed);
                    b.launch(cfg(n))?;
                }
            }
            self.timers.mark(&s, Stage::Kick)?;
            self.launch_ghost_velocity(gpu)?;
            self.launch_rates_once(gpu, RatesPass::DensityRate)?;
            self.timers.mark(&s, Stage::SecondDensityRate)?;
            self.launch_map_rates(gpu, RatesPass::DensityRate)?;
        }
        let kicked: i32 = new_order.into();
        let pinch_relax_alpha = if self.prm.wall_map_pinch_relief && self.ksum_valid {
            (dt * c0 / self.d.h_m).min(0.1)
        } else {
            0.0
        };
        let p = &mut self.particles;
        let u2_limit = (self.prm.speed_guard_fraction * c0).powi(2);
        let step_u64 = self.steps_done + 1;
        let step_no = step_u64.min(u32::MAX as u64 - 1) as u32;
        let excludes = self.pool.as_ref().is_some_and(|pool| pool.excludes());
        if excludes {
            let pool = self.pool.as_mut().expect("pool");
            let (ids, pk, log, rows, cnt) = pool.exclude_args_mut().expect("exclude args");
            // SAFETY: argument order/types match ps_wcsph_integrate_exclude; fluid/pool buffers hold >= n_fluid entries.
            unsafe {
                let mut b = s.launch_builder(&self.f_int_exclude);
                b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                    .arg(&mut self.rho).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&self.drho)
                    .arg(&n).arg(&dt).arg(&damp).arg(&self.period_z).arg(&mut self.max_u2).arg(&mut self.non_finite).arg(&mut self.removed)
                    .arg(&u2_limit).arg(&kicked)
                    .arg(&self.ksum).arg(&pinch_relax_alpha).arg(&self.rho0)
                    .arg(ids).arg(&step_u64)
                    .arg(&pk.x0).arg(&pk.dx).arg(&pk.y0).arg(&pk.z0).arg(&pk.cell).arg(&pk.ny).arg(&pk.nz)
                    .arg(log).arg(&rows).arg(cnt);
                b.launch(cfg(n))?;
            }
        } else {
            // SAFETY: argument order/types match ps_wcsph_integrate; fluid buffers hold >= n_fluid entries, first_over 2.
            unsafe {
                let mut b = s.launch_builder(&self.f_int);
                b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                    .arg(&mut self.rho).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&self.drho)
                    .arg(&n).arg(&dt).arg(&damp).arg(&self.period_z).arg(&mut self.max_u2).arg(&mut self.non_finite).arg(&mut self.removed)
                    .arg(&u2_limit).arg(&step_no).arg(&mut self.first_over).arg(&kicked)
                    .arg(&self.ksum).arg(&pinch_relax_alpha).arg(&self.rho0);
                b.launch(cfg(n))?;
            }
        }
        self.timers.mark(&s, Stage::Integrate)?;
        if self.prm.particle_shifting > 0.0
            && (self.steps_done + 1) % (self.prm.shift_interval_steps as u64) == 0
        {
            if self.listless_rehash_before_shift {
                self.search.sort_timed(gpu, &self.particles, None)?;
                self.launch_listless_bounds_and_pack(gpu, false)?;
            } else {
                self.launch_listless_repack_pos(gpu)?;
            }
            let applied = self.launch_shift(gpu, true)?;
            if !applied {
                self.launch_density_follows_shift(gpu)?;
                let p = &mut self.particles;
                // SAFETY: argument order/types match ps_apply_shift; shift buffers (ax/ay/az) hold n_fluid entries.
                unsafe {
                    let mut b = s.launch_builder(&self.f_apply_shift);
                    b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&n).arg(&self.period_z);
                    b.launch(cfg(n))?;
                }
                self.timers.mark(&s, Stage::Shift)?;
            }
        }
        self.launch_map_guard(gpu)?;
        let p = &mut self.particles;
        if collect {
            let c = self.collector.as_mut().expect("collector");
            c.capture(gpu, &mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.removed, n)?;
        }
        if let Some(pool) = self.pool.as_mut() {
            let cap = self.collector.as_ref().map(|c| &c.captured);
            pool.drain_and_ledger(gpu, dt, &mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.removed, cap)?;
        }
        self.timers.mark(&s, Stage::Collector)?;
        self.timers.end();
        self.steps_done += 1;
        self.time_s = self.time_offset_s + (self.steps_done - self.step_offset) as f64 * dt;
        if !guard { return Ok(self.last_umax); }
        // Guard readback: pack non_finite, max_u2, optional pool cnt/led/captured, and first_over into 192 B
        // and reset non_finite, max_u2, and (when !excludes) first_over on GPU in a single 1-thread launch.
        let t_guard = std::time::Instant::now();
        let null: u64 = 0;
        let reset_first_over: i32 = (!excludes).into();
        // SAFETY: argument order/types match ps_pack_guard_status; guard_status holds 24 u64 words.
        unsafe {
            let mut b = s.launch_builder(&self.f_pack_guard_status);
            b.arg(&mut self.non_finite).arg(&mut self.max_u2);
            if let Some(pool) = self.pool.as_ref() {
                let (cnt, led) = pool.status_slices();
                b.arg(cnt).arg(led);
            } else {
                b.arg(&null).arg(&null);
            }
            if let Some(c) = self.collector.as_ref() {
                b.arg(&c.captured);
            } else {
                b.arg(&null);
            }
            if !excludes {
                b.arg(&mut self.first_over);
            } else {
                b.arg(&null);
            }
            b.arg(&reset_first_over).arg(&mut self.guard_status);
            b.launch(cfg(1))?;
        }
        let gs = s.clone_dtoh(&self.guard_status)?;
        let bad = gs[0] as u32;
        let umax = f64::from_bits(gs[1]).sqrt();
        if let Some(pool) = self.pool.as_mut() {
            let cached = crate::pool::DevicePool::decode_ledger(&gs[2..10], &gs[10..20], gs[20]);
            pool.cache_ledger(self.steps_done, cached);
        }
        let overflow = self.search.check_overflow(gpu);
        if let Some(entries) = self.search.pool_entries() {
            let (max_step_demand, max_step_time_s) = self.search.pool_peak(gpu)?;
            self.timers.neighbour_pool = Some(crate::timing::NeighbourPoolUse { entries, used_at_readbacks: self.search.pool_used,
                initial_demand: self.initial_pool_demand, max_step_demand, max_step_time_s, longest_list: self.search.longest_list });
        }
        self.timers.guard_readback_s += t_guard.elapsed().as_secs_f64();
        self.timers.guard_readbacks += 1;
        self.timers.collect()?;
        self.last_umax = umax;
        overflow?;
        if bad > 0 {
            return Err(format!("{bad} fluid particles became non-finite at step {}", self.steps_done).into());
        }
        let fr = self.prm.speed_guard_fraction;
        // M1-081: where runaways are taken out, the run goes on until too much oil is gone. `umax` contains their last speed.
        if let Some(pool) = self.pool.as_ref().filter(|_| excludes) {
            let (gone, n0) = (gs[2 + 5], pool.initial);
            if crate::pool::too_much_excluded(gone, n0) {
                return Err(format!("run failed at step {}: {gone} of {n0} oil particles passed the speed limit {fr} c0 = {} m/s and were taken out, {:.3} %, above {} % of the initial oil",
                    self.steps_done, fr * c0, 100.0 * gone as f64 / n0 as f64, crate::pool::EXCLUDED_LIMIT_PERCENT).into());
            }
        }
        if !excludes && umax > fr * c0 {
            let fo0 = gs[21] as u32;
            let fo1 = gs[22] as u32;
            self.first_exceed = (fo0 != u32::MAX).then(|| (fo0, fo1 as u64));
            let first = self.first_exceed.map(|(i, k)| format!("; first exceeding particle {i} at step {k}")).unwrap_or_default();
            return Err(format!("max |u| = {umax} m/s exceeds {fr} c0 = {} m/s at step {}{first}: sound speed assumption broken", fr * c0, self.steps_done).into());
        }
        Ok(umax)
    }

    /// Move the particles into the order the grid sort of this step has just visited them in (M1-115, [`crate::cell_order`]). Between the sort and the cell
    /// ranges the accelerations and the density rate hold values of the step before, which nothing reads.
    fn launch_cell_order(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let (Some(order), Some(pool)) = (self.cell_order.as_mut(), self.pool.as_mut()) else { return Ok(()) };
        let p = &mut self.particles;
        order.run(gpu, &mut self.search, p.count, self.n_fluid, &self.removed, cell_order::Moved {
            fluid: [&mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.rho], ids: &mut pool.ids,
            guard_uses: self.wall_maps.as_mut().and_then(|m| m.guard.as_mut()).map(|g| &mut g.touched), first_over: &mut self.first_over,
            spare: [&mut self.ax, &mut self.ay, &mut self.az, &mut self.drho],
            scratch_u32: self.listless.as_mut().map(|ll| &mut ll.nonempty_cells),
        })
    }

    /// Mark cell bounds, compact non-empty cell keys, and pack step-start cell-relative `float4` working arrays
    /// (M1-115 Tier-1 Step 2; no-op when `listless_float4` is false). When `save_step_start` is true and the pool
    /// uses step-start positions under particle shifting, also writes `(x0_out, y0_out, z0_out)` from already-loaded
    /// registers (M1-115 Priority #3, Fusion 3A).
    fn launch_listless_bounds_and_pack(&mut self, gpu: &Gpu, save_step_start: bool) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        let s = &gpu.stream;
        s.memset_zeros(&mut ll.n_nonempty)?;
        let [ox, oy, oz] = self.search.origin;
        let [nx, ny, _] = self.search.dims;
        let p = &self.particles;
        let null: u64 = 0;
        let want_start = save_step_start && self.prm.particle_shifting > 0.0;
        let mut wrote_start = false;
        let start_bufs = if want_start {
            match self.pool.as_mut() {
                Some(pool) => pool.step_start_buffers_mut(gpu)?,
                None => None,
            }
        } else {
            None
        };
        // SAFETY: argument order/types match ps_listless_bounds_and_pack; all fluid/sorted buffers hold >= n_fluid entries.
        unsafe {
            let mut b = s.launch_builder(&ll.f_bounds_pack);
            b.arg(&self.search.sorted_keys).arg(&self.search.sorted_vals).arg(&n)
                .arg(&mut self.search.cell_start).arg(&mut self.search.cell_end)
                .arg(&mut ll.nonempty_cells).arg(&mut ll.n_nonempty)
                .arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz)
                .arg(&self.rho).arg(&self.removed)
                .arg(&ox).arg(&oy).arg(&oz).arg(&self.search.cell).arg(&self.search.cell_z).arg(&self.period_z)
                .arg(&nx).arg(&ny).arg(&self.rho0).arg(&self.d.particle_mass_kg)
                .arg(&mut ll.pos_drho_s).arg(&mut ll.vel_vol_s);
            if let Some([x0, y0, z0]) = start_bufs {
                b.arg(x0).arg(y0).arg(z0);
                wrote_start = true;
            } else {
                b.arg(&null).arg(&null).arg(&null);
            }
            b.launch(cfg(n))?;
        }
        if wrote_start {
            if let Some(pool) = self.pool.as_mut() {
                pool.mark_step_start_saved();
            }
        }
        Ok(())
    }

    /// Refresh density offset and volume in `float4` working arrays after density reset (no-op when `listless_float4` is false).
    fn launch_listless_update_rho(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        // SAFETY: argument order/types match ps_listless_update_rho.
        unsafe {
            let mut b = gpu.stream.launch_builder(&ll.f_update_rho);
            b.arg(&self.search.sorted_vals).arg(&n).arg(&self.rho).arg(&self.removed)
                .arg(&self.rho0).arg(&self.d.particle_mass_kg)
                .arg(&mut ll.pos_drho_s).arg(&mut ll.vel_vol_s);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Fused velocity kick + `vel_vol_s` refresh in sorted order (M1-115 Priority #3, Fusion 3B).
    fn launch_listless_kick_and_update_vel(&mut self, gpu: &Gpu, dt: f64, damp: f64) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        // SAFETY: argument order/types match ps_listless_kick_and_update_vel; all buffers hold >= n_fluid entries.
        unsafe {
            let mut b = gpu.stream.launch_builder(&ll.f_kick_update_vel);
            b.arg(&self.search.sorted_vals).arg(&n)
                .arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                .arg(&self.ax).arg(&self.ay).arg(&self.az)
                .arg(&dt).arg(&damp).arg(&mut ll.vel_vol_s);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Refresh velocities in `vel_vol_s` after kick (no-op when `listless_float4` is false).
    #[allow(dead_code)]
    fn launch_listless_update_vel(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        // SAFETY: argument order/types match ps_listless_update_vel.
        unsafe {
            let mut b = gpu.stream.launch_builder(&ll.f_update_vel);
            b.arg(&self.search.sorted_vals).arg(&n).arg(&self.vx).arg(&self.vy).arg(&self.vz)
                .arg(&mut ll.vel_vol_s);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Re-pack post-drift positions and rho/removed relative to step-start cell origins without re-sorting
    /// (Mandatory Guardrail 2; no-op when `listless_float4` is false).
    fn launch_listless_repack_pos(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        let [ox, oy, oz] = self.search.origin;
        let [nx, ny, _] = self.search.dims;
        let p = &self.particles;
        // SAFETY: argument order/types match ps_listless_repack_pos.
        unsafe {
            let mut b = gpu.stream.launch_builder(&ll.f_repack_pos);
            b.arg(&self.search.sorted_keys).arg(&self.search.sorted_vals).arg(&n)
                .arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&self.removed)
                .arg(&ox).arg(&oy).arg(&oz).arg(&self.search.cell).arg(&self.search.cell_z).arg(&self.period_z)
                .arg(&nx).arg(&ny).arg(&self.rho0).arg(&self.d.particle_mass_kg)
                .arg(&mut ll.pos_drho_s).arg(&mut ll.vel_vol_s);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Rates from the current state and neighbour lists; on load steps with several bodies also the per-body
    /// split. If its shared-contact list was too short the list grows and the launch repeats (the rates kernel
    /// reads no buffer it writes).
    fn launch_rates(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        if !self.record_loads || self.body_split.is_none() {
            self.launch_rates_once(gpu, RatesPass::All)?;
            self.timers.mark(&gpu.stream, Stage::FluidRates)?;
            return self.launch_map_rates(gpu, RatesPass::All);
        }
        let s = &gpu.stream;
        loop {
            s.memset_zeros(&mut self.body_split.as_mut().expect("body split").count)?;
            self.launch_rates_once(gpu, RatesPass::ByBody)?;
            self.timers.mark(s, Stage::FluidRates)?;
            self.launch_map_rates(gpu, RatesPass::ByBody)?;
            let b = self.body_split.as_mut().expect("body split");
            b.used = s.clone_dtoh(&b.count)?[0] as usize;
            self.timers.mark(s, Stage::FluidRates)?;
            if b.used <= b.cap { return Ok(()); }
            let cap = b.used + b.used / 4;
            (b.key, b.load, b.cap) = (s.alloc_zeros(2 * cap)?, s.alloc_zeros(6 * cap)?, cap);
        }
    }

    /// Pose of a wall map at the start of the step: rotation, origin and angular velocity of its body.
    fn map_pose(&self, map: &WallMap) -> ([[f64; 3]; 3], [f64; 3], [f64; 3]) { self.map_pose_at(map, self.time_s) }

    fn map_pose_at(&self, map: &WallMap, t: f64) -> ([[f64; 3]; 3], [f64; 3], [f64; 3]) {
        match map.group {
            0 => ([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [0.0; 3], [0.0; 3]),
            g => {
                let b = &self.bodies[g as usize - 1];
                (b.rotation_matrix_with_start_angle(t, map.start_angle_rad), b.origin_m, b.angular_velocity(t))
            }
        }
    }

    fn map_ptr<'a>(data: &'a MapData, s: &'a std::sync::Arc<cudarc::driver::CudaStream>) -> (u64, cudarc::driver::SyncOnDrop<'a>) {
        match data {
            MapData::Single(v) => v.device_ptr(s),
            MapData::Half(v) => v.device_ptr(s),
        }
    }

    fn build_body_f32(&self, map: &WallMap, map_ptr: u64, reach: &DeviceReach, reach_ptr: u64, central_ptr: u64, t: f64) -> WallMapBodyF32 {
        let (r, o, w) = self.map_pose_at(map, t);
        let al = map.group.checked_sub(1).map_or([0.0; 3], |k| self.bodies[k as usize].angular_acceleration(t));
        let go = self.search.origin;
        let prm = &self.prm;
        WallMapBodyF32 {
            map: map_ptr,
            reach_bits: reach_ptr,
            central: central_ptr,
            nx: map.dims[0], ny: map.dims[1], nz: map.dims[2],
            bnx: reach.dims[0], bny: reach.dims[1], bnz: reach.dims[2],
            bshift: reach.shift, group: map.group,
            rel_ox: (go[0] - o[0]) as f32, rel_oy: (go[1] - o[1]) as f32, rel_oz: (go[2] - o[2]) as f32,
            mox: (o[0] - map.origin[0]) as f32, moy: (o[1] - map.origin[1]) as f32, moz: (o[2] - map.origin[2]) as f32,
            inv_step: (1.0 / map.step) as f32, dp: map.spacing as f32, inv_dp: (1.0 / map.spacing) as f32,
            dp_over_step: (map.spacing / map.step) as f32,
            r00: r[0][0] as f32, r01: r[0][1] as f32, r02: r[0][2] as f32,
            r10: r[1][0] as f32, r11: r[1][1] as f32, r12: r[1][2] as f32,
            r20: r[2][0] as f32, r21: r[2][1] as f32, r22: r[2][2] as f32,
            wx: w[0] as f32, wy: w[1] as f32, wz: w[2] as f32,
            alx: al[0] as f32, aly: al[1] as f32, alz: al[2] as f32,
            wall_vnear: (prm.wall_density_ghost_within_spacings * map.spacing) as f32,
            wall_vramp: (prm.wall_density_ghost_ramp_spacings * map.spacing) as f32,
            wall_bar_r: (prm.wall_barrier_spacings * map.spacing) as f32,
            pad0: 0.0, pad1: 0.0,
        }
    }

    fn build_guard_body_f64(&self, map: &WallMap, map_ptr: u64, t: f64) -> WallMapGuardBody {
        let (r, o, w) = self.map_pose_at(map, t);
        WallMapGuardBody {
            map: map_ptr,
            ox: o[0], oy: o[1], oz: o[2],
            mx: map.origin[0], my: map.origin[1], mz: map.origin[2],
            step: map.step, dp: map.spacing,
            r00: r[0][0], r01: r[0][1], r02: r[0][2],
            r10: r[1][0], r11: r[1][1], r12: r[1][2],
            r20: r[2][0], r21: r[2][1], r22: r[2][2],
            wx: w[0], wy: w[1], wz: w[2],
            nx: map.dims[0], ny: map.dims[1], nz: map.dims[2], group: map.group,
        }
    }

    fn build_body_sparse_f32(&self, map: &WallMap, map_ptr: u64, reach: &DeviceReach, reach_ptr: u64, central_ptr: u64, bt_ptr: u64, t: f64) -> WallMapBodySparseF32 {
        let b = self.build_body_f32(map, map_ptr, reach, reach_ptr, central_ptr, t);
        let meta = map.sparse_meta.expect("sparse_meta");
        WallMapBodySparseF32 {
            map: b.map, reach_bits: b.reach_bits, central: b.central, block_table: bt_ptr,
            nx: b.nx, ny: b.ny, nz: b.nz, tnx: meta.brick_dims[0], tny: meta.brick_dims[1],
            bnx: b.bnx, bny: b.bny, bnz: b.bnz, bshift: b.bshift, group: b.group,
            rel_ox: b.rel_ox, rel_oy: b.rel_oy, rel_oz: b.rel_oz,
            mox: b.mox, moy: b.moy, moz: b.moz,
            inv_step: b.inv_step, dp: b.dp, inv_dp: b.inv_dp, dp_over_step: b.dp_over_step,
            r00: b.r00, r01: b.r01, r02: b.r02,
            r10: b.r10, r11: b.r11, r12: b.r12,
            r20: b.r20, r21: b.r21, r22: b.r22,
            wx: b.wx, wy: b.wy, wz: b.wz,
            alx: b.alx, aly: b.aly, alz: b.alz,
            wall_vnear: b.wall_vnear, wall_vramp: b.wall_vramp, wall_bar_r: b.wall_bar_r,
            pad0: 0.0, pad1: 0.0,
        }
    }

    fn build_guard_body_sparse_f64(&self, map: &WallMap, map_ptr: u64, bt_ptr: u64, t: f64) -> WallMapGuardBodySparse {
        let g = self.build_guard_body_f64(map, map_ptr, t);
        let meta = map.sparse_meta.expect("sparse_meta");
        WallMapGuardBodySparse {
            map: g.map, block_table: bt_ptr,
            ox: g.ox, oy: g.oy, oz: g.oz,
            mx: g.mx, my: g.my, mz: g.mz,
            step: g.step, dp: g.dp,
            r00: g.r00, r01: g.r01, r02: g.r02,
            r10: g.r10, r11: g.r11, r12: g.r12,
            r20: g.r20, r21: g.r21, r22: g.r22,
            wx: g.wx, wy: g.wy, wz: g.wz,
            nx: g.nx, ny: g.ny, nz: g.nz, group: g.group,
            tnx: meta.brick_dims[0], tny: meta.brick_dims[1],
        }
    }

    /// What the walls without wall particles add to the rates just computed (`ps_wall_map_rates`, M1-080): one launch per body; none without the option.
    fn launch_map_rates(&mut self, gpu: &Gpu, pass: RatesPass) -> Result<(), DynErr> {
        let Some(m) = &self.wall_maps else { return Ok(()) };
        if let Some(fast) = &m.fast {
            let ll = self.listless.as_ref().expect("wall_map_fast_f32 requires listless_float4");
            let s = &gpu.stream;
            let (n, prm) = (self.n_fluid, &self.prm);
            let [grid_nx, grid_ny, _] = self.search.dims;
            let [grid_ox, grid_oy, grid_oz] = self.search.origin;
            let (cell_d, cell_z_d) = (self.search.cell, self.search.cell_z);
            let (cell_f, cell_z_f) = (cell_d as f32, cell_z_d as f32);
            let [gx_d, gy_d, gz_d] = self.gravity;
            let (gx_f, gy_f, gz_f) = (gx_d as f32, gy_d as f32, gz_d as f32);
            let reach_f = self.d.support_m as f32;
            let rho0_f = self.rho0 as f32;
            let c0_f = self.d.c0_m_s as f32;
            let inv_c0_f = (1.0 / self.d.c0_m_s) as f32;
            let c02_f = (self.d.c0_m_s * self.d.c0_m_s) as f32;
            let mu_f = prm.viscosity_pa_s as f32;
            let flag = |b: bool| -> i32 { b.into() };
            let (limiter, wall_inward_damping, corner_exact_normal, corner_convex_only, wall_pclamp, pfloor_on, wall_vdens) = (
                flag(prm.riemann_dissipation_limiter), flag(prm.wall_map_inward_damping),
                flag(prm.wall_map_corner_exact_normal), flag(prm.wall_map_corner_convex_only),
                flag(prm.wall_pressure_non_negative), flag(prm.tensile_pressure_floor_pa.is_some()),
                flag(prm.wall_density_prescribed_velocity),
            );
            let pfloor_f = prm.tensile_pressure_floor_pa.unwrap_or(0.0) as f32;
            let wall_vmach_f = prm.wall_density_ghost_impact_mach as f32;
            let wall_bar_k_f = prm.wall_barrier_stiffness as f32;
            let wall_bar_p = prm.wall_barrier_exponent as i32;
            let wall_bar_damp_f = prm.wall_barrier_damping as f32;
            let floor_below_f = prm.no_suction_below_kernel_sum as f32;
            let pinch_relief = flag(prm.wall_map_pinch_relief);
            let by_body = flag(pass == RatesPass::ByBody);
            let n_maps = m.maps.len();
            for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                let mut pack = WallMapPackF32 { count: (end - start) as u32, ..Default::default() };
                let mut pack_sparse = WallMapPackSparseF32 { count: (end - start) as u32, ..Default::default() };
                let mut guards = Vec::with_capacity(4 * (end - start));
                for (slot, k) in (start..end).enumerate() {
                    let (mp, g1) = Self::map_ptr(&m.data[k], s);
                    let (rp, g2) = m.reach[k].bits.device_ptr(s);
                    let cp = if let Some(c) = m.central.get(k) {
                        let (p, g3) = c.device_ptr(s);
                        guards.push(g3);
                        p
                    } else { 0u64 };
                    guards.push(g1);
                    guards.push(g2);
                    if prm.wall_map_sparse {
                        let (btp, g4) = m.block_tables[k].device_ptr(s);
                        guards.push(g4);
                        pack_sparse.bodies[slot] = self.build_body_sparse_f32(&m.maps[k], mp, &m.reach[k], rp, cp, btp, self.time_s);
                    } else {
                        pack.bodies[slot] = self.build_body_f32(&m.maps[k], mp, &m.reach[k], rp, cp, self.time_s);
                    }
                }
                if pass == RatesPass::DensityRate {
                    let need_clamp = prm.wall_pressure_non_negative || prm.no_suction_below_kernel_sum > 0.0 || prm.wall_map_pinch_relief;
                    let f = if need_clamp { &fast.f_drho_clamp } else { &fast.f_drho_noclamp };
                    // SAFETY: argument order/types match ps_wall_map_drho_multi_f32_{noclamp,clamp}; guards keep device ptrs valid across launch.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                            .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f);
                        if prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                        b.arg(&gx_f).arg(&gy_f).arg(&gz_f)
                            .arg(&reach_f).arg(&rho0_f).arg(&c0_f).arg(&inv_c0_f).arg(&c02_f)
                            .arg(&wall_pclamp).arg(&pfloor_on).arg(&pfloor_f).arg(&wall_vdens).arg(&wall_vmach_f)
                            .arg(&pinch_relief)
                            .arg(&self.ksum).arg(&floor_below_f)
                            .arg(&mut self.drho);
                        b.launch(cfg(n))?;
                    }
                } else {
                    let write_drho = !prm.density_rate_from_new_velocity;
                    let central = prm.viscosity_form == ViscosityForm::MonaghanCentral;
                    let idx = (write_drho as usize) | ((self.record_loads as usize) << 1) | ((central as usize) << 2);
                    // SAFETY: argument order/types match ps_wall_map_rates_multi_f32_*; guards keep device ptrs valid across launch.
                    unsafe {
                        let mut b = s.launch_builder(&fast.f_rates[idx]);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                            .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f)
                            .arg(&grid_ox).arg(&grid_oy).arg(&grid_oz).arg(&cell_d).arg(&cell_z_d).arg(&self.period_z);
                        if prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                        b.arg(&gx_f).arg(&gy_f).arg(&gz_f)
                            .arg(&reach_f).arg(&self.d.particle_mass_kg).arg(&rho0_f).arg(&c0_f).arg(&inv_c0_f).arg(&c02_f).arg(&mu_f)
                            .arg(&limiter).arg(&wall_inward_damping).arg(&corner_exact_normal).arg(&corner_convex_only)
                            .arg(&wall_pclamp).arg(&pfloor_on).arg(&pfloor_f)
                            .arg(&wall_vdens).arg(&wall_vmach_f).arg(&wall_bar_k_f).arg(&wall_bar_p).arg(&wall_bar_damp_f)
                            .arg(&pinch_relief)
                            .arg(&self.ksum).arg(&floor_below_f).arg(&by_body)
                            .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho).arg(&mut self.wall_load);
                        let (cap, null) = (self.body_split.as_ref().map_or(0, |x| x.cap as u32), 0u64);
                        match self.body_split.as_mut() {
                            Some(x) => { b.arg(&mut x.owner).arg(&cap).arg(&mut x.count).arg(&mut x.key).arg(&mut x.load); }
                            None => { b.arg(&null).arg(&cap).arg(&null).arg(&null).arg(&null); }
                        }
                        b.launch(cfg(n))?;
                    }
                }
                drop(guards);
            }
            self.timers.mark(s, Stage::MapRates)?;
            return Ok(());
        }
        let Some(mut m) = self.wall_maps.take() else { return Ok(()) };
        let (n, p, prm) = (self.n_fluid, &self.particles, &self.prm);
        let flag = |b: bool| -> i32 { b.into() };
        let (limiter, wall_inward_damping, corner_exact_normal, corner_convex_only, clamp, pfloor_on, vdens, pinch_relief) = (flag(prm.riemann_dissipation_limiter), flag(prm.wall_map_inward_damping), flag(prm.wall_map_corner_exact_normal), flag(prm.wall_map_corner_convex_only), flag(prm.wall_pressure_non_negative), flag(prm.tensile_pressure_floor_pa.is_some()), flag(prm.wall_density_prescribed_velocity), flag(prm.wall_map_pinch_relief));
        let pfloor = prm.tensile_pressure_floor_pa.unwrap_or(0.0);
        let (density_only, loads, by_body) = (flag(pass == RatesPass::DensityRate), flag(self.record_loads), flag(pass == RatesPass::ByBody));
        if prm.wall_map_pinch_relief {
            let scratch = m.pinch_scratch.as_mut().expect("pinch_scratch");
            let f_accum = m.f_pinch_accum.as_ref().expect("f_pinch_accum");
            gpu.stream.memset_zeros(scratch)?;
            for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
                let (r, o, w) = self.map_pose(map);
                // SAFETY: argument order/types match ps_wall_map_pinch_accum; scratch holds 8 * n_fluid entries.
                unsafe {
                    let mut b = gpu.stream.launch_builder(f_accum);
                    b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n).arg(data);
                    if let Some(bt) = m.block_tables.get(k) {
                        let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                        b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                    }
                    b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                    for v in r.iter().flatten() { b.arg(v); }
                    b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&w[0]).arg(&w[1]).arg(&w[2]).arg(&mut *scratch);
                    b.launch(cfg(n))?;
                }
            }
        }
        let null_ptr = 0u64;
        for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
            let (r, o, w) = self.map_pose(map);
            let wall_vnear = prm.wall_density_ghost_within_spacings * map.spacing;
            let wall_vramp = prm.wall_density_ghost_ramp_spacings * map.spacing;
            let wall_vmach = prm.wall_density_ghost_impact_mach;
            let wall_bar_r = prm.wall_barrier_spacings * map.spacing;
            let wall_bar_k = prm.wall_barrier_stiffness;
            let wall_bar_p = prm.wall_barrier_exponent as i32;
            let wall_bar_damp = prm.wall_barrier_damping;
            // M1-087: the weight of the liquid beside the wall, p_w = p_i + rho (g - a_w).(y - x).
            let ([gx, gy, gz], al) = (self.gravity, map.group.checked_sub(1).map_or([0.0; 3], |k| self.bodies[k as usize].angular_acceleration(self.time_s)));
            // SAFETY: argument order/types match ps_wall_map_rates; fluid buffers hold >= n_fluid entries, wall_load 12 rows of them, the map FIELDS numbers
            // per node; ksum is read only if floor_below > 0; the split buffers are read and written only with by_body = 1. The kernels of the central
            // viscosity form take one more table, of CENTRAL_FIELDS numbers per node; `central` holds one per map exactly when f_rates is one of them.
            unsafe {
                let mut b = gpu.stream.launch_builder(&m.f_rates);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho).arg(&self.removed).arg(&n).arg(data);
                if let Some(bt) = m.block_tables.get(k) {
                    let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                    b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                }
                b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                for v in r.iter().flatten() { b.arg(v); }
                b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&w[0]).arg(&w[1]).arg(&w[2]).arg(&map.group)
                    .arg(&gx).arg(&gy).arg(&gz).arg(&al[0]).arg(&al[1]).arg(&al[2]).arg(&self.d.support_m).arg(&self.d.particle_mass_kg).arg(&self.rho0).arg(&self.d.c0_m_s).arg(&prm.viscosity_pa_s).arg(&limiter).arg(&wall_inward_damping).arg(&corner_exact_normal).arg(&corner_convex_only).arg(&clamp).arg(&pfloor_on).arg(&pfloor).arg(&vdens).arg(&wall_vnear).arg(&wall_vramp).arg(&wall_vmach).arg(&wall_bar_r).arg(&wall_bar_k).arg(&wall_bar_p).arg(&wall_bar_damp)
                    .arg(&pinch_relief);
                match m.pinch_scratch.as_ref() {
                    Some(sc) => { b.arg(sc); }
                    None => { b.arg(&null_ptr); }
                }
                b.arg(&self.ksum).arg(&prm.no_suction_below_kernel_sum).arg(&density_only).arg(&loads).arg(&by_body)
                    .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho).arg(&mut self.wall_load);
                let (cap, null) = (self.body_split.as_ref().map_or(0, |x| x.cap as u32), 0u64);
                match self.body_split.as_mut() {
                    Some(x) => { b.arg(&mut x.owner).arg(&cap).arg(&mut x.count).arg(&mut x.key).arg(&mut x.load); }
                    None => { b.arg(&null).arg(&cap).arg(&null).arg(&null).arg(&null); }
                }
                if let Some(c) = m.central.get(k) { b.arg(c); }
                if let Some(t) = m.reach.get(k) { t.add(&mut b); }
                b.launch(cfg(n))?;
            }
        }
        let writes_drho = pass == RatesPass::DensityRate || !prm.density_rate_from_new_velocity;
        if prm.wall_map_pinch_relief && writes_drho {
            let scratch = m.pinch_scratch.as_ref().expect("pinch_scratch");
            let f_fin = m.f_pinch_drho_finalize.as_ref().expect("f_pinch_drho_finalize");
            // SAFETY: argument order/types match ps_wall_map_pinch_drho_finalize.
            unsafe {
                let mut b = gpu.stream.launch_builder(f_fin);
                b.arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho)
                    .arg(&self.removed).arg(&n)
                    .arg(&self.rho0).arg(&self.d.c0_m_s).arg(scratch).arg(&mut self.drho);
                b.launch(cfg(n))?;
            }
        }
        self.wall_maps = Some(m);
        self.timers.mark(&gpu.stream, Stage::MapRates)?;
        Ok(())
    }

    /// The guard at the maps (`ps_wall_map_guard`, M1-087) on the liquid at the end of the step, one launch per body in its pose there; none without the
    /// option. It runs after the shift and before the collector and the drains, so no plane counts liquid that was in a wall.
    fn launch_map_guard(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(mut m) = self.wall_maps.take() else { return Ok(()) };
        if let Some(g) = m.guard.as_mut() {
            gpu.stream.memset_zeros(&mut g.now)?;
            let (n, dt) = (self.n_fluid, self.d.dt_s);
            let t_end = (self.steps_done + 1) as f64 * dt;
            if let Some(fast) = m.fast.as_mut() {
                let s = &gpu.stream;
                let [grid_ox, grid_oy, grid_oz] = self.search.origin;
                let hit_count = fast.guard_hit_count.as_mut().expect("guard_hit_count");
                let hit_indices = fast.guard_hit_indices.as_mut().expect("guard_hit_indices");
                let n_maps = m.maps.len();
                let push_cfg = LaunchConfig { grid_dim: (16, 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 };
                for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                    let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                    s.memset_zeros(hit_count)?;
                    let mut pack = WallMapPackF32 { count: (end - start) as u32, ..Default::default() };
                    let mut gpack = WallMapGuardPack { count: (end - start) as u32, ..Default::default() };
                    let mut pack_sparse = WallMapPackSparseF32 { count: (end - start) as u32, ..Default::default() };
                    let mut gpack_sparse = WallMapGuardPackSparse { count: (end - start) as u32, ..Default::default() };
                    let mut guards = Vec::with_capacity(3 * (end - start));
                    for (slot, k) in (start..end).enumerate() {
                        let (mp, g1) = Self::map_ptr(&m.data[k], s);
                        let (rp, g2) = m.reach[k].bits.device_ptr(s);
                        guards.push(g1);
                        guards.push(g2);
                        if self.prm.wall_map_sparse {
                            let (btp, g3) = m.block_tables[k].device_ptr(s);
                            guards.push(g3);
                            pack_sparse.bodies[slot] = self.build_body_sparse_f32(&m.maps[k], mp, &m.reach[k], rp, 0u64, btp, t_end);
                            gpack_sparse.bodies[slot] = self.build_guard_body_sparse_f64(&m.maps[k], mp, btp, t_end);
                        } else {
                            pack.bodies[slot] = self.build_body_f32(&m.maps[k], mp, &m.reach[k], rp, 0u64, t_end);
                            gpack.bodies[slot] = self.build_guard_body_f64(&m.maps[k], mp, t_end);
                        }
                    }
                    let p = &mut self.particles;
                    let pinch_relief: i32 = self.prm.wall_map_pinch_relief.into();
                    // SAFETY: argument order/types match ps_wall_map_guard_multi_f32 and ps_wall_map_guard_pushback_f64.
                    unsafe {
                        let mut b = s.launch_builder(&fast.f_guard_multi);
                        b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n)
                            .arg(&grid_ox).arg(&grid_oy).arg(&grid_oz);
                        if self.prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                        b.arg(&PS_GUARD_HIT_CAP).arg(&mut *hit_count).arg(&mut *hit_indices);
                        b.launch(cfg(n))?;
                        let mut pb = s.launch_builder(&fast.f_guard_pushback);
                        pb.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                            .arg(&self.removed).arg(&n);
                        if self.prm.wall_map_sparse { pb.arg(&gpack_sparse); } else { pb.arg(&gpack); }
                        pb.arg(&self.d.particle_mass_kg).arg(&dt).arg(&pinch_relief)
                            .arg(&PS_GUARD_HIT_CAP).arg(&*hit_count).arg(&*hit_indices)
                            .arg(&mut g.totals).arg(&mut g.now).arg(&mut g.touched);
                        pb.launch(push_cfg)?;
                    }
                    drop(guards);
                }
            } else if let Some(f_wedge) = m.f_guard_wedge.as_ref() {
                let s = &gpu.stream;
                let n_maps = m.maps.len();
                for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                    let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                    let mut gpack = WallMapGuardPack { count: (end - start) as u32, ..Default::default() };
                    let mut gpack_sparse = WallMapGuardPackSparse { count: (end - start) as u32, ..Default::default() };
                    let mut guards = Vec::with_capacity(2 * (end - start));
                    for (slot, k) in (start..end).enumerate() {
                        let (mp, g1) = Self::map_ptr(&m.data[k], s);
                        guards.push(g1);
                        if self.prm.wall_map_sparse {
                            let (btp, g2) = m.block_tables[k].device_ptr(s);
                            guards.push(g2);
                            gpack_sparse.bodies[slot] = self.build_guard_body_sparse_f64(&m.maps[k], mp, btp, t_end);
                        } else {
                            gpack.bodies[slot] = self.build_guard_body_f64(&m.maps[k], mp, t_end);
                        }
                    }
                    let p = &mut self.particles;
                    // SAFETY: argument order/types match ps_wall_map_guard_wedge_f64; guards keep map device ptrs valid.
                    unsafe {
                        let mut pb = s.launch_builder(f_wedge);
                        pb.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                            .arg(&self.removed).arg(&n);
                        if self.prm.wall_map_sparse { pb.arg(&gpack_sparse); } else { pb.arg(&gpack); }
                        pb.arg(&self.d.particle_mass_kg).arg(&dt)
                            .arg(&mut g.totals).arg(&mut g.now).arg(&mut g.touched);
                        pb.launch(cfg(n))?;
                    }
                    drop(guards);
                }
            } else {
                for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
                    let (r, o, w) = self.map_pose_at(map, t_end);
                    let p = &mut self.particles;
                    // SAFETY: argument order/types match ps_wall_map_guard; fluid buffers and `touched` hold >= n_fluid entries, the sums 9 and 6 per wall group.
                    unsafe {
                        let mut b = gpu.stream.launch_builder(&g.f);
                        b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz).arg(&self.removed).arg(&n).arg(data);
                        if let Some(bt) = m.block_tables.get(k) {
                            let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                            b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                        }
                        b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                        for v in r.iter().flatten() { b.arg(v); }
                        b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&w[0]).arg(&w[1]).arg(&w[2]).arg(&map.group).arg(&self.d.particle_mass_kg).arg(&dt)
                            .arg(&mut g.totals).arg(&mut g.now).arg(&mut g.touched);
                        if let Some(t) = m.reach.get(k) { t.add(&mut b); }
                        b.launch(cfg(n))?;
                    }
                }
            }
            self.timers.mark(&gpu.stream, Stage::MapGuard)?;
        }
        self.wall_maps = Some(m);
        Ok(())
    }

    /// What the guard did since the start, per wall group; None without it. The device adds in any order, so the last digits may differ between equal runs.
    /// Production caller: [`Solver::wall_map_guard_report`].
    pub fn guard_totals(&self, gpu: &Gpu) -> Result<Option<Vec<GuardTotals>>, DynErr> {
        let Some(g) = self.wall_maps.as_ref().and_then(|m| m.guard.as_ref()) else { return Ok(None) };
        Ok(Some(gpu.stream.clone_dtoh(&g.totals)?.chunks_exact(9).map(|q| GuardTotals { uses: q[0] as u64, impulse_n_s: [q[1], q[2], q[3]],
            moment_origin_nm_s: [q[4], q[5], q[6]], energy_j: q[7], moved_m: q[8] }).collect()))
    }

    /// Sums of the guard and its uses per particle in one list, for a saved state; None without it. Production caller: `scene::run_with`.
    pub fn guard_state(&self, gpu: &Gpu) -> Result<Option<Vec<f64>>, DynErr> {
        let Some(g) = self.wall_maps.as_ref().and_then(|m| m.guard.as_ref()) else { return Ok(None) };
        let mut v = gpu.stream.clone_dtoh(&g.totals)?;
        v.extend(gpu.stream.clone_dtoh(&g.touched)?.into_iter().map(f64::from));
        Ok(Some(v))
    }

    /// Put back what [`Solver::guard_state`] gave. Production caller: `scene::run_with`.
    pub fn restore_guard(&mut self, gpu: &Gpu, state: &[f64]) -> Result<(), DynErr> {
        match self.wall_maps.as_mut().and_then(|m| m.guard.as_mut()) {
            Some(g) if state.len() == g.totals.len() + g.touched.len() => {
                let (sums, uses) = state.split_at(g.totals.len());
                gpu.stream.memcpy_htod(sums, &mut g.totals)?;
                Ok(gpu.stream.memcpy_htod(&uses.iter().map(|v| *v as u32).collect::<Vec<_>>(), &mut g.touched)?)
            }
            _ => Err("saved state: sums of the guard at the wall map do not fit the case".into()),
        }
    }

    /// The guard's block of a run record (M1-087); None without it. Production callers: the run records of scene, couette, dam break and tank.
    pub fn wall_map_guard_report(&self, gpu: &Gpu) -> Result<Option<serde_json::Value>, DynErr> {
        let Some(t) = self.guard_totals(gpu)? else { return Ok(None) };
        let g = self.wall_maps.as_ref().and_then(|m| m.guard.as_ref()).expect("guard");
        let touched = gpu.stream.clone_dtoh(&g.touched)?;
        let uses: u64 = t.iter().map(|q| q.uses).sum();
        Ok(Some(serde_json::json!({
            "definition": "after each step liquid behind the surface of the wall map goes back onto it and loses the part of its velocity relative to the wall that points into it; sums since the start, per wall group (0 = not moving); the force and moment of a step are in the wall loads of that step",
            "totals": t, "uses": uses, "uses_per_step": uses as f64 / self.steps_done.max(1) as f64,
            "share_of_liquid_per_step": uses as f64 / (self.steps_done.max(1) as f64 * self.n_fluid.max(1) as f64),
            "liquid_particles_ever_put_back": touched.iter().take(self.n_fluid as usize).filter(|v| **v > 0).count(),
            "most_uses_of_one_particle": touched.iter().max()})))
    }

    /// S (or direct GPU wall-fixed S_lat when `use_lat`, M1-103/M1-107) and G of all walls at the current positions, bodies as at the start of the step (`ps_wall_map_sums`, M1-080).
    fn launch_map_sums(&mut self, gpu: &Gpu, use_lat: bool) -> Result<(), DynErr> {
        let Some(mut m) = self.wall_maps.take() else { return Ok(()) };
        let (n, p) = (self.n_fluid, &self.particles);
        let (h, alpha) = (self.d.h_m, wendland_alpha(self.d.h_m));
        if let Some(fast) = &m.fast {
            let ll = self.listless.as_ref().expect("wall_map_fast_f32 requires listless_float4");
            let s = &gpu.stream;
            let [grid_nx, grid_ny, _] = self.search.dims;
            let (cell_f, cell_z_f) = (self.search.cell as f32, self.search.cell_z as f32);
            let n_maps = m.maps.len();
            let pinch_relief: i32 = self.prm.wall_map_pinch_relief.into();
            if !use_lat {
                // Multi-body overwrite on first chunk eliminates the 11 MB memset_zeros(&mut m.sums).
                for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                    let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                    let overwrite: i32 = (start == 0).into();
                    let mut pack = WallMapPackF32 { count: (end - start) as u32, ..Default::default() };
                    let mut pack_sparse = WallMapPackSparseF32 { count: (end - start) as u32, ..Default::default() };
                    let mut guards = Vec::with_capacity(3 * (end - start));
                    for (slot, k) in (start..end).enumerate() {
                        let (mp, g1) = Self::map_ptr(&m.data[k], s);
                        let (rp, g2) = m.reach[k].bits.device_ptr(s);
                        guards.push(g1);
                        guards.push(g2);
                        if self.prm.wall_map_sparse {
                            let (btp, g3) = m.block_tables[k].device_ptr(s);
                            guards.push(g3);
                            pack_sparse.bodies[slot] = self.build_body_sparse_f32(&m.maps[k], mp, &m.reach[k], rp, 0u64, btp, self.time_s);
                        } else {
                            pack.bodies[slot] = self.build_body_f32(&m.maps[k], mp, &m.reach[k], rp, 0u64, self.time_s);
                        }
                    }
                    // SAFETY: argument order/types match ps_wall_map_sums_multi_f32.
                    unsafe {
                        let mut b = s.launch_builder(&fast.f_sums_multi);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                            .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f);
                        if self.prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                        b.arg(&overwrite).arg(&pinch_relief).arg(&mut m.sums);
                        b.launch(cfg(n))?;
                    }
                    drop(guards);
                }
            } else {
                let (h_f, inv_h_f, alpha_f) = (h as f32, (1.0 / h) as f32, alpha as f32);
                for k in 0..n_maps {
                    let overwrite: i32 = (k == 0).into();
                    let (mp, g1) = Self::map_ptr(&m.data[k], s);
                    let (rp, g2) = m.reach[k].bits.device_ptr(s);
                    let map = &m.maps[k];
                    let (anc_rel_x, anc_rel_y, anc_rel_z) = (
                        (map.anchor[0] - map.origin[0]) as f32,
                        (map.anchor[1] - map.origin[1]) as f32,
                        (map.anchor[2] - map.origin[2]) as f32,
                    );
                    let (shape_kind, cyl_cx, cyl_cy, cyl_cz, cyl_r, cyl_hl) = map.shape.cylindrical_params();
                    let (cyl_rel_x, cyl_rel_y, cyl_rel_z) = (
                        (cyl_cx - map.origin[0]) as f32,
                        (cyl_cy - map.origin[1]) as f32,
                        (cyl_cz - map.origin[2]) as f32,
                    );
                    let (cyl_r_f, cyl_hl_f) = (cyl_r as f32, cyl_hl as f32);
                    if self.prm.wall_map_sparse {
                        let (btp, g3) = m.block_tables[k].device_ptr(s);
                        let body = self.build_body_sparse_f32(map, mp, &m.reach[k], rp, 0u64, btp, self.time_s);
                        // SAFETY: argument order/types match ps_wall_map_sums_lat_f32 (sparse).
                        unsafe {
                            let mut b = s.launch_builder(&fast.f_sums_lat);
                            b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                                .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f)
                                .arg(&body)
                                .arg(&anc_rel_x).arg(&anc_rel_y).arg(&anc_rel_z)
                                .arg(&h_f).arg(&inv_h_f).arg(&alpha_f)
                                .arg(&shape_kind).arg(&cyl_rel_x).arg(&cyl_rel_y).arg(&cyl_rel_z).arg(&cyl_r_f).arg(&cyl_hl_f)
                                .arg(&overwrite).arg(&pinch_relief).arg(&mut m.sums);
                            b.launch(cfg(n))?;
                        }
                        drop((g1, g2, g3));
                    } else {
                        let body = self.build_body_f32(map, mp, &m.reach[k], rp, 0u64, self.time_s);
                        // SAFETY: argument order/types match ps_wall_map_sums_lat_f32.
                        unsafe {
                            let mut b = s.launch_builder(&fast.f_sums_lat);
                            b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                                .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f)
                                .arg(&body)
                                .arg(&anc_rel_x).arg(&anc_rel_y).arg(&anc_rel_z)
                                .arg(&h_f).arg(&inv_h_f).arg(&alpha_f)
                                .arg(&shape_kind).arg(&cyl_rel_x).arg(&cyl_rel_y).arg(&cyl_rel_z).arg(&cyl_r_f).arg(&cyl_hl_f)
                                .arg(&overwrite).arg(&pinch_relief).arg(&mut m.sums);
                            b.launch(cfg(n))?;
                        }
                        drop((g1, g2));
                    }
                }
            }
            self.wall_maps = Some(m);
            return Ok(());
        }
        gpu.stream.memset_zeros(&mut m.sums)?;
        let use_lat: i32 = use_lat.into();
        let pinch_relief: i32 = self.prm.wall_map_pinch_relief.into();
        for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
            let (r, o, _) = self.map_pose(map);
            let (shape_kind, cyl_cx, cyl_cy, cyl_cz, cyl_r, cyl_hl) = map.shape.cylindrical_params();
            // SAFETY: argument order/types match ps_wall_map_sums; the callers run only with an option that sizes `sums` to 4 (or 5) n_fluid.
            unsafe {
                let mut b = gpu.stream.launch_builder(&m.f_sums);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n).arg(data);
                if let Some(bt) = m.block_tables.get(k) {
                    let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                    b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                }
                b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                for v in r.iter().flatten() { b.arg(v); }
                b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&use_lat)
                    .arg(&map.anchor[0]).arg(&map.anchor[1]).arg(&map.anchor[2]).arg(&h).arg(&alpha)
                    .arg(&shape_kind).arg(&cyl_cx).arg(&cyl_cy).arg(&cyl_cz).arg(&cyl_r).arg(&cyl_hl)
                    .arg(&pinch_relief).arg(&mut m.sums);
                if let Some(t) = m.reach.get(k) { t.add(&mut b); }
                b.launch(cfg(n))?;
            }
        }
        self.wall_maps = Some(m);
        Ok(())
    }

    /// The exact-wall maps of this run for its record (M1-080); None without the option. Production callers: the run records of scene, couette, dam break and tank.
    pub fn wall_map_report(&self) -> Option<serde_json::Value> {
        let mut v = self.wall_map_sizes()?;
        if self.prm.wall_map_sparse {
            let m = self.wall_maps.as_ref()?;
            let mut total_data = 0u64;
            let mut total_table = 0u64;
            let mut total_dense_eq = 0u64;
            for (k, entry) in v["maps"].as_array_mut()?.iter_mut().enumerate() {
                let meta = m.maps[k].sparse_meta.expect("sparse_meta");
                let data_bytes = m.data[k].bytes();
                let table_bytes = meta.table_bytes;
                let dense_eq_bytes = m.maps[k].dims.iter().map(|d| *d as u64).product::<u64>()
                    * crate::wall_map::FIELDS as u64
                    * if self.prm.wall_map_half { 2 } else { 4 };
                let total = data_bytes + table_bytes;
                total_data += data_bytes;
                total_table += table_bytes;
                total_dense_eq += dense_eq_bytes;
                entry["bytes"] = total.into();
                entry["sparse"] = serde_json::json!({
                    "brick_edge": crate::wall_map::sparse::BRICK_EDGE,
                    "brick_dims": meta.brick_dims,
                    "allocated_bricks": meta.allocated_bricks,
                    "active_bricks": meta.active_bricks,
                    "total_bricks": meta.total_bricks,
                    "table_bytes": table_bytes,
                    "data_bytes": data_bytes,
                    "dense_equivalent_bytes": dense_eq_bytes,
                    "compression_ratio": if total > 0 { dense_eq_bytes as f64 / total as f64 } else { 1.0 },
                });
            }
            let total_sparse = total_data + total_table;
            v["bytes"] = total_sparse.into();
            v["sparse"] = serde_json::json!({
                "brick_edge": crate::wall_map::sparse::BRICK_EDGE,
                "table_bytes": total_table,
                "data_bytes": total_data,
                "dense_equivalent_bytes": total_dense_eq,
                "compression_ratio": if total_sparse > 0 { total_dense_eq as f64 / total_sparse as f64 } else { 1.0 },
                "bound_bricks_per_body": crate::wall_map::sparse::MAX_SPARSE_BRICKS,
            });
            if self.prm.wall_map_half {
                v["stored_as"] = "IEEE half floats, rounded to nearest even (M1-115)".into();
            }
            return Some(v);
        }
        if self.prm.wall_map_half { // the bytes that lie on the device
            let bytes: Vec<u64> = self.wall_maps.as_ref()?.data.iter().map(MapData::bytes).collect();
            for (map, b) in v["maps"].as_array_mut()?.iter_mut().zip(&bytes) { map["bytes"] = (*b).into(); }
            v["bytes"] = bytes.iter().sum::<u64>().into();
            v["stored_as"] = "IEEE half floats, rounded to nearest even (M1-115)".into();
        }
        Some(v)
    }

    /// The record of the maps in single precision; [`Solver::wall_map_report`] puts the sizes of half floats in.
    fn wall_map_sizes(&self) -> Option<serde_json::Value> {
        let m = self.wall_maps.as_ref()?;
        let bytes = |m: &WallMap| m.dims.iter().map(|d| *d as u64).product::<u64>() * crate::wall_map::FIELDS as u64 * 4;
        let mut v = serde_json::json!({"model": crate::wall_map::WALL_MODEL, "maps": m.maps.iter().map(|m| serde_json::json!({"wall_group": m.group, "nodes": m.dims, "node_distance_m": m.step, "bytes": bytes(m)})).collect::<Vec<_>>(),
            "bytes": m.maps.iter().map(bytes).sum::<u64>(), "bytes_per_liquid_particle_for_sums": if m.sums.len() > 1 { 32 } else { 0 }, "bound_nodes_per_body": crate::wall_map::MAX_MAP_NODES});
        // Only with the option: without it a record is as before.
        if !m.reach.is_empty() {
            v["reach_test"] = serde_json::json!({"definition": "reads of a map that cannot change any number are skipped (M1-115); one byte per block of cells",
                "cells_per_block_edge": m.reach.iter().map(|t| 1u32 << t.shift).max(), "bytes": m.reach.iter().map(|t| t.bits.len() as u64).sum::<u64>()});
        }
        if !m.central.is_empty() {
            v["central_viscosity"] = serde_json::json!({"viscosity_form": self.prm.viscosity_form, "definition": "friction of the wall -(20 mu/rho) K (u - v_w), K = integral of |W'|/r e e over the wall, in place of the mirror friction of the model text; its moment is taken at the particle (M1-118)",
                "numbers_per_node": crate::wall_map::CENTRAL_FIELDS, "bytes": m.central.iter().map(|c| c.num_bytes() as u64).sum::<u64>()});
        }
        Some(v)
    }

    /// No-penetration correction of the accelerations just computed (M1-069; no launch without the option).
    fn launch_no_penetration(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(totals) = self.no_pen.as_mut() else { return Ok(()) };
        let (n, p, dp, max_nb) = (self.n_fluid, &self.particles, self.d.wall_volume_m3.cbrt(), self.search.max_neighbours);
        let pooled: i32 = self.search.pool_entries().is_some().into();
        // SAFETY: argument order/types match ps_wall_no_penetration; fluid buffers hold >= n_fluid entries, wall buffers n_wall, `totals` 8 per wall group.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_no_pen);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&n)
                .arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb).arg(&self.period_z)
                .arg(&dp).arg(&self.d.dt_s).arg(&self.d.particle_mass_kg).arg(&self.wvx).arg(&self.wvy).arg(&self.wvz).arg(&self.wall_group)
                .arg(&self.wnx).arg(&self.wny).arg(&self.wnz).arg(&self.wdepth).arg(&self.removed)
                .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(totals);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Sums of the no-penetration correction since the start: [stationary walls, body 0, body 1, ..]; None without the option. The device adds in
    /// any order, so the last digits may differ between two equal runs. Production callers: the run records of scene, dam break and tank.
    pub fn no_penetration_totals(&self, gpu: &Gpu) -> Result<Option<Vec<NoPenetrationTotals>>, DynErr> {
        Ok(self.no_penetration_sums(gpu)?.map(|t| t.chunks_exact(8).map(|q| NoPenetrationTotals { corrections: q[0] as u64, impulse_n_s: [q[1], q[2], q[3]],
            moment_origin_nm_s: [q[4], q[5], q[6]], energy_j: q[7] }).collect()))
    }

    /// The same sums as they lie on the device, 8 numbers per wall group. Production caller: `scene::run_with`.
    pub fn no_penetration_sums(&self, gpu: &Gpu) -> Result<Option<Vec<f64>>, DynErr> { Ok(self.no_pen.as_ref().map(|t| gpu.stream.clone_dtoh(t)).transpose()?) }

    /// Put back the sums of a saved run (8 numbers per wall group). Production caller: `scene::run_with`.
    pub fn restore_no_penetration(&mut self, gpu: &Gpu, sums: &[f64]) -> Result<(), DynErr> {
        match self.no_pen.as_mut() {
            Some(t) if t.len() == sums.len() => Ok(gpu.stream.memcpy_htod(sums, t)?),
            _ => Err("saved state: sums of the no-penetration correction do not fit the case".into()),
        }
    }

    /// Shepard ghost velocities of the wall particles from the current fluid velocities (no launch under the other rules).
    fn launch_ghost_velocity(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let (n, nw) = (self.n_fluid, self.n_wall());
        if self.prm.wall_velocity != WallVelocity::Shepard || nw == 0 { return Ok(()); }
        let (h, alpha) = (self.d.h_m, wendland_alpha(self.d.h_m));
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let p = &self.particles;
        // SAFETY: argument order/types match ps_wall_ghost_velocity; lists cover all n_fluid + n_wall ids.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_ghost);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&n).arg(&nw)
                .arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb).arg(&h).arg(&alpha).arg(&self.period_z)
                .arg(&self.wvx).arg(&self.wvy).arg(&self.wvz).arg(&mut self.gvx).arg(&mut self.gvy).arg(&mut self.gvz);
            b.launch(cfg(nw))?;
        }
        Ok(())
    }

    /// G (3) and global-frame R T R^T (6) of all wall maps at the current positions (`ps_wall_map_surface_sums`, M1-096).
    fn launch_map_surface_sums(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(mut m) = self.wall_maps.take() else { return Ok(()) };
        gpu.stream.memset_zeros(&mut m.surface_sums)?;
        let (n, p) = (self.n_fluid, &self.particles);
        for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
            let (r, o, _) = self.map_pose(map);
            // SAFETY: argument order/types match ps_wall_map_surface_sums; caller runs only when density_reset_two_sided sizes surface_sums to 9 n_fluid.
            unsafe {
                let mut b = gpu.stream.launch_builder(&m.f_surface_sums);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n).arg(data);
                if let Some(bt) = m.block_tables.get(k) {
                    let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                    b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                }
                b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                for v in r.iter().flatten() { b.arg(v); }
                b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&mut m.surface_sums);
                if let Some(t) = m.reach.get(k) { t.add(&mut b); }
                b.launch(cfg(n))?;
            }
        }
        self.wall_maps = Some(m);
        Ok(())
    }

    /// Density reset of the active liquid from the current positions and neighbour lists, in place (`ps_density_reset`, M1-064;
    /// Marrone-gated two-sided form `ps_density_reset_two_sided`, M1-096).
    fn launch_density_reset(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        if !self.prm.density_reset_two_sided {
            return self.launch_lattice_sum(gpu, true);
        }
        // 1. Kernel sum over rest S into ksum (fluid + wall particles or exact_wall_map).
        self.launch_lattice_sum(gpu, false)?;
        // 2. Marrone et al. (2010) free-surface flags into self.surface.
        let n = self.n_fluid;
        let (h, m, vw) = (self.d.h_m, self.d.particle_mass_kg, self.d.wall_volume_m3);
        let (alpha, scan) = (wendland_alpha(h), SURFACE_SCAN * vw.cbrt());
        if self.listless.is_some() {
            self.launch_map_surface_sums(gpu)?;
            let ll = self.listless.as_ref().expect("listless");
            let maps = self.wall_maps.as_ref().expect("wall maps");
            let [nx, ny, nz] = self.search.dims;
            let cell_f = self.search.cell as f32;
            let cell_z_f = self.search.cell_z as f32;
            let periodic_z: i32 = (self.period_z > 0.0).into();
            let hf = h as f32;
            let inv_h = (1.0 / h) as f32;
            let dw_over_r_coef = (-5.0 * alpha / (h * h)) as f32;
            let lam_lo = SURFACE_LAMBDA_LO as f32;
            let lam_hi = SURFACE_LAMBDA_HI as f32;
            let scan_f = scan as f32;
            let wcfg = ll_warp_cfg(n, self.search.dims);
            // SAFETY: argument order/types match ps_listless_surface_flags_map_f32.
            unsafe {
                let mut b = gpu.stream.launch_builder(&ll.f_surface_map);
                b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                    .arg(&self.search.cell_start).arg(&self.search.cell_end)
                    .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                    .arg(&n).arg(&nx).arg(&ny).arg(&nz)
                    .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                    .arg(&hf).arg(&inv_h).arg(&dw_over_r_coef)
                    .arg(&lam_lo).arg(&lam_hi).arg(&scan_f)
                    .arg(&maps.surface_sums).arg(&mut self.surface);
                b.launch(wcfg)?;
            }
            let rho_min = match self.prm.tensile_pressure_floor_pa {
                Some(floor) => eos_density(floor, self.rho0, self.d.c0_m_s),
                None => 0.0,
            };
            let relaxation = self.prm.density_reset_relaxation;
            let below_ksum = self.prm.density_reset_two_sided_below_ksum;
            // SAFETY: argument order/types match ps_listless_density_reset_two_sided.
            unsafe {
                let mut b = gpu.stream.launch_builder(&ll.f_reset_two_sided);
                b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                    .arg(&self.search.cell_start).arg(&self.search.cell_end)
                    .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                    .arg(&nx).arg(&ny).arg(&nz)
                    .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                    .arg(&hf).arg(&self.rho0).arg(&rho_min).arg(&relaxation).arg(&below_ksum)
                    .arg(&self.surface).arg(&self.ksum).arg(&mut self.rho);
                b.launch(wcfg)?;
            }
            return Ok(());
        }
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        if self.wall_maps.is_some() {
            self.launch_map_surface_sums(gpu)?;
            let maps = self.wall_maps.as_ref().expect("wall maps");
            let p = &self.particles;
            // SAFETY: argument order/types match ps_surface_flags_map; rho, removed, surface hold n_fluid entries, surface_sums 9 n_fluid.
            unsafe {
                let mut b = gpu.stream.launch_builder(&self.f_surface_map);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                    .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&self.period_z).arg(&SURFACE_LAMBDA_LO).arg(&SURFACE_LAMBDA_HI).arg(&scan).arg(&self.removed).arg(&mut self.surface)
                    .arg(&maps.surface_sums);
                b.launch(cfg(n))?;
            }
        } else {
            let p = &self.particles;
            // SAFETY: argument order/types match ps_surface_flags; rho, removed, surface hold n_fluid entries, positions and lists cover fluid + wall ids.
            unsafe {
                let mut b = gpu.stream.launch_builder(&self.f_surface);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                    .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&self.period_z).arg(&SURFACE_LAMBDA_LO).arg(&SURFACE_LAMBDA_HI).arg(&scan).arg(&self.removed).arg(&mut self.surface);
                b.launch(cfg(n))?;
            }
        }
        // 3. Two-sided reset outside the Marrone 2h band (clamped at tensile_pressure_floor_pa when set), one-sided inside.
        let rho_min = match self.prm.tensile_pressure_floor_pa {
            Some(floor) => eos_density(floor, self.rho0, self.d.c0_m_s),
            None => 0.0,
        };
        let p = &self.particles;
        let relaxation = self.prm.density_reset_relaxation;
        let below_ksum = self.prm.density_reset_two_sided_below_ksum;
        // SAFETY: argument order/types match ps_density_reset_two_sided; removed, surface, ksum and rho hold n_fluid entries.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_reset_two_sided);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                .arg(&h).arg(&self.period_z).arg(&self.rho0).arg(&rho_min).arg(&relaxation).arg(&below_ksum).arg(&self.removed).arg(&self.surface).arg(&self.ksum).arg(&mut self.rho);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Kernel sums of the active liquid from the current positions and neighbour lists into `ksum` (`ps_kernel_sum`, M1-068; no launch
    /// if `no_suction_below_kernel_sum` is off).
    fn launch_kernel_sum(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        if self.prm.no_suction_below_kernel_sum > 0.0 { self.launch_lattice_sum(gpu, false) } else { Ok(()) }
    }

    /// Surface particles, then the particles on the p_j - p_i form (M1-078), from the positions and densities at the start of the step and its lists (no
    /// launch without `tension_control`).
    fn launch_tension_switch(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        if !self.prm.tension_control { return Ok(()); }
        let n = self.n_fluid;
        let (h, m, vw) = (self.d.h_m, self.d.particle_mass_kg, self.d.wall_volume_m3);
        let (alpha, scan) = (wendland_alpha(h), SURFACE_SCAN * vw.cbrt());
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let p = &self.particles;
        // SAFETY: argument order/types match ps_surface_flags and ps_tension_switch; rho, removed, surface and switched hold n_fluid entries, positions
        // and neighbour lists cover fluid + wall ids.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_surface);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&self.period_z).arg(&SURFACE_LAMBDA_LO).arg(&SURFACE_LAMBDA_HI).arg(&scan).arg(&self.removed).arg(&mut self.surface);
            b.launch(cfg(n))?;
            let mut b = gpu.stream.launch_builder(&self.f_switch);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                .arg(&h).arg(&self.period_z).arg(&self.rho0).arg(&self.removed).arg(&self.surface).arg(&mut self.switched);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Surface particles and particles on the p_j - p_i form the next step would use (verification, tests/tension_control.rs): rebuilds the neighbour lists.
    /// No time advance.
    pub fn tension_preview(&mut self, gpu: &Gpu) -> Result<(Vec<bool>, Vec<bool>), DynErr> {
        if !self.prm.tension_control { return Err("no flags without tension_control".into()); }
        self.search.update(gpu, &self.particles)?;
        self.launch_tension_switch(gpu)?;
        let get = |b: &CudaSlice<u32>| -> Result<Vec<bool>, DynErr> { Ok(gpu.stream.clone_dtoh(b)?.iter().take(self.n_fluid as usize).map(|f| *f != 0).collect()) };
        Ok((get(&self.surface)?, get(&self.switched)?))
    }

    /// What the tension control did in the last step taken with `record_loads`; None without the option. The device adds in any order, so the last digits may
    /// differ between two equal runs. Production callers: the run records of scene, couette, dam break and tank.
    pub fn tension_totals(&self, gpu: &Gpu) -> Result<Option<TensionTotals>, DynErr> {
        if !self.prm.tension_control { return Ok(None); }
        let t = gpu.stream.clone_dtoh(&self.tension)?;
        let load = |k: usize| WallLoad { force_n: [t[k], t[k + 1], t[k + 2]], moment_origin_nm: [t[k + 3], t[k + 4], t[k + 5]] };
        Ok(Some(TensionTotals { switched: t[0] as u64, oil_pairs_net: load(1), walls: [load(7), load(13)], oil_pairs_size_n: t[19] }))
    }

    /// The kernel sum over its lattice value, as a density into `rho` (`reset`) or as it is into `ksum`.
    fn launch_lattice_sum(&mut self, gpu: &Gpu, reset: bool) -> Result<(), DynErr> {
        self.launch_lattice_sum_with_lat(gpu, reset, self.prm.wall_map_ksum_lattice)
    }

    fn launch_lattice_sum_with_lat(&mut self, gpu: &Gpu, reset: bool, use_lat: bool) -> Result<(), DynErr> {
        let n = self.n_fluid;
        let (h, m, rho0) = (self.d.h_m, self.d.particle_mass_kg, self.rho0);
        let (alpha, sigma0, wall_weight) = (wendland_alpha(h), lattice_number_density((m / rho0).cbrt(), h), self.d.wall_volume_m3 * rho0 / m);
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let p = &self.particles;
        let with_map = self.wall_maps.is_some();
        let (f, out) = if reset && !with_map { (&self.f_reset, &mut self.rho) } else { (&self.f_sum, &mut self.ksum) };
        let relaxation = self.prm.density_reset_relaxation;
        if let Some(ll) = &self.listless {
            let [nx, ny, nz] = self.search.dims;
            let cell_f = self.search.cell as f32;
            let cell_z_f = self.search.cell_z as f32;
            let periodic_z: i32 = (self.period_z > 0.0).into();
            let hf = h as f32;
            let inv_h = (1.0 / h) as f32;
            let alpha_over_sigma0 = alpha / sigma0;
            let wcfg = ll_warp_cfg(n, self.search.dims);
            // SAFETY: argument order/types match ps_listless_ksum_f32.
            unsafe {
                let mut b = gpu.stream.launch_builder(&ll.f_ksum);
                b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                    .arg(&self.search.cell_start).arg(&self.search.cell_end)
                    .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                    .arg(&nx).arg(&ny).arg(&nz)
                    .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                    .arg(&hf).arg(&inv_h).arg(&alpha_over_sigma0)
                    .arg(&mut self.ksum);
                b.launch(wcfg)?;
            }
        } else {
            // SAFETY: argument order/types match ps_density_reset and ps_kernel_sum, which are the same; rho, ksum (option on) and removed
            // hold n_fluid entries, positions and neighbour lists cover fluid + wall ids.
            unsafe {
                let mut b = gpu.stream.launch_builder(f);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                    .arg(&h).arg(&alpha).arg(&self.period_z).arg(&rho0).arg(&sigma0).arg(&wall_weight).arg(&self.removed).arg(&relaxation).arg(out);
                b.launch(cfg(n))?;
            }
        }
        if with_map { // M1-080: the walls' share from the map; the reset takes the larger of both densities only after that
            self.launch_map_sums(gpu, use_lat)?;
            let maps = self.wall_maps.as_ref().expect("wall maps");
            let (weight, reset, pinch_relief): (f64, i32, i32) = (rho0 / m / sigma0, reset.into(), self.prm.wall_map_pinch_relief.into());
            // SAFETY: argument order/types match ps_wall_map_kernel_sum; ksum and rho hold n_fluid entries, sums 4 (or 5) n_fluid.
            unsafe {
                let mut b = gpu.stream.launch_builder(&maps.f_kernel_sum);
                b.arg(&maps.sums).arg(&self.removed).arg(&n).arg(&weight).arg(&reset).arg(&rho0).arg(&relaxation).arg(&pinch_relief).arg(&mut self.ksum).arg(&mut self.rho);
                b.launch(cfg(n))?;
            }
        }
        if !reset || with_map { self.ksum_valid = true; }
        Ok(())
    }

    /// Densities after a reset of the current state (verification, tests/density_reset.rs): rebuilds the neighbour lists, resets and
    /// reads back. No time advance.
    pub fn density_reset_preview(&mut self, gpu: &Gpu) -> Result<Vec<f64>, DynErr> {
        self.search.update(gpu, &self.particles)?;
        self.launch_listless_bounds_and_pack(gpu, false)?;
        self.launch_density_reset(gpu)?;
        self.launch_listless_update_rho(gpu)?;
        let mut v = gpu.stream.clone_dtoh(&self.rho)?;
        v.truncate(self.n_fluid as usize);
        Ok(v)
    }

    /// Kernel sums over rest the next step would use (verification, tests/floor_by_kernel_sum.rs): rebuilds the neighbour lists, sums and
    /// reads back; zeros if the option is off. No time advance.
    pub fn kernel_sum_preview(&mut self, gpu: &Gpu) -> Result<Vec<f64>, DynErr> {
        self.search.update(gpu, &self.particles)?;
        self.launch_listless_bounds_and_pack(gpu, false)?;
        self.launch_kernel_sum(gpu)?;
        let mut v = gpu.stream.clone_dtoh(&self.ksum)?;
        v.resize(self.n_fluid as usize, 0.0);
        Ok(v)
    }

    /// One launch of the rates kernel (accelerations into ax/ay/az, density rate into drho; [`RatesPass`]).
    fn launch_rates_once(&mut self, gpu: &Gpu, pass: RatesPass) -> Result<(), DynErr> {
        let s = &gpu.stream;
        let n = self.n_fluid;
        if let Some(ll) = &self.listless {
            if self.record_loads && pass != RatesPass::DensityRate {
                s.memset_zeros(&mut self.wall_load)?;
                if let Some(x) = self.body_split.as_mut().filter(|_| pass == RatesPass::ByBody) {
                    s.memset_zeros(&mut x.owner)?;
                }
            }
            let [nx, ny, nz] = self.search.dims;
            let cell_f = self.search.cell as f32;
            let cell_z_f = self.search.cell_z as f32;
            let periodic_z: i32 = (self.period_z > 0.0).into();
            let h = self.d.h_m;
            let alpha = wendland_alpha(h);
            let hf = h as f32;
            let inv_h = (1.0 / h) as f32;
            let dw_coef = (-5.0 * alpha / h) as f32;
            let rho0_f = self.rho0 as f32;
            let c0 = self.d.c0_m_s as f32;
            let inv_c0 = (1.0 / self.d.c0_m_s) as f32;
            let c02 = (self.d.c0_m_s * self.d.c0_m_s) as f32;
            let mu = self.prm.viscosity_pa_s as f32;
            let [gx_d, gy_d, gz_d] = self.gravity;
            let (gx, gy, gz) = (gx_d as f32, gy_d as f32, gz_d as f32);
            let limiter: i32 = self.prm.riemann_dissipation_limiter.into();
            let (beta_low_eff, inv_vcut2_d) = effective_riemann_low_speed_gate(&self.prm, self.gravity, h, self.d.c0_m_s);
            let beta_min = beta_low_eff as f32;
            let inv_vcut2 = inv_vcut2_d as f32;
            let visc_form: i32 = match self.prm.viscosity_form { ViscosityForm::Morris => 0, ViscosityForm::MonaghanCentral => 1 };
            let pfloor_on: i32 = self.prm.tensile_pressure_floor_pa.is_some().into();
            let pfloor = self.prm.tensile_pressure_floor_pa.unwrap_or(0.0) as f32;
            let floor_below = self.prm.no_suction_below_kernel_sum as f32;
            let delta_hc2 = (2.0 * self.prm.density_diffusion_delta * h * self.d.c0_m_s) as f32;
            let rho0_inv_c02 = (self.rho0 / (self.d.c0_m_s * self.d.c0_m_s)) as f32;
            let wcfg = ll_warp_cfg(n, self.search.dims);
            if pass == RatesPass::DensityRate {
                if let Some(slim) = &ll.slim {
                    let nxy = nx * ny;
                    let r2_max = 4.0_f32 * hf * hf;
                    let r2_cull = r2_max * 1.0001_f32;
                    let r_min = 1e-12_f32 * hf;
                    let r2_min = r_min * r_min;
                    let half_inv_h = 0.5_f32 * inv_h;
                    let cw_coef = (5.0 * alpha / (h * h)) as f32;
                    let f = match (delta_hc2 > 0.0, periodic_z != 0) {
                        (false, false) => &slim.f_dr_d0_np,
                        (false, true) => &slim.f_dr_d0_pz,
                        (true, false) => &slim.f_dr_d1_np,
                        (true, true) => &slim.f_dr_d1_pz,
                    };
                    // SAFETY: argument order/types match ps_listless_density_rate_slim_f32_*.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz).arg(&nxy)
                            .arg(&cell_f).arg(&cell_z_f)
                            .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&half_inv_h)
                            .arg(&cw_coef).arg(&rho0_f).arg(&inv_c0).arg(&c02)
                            .arg(&gx).arg(&gy).arg(&gz)
                            .arg(&delta_hc2).arg(&rho0_inv_c02)
                            .arg(&mut self.drho);
                        b.launch(wcfg)?;
                    }
                } else {
                    // SAFETY: argument order/types match ps_listless_density_rate_f32.
                    unsafe {
                        let mut b = s.launch_builder(&ll.f_density_rate);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz)
                            .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                            .arg(&hf).arg(&inv_h).arg(&dw_coef).arg(&rho0_f).arg(&c0).arg(&c02)
                            .arg(&gx).arg(&gy).arg(&gz)
                            .arg(&delta_hc2).arg(&rho0_inv_c02)
                            .arg(&mut self.drho);
                        b.launch(wcfg)?;
                    }
                }
            } else if self.prm.density_rate_from_new_velocity {
                if let Some(slim) = &ll.slim {
                    let r2_max = 4.0_f32 * hf * hf;
                    let r2_cull = r2_max * 1.0001_f32;
                    let r_min = 1e-12_f32 * hf;
                    let r2_min = r_min * r_min;
                    let half_inv_h = 0.5_f32 * inv_h;
                    let dw_over_r_coef = (-5.0 * alpha / (h * h)) as f32;
                    let pfloor_eff = if pfloor_on != 0 { pfloor } else { -1e30_f32 };
                    let pz = periodic_z != 0;
                    let f = if visc_form == 0 && floor_below <= 0.0 {
                        match (inv_vcut2 > 0.0, pz) {
                            (false, false) => &slim.f_rates_m_v0_t0_np,
                            (false, true) => &slim.f_rates_m_v0_t0_pz,
                            (true, false) => &slim.f_rates_m_v1_t0_np,
                            (true, true) => &slim.f_rates_m_v1_t0_pz,
                        }
                    } else if pz {
                        &slim.f_rates_gen_pz
                    } else {
                        &slim.f_rates_gen_np
                    };
                    // SAFETY: argument order/types match ps_listless_rates_nodrho_slim_f32_*.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz)
                            .arg(&cell_f).arg(&cell_z_f)
                            .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&half_inv_h)
                            .arg(&dw_over_r_coef).arg(&rho0_f).arg(&c0).arg(&inv_c0).arg(&c02)
                            .arg(&mu).arg(&gx_d).arg(&gy_d).arg(&gz_d)
                            .arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form).arg(&pfloor_eff)
                            .arg(&self.ksum).arg(&floor_below)
                            .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                        b.launch(wcfg)?;
                    }
                } else {
                    // SAFETY: argument order/types match ps_listless_rates_nodrho_f32.
                    unsafe {
                        let mut b = s.launch_builder(&ll.f_rates_nodrho);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz)
                            .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                            .arg(&hf).arg(&inv_h).arg(&dw_coef).arg(&rho0_f).arg(&c0).arg(&inv_c0).arg(&c02)
                            .arg(&mu).arg(&gx).arg(&gy).arg(&gz)
                            .arg(&gx_d).arg(&gy_d).arg(&gz_d)
                            .arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form).arg(&pfloor_on).arg(&pfloor)
                            .arg(&self.ksum).arg(&floor_below)
                            .arg(&delta_hc2).arg(&rho0_inv_c02)
                            .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho);
                        b.launch(wcfg)?;
                    }
                }
            } else {
                // When density_rate_from_new_velocity == false, cleanly retain ps_listless_rates_f32 from listless.cu.
                // SAFETY: argument order/types match ps_listless_rates_f32.
                unsafe {
                    let mut b = s.launch_builder(&ll.f_rates);
                    b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                        .arg(&self.search.cell_start).arg(&self.search.cell_end)
                        .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                        .arg(&nx).arg(&ny).arg(&nz)
                        .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                        .arg(&hf).arg(&inv_h).arg(&dw_coef).arg(&rho0_f).arg(&c0).arg(&inv_c0).arg(&c02)
                        .arg(&mu).arg(&gx).arg(&gy).arg(&gz)
                        .arg(&gx_d).arg(&gy_d).arg(&gz_d)
                        .arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form).arg(&pfloor_on).arg(&pfloor)
                        .arg(&self.ksum).arg(&floor_below)
                        .arg(&delta_hc2).arg(&rho0_inv_c02)
                        .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho);
                    b.launch(wcfg)?;
                }
            }
            return Ok(());
        }
        let (h, alpha, m, vw, rho0, c0, mu) = (self.d.h_m, wendland_alpha(self.d.h_m), self.d.particle_mass_kg,
            self.d.wall_volume_m3, self.rho0, self.d.c0_m_s, self.prm.viscosity_pa_s);
        let [gx, gy, gz] = self.gravity;
        let wall_accel: i32 = self.prm.wall_acceleration_pressure.into();
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let limiter: i32 = self.prm.riemann_dissipation_limiter.into();
        let (beta_min, inv_vcut2) = effective_riemann_low_speed_gate(&self.prm, self.gravity, h, c0);
        let visc_form: i32 = match self.prm.viscosity_form { ViscosityForm::Morris => 0, ViscosityForm::MonaghanCentral => 1 };
        let loads: i32 = self.record_loads.into();
        let wall_mode: i32 = match self.prm.wall_velocity { WallVelocity::Mirror => 0, WallVelocity::Shepard => 1, WallVelocity::Extrapolated => 2, WallVelocity::MirrorPoint => 1 }; // the profile kernels do not read it
        let d_floor = 0.5 * self.d.wall_volume_m3.cbrt();
        let wall_pmode: i32 = (self.prm.wall_pressure == WallPressure::Adami).into();
        let wall_pclamp: i32 = self.prm.wall_pressure_non_negative.into();
        let pfloor_on: i32 = self.prm.tensile_pressure_floor_pa.is_some().into();
        let pfloor: f64 = self.prm.tensile_pressure_floor_pa.unwrap_or(0.0);
        let wall_vdens: i32 = self.prm.wall_density_prescribed_velocity.into();
        let wall_vnear = self.prm.wall_density_ghost_within_spacings * self.d.wall_volume_m3.cbrt(); // V_w = dp^3
        let wall_dnormal: i32 = self.prm.wall_dissipation_normal_only.into();
        let floor_below = self.prm.no_suction_below_kernel_sum;
        if loads != 0 && self.prm.tension_control && pass != RatesPass::DensityRate { s.memset_zeros(&mut self.tension)?; }
        let p = &self.particles;
        // SAFETY: argument order/types match kernels/wcsph.cu; ksum holds n_fluid entries if floor_below > 0 and is not read otherwise; fluid buffers hold >= n_fluid entries,
        // positions and neighbour lists hold >= count (fluid + wall) entries.
        unsafe {
            let mut b = s.launch_builder(match pass { RatesPass::All => &self.f_rates, RatesPass::ByBody => &self.f_rates_bodies, RatesPass::DensityRate => &self.f_density_rate });
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho)
                .arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&rho0).arg(&c0).arg(&mu).arg(&gx).arg(&gy).arg(&gz).arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form)
                .arg(&self.wvx).arg(&self.wvy).arg(&self.wvz).arg(&self.wall_group)
                .arg(&self.gvx).arg(&self.gvy).arg(&self.gvz).arg(&wall_mode)
                .arg(&self.wnx).arg(&self.wny).arg(&self.wnz).arg(&self.wdepth).arg(&d_floor)
                .arg(&self.period_z).arg(&loads)
                .arg(&wall_accel).arg(&self.wax).arg(&self.way).arg(&self.waz).arg(&self.prm.density_diffusion_delta)
                .arg(&wall_pmode).arg(&wall_pclamp).arg(&self.pw).arg(&pfloor_on).arg(&pfloor).arg(&wall_vdens).arg(&wall_vnear).arg(&wall_dnormal).arg(&self.ksum).arg(&floor_below)
                .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho).arg(&mut self.wall_load);
            let cap;
            if let Some(x) = self.body_split.as_mut().filter(|_| pass == RatesPass::ByBody) {
                cap = u32::try_from(x.cap)?;
                b.arg(&mut x.owner).arg(&cap).arg(&mut x.count).arg(&mut x.key).arg(&mut x.load);
            }
            if self.prm.tension_control && pass != RatesPass::DensityRate { b.arg(&self.switched).arg(&mut self.tension); }
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Put the particles in cell order now, without a step, and build the lists for their new places (verification, tests/gpu_cell_order.rs, M1-115).
    pub fn put_in_cell_order(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        self.search.sort_timed(gpu, &self.particles, None)?;
        self.launch_cell_order(gpu)?;
        self.search.list_timed(gpu, &self.particles, None)?;
        self.launch_listless_bounds_and_pack(gpu, false)
    }

    /// Accelerations the next step would use (verification, tests/gpu_wcsph.rs, M1-017): rebuilds the neighbour
    /// lists, runs the wall pressure (adami) and rates kernels and reads back. No time advance.
    pub fn rates_preview(&mut self, gpu: &Gpu) -> Result<Vec<[f64; 3]>, DynErr> {
        self.search.update(gpu, &self.particles)?;
        self.launch_listless_bounds_and_pack(gpu, false)?;
        self.launch_kernel_sum(gpu)?;
        self.launch_tension_switch(gpu)?;
        if self.prm.wall_pressure == WallPressure::Adami && self.n_wall() > 0 { self.launch_wall_pressure(gpu)?; }
        self.launch_mirror_point(gpu)?;
        self.launch_rates(gpu)?;
        let s = &gpu.stream;
        let (a, b, c) = (s.clone_dtoh(&self.ax)?, s.clone_dtoh(&self.ay)?, s.clone_dtoh(&self.az)?);
        Ok((0..self.n_fluid as usize).map(|i| [a[i], b[i], c[i]]).collect())
    }

    /// Density rates [kg/(m^3 s)] of the last rates launch, after a step those the step applied (verification, tests/gpu_wall_density.rs, M1-047).
    pub fn density_rates(&self, gpu: &Gpu) -> Result<Vec<f64>, DynErr> {
        let mut v = gpu.stream.clone_dtoh(&self.drho)?;
        v.truncate(self.n_fluid as usize);
        Ok(v)
    }

    /// Particle shift of every fluid particle from the current positions, velocities and the last neighbour
    /// lists, into the ax/ay/az buffers (consumed by the integrator already; overwritten by the next rates).
    /// Returns `true` when `apply_shift` was already fused into `ps_wall_map_project_shift_and_apply_multi_f32`.
    fn launch_shift(&mut self, gpu: &Gpu, apply_shift: bool) -> Result<bool, DynErr> {
        self.launch_map_sums(gpu, false)?;
        let s = &gpu.stream;
        if self.wall_maps.is_some() { self.timers.mark(s, Stage::MapSums)?; }
        let n = self.n_fluid;
        let (h, m, vw) = (self.d.h_m, self.d.particle_mass_kg, self.d.wall_volume_m3);
        let alpha = wendland_alpha(h);
        let dp = vw.cbrt();
        let w_dp = wendland(dp, h);
        let max_shift = SHIFT_MAX_FRACTION * dp;
        let dt_shift = (self.prm.shift_interval_steps as f64) * self.d.dt_s;
        let wall_mode: i32 = if self.prm.no_shift_at_walls { 1 } else if self.prm.shift_tangent_at_walls { 2 } else if self.prm.shift_wall_tangent_symmetric { 3 } else { 0 };
        if let Some(ll) = &self.listless {
            let wm = self.wall_maps.as_ref().expect("listless_float4 requires exact_wall_map");
            let [nx, ny, nz] = self.search.dims;
            let cell_f = self.search.cell as f32;
            let cell_z_f = self.search.cell_z as f32;
            let periodic_z: i32 = (self.period_z > 0.0).into();
            let hf = h as f32;
            let inv_h = (1.0 / h) as f32;
            let alpha_f = alpha as f32;
            let dw_over_r_coef = (-5.0 * alpha / (h * h)) as f32;
            let inv_w_dp = (1.0 / w_dp) as f32;
            let wcfg = ll_warp_cfg(n, self.search.dims);
            if let Some(slim) = &ll.slim {
                let r2_max = 4.0_f32 * hf * hf;
                let r2_cull = r2_max * 1.0001_f32;
                let r_min = 1e-12_f32 * hf;
                let r2_min = r_min * r_min;
                let coef_h_dt = self.prm.particle_shifting * h * dt_shift;
                let wn_min = 1e-12 / h;
                let f = if periodic_z != 0 { &slim.f_shift_pz } else { &slim.f_shift_np };
                // SAFETY: argument order/types match ps_listless_shift_map_slim_f32_*.
                unsafe {
                    let mut b = s.launch_builder(f);
                    b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                        .arg(&self.search.cell_start).arg(&self.search.cell_end)
                        .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                        .arg(&n).arg(&nx).arg(&ny).arg(&nz)
                        .arg(&cell_f).arg(&cell_z_f)
                        .arg(&wm.sums)
                        .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&inv_h)
                        .arg(&alpha_f).arg(&dw_over_r_coef).arg(&inv_w_dp)
                        .arg(&coef_h_dt).arg(&wn_min).arg(&SHIFT_SURFACE_LO).arg(&SHIFT_SURFACE_HI).arg(&max_shift).arg(&wall_mode)
                        .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                    b.launch(wcfg)?;
                }
            } else {
                // SAFETY: argument order/types match ps_listless_shift_map_f32.
                unsafe {
                    let mut b = s.launch_builder(&ll.f_shift_map);
                    b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                        .arg(&self.search.cell_start).arg(&self.search.cell_end)
                        .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                        .arg(&n).arg(&nx).arg(&ny).arg(&nz)
                        .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                        .arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&wm.sums)
                        .arg(&h).arg(&hf).arg(&inv_h).arg(&alpha_f).arg(&dw_over_r_coef).arg(&inv_w_dp)
                        .arg(&self.prm.particle_shifting).arg(&dt_shift).arg(&SHIFT_SURFACE_LO).arg(&SHIFT_SURFACE_HI).arg(&max_shift).arg(&wall_mode)
                        .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                    b.launch(wcfg)?;
                }
            }
        } else {
            let max_nb = self.search.max_neighbours;
            let pooled: i32 = self.search.pool_entries().is_some().into();
            let p = &self.particles;
            // SAFETY: argument order/types match ps_particle_shift; fluid buffers hold n_fluid entries, positions and
            // neighbour lists cover fluid + wall ids.
            unsafe {
                let mut b = s.launch_builder(&self.f_shift);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho).arg(&n)
                    .arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb).arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&self.period_z)
                    .arg(&self.prm.particle_shifting).arg(&dt_shift).arg(&w_dp).arg(&SHIFT_SURFACE_LO).arg(&SHIFT_SURFACE_HI).arg(&max_shift).arg(&wall_mode)
                    .arg(&self.removed).arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                if let Some(m) = &self.wall_maps { b.arg(&m.sums); } // ps_particle_shift_map
                b.launch(cfg(n))?;
            }
        }
        self.timers.mark(s, Stage::Shift)?;
        let mut applied = false;
        if self.prm.shift_wall_tangent_exact_normal {
            if let Some(wm) = self.wall_maps.take() {
                let reach_dp = 2.0 * h / dp;
                if let Some(fast) = &wm.fast {
                    let ll = self.listless.as_ref().expect("wall_map_fast_f32 requires listless_float4");
                    let s = &gpu.stream;
                    let [grid_nx, grid_ny, _] = self.search.dims;
                    let (cell_f, cell_z_f) = (self.search.cell as f32, self.search.cell_z as f32);
                    let reach_dp_f = reach_dp as f32;
                    let n_maps = wm.maps.len();
                    for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                        let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                        let do_apply: i32 = (apply_shift && end == n_maps).into();
                        let mut pack = WallMapPackF32 { count: (end - start) as u32, ..Default::default() };
                        let mut pack_sparse = WallMapPackSparseF32 { count: (end - start) as u32, ..Default::default() };
                        let mut guards = Vec::with_capacity(3 * (end - start));
                        for (slot, k) in (start..end).enumerate() {
                            let (mp, g1) = Self::map_ptr(&wm.data[k], s);
                            let (rp, g2) = wm.reach[k].bits.device_ptr(s);
                            guards.push(g1);
                            guards.push(g2);
                            if self.prm.wall_map_sparse {
                                let (btp, g3) = wm.block_tables[k].device_ptr(s);
                                guards.push(g3);
                                pack_sparse.bodies[slot] = self.build_body_sparse_f32(&wm.maps[k], mp, &wm.reach[k], rp, 0u64, btp, self.time_s);
                            } else {
                                pack.bodies[slot] = self.build_body_f32(&wm.maps[k], mp, &wm.reach[k], rp, 0u64, self.time_s);
                            }
                        }
                        let p = &mut self.particles;
                        // SAFETY: argument order/types match ps_wall_map_project_shift_and_apply_multi_f32.
                        unsafe {
                            let mut b = s.launch_builder(&fast.f_project_shift_apply);
                            b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                                .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f);
                            if self.prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                            b.arg(&reach_dp_f)
                                .arg(&do_apply).arg(&self.period_z)
                                .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az)
                                .arg(&mut p.x).arg(&mut p.y).arg(&mut p.z);
                            b.launch(cfg(n))?;
                        }
                        drop(guards);
                    }
                    applied = apply_shift;
                } else {
                    for (k, (map, data)) in wm.maps.iter().zip(&wm.data).enumerate() {
                        let (r, o, _) = self.map_pose(map);
                        let p = &self.particles;
                        // SAFETY: argument order/types match ps_wall_map_project_shift; fluid buffers and ax/ay/az hold n_fluid entries.
                        unsafe {
                            let mut b = gpu.stream.launch_builder(&wm.f_project_shift);
                            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n).arg(data);
                            if let Some(bt) = wm.block_tables.get(k) {
                                let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                                b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                            }
                            b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                            for v in r.iter().flatten() { b.arg(v); }
                            b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&reach_dp).arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                            if let Some(t) = wm.reach.get(k) { t.add(&mut b); }
                            b.launch(cfg(n))?;
                        }
                    }
                }
                self.wall_maps = Some(wm);
                self.timers.mark(s, Stage::ShiftProjection)?;
            }
        }
        Ok(applied)
    }

    /// M1-083: density change from the particle shifts in ax/ay/az, evaluated at the pre-shift positions with
    /// the current neighbour lists (and wall-map sums from `launch_shift`), written to `drho` and added to `rho`.
    fn launch_density_follows_shift(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let form: i32 = match self.prm.density_follows_shift {
            DensityFollowsShift::None => return Ok(()),
            DensityFollowsShift::FirstTerm => 1,
            DensityFollowsShift::BothTerms => 2,
        };
        let s = &gpu.stream;
        let n = self.n_fluid;
        let (h, m, vw) = (self.d.h_m, self.d.particle_mass_kg, self.d.wall_volume_m3);
        let alpha = wendland_alpha(h);
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let p = &self.particles;
        // SAFETY: argument order/types match ps_density_follows_shift[_map]; fluid buffers hold n_fluid entries,
        // ax/ay/az hold the step shifts, drho was consumed by ps_wcsph_integrate.
        unsafe {
            let mut b = s.launch_builder(&self.f_density_shift);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&n)
                .arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&self.period_z).arg(&form)
                .arg(&self.removed).arg(&mut self.drho);
            if let Some(m) = &self.wall_maps { b.arg(&m.sums); } // ps_density_follows_shift_map
            b.launch(cfg(n))?;
            let mut b = s.launch_builder(&self.f_apply_density_shift);
            b.arg(&mut self.rho).arg(&self.drho).arg(&n).arg(&self.removed);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Adami et al. 2012 per-wall pressure (`ps_wall_pressure`, M1-016) from the current state and neighbour lists.
    fn launch_wall_pressure(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let s = &gpu.stream;
        let (n, nw) = (self.n_fluid, self.n_wall());
        let (h, c0, rho0) = (self.d.h_m, self.d.c0_m_s, self.rho0);
        let alpha = wendland_alpha(h);
        let [gx, gy, gz] = self.gravity;
        let wall_accel: i32 = self.prm.wall_acceleration_pressure.into();
        let clamp: i32 = self.prm.wall_pressure_non_negative.into();
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let p = &self.particles;
        // SAFETY: argument order/types match ps_wall_pressure; wall buffers hold n_wall entries, positions and
        // neighbour lists cover fluid + wall ids, rho/removed hold n_fluid.
        unsafe {
            let mut b = s.launch_builder(&self.f_wall_p);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&n).arg(&nw)
                .arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb).arg(&h).arg(&alpha).arg(&self.period_z)
                .arg(&rho0).arg(&c0).arg(&gx).arg(&gy).arg(&gz).arg(&wall_accel).arg(&self.wax).arg(&self.way).arg(&self.waz)
                .arg(&clamp).arg(&self.removed).arg(&mut self.pw);
            b.launch(cfg(nw))?;
        }
        Ok(())
    }

    /// Density and no-slip velocity of the wall particles from their mirror points (`ps_wall_mirror_point`, M1-074), from the state at the start of the
    /// step and the cell grid of its neighbour build. No launch without the profile.
    fn launch_mirror_point(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let (n, nw) = (self.n_fluid, self.n_wall());
        if self.prm.scheme_profile.is_none() || nw == 0 { return Ok(()); }
        let (d, q, p, [gx, gy, gz]) = (&self.d, &self.search, &self.particles, self.gravity);
        let (alpha, dp) = (wendland_alpha(d.h_m), d.wall_volume_m3.cbrt());
        // SAFETY: argument order/types match ps_wall_mirror_point; wall buffers hold n_wall entries, fluid buffers n_fluid, positions both; the cell
        // arrays belong to the build of these positions.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_mirror);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho).arg(&n).arg(&nw)
                .arg(&q.sorted_vals).arg(&q.cell_start).arg(&q.cell_end).arg(&q.origin[0]).arg(&q.origin[1]).arg(&q.origin[2])
                .arg(&q.cell).arg(&q.cell_z).arg(&self.period_z).arg(&q.dims[0]).arg(&q.dims[1]).arg(&q.dims[2])
                .arg(&d.h_m).arg(&alpha).arg(&dp).arg(&d.particle_mass_kg).arg(&self.rho0).arg(&d.c0_m_s).arg(&gx).arg(&gy).arg(&gz)
                .arg(&self.wnx).arg(&self.wny).arg(&self.wnz).arg(&self.wdepth).arg(&self.wvx).arg(&self.wvy).arg(&self.wvz)
                .arg(&self.wax).arg(&self.way).arg(&self.waz).arg(&self.removed)
                .arg(&mut self.pw).arg(&mut self.gvx).arg(&mut self.gvy).arg(&mut self.gvz);
            b.launch(cfg(nw))?;
        }
        Ok(())
    }

    /// (density, no-slip velocity) of every wall particle as the last step or preview used them, density 0 = switched off (verification,
    /// tests/gpu_mirror_point.rs and validation/runs/M1-074).
    pub fn mirror_point_values(&self, gpu: &Gpu) -> Result<Vec<(f64, [f64; 3])>, DynErr> {
        if self.prm.scheme_profile.is_none() { return Err("no mirror points without scheme_profile".into()); }
        let s = &gpu.stream;
        let (r, a, b, c) = (s.clone_dtoh(&self.pw)?, s.clone_dtoh(&self.gvx)?, s.clone_dtoh(&self.gvy)?, s.clone_dtoh(&self.gvz)?);
        Ok((0..self.n_wall() as usize).map(|k| (r[k], [a[k], b[k], c[k]])).collect())
    }

    /// Wall pressures the next step would use in Adami mode (verification, tests/gpu_wcsph.rs): rebuilds the
    /// neighbour lists, runs `ps_wall_pressure` and reads back (index = wall id - n_fluid). No time advance.
    pub fn wall_pressure_preview(&mut self, gpu: &Gpu) -> Result<Vec<f64>, DynErr> {
        self.search.wall_lists = WallLists::FluidOnly(self.n_fluid);
        self.search.update(gpu, &self.particles)?;
        if self.n_wall() == 0 { return Ok(Vec::new()); }
        self.launch_wall_pressure(gpu)?;
        Ok(gpu.stream.clone_dtoh(&self.pw)?)
    }

    /// Shifts the next step would apply to the current state (verification, tests/gpu_wcsph.rs): rebuilds the
    /// neighbour lists, runs `ps_particle_shift` and reads back. Does not move particles or advance time.
    pub fn shift_preview(&mut self, gpu: &Gpu) -> Result<Vec<[f64; 3]>, DynErr> {
        self.search.update(gpu, &self.particles)?;
        self.launch_listless_bounds_and_pack(gpu, false)?;
        self.launch_shift(gpu, false)?;
        let s = &gpu.stream;
        let (a, b, c) = (s.clone_dtoh(&self.ax)?, s.clone_dtoh(&self.ay)?, s.clone_dtoh(&self.az)?);
        Ok((0..self.n_fluid as usize).map(|i| [a[i], b[i], c[i]]).collect())
    }

    /// Overwrite the fluid velocities (verification set-ups).
    pub fn set_velocities(&mut self, gpu: &Gpu, v: &[[f64; 3]]) -> Result<(), DynErr> {
        if v.len() != self.n_fluid as usize { return Err("set_velocities: length must equal n_fluid".into()); }
        let s = &gpu.stream;
        for (k, buf) in [&mut self.vx, &mut self.vy, &mut self.vz].into_iter().enumerate() {
            let col: Vec<f64> = v.iter().map(|u| u[k]).collect();
            s.memcpy_htod(&col, buf)?;
        }
        Ok(())
    }

    /// The state between two steps (M1-063); with `steps_done` and `time_s` it decides every later step. Everything else is rebuilt
    /// in a step before it is read. A buffer that a step reads from the one before must be added here (and, by slot, to [`cell_order::Moved`]), and
    /// [`crate::saved_state::FORMAT`] raised. Production caller: `saved_state`.
    pub fn carried(&mut self) -> Result<Carried<'_>, DynErr> {
        if self.collector.is_some() { return Err("a run with a collector cannot be saved".into()); }
        let p = &mut self.particles;
        Ok(Carried { fluid: [&mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.rho], removed: &mut self.removed,
            max_u2: &mut self.max_u2, non_finite: &mut self.non_finite, first_over: &mut self.first_over, last_umax: &mut self.last_umax, pool: self.pool.as_mut() })
    }

    /// Check the neighbour lists built since the last guard readback, so that no state behind a truncated list is saved (M1-063).
    /// Leaves the figures of the run record as they are. Production caller: `scene::run_with`.
    pub fn check_lists(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let used = self.search.pool_used;
        self.search.check_overflow(gpu)?;
        self.search.pool_used = used;
        Ok(())
    }

    pub fn snapshot(&self, gpu: &Gpu) -> Result<Snapshot, DynErr> {
        let n = self.n_fluid as usize;
        let s = &gpu.stream;
        let all = gpu.read_back(&self.particles)?;
        let (vx, vy, vz, rho) = (s.clone_dtoh(&self.vx)?, s.clone_dtoh(&self.vy)?, s.clone_dtoh(&self.vz)?, s.clone_dtoh(&self.rho)?);
        Ok(Snapshot {
            pos: all[..n].to_vec(),
            vel: (0..n).map(|i| [vx[i], vy[i], vz[i]]).collect(),
            rho: rho[..n].to_vec(),
        })
    }

    /// Device positions, densities and removal flags of the fluid (read-only; M1-012 probes,
    /// [`crate::dam_break`]).
    pub fn fluid_buffers(&self) -> (&DeviceParticles, &CudaSlice<f64>, &CudaSlice<u32>) { (&self.particles, &self.rho, &self.removed) }

    pub fn pressure(&self, rho: f64) -> f64 { eos_pressure(rho, self.rho0, self.d.c0_m_s) }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Neighbours of the origin on a cubic lattice of spacing dp, with an optional hole half-space (y > cut).
    fn lattice_nb(dp: f64, h: f64, offset: [f64; 3], y_cut: f64) -> Vec<([f64; 3], f64)> {
        let mut v = Vec::new();
        for i in -4i32..=4 { for j in -4i32..=4 { for k in -4i32..=4 {
            if (i, j, k) == (0, 0, 0) { continue; }
            let d = [i as f64 * dp - offset[0], j as f64 * dp - offset[1], k as f64 * dp - offset[2]];
            if j as f64 * dp > y_cut { continue; }
            if (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt() < 2.0 * h { v.push((d, dp.powi(3))); }
        }}}
        v
    }

    /// M1-024: the layout a case gets. Absent: pooled up to 256 neighbours, stored above. 0: stored. k: as given.
    #[test]
    fn neighbour_list_layout_default_and_choice() {
        let p = |t: &str| serde_json::from_str::<WcsphParams>(t).unwrap().list_pool_entries();
        assert_eq!(p("{}"), Some(128));
        assert_eq!(p(r#"{"neighbour_pool_entries": null}"#), Some(128));
        assert_eq!(p(r#"{"max_neighbours": 256}"#), Some(128));
        assert_eq!(p(r#"{"max_neighbours": 257}"#), None);
        assert_eq!(p(r#"{"neighbour_pool_entries": 0}"#), None);
        assert_eq!(p(r#"{"max_neighbours": 512, "neighbour_pool_entries": 0}"#), None);
        assert_eq!(p(r#"{"neighbour_pool_entries": 100}"#), Some(100));
        assert_eq!(p(r#"{"max_neighbours": 512, "neighbour_pool_entries": 100}"#), Some(100), "left to the error of the search");
    }

    /// M1-024: the default pool holds a full lattice, a lattice compressed by 1 % in length, and the mean number in a
    /// disordered fluid, each with margin, at every ratio. Counted here by brute force, not with the code's own loop.
    #[test]
    fn default_pool_entries_cover_a_full_fluid_at_other_h_ratios() {
        let count = |r: f64| {
            let m = r.ceil() as i32;
            let mut n = 0u32;
            for i in -m..=m { for j in -m..=m { for k in -m..=m {
                if ((i * i + j * j + k * k) as f64) <= r * r { n += 1; }
            } } }
            n - 1
        };
        assert_eq!(count(3.0), 122);
        assert_eq!(default_pool_entries(1.5), 128);
        for q in 100..=180 {
            let (h, k) = (q as f64 / 100.0, default_pool_entries(q as f64 / 100.0));
            let need = (count(2.0 * h) as f64).max(count(2.0 * h * 1.01) as f64).max(4.0 / 3.0 * PI * (2.0 * h).powi(3));
            assert!(k as f64 > 1.02 * need && (k as f64) <= 1.05 * need, // 5 % less the rounding
                "h_ratio {h}: {k} entries for {need}");
        }
        assert_eq!(default_pool_entries(0.1), 1);
        for h in [3.0, 1e6, f64::INFINITY, f64::NAN, 0.0, -1.0] { assert_eq!(default_pool_entries(h), crate::neighbours::POOLED_MAX_NEIGHBOURS); }
    }

    /// M1-024: every bundled case parses to the layout decision 0011 gives it.
    #[test]
    fn bundled_cases_get_the_decided_layout() {
        use crate::case::CaseFile;
        let root = concat!(env!("CARGO_MANIFEST_DIR"), "/../../cases");
        let mut seen = 0;
        for d in std::fs::read_dir(root).unwrap() { for f in std::fs::read_dir(d.unwrap().path()).unwrap() {
            let f = f.unwrap().path();
            if f.extension().is_none_or(|e| e != "json") { continue; }
            let prm = match CaseFile::parse(&std::fs::read_to_string(&f).unwrap()).unwrap() {
                CaseFile::Scene(c) => c.wcsph, CaseFile::Couette(c) => c.wcsph, CaseFile::DamBreak(c) => c.wcsph,
                CaseFile::TankDrain(c) => c.wcsph, CaseFile::GearSump(c) => c.wcsph,
                CaseFile::Tank(c) => match c.wcsph { Some(w) => w, None => continue },
            };
            let want = if f.ends_with("tank_drain_flood.json") { None } else { Some(128) };
            assert_eq!(prm.list_pool_entries(), want, "{}", f.display());
            seen += 1;
        } }
        assert!(seen > 20, "{seen} cases");
    }

    /// M1-015 shifting oracle: no shift on a uniform lattice or at rest; a displaced particle is pushed back
    /// towards its lattice site; a free-surface particle moves only tangentially; the cap holds.
    #[test]
    fn particle_shift_oracle() {
        let (dp, h, dt): (f64, f64, f64) = (0.005, 0.0075, 3.4e-5);
        let v = dp.powi(3);
        let (s, gam) = shift_displacement(&lattice_nb(dp, h, [0.0; 3], 1.0), v, 3.0, h, dp, 2.0, dt);
        assert!(s.iter().all(|c| c.abs() < 1e-15), "uniform lattice: {s:?}");
        assert!((gam - 1.0).abs() < 0.05, "bulk Gamma {gam}");
        // Particle displaced +x by 0.2 dp: neighbours seen at d - offset; the shift points back (-x).
        let off = [0.2 * dp, 0.0, 0.0];
        let (s, _) = shift_displacement(&lattice_nb(dp, h, off, 1.0), v, 3.0, h, dp, 2.0, dt);
        assert!(s[0] < 0.0 && s[1].abs() < 1e-15 && s[2].abs() < 1e-15, "{s:?}");
        assert_eq!(shift_displacement(&lattice_nb(dp, h, off, 1.0), v, 0.0, h, dp, 2.0, dt).0, [0.0; 3], "at rest");
        // Top layer of a free surface (no fluid above y = 0), displaced in x and y: Gamma ~0.5, no y shift.
        let off = [0.2 * dp, -0.2 * dp, 0.0];
        let (s, gam) = shift_displacement(&lattice_nb(dp, h, off, 0.0), v, 3.0, h, dp, 2.0, dt);
        assert!(gam > SHIFT_SURFACE_LO && gam < SHIFT_SURFACE_HI, "surface Gamma {gam}");
        assert!(s[0] < 0.0 && s[1].abs() < 0.1 * s[0].abs(), "mostly tangential: {s:?}");
        // Displaced only along the normal (y): by symmetry the normal is y, so nothing is left after projection.
        let (s, _) = shift_displacement(&lattice_nb(dp, h, [0.0, -0.2 * dp, 0.0], 0.0), v, 3.0, h, dp, 2.0, dt);
        assert!(s.iter().all(|c| c.abs() < 1e-18), "no normal shift: {s:?}");
        // Cap: a huge coefficient is limited to SHIFT_MAX_FRACTION dp.
        let (s, _) = shift_displacement(&lattice_nb(dp, h, [0.2 * dp, 0.0, 0.0], 1.0), v, 3.0, h, dp, 1e9, dt);
        assert!(((s[0] * s[0] + s[1] * s[1] + s[2] * s[2]).sqrt() - SHIFT_MAX_FRACTION * dp).abs() < 1e-15);
    }

    /// M1-016 wall pressure oracle: Adami eq. 27 reproduces a hydrostatic field exactly at the wall, a suction
    /// neighbourhood gives a negative wall pressure that the non-negative option floors at 0; pair mode matches.
    #[test]
    fn adami_wall_pressure_oracle() {
        let (rho0, g, hgt, dp, h) = (1000.0, 9.81, 0.3, 0.005, 0.0075);
        let gv = [0.0, -g, 0.0];
        let yw = -0.5 * dp;
        let mut nb = Vec::new();
        for ix in -3i32..=3 { for iy in 0..3 { for iz in -3i32..=3 {
            let r = [ix as f64 * dp, iy as f64 * dp + 0.5 * dp, iz as f64 * dp];
            let d = [-r[0], yw - r[1], -r[2]];
            let dist = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
            nb.push((wendland(dist, h), rho0 * g * (hgt - r[1]), rho0, d));
        } } }
        let p = adami_wall_pressure(&nb, gv, false);
        assert!((p - rho0 * g * (hgt - yw)).abs() < 1e-9 * p, "hydrostatic: {p}");
        // Default defaults: off.
        let d = WcsphParams::default();
        assert_eq!((d.wall_pressure, d.wall_pressure_non_negative), (WallPressure::Pair, false));
        // Suction: fluid at -40 kPa near the wall.
        let suck: Vec<_> = nb.iter().map(|&(w, _, r, d)| (w, -4.0e4, r, d)).collect();
        assert!(adami_wall_pressure(&suck, gv, false) < -3.9e4);
        assert_eq!(adami_wall_pressure(&suck, gv, true), 0.0);
        assert_eq!(adami_wall_pressure(&[], gv, false), 0.0, "no fluid neighbour");
        // Pair mode: same hydrostatic extrapolation per pair, floored if asked.
        let pp = pair_wall_pressure(1000.0, rho0, gv, [0.0, -dp, 0.0], false);
        assert!((pp - (1000.0 + rho0 * g * dp)).abs() < 1e-9);
        assert_eq!(pair_wall_pressure(-4.0e4, rho0, gv, [0.0, -dp, 0.0], true), 0.0);
        let j: WcsphParams = serde_json::from_str(r#"{"wall_pressure":"adami","wall_pressure_non_negative":true}"#).unwrap();
        assert_eq!((j.wall_pressure, j.wall_pressure_non_negative), (WallPressure::Adami, true));
    }

    /// M1-017 tensile control oracle: off by default (no clipping), the cut-off clips only below the floor, and a
    /// uniform negative-pressure block's interior particle feels the clipped pair force (zero at a uniform field,
    /// and a clipped suction gradient gives no net pull towards the more negative side).
    #[test]
    fn tensile_cutoff_oracle() {
        let d = WcsphParams::default();
        assert_eq!(d.tensile_pressure_floor_pa, None, "default off keeps earlier cases");
        assert_eq!(tensile_cutoff(-5.0e4, None), -5.0e4);
        assert_eq!(tensile_cutoff(-5.0e4, Some(-1.0e4)), -1.0e4);
        assert_eq!(tensile_cutoff(2.0e3, Some(0.0)), 2.0e3);
        assert_eq!(tensile_cutoff(-1.0, Some(0.0)), 0.0);
        let j: WcsphParams = serde_json::from_str(r#"{"tensile_pressure_floor_pa": -10000.0}"#).unwrap();
        assert_eq!(j.tensile_pressure_floor_pa, Some(-1.0e4));
        validate_run_controls(&j).unwrap();
        assert!(validate_run_controls(&WcsphParams { tensile_pressure_floor_pa: Some(1.0), ..d.clone() }).is_err());
        assert!(validate_run_controls(&WcsphParams { tensile_pressure_floor_pa: Some(f64::NAN), ..d }).is_err());
        // Pressure gradient along x in a lattice, all pressures negative: unclipped, i is pulled towards the
        // more negative side (+x, the tensile pull); clipped at 0, the force vanishes.
        let (rho0, c0, dp) = (1000.0, 50.0, 0.005);
        let h = 1.5 * dp;
        let rho_at = |x: f64| rho0 - 10.0 - 400.0 * x;  // p = c0^2 (rho - rho0) < 0, more negative at +x
        let mut nb = Vec::new();
        for ix in -3i32..=3 { for iy in -3i32..=3 { for iz in -3i32..=3 {
            if ix == 0 && iy == 0 && iz == 0 { continue; }
            let d = [ix as f64 * dp, iy as f64 * dp, iz as f64 * dp];
            nb.push((d, rho_at(d[0])));
        } } }
        let m = rho0 * dp.powi(3);
        let raw = rest_pressure_acceleration(rho_at(0.0), &nb, m, h, rho0, c0, None);
        let cut = rest_pressure_acceleration(rho_at(0.0), &nb, m, h, rho0, c0, Some(0.0));
        let mid = rest_pressure_acceleration(rho_at(0.0), &nb, m, h, rho0, c0, Some(-2.0e4));
        assert!(raw[0] > 0.0, "tensile pull towards lower pressure: {raw:?}");
        assert!(cut.iter().all(|v| v.abs() < 1e-9), "clipped at 0: {cut:?}");
        assert!(mid[0] > 0.0 && mid[0] < raw[0], "partial floor reduces the pull: {mid:?} {raw:?}");
    }

    #[test]
    fn shifting_and_guard_defaults_keep_earlier_cases() {
        let d = WcsphParams::default();
        assert_eq!((d.particle_shifting, d.speed_guard_fraction), (0.0, 0.1));
        assert!(validate_run_controls(&WcsphParams { particle_shifting: -1.0, ..d.clone() }).is_err());
        assert!(validate_run_controls(&WcsphParams { speed_guard_fraction: 0.0, ..d.clone() }).is_err());
        assert!(validate_run_controls(&WcsphParams { speed_guard_fraction: 0.5, ..d }).is_err());
    }

    /// Midpoint-rule radial integral of W over the support sphere must be 1.
    #[test]
    fn wendland_normalised() {
        for h in [1.0, 0.013, 3.25e-3] {
            let n = 200_000;
            let dr = 2.0 * h / n as f64;
            let s: f64 = (0..n).map(|k| { let r = (k as f64 + 0.5) * dr; 4.0 * PI * r * r * wendland(r, h) * dr }).sum();
            assert!((s - 1.0).abs() < 1e-8, "h = {h}: integral {s}");
        }
    }

    /// Lattice sum (spacing dp, h = 1.3 dp) is close to 1, as the operators assume in the bulk.
    #[test]
    fn wendland_lattice_partition_of_unity() {
        let (dp, h) = (0.01, 0.013);
        let mut s = 0.0;
        for i in -3i32..=3 { for j in -3i32..=3 { for k in -3i32..=3 {
            let r = dp * ((i * i + j * j + k * k) as f64).sqrt();
            s += wendland(r, h) * dp.powi(3);
        }}}
        assert!((s - 1.0).abs() < 0.02, "lattice sum {s}");
    }

    #[test]
    fn wendland_derivative_matches_finite_difference_and_vanishes_at_support() {
        let h = 0.5;
        for r in [0.05, 0.3, 0.5, 0.8, 0.99] {
            let e = 1e-6;
            let fd = (wendland(r + e, h) - wendland(r - e, h)) / (2.0 * e);
            assert!((fd - wendland_dw(r, h)).abs() < 1e-6 * wendland_alpha(h), "r = {r}");
            assert!(wendland_dw(r, h) < 0.0);
        }
        assert_eq!(wendland(1.0, h), 0.0);
        assert_eq!(wendland_dw(1.0, h), 0.0);
        assert_eq!(wendland_dw(0.0, h), 0.0);
    }

    #[test]
    fn eos_linear_round_trip() {
        let (rho0, c0) = (1000.0, 19.8);
        assert_eq!(eos_pressure(rho0, rho0, c0), 0.0);
        for p in [-50.0, 0.0, 1962.0, 1e5] {
            let rho = eos_density(p, rho0, c0);
            assert!((eos_pressure(rho, rho0, c0) - p).abs() < 1e-9 * p.abs().max(1.0));
        }
        // 1 % compression at c0 = 19.8 m/s: p = c0^2 * 10 kg/m^3.
        assert!((eos_pressure(1010.0, rho0, c0) - 19.8f64.powi(2) * 10.0).abs() < 1e-9);
    }

    fn hydro_case() -> TankCase {
        serde_json::from_str(include_str!("../../../cases/hydrostatic/tank_h40.json")).unwrap()
    }

    #[test]
    fn derived_time_step_and_threshold() {
        let c = hydro_case();
        let prm = WcsphParams::default();
        let d = derive(&c, &prm).unwrap();
        let c0 = 10.0 * (2.0 * 9.81 * c.fill_height_m).sqrt();
        assert!((d.c0_m_s - c0).abs() < 1e-12);
        assert!(d.dt_s <= d.dt_acoustic_s && d.dt_s <= d.dt_viscous_s && d.dt_s <= d.dt_body_force_s);
        assert!((d.residual_velocity_threshold_m_s - 0.01 * (9.81 * c.fill_height_m).sqrt()).abs() < 1e-15);
        assert!((d.steps as f64 * d.dt_s - prm.end_time_s).abs() < 1e-9);
        assert!(derive(&c, &WcsphParams { wall_layers: 2, ..prm }).is_err(), "2 layers do not cover 2h = 2.6 dp");
    }

    #[test]
    fn walls_surround_fluid_without_overlap() {
        let c = crate::tests::reference(); // 4 x 4 cells base, height 4 cells, 3 layers
        let w = wall_positions(&c, 3);
        // (4+6)^2 * (4+3) cells minus the 4*4*4 interior.
        assert_eq!(w.len(), 10 * 10 * 7 - 64);
        let fluid = crate::expected_positions(&c.plan().unwrap(), c.spacing_m);
        assert!(fluid.iter().all(|f| w.iter().all(|x| (0..3).any(|d| (x[d] - f[d]).abs() > 1e-9))));
        let dom = solver_domain(&c, 3);
        assert!(w.iter().all(|x| (0..3).all(|d| x[d] >= dom.min[d] && x[d] <= dom.max[d])));
    }

    /// M1-047 host rule: off by default and off keeps the ghost velocity; on, one wall pair gives the density rate at which its
    /// kernel value grows, for a resting and a moving wall; the ghost velocity gives twice that; at rest both give the jump alone.
    #[test]
    fn wall_density_rate_rule() {
        let d = WcsphParams::default();
        assert!(!d.wall_density_prescribed_velocity && wall_density_note(&d).is_empty());
        let j: WcsphParams = serde_json::from_str(r#"{"wall_density_prescribed_velocity": true}"#).unwrap();
        assert!(j.wall_density_prescribed_velocity && wall_density_note(&j).contains("prescribed wall velocity"));
        let (dp, h, rho, c0) = (0.005, 0.0075, 1002.0, 50.0);
        let (u, rij, v) = ([0.3, -1.0, 0.2], [0.2 * dp, -0.9 * dp, 0.4 * dp], dp * dp * dp);
        for vw in [[0.0; 3], [0.1, 0.4, -0.2]] {
            let w = |t: f64| { let q: [f64; 3] = std::array::from_fn(|k| rij[k] + t * (vw[k] - u[k])); wendland((q[0] * q[0] + q[1] * q[1] + q[2] * q[2]).sqrt(), h) };
            let want = rho * v * (w(1e-7) - w(-1e-7)) / 2e-7;
            let rate = |on| wall_pair_density_rate(rho, u, wall_density_velocity(on, vw, ghost_velocity(u, vw)), rij, v, h, c0, 0.0);
            assert!((rate(true) / want - 1.0).abs() < 1e-7 && (rate(false) / want - 2.0).abs() < 1e-7, "{vw:?}: {} {} {want}", rate(true), rate(false));
        }
        let rest = |on| wall_pair_density_rate(rho, [0.0; 3], wall_density_velocity(on, [0.0; 3], ghost_velocity([0.0; 3], [0.0; 3])), rij, v, h, c0, -2500.0);
        assert!(rest(true) == rest(false) && rest(true) > 0.0);
    }

    /// M1-055 host rule: off by default, refused alone, and only a closing pair within the distance keeps the ghost velocity,
    /// closing being relative to the moving wall.
    #[test]
    fn wall_density_near_rule() {
        let d = WcsphParams::default();
        assert_eq!(d.wall_density_ghost_within_spacings, 0.0);
        let with = |prescribed, near| WcsphParams { wall_density_prescribed_velocity: prescribed, wall_density_ghost_within_spacings: near, ..d.clone() };
        assert!(validate_run_controls(&with(true, 1.0)).is_ok() && validate_run_controls(&with(true, 0.0)).is_ok());
        assert!(validate_run_controls(&with(false, 1.0)).unwrap_err().contains("needs wall_density_prescribed_velocity"));
        for bad in [-1.0, f64::NAN, f64::INFINITY] { assert!(validate_run_controls(&with(true, bad)).is_err()); }
        assert!(wall_density_note(&with(true, 1.0)).contains("except closing pairs") && !wall_density_note(&with(true, 0.0)).contains("except"));
        let (dp, down, up) = (0.005, [0.1, -1.0, 0.0], [0.1, 1.0, 0.0]);
        let (near, far) = ([0.0, -0.9 * dp, 0.0], [0.0, -1.1 * dp, 0.0]); // fluid to wall particle below
        let is_ghost = |prescribed, spacings: f64, u, vw, rij| wall_density_velocity_near(prescribed, spacings * dp, u, vw, ghost_velocity(u, vw), rij) == ghost_velocity(u, vw);
        let rest = [0.0; 3];
        assert!(is_ghost(true, 1.0, down, rest, near));
        assert!(!is_ghost(true, 1.0, up, rest, near) && !is_ghost(true, 1.0, down, rest, far) && !is_ghost(true, 0.0, down, rest, near));
        assert!(!is_ghost(true, 1.0, down, [0.0, -2.0, 0.0], near), "the wall runs away faster: opening");
        assert!(is_ghost(true, 1.0, up, [0.0, 2.0, 0.0], near), "the wall catches up: closing");
        assert!(is_ghost(false, 0.0, up, rest, far), "without the M1-047 rule every pair keeps the ghost velocity");
    }

    #[test]
    fn ghost_velocity_rule() {
        // Stationary wall: the M1-001 rule u_w = -u_i.
        assert_eq!(ghost_velocity([0.3, -0.2, 0.1], [0.0; 3]), [-0.3, 0.2, -0.1]);
        // Moving wall: the pair mean equals the wall velocity; a fluid moving with the wall sees it.
        let (u, v) = ([0.01, 0.02, -0.03], [0.5, -0.25, 0.125]);
        let g = ghost_velocity(u, v);
        for d in 0..3 { assert!((0.5 * (g[d] + u[d]) - v[d]).abs() < 1e-15); }
        assert_eq!(ghost_velocity(v, v), v);
    }

    /// Both viscosity forms reproduce the Laplacian of a divergence-free field on a lattice
    /// (simple shear u = (γ z, 0, 0) with a parabolic term: ∇²u = (2 κ, 0, 0) for u_x = γ z + κ z²);
    /// only the central form gives zero net pair moment (angular momentum) for a rigid rotation.
    #[test]
    fn viscosity_forms_laplacian_and_angular_momentum() {
        let (dp, h, mu, rho) = (1e-3, 1.5e-3, 1.0, 1000.0);
        let (g, kap) = (2.0, 300.0);
        let u = |p: [f64; 3]| [g * p[2] + kap * p[2] * p[2], 0.0, 0.0];
        for form in [ViscosityForm::Morris, ViscosityForm::MonaghanCentral] {
            let mut a = [0.0; 3];
            for i in -3i32..=3 { for j in -3i32..=3 { for k in -3i32..=3 {
                let rv = [i as f64 * dp, j as f64 * dp, k as f64 * dp];
                let r = (rv[0] * rv[0] + rv[1] * rv[1] + rv[2] * rv[2]).sqrt();
                if r == 0.0 { continue; }
                let e = [rv[0] / r, rv[1] / r, rv[2] / r];
                let uj = u(rv);
                let pa = viscous_pair_acceleration(form, mu, dp.powi(3), rho, wendland_dw(r, h), r, [-uj[0], -uj[1], -uj[2]], e);
                for d in 0..3 { a[d] += pa[d]; }
            }}}
            let want = mu / rho * 2.0 * kap;
            eprintln!("{form:?}: lattice Laplacian ratio {}", a[0] / want);
            assert!((a[0] / want - 1.0).abs() < 0.08, "{form:?}: {a:?} vs {want}");
            assert!(a[1].abs() < 1e-12 && a[2].abs() < 1e-12 * want.abs().max(1.0) + 1e-9, "{form:?}: {a:?}");
        }
        // Rigid rotation about z: pair (i at 0, j at r) with u_ij = -(w x r_j); moment r_j x F about i.
        let rj: [f64; 3] = [1e-3, 5e-4, 0.0];
        let r = (rj[0] * rj[0] + rj[1] * rj[1]).sqrt();
        let e = [rj[0] / r, rj[1] / r, 0.0];
        let uij = [5e-4, -1e-3, 0.0]; // -(w x r_j), w = 1 z
        let mz = |f: [f64; 3]| rj[0] * f[1] - rj[1] * f[0];
        let m_central = mz(viscous_pair_acceleration(ViscosityForm::MonaghanCentral, mu, 1e-9, rho, wendland_dw(r, h), r, uij, e));
        let m_morris = mz(viscous_pair_acceleration(ViscosityForm::Morris, mu, 1e-9, rho, wendland_dw(r, h), r, uij, e));
        assert!(m_central.abs() < 1e-30 && m_morris.abs() > 1e-20, "{m_central} {m_morris}");
    }

    /// M1-069: on a flat wall the velocity along the normal is mirrored and the pressure along it dropped; an edge mirrors each face once.
    #[test]
    fn no_penetration_mirrors_each_face_once() {
        let near = |r: [f64; 3], normal: [f64; 3], velocity: [f64; 3]| NearWall { r, normal, depth: 0.5, velocity };
        let (x, y) = ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0]);
        let (dt, a) = (0.5, [3.0, 4.0, 5.0]);
        let after = |u: [f64; 3], w: &[NearWall]| { let (b, f) = no_penetration(u, a, dt, 1.0, w); (std::array::from_fn::<f64, 3, _>(|k| u[k] + dt * b[k]), f) };
        // Two wall particles of one floor: the nearer one acts, once. The floor rises at 0.5.
        let floor = [near([0.6, 0.6, 0.0], y, [0.0; 3]), near([0.1, 0.6, 0.0], y, [0.0; 3])];
        assert_eq!(after([1.0, -2.0, 0.0], &floor), ([2.5, 2.0, 2.5], vec![1]));
        assert_eq!(after([1.0, -2.0, 0.0], &[near([0.1, 0.6, 0.0], y, [9.0, 0.5, 0.0])]), ([2.5, 3.0, 2.5], vec![0]));
        assert_eq!(after([-1.0, -2.0, 0.0], &[floor[1], near([0.6, 0.2, 0.0], x, [0.0; 3])]).0, [1.0, 2.0, 2.5]);
        // Leaving, sliding, too high, too far, second layer: nothing.
        for (u, w) in [([0.0, 1.0, 0.0], floor[1]), ([1.0, 0.0, 0.0], floor[1]), ([0.0, -1.0, 0.0], near([0.1, 0.75, 0.0], y, [0.0; 3])),
                       ([0.0, -1.0, 0.0], near([1.2, 0.6, 0.0], y, [0.0; 3])), ([0.0, -1.0, 0.0], NearWall { depth: 1.5, ..floor[1] })] {
            assert_eq!(no_penetration(u, a, dt, 1.0, &[w]), (a, vec![]));
        }
        let d = WcsphParams::default();
        assert!(!d.wall_no_penetration && no_penetration_note(&d).is_empty());
        let on: WcsphParams = serde_json::from_str(r#"{"wall_no_penetration": true}"#).unwrap();
        assert!(no_penetration_note(&on).contains("mirrored"));
        // Beside the corner of a box the normal points along the diagonal.
        let (n, depth) = box_wall_geometry(&[[-0.5, -0.5, 3.0], [2.5, 1.0, 1.0]], [2.0, 2.0, f64::INFINITY]);
        assert!((n[0][0] - 0.5f64.sqrt()).abs() < 1e-12 && n[0][2] == 0.0 && (depth[0] - 0.5f64.sqrt()).abs() < 1e-12);
        assert_eq!((n[1], depth[1]), ([-1.0, 0.0, 0.0], 0.5));
    }

    /// M1-056: sliding gives no approach, motion along the normal gives the one of the pair rule; off by default, limiter needed.
    #[test]
    fn wall_dissipation_sees_only_the_normal_motion() {
        let d = WcsphParams::default();
        assert!(!d.wall_dissipation_normal_only && wall_dissipation_note(&d).is_empty());
        let on: WcsphParams = serde_json::from_str(r#"{"wall_dissipation_normal_only": true, "riemann_dissipation_limiter": true}"#).unwrap();
        assert!(wall_dissipation_note(&on).contains("along the wall normal"));
        validate_run_controls(&on).unwrap();
        assert!(validate_run_controls(&WcsphParams { riemann_dissipation_limiter: false, ..on }).unwrap_err().contains("riemann_dissipation_limiter"));
        let (n, u) = (Some([0.0, 1.0, 0.0]), [0.4, -0.5, 0.1]);
        let (dp, h, c0) = (0.004, 0.006, 100.0);
        for i in -2..=2 { for k in -2..=2 {
            let r = [i as f64 * dp + 0.0005, -dp, k as f64 * dp];
            let l = r.iter().map(|v| v * v).sum::<f64>().sqrt();
            let e = r.map(|v| v / l);
            let slide = ghost_velocity([0.0; 3], [8.43, 0.0, 2.0]);
            assert_eq!(wall_approach_speed(n, [0.0; 3], slide, e), 0.0);
            assert!(wall_approach_speed(None, [0.0; 3], slide, e).abs() > 0.1);
            let hit = ghost_velocity([0.0, u[1], 0.0], [0.0, 1.0, 0.0]);
            let (a, b) = (wall_approach_speed(n, [0.0, u[1], 0.0], hit, e), wall_approach_speed(None, [0.0, u[1], 0.0], hit, e));
            assert!(a > 0.0 && (a - b).abs() < 1e-14);
            let f = wall_dissipation_acceleration(a, r, dp.powi(3), h, c0);
            assert!(f[1] >= 0.0 && wall_dissipation_acceleration(-a, r, dp.powi(3), h, c0).iter().all(|v| *v == 0.0), "away from the wall, on approach only");
        } }
    }

    #[test]
    fn extrapolated_ghost_velocity_continues_linear_shear() {
        // Plane wall z = 0 moving with v_w = (0.2, 0, 0); fluid shear u = v_w + g z x̂.
        let (g, vw) = (5.0, [0.2, 0.0, 0.0]);
        let u = |z: f64| [vw[0] + g * z, 0.0, 0.0];
        let (ri, rj, n) = ([0.3, 0.1, 0.0015], [0.1, -0.2, -0.002], [0.0, 0.0, 1.0]);
        let gh = extrapolated_ghost_velocity(u(ri[2]), vw, ri, rj, n, 0.002, 1e-4);
        for k in 0..3 { assert!((gh[k] - u(rj[2])[k]).abs() < 1e-13, "{gh:?}"); }
        // Floor: a fluid particle on the surface uses d_floor.
        let gh = extrapolated_ghost_velocity([1.0, 0.0, 0.0], [0.0; 3], [0.0; 3], [0.0, 0.0, -0.001], n, 0.001, 0.0005);
        assert!((gh[0] + 2.0).abs() < 1e-12);
    }

    #[test]
    fn shepard_ghost_velocity_rigid_rotation_is_stress_free() {
        // Fluid in rigid rotation w x r around a wall particle at r_w moving with w x r_w: the
        // Shepard mean of a linear field over a symmetric stencil is exact, so the ghost equals v_w
        // (no spurious shear), whereas the per-pair mirror differs by 2 w x (r_w - r_i).
        let w = 3.0;
        let vel = |p: [f64; 3]| [-w * p[1], w * p[0], 0.0];
        let rw = [0.01, 0.002, 0.0];
        let (h, dp) = (7.5e-4, 5e-4);
        let mut nb = Vec::new();
        for i in -3i32..=3 { for j in -3i32..=3 { for k in -3i32..=3 {
            let p = [rw[0] + i as f64 * dp, rw[1] + j as f64 * dp, k as f64 * dp];
            let r = ((i * i + j * j + k * k) as f64).sqrt() * dp;
            if r > 0.0 { nb.push((wendland(r, h), vel(p))); }
        }}}
        let g = shepard_ghost_velocity(&nb, vel(rw));
        for d in 0..3 { assert!((g[d] - vel(rw)[d]).abs() < 1e-15, "{g:?}"); }
        let pi = [rw[0] + dp, rw[1], 0.0];
        assert!((ghost_velocity(vel(pi), vel(rw))[1] - vel(rw)[1]).abs() > 1e-4);
        assert_eq!(shepard_ghost_velocity(&[], [1.0, 2.0, 3.0]), [1.0, 2.0, 3.0]);
    }

    #[test]
    fn performance_controls_default_parse_and_validate() {
        let d = WcsphParams::default();
        assert_eq!((d.precision, d.guard_interval_steps), (Precision::F64, 1), "defaults keep earlier cases unchanged");
        let p: WcsphParams = serde_json::from_str(r#"{"precision": "f32", "guard_interval_steps": 50}"#).unwrap();
        assert_eq!((p.precision, p.guard_interval_steps), (Precision::F32, 50));
        assert!(serde_json::from_str::<WcsphParams>(r#"{"precision": "f16"}"#).is_err());
        assert!(validate_run_controls(&p).is_ok());
        assert!(validate_run_controls(&WcsphParams { guard_interval_steps: 0, ..d.clone() }).is_err());
        assert!(validate_run_controls(&WcsphParams { guard_interval_steps: MAX_GUARD_INTERVAL + 1, ..d }).is_err());
    }

    #[test]
    fn split_by_body_sums_owned_and_shared_particles_in_any_record_order() {
        // 4 fluid particles: 0 loads body 1, 1 loads bodies 1 and 3, 2 loads none, 3 loads body 3. Body 2 is dry.
        let n = 4;
        let row = |q: usize| [1.0, 30.0, 0.0, 5.0].map(|x: f64| x * (q + 1) as f64);
        let mut v = vec![9.0; 6 * n]; // stationary rows: never attributed to a body
        for q in 0..6 { v.extend(row(q)); }
        let rec = |x: f64| -> Vec<f64> { (0..6).map(|q| x * (q + 1) as f64).collect() };
        let a = split_by_body(&v, n, &[1, SHARED, 0, 3], &[1, 1, 1, 3], &[rec(10.0), rec(20.0)].concat(), 3);
        let b = split_by_body(&v, n, &[1, SHARED, 0, 3], &[1, 3, 1, 1], &[rec(20.0), rec(10.0)].concat(), 3);
        assert_eq!(a, b);
        assert_eq!(a[0].force_n, [11.0, 22.0, 33.0]);
        assert_eq!(a[1], WallLoad::default());
        assert_eq!(a[2].moment_origin_nm, [100.0, 125.0, 150.0]);
        let t = load_totals(&v, n);
        assert_eq!(t[0].force_n, [36.0; 3]);
        for q in 0..3 { assert_eq!(a[0].force_n[q] + a[2].force_n[q], t[1].force_n[q]); }
    }

    #[test]
    fn wall_load_torque_about_offset_axis() {
        // Force (0, 1, 0) N applied at (2, 0, 0): moment about origin (0, 0, 2); about x = 1: 1.
        let l = WallLoad { force_n: [0.0, 1.0, 0.0], moment_origin_nm: [0.0, 0.0, 2.0] };
        assert!((l.torque_about([0.0; 3], [0.0, 0.0, 1.0]) - 2.0).abs() < 1e-15);
        assert!((l.torque_about([1.0, 0.0, 5.0], [0.0, 0.0, 1.0]) - 1.0).abs() < 1e-15);
    }

    #[test]
    fn shepard_sample_of_uniform_field() {
        let pos = vec![[0.0, 0.0, 0.0], [0.01, 0.0, 0.0]];
        let v = sample_pressure([0.005, 0.0, 0.0], &pos, &[5.0, 5.0], &[1000.0, 1000.0], 1e-3, 0.013).unwrap();
        assert!((v - 5.0).abs() < 1e-12);
        assert!(sample_pressure([1.0, 0.0, 0.0], &pos, &[5.0, 5.0], &[1000.0, 1000.0], 1e-3, 0.013).is_none());
    }

    #[test]
    fn shift_interval_steps_defaults_and_validation() {
        let d = WcsphParams::default();
        assert_eq!(d.shift_interval_steps, 1);
        assert!(!serde_json::to_string(&d).unwrap().contains("shift_interval_steps"));
        assert!(validate_run_controls(&WcsphParams { shift_interval_steps: 0, ..d.clone() }).is_err());
        assert!(validate_run_controls(&WcsphParams { shift_interval_steps: 3, particle_shifting: 0.0, ..d.clone() }).is_err());
        assert!(validate_run_controls(&WcsphParams {
            shift_interval_steps: 3,
            particle_shifting: 2.0,
            density_follows_shift: DensityFollowsShift::FirstTerm,
            ..d.clone()
        }).is_err());
        let ok = WcsphParams { shift_interval_steps: 3, particle_shifting: 2.0, ..d };
        validate_run_controls(&ok).unwrap();
        let js = serde_json::to_string(&ok).unwrap();
        assert!(js.contains("\"shift_interval_steps\":3"), "{js}");
        let back: WcsphParams = serde_json::from_str(&js).unwrap();
        assert_eq!(back.shift_interval_steps, 3);
    }
}
