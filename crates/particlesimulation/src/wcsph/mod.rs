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

mod device_types;
mod launch_fluid;
mod launch_wall_map;
mod oracles;
mod params;
mod solver;
mod validate;

#[cfg(test)]
mod tests;

pub const WCSPH_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wcsph.ptx"));

pub use device_types::{
    body_spans, BodyLoads, Carried, Snapshot, WallGeometry, WallLoad, LISTLESS_PTX,
    LISTLESS_SLIM_PTX,
};
pub use oracles::{
    adami_wall_pressure, balsara_switch, box_wall_geometry, density_reset_due, eos_density, eos_pressure,
    extrapolated_ghost_velocity, ghost_velocity, kernel_sum_over_rest, ksum_splash_riemann_pressure,
    ksum_splash_suction_gate, lattice_number_density, pair_wall_pressure, relax_reset_density,
    reset_density, reset_density_two_sided, rest_pressure_acceleration, sample_pressure,
    shepard_ghost_velocity, shift_displacement, smagorinsky_eddy_viscosity, surface_test,
    tensile_cutoff, turbulent_wall_viscosity_ratio, viscous_pair_acceleration, wall_approach_speed,
    wall_dissipation_acceleration, wall_pair_density_rate, wendland, wendland_alpha, wendland_dw,
    SHIFT_MAX_FRACTION, SHIFT_SURFACE_HI, SHIFT_SURFACE_LO, SURFACE_LAMBDA_HI, SURFACE_LAMBDA_LO,
    SURFACE_SCAN,
};
pub use params::{
    default_pool_entries, Precision, RiemannShearLimiter, ViscosityForm, WallPressure, WallVelocity,
    WcsphParams, MAX_GUARD_INTERVAL,
};
pub use solver::Solver;
pub use validate::{
    derive, effective_riemann_low_speed_gate, name_viscosity, solver_domain, validate_run_controls,
    wall_dissipation_note, wall_positions, Derived,
};
