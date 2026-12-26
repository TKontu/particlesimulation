//! Derived solver constants, run-control validation, and box tank layout helpers.
use serde::Serialize;

use crate::neighbours::Domain;
use crate::TankCase;

use super::params::{ViscosityForm, WcsphParams, MAX_GUARD_INTERVAL};

/// Addition to a run record's `wall_model` text: empty unless the dissipation at walls sees only the normal motion.
pub fn wall_dissipation_note(prm: &WcsphParams) -> &'static str {
    if prm.wall_dissipation_normal_only { "; dissipation part of p* of wall pairs: only the motion along the wall normal" } else { "" }
}

/// Puts the viscosity form into the `solver` text of a run record, which names the default one (M1-118). Callers: the records of couette.rs, film.rs and the tank in main.rs.
pub fn name_viscosity(record: &mut serde_json::Value, prm: &WcsphParams) {
    if prm.viscosity_form == ViscosityForm::MonaghanCentral {
        record["solver"] = record["solver"].as_str().unwrap_or_default().replace("Morris viscosity", "central viscosity (monaghan_central)").into();
    }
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
    if prm.shift_interval_steps > 1 && prm.particle_shifting == 0.0 {
        return Err("wcsph.shift_interval_steps > 1 needs particle_shifting > 0".into());
    }
    if prm.shift_wall_tangent_exact_normal && prm.particle_shifting == 0.0 { return Err("wcsph.shift_wall_tangent_exact_normal needs particle_shifting (there is no shift to project)".into()); }
    if let Some(d_cut) = prm.shift_wall_tangent_within_spacings {
        if !(d_cut.is_finite() && d_cut >= 0.0) {
            return Err(format!("wcsph.shift_wall_tangent_within_spacings must be finite and >= 0 (got {d_cut})"));
        }
        if !prm.shift_wall_tangent_exact_normal {
            return Err("wcsph.shift_wall_tangent_within_spacings needs shift_wall_tangent_exact_normal".into());
        }
    }
    if !(prm.speed_guard_fraction > 0.0 && prm.speed_guard_fraction <= 0.3) {
        return Err(format!("wcsph.speed_guard_fraction must be in (0, 0.3] (got {})", prm.speed_guard_fraction));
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
    if let Some(f) = prm.tensile_pressure_floor_pa {
        if !(f.is_finite() && f <= 0.0) { return Err(format!("wcsph.tensile_pressure_floor_pa must be finite and <= 0 (got {f})")); }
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
    let gcut = prm.riemann_dissipation_gravity_cut;
    if !(gcut.is_finite() && gcut >= 0.0) {
        return Err(format!("wcsph.riemann_dissipation_gravity_cut must be finite and >= 0 (got {gcut})"));
    }
    if gcut > 0.0 && !(prm.riemann_dissipation_limiter && bmin > 0.0) {
        return Err("wcsph.riemann_dissipation_gravity_cut > 0 needs riemann_dissipation_limiter and riemann_dissipation_min_beta > 0".into());
    }
    let fscale = prm.riemann_dissipation_froude_scale;
    if !(fscale.is_finite() && fscale >= 0.0) {
        return Err(format!("wcsph.riemann_dissipation_froude_scale must be finite and >= 0 (got {fscale})"));
    }
    if fscale > 0.0 && !(prm.riemann_dissipation_limiter && bmin > 0.0) {
        return Err("wcsph.riemann_dissipation_froude_scale > 0 needs riemann_dissipation_limiter and riemann_dissipation_min_beta > 0".into());
    }
    if !prm.riemann_shear_limiter.is_none() {
        if !prm.riemann_dissipation_limiter {
            return Err("wcsph.riemann_shear_limiter needs riemann_dissipation_limiter".into());
        }
        if !prm.use_fast_f32_wall_map() {
            return Err("wcsph.riemann_shear_limiter requires exact_wall_map with precision = f32".into());
        }
        if !prm.density_rate_from_new_velocity {
            return Err("wcsph.riemann_shear_limiter requires density_rate_from_new_velocity".into());
        }
    }
    if prm.wall_map_ksum_splash_gate && !prm.use_fast_f32_wall_map() {
        return Err("wcsph.wall_map_ksum_splash_gate requires exact_wall_map with precision = f32".into());
    }
    if prm.wall_map_turbulent_wall_stress {
        if !prm.use_fast_f32_wall_map() {
            return Err("wcsph.wall_map_turbulent_wall_stress requires exact_wall_map with precision = f32".into());
        }
        if !(prm.viscosity_pa_s.is_finite() && prm.viscosity_pa_s > 0.0) {
            return Err("wcsph.wall_map_turbulent_wall_stress requires viscosity_pa_s > 0".into());
        }
    }
    if prm.sps_les_smagorinsky {
        if !prm.use_fast_f32_wall_map() {
            return Err("wcsph.sps_les_smagorinsky requires exact_wall_map with precision = f32".into());
        }
        if !prm.density_rate_from_new_velocity {
            return Err("wcsph.sps_les_smagorinsky requires density_rate_from_new_velocity".into());
        }
        if !(prm.viscosity_pa_s.is_finite() && prm.viscosity_pa_s > 0.0) {
            return Err("wcsph.sps_les_smagorinsky requires viscosity_pa_s > 0".into());
        }
        if !prm.riemann_shear_limiter.is_none() {
            return Err("wcsph.sps_les_smagorinsky cannot be combined with riemann_shear_limiter".into());
        }
    }
    crate::wall_map::check_settings(prm)?;
    Ok(())
}

/// Pure host helper computing effective `(beta_low_eff, inv_vcut2)` for the low-speed fluid-fluid
/// Riemann dissipation gate (M1-118). Called from both the `listless_float4` and standard `wcsph.cu`
/// launch sites in [`Solver::launch_rates_once`].
///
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
