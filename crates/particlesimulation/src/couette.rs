//! Rotating-cylinder Couette case (M1-002, validation V-COU): an inner cylinder of radius R1 rotating
//! at ω inside a stationary outer cylinder of radius R2, axis along z through the origin, periodic in
//! z, gravity off. Fluid and dummy wall particles are placed on concentric rings (spacing ≈ dp);
//! wall rings sit at R1 − (k + ½)dp and R2 + (k + ½)dp, so the effective walls are at R1 and R2.
//!
//! With a `"film"` block (M1-118) there is no outer cylinder: gravity acts across the axis and the liquid is a thin film on the
//! inner one ([`crate::film`]).
//!
//! Production caller: the CLI `run` path (`main.rs`) for a case file with a `"couette"` block.
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::f64::consts::PI;

use crate::film::{self, FilmCase};
use crate::kinematics::RotatingBody;
use crate::neighbours::Domain;
use crate::wall_map::WallShape;
use crate::wcsph::{Derived, Solver, WallGeometry, WcsphParams};
use crate::Gpu;

fn is_zero(v: &f64) -> bool { *v == 0.0 }

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CouetteCase {
    pub r_inner_m: f64,
    /// Left out with `film`, as `sample_radii_m` and `profile_tolerance`; needed without it.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub r_outer_m: f64,
    /// Periodic axial length; rounded to a whole number of spacings.
    pub length_z_m: f64,
    pub spacing_m: f64,
    pub density_kg_m3: f64,
    /// Inner cylinder angular speed [rad/s] and linear spin-up time [s].
    pub omega_rad_s: f64,
    pub ramp_s: f64,
    /// Explicit sound speed [m/s] (no gravity scale exists here).
    pub sound_speed_m_s: f64,
    /// Steady-state averaging window [average_from_s, wcsph.end_time_s], declared before the run.
    pub average_from_s: f64,
    /// Snapshot interval (steps) inside the averaging window.
    pub sample_every_steps: u64,
    /// Radii where u_θ is compared, each at least one kernel support (2h) from both walls.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub sample_radii_m: Vec<f64>,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub profile_tolerance: f64,
    pub torque_tolerance: f64,
    pub max_particles: u64,
    /// A thin film on the inner cylinder instead of a gap full of liquid (M1-118). Absent (default): the ring case as it always was.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub film: Option<FilmCase>,
    /// Solver controls; gravity_m_s2 must be 0 (with `film`: above 0, along -y), end_time_s is the run end.
    pub wcsph: WcsphParams,
}

/// Analytic circular Couette solution.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct Analytic {
    pub a: f64,
    pub b: f64,
}

impl Analytic {
    pub fn new(r1: f64, r2: f64, omega: f64) -> Self {
        let den = r2 * r2 - r1 * r1;
        Analytic { a: -omega * r1 * r1 / den, b: omega * r1 * r1 * r2 * r2 / den }
    }
    /// u_θ(r) = A r + B / r.
    pub fn u_theta(&self, r: f64) -> f64 { self.a * r + self.b / r }
    /// Magnitude of the torque per unit length on either cylinder: 4π μ B = 4π μ ω R1² R2² / (R2² − R1²).
    pub fn torque_per_length(&self, mu: f64) -> f64 { 4.0 * PI * mu * self.b }
}

/// Points on concentric rings at radii `radii`, `nz` layers of spacing dp from z = dp/2.
/// Ring k at radius r gets round(2π r / dp) points; alternate rings are offset by half a step.
pub fn ring_points(radii: &[f64], dp: f64, nz: u32) -> Vec<[f64; 3]> {
    let mut v = Vec::new();
    for kz in 0..nz {
        let z = (kz as f64 + 0.5) * dp;
        for (k, &r) in radii.iter().enumerate() {
            let n = ((2.0 * PI * r / dp).round() as usize).max(1);
            let off = if (k + kz as usize) % 2 == 1 { 0.5 } else { 0.0 };
            for i in 0..n {
                let th = 2.0 * PI * (i as f64 + off) / n as f64;
                v.push([r * th.cos(), r * th.sin(), z]);
            }
        }
    }
    v
}

pub struct Geometry {
    pub fluid: Vec<[f64; 3]>,
    /// Start velocities of the film; empty for the ring, which starts at rest.
    pub velocity: Vec<[f64; 3]>,
    pub walls: Vec<[f64; 3]>,
    /// Groups (1 = inner rotating wall, 0 = outer stationary), normals into the fluid, depths.
    pub wall: WallGeometry,
    pub nz: u32,
    pub length_z_m: f64,
    pub domain: Domain,
}

impl CouetteCase {
    pub fn validate(&self) -> Result<(), String> {
        for (n, v) in [("r_inner_m", self.r_inner_m), ("spacing_m", self.spacing_m), ("density_kg_m3", self.density_kg_m3),
                       ("length_z_m", self.length_z_m), ("sound_speed_m_s", self.sound_speed_m_s),
                       ("torque_tolerance", self.torque_tolerance), ("wcsph.viscosity_pa_s", self.wcsph.viscosity_pa_s),
                       ("wcsph.end_time_s", self.wcsph.end_time_s), ("wcsph.cfl", self.wcsph.cfl), ("wcsph.viscous_cfl", self.wcsph.viscous_cfl), ("wcsph.h_ratio", self.wcsph.h_ratio)] {
            if !(v.is_finite() && v > 0.0) { return Err(format!("couette.{n} must be finite and > 0 (got {v})")); }
        }
        if self.film.is_none() {
            if !(self.profile_tolerance.is_finite() && self.profile_tolerance > 0.0) { return Err(format!("couette.profile_tolerance must be finite and > 0 (got {})", self.profile_tolerance)); }
            if !(self.r_outer_m > self.r_inner_m) { return Err("couette.r_outer_m must exceed r_inner_m".into()); }
            if self.wcsph.gravity_m_s2 != 0.0 { return Err("couette: wcsph.gravity_m_s2 must be 0 (gravity off)".into()); }
        }
        if !(self.omega_rad_s.is_finite() && self.omega_rad_s != 0.0) { return Err("couette.omega_rad_s must be finite and nonzero".into()); }
        if !(self.ramp_s >= 0.0 && self.average_from_s >= self.ramp_s && self.average_from_s < self.wcsph.end_time_s) {
            return Err("couette: need 0 <= ramp_s <= average_from_s < wcsph.end_time_s".into());
        }
        if self.sample_every_steps == 0 { return Err("couette.sample_every_steps must be >= 1".into()); }
        let dp = self.spacing_m;
        let support = 2.0 * self.wcsph.h_ratio * dp;
        if (self.wcsph.wall_layers as f64) * dp < support - 1e-12 { return Err("couette: wall_layers do not cover the support 2h".into()); }
        if self.r_inner_m - self.wcsph.wall_layers as f64 * dp <= 0.0 { return Err("couette: inner wall layers reach the axis; enlarge r_inner_m".into()); }
        if let Some(f) = &self.film { return film::validate(self, f); }
        if self.sample_radii_m.len() < 5 { return Err("couette: at least 5 sample_radii_m".into()); }
        for &r in &self.sample_radii_m {
            if !(r >= self.r_inner_m + support - 1e-12 && r <= self.r_outer_m - support + 1e-12) {
                return Err(format!("couette: sample radius {r} is within one kernel support ({support} m) of a wall"));
            }
        }
        Ok(())
    }

    pub fn gap_particles(&self) -> u32 { ((self.r_outer_m - self.r_inner_m) / self.spacing_m).round() as u32 }

    pub fn geometry(&self) -> Result<Geometry, String> {
        self.validate()?;
        let dp = self.spacing_m;
        let nz = (self.length_z_m / dp).round().max(1.0) as u32;
        let lz = nz as f64 * dp;
        if let Some(f) = &self.film {
            let s = film::start(self, f, nz);
            if s.pos.len() as u64 > self.max_particles.min(u32::MAX as u64) { return Err(format!("couette needs {} particles, above max_particles = {}", s.pos.len(), self.max_particles)); }
            let ext = self.r_inner_m + f.room_m;
            return Ok(Geometry { fluid: s.pos, velocity: s.vel, walls: vec![], wall: WallGeometry::default(), nz, length_z_m: lz, domain: Domain { min: [-ext, -ext, 0.0], max: [ext, ext, lz] } });
        }
        let ng = self.gap_particles();
        let gap_dp = (self.r_outer_m - self.r_inner_m) / ng as f64; // radial spacing tiling the gap exactly
        let fr: Vec<f64> = (0..ng).map(|k| self.r_inner_m + (k as f64 + 0.5) * gap_dp).collect();
        let l = self.wcsph.wall_layers;
        let inner: Vec<f64> = (0..l).map(|k| self.r_inner_m - (k as f64 + 0.5) * dp).collect();
        let outer: Vec<f64> = (0..l).map(|k| self.r_outer_m + (k as f64 + 0.5) * dp).collect();
        let fluid = ring_points(&fr, dp, nz);
        // M1-080: no wall particles with the exact-wall map.
        let (inner, outer) = if self.wcsph.exact_wall_map { (vec![], vec![]) } else { (inner, outer) };
        let wi = ring_points(&inner, dp, nz);
        let wo = ring_points(&outer, dp, nz);
        let total = (fluid.len() + wi.len() + wo.len()) as u64;
        if total > self.max_particles.min(u32::MAX as u64) {
            return Err(format!("couette needs {total} particles, above max_particles = {}", self.max_particles));
        }
        let mut groups = vec![1u32; wi.len()];
        groups.extend(std::iter::repeat_n(0u32, wo.len()));
        let radial = |p: &[f64; 3], s: f64| { let r = (p[0] * p[0] + p[1] * p[1]).sqrt(); [s * p[0] / r, s * p[1] / r, 0.0] };
        let mut normals: Vec<[f64; 3]> = wi.iter().map(|p| radial(p, 1.0)).collect();
        normals.extend(wo.iter().map(|p| radial(p, -1.0)));
        let rad = |p: &[f64; 3]| (p[0] * p[0] + p[1] * p[1]).sqrt();
        let mut depths: Vec<f64> = wi.iter().map(|p| self.r_inner_m - rad(p)).collect();
        depths.extend(wo.iter().map(|p| rad(p) - self.r_outer_m));
        let mut walls = wi;
        walls.extend(wo);
        let ext = self.r_outer_m + l as f64 * dp;
        Ok(Geometry { fluid, velocity: vec![], walls, wall: WallGeometry { groups, normals, depths }, nz, length_z_m: lz, domain: Domain { min: [-ext, -ext, 0.0], max: [ext, ext, lz] } })
    }

    /// The walls without wall particles (M1-080): the solid inner cylinder (group 1) and, without a film, everything outside the outer one, both endless along z.
    pub fn wall_shapes(&self) -> Vec<(u32, WallShape)> {
        let mut walls = vec![(1, WallShape::Cylinder { centre: [0.0; 3], radius: self.r_inner_m, half_length: f64::INFINITY })];
        if self.film.is_none() { walls.push((0, WallShape::OutsideCylinder { centre: [0.0; 3], radius: self.r_outer_m })); }
        walls
    }

    pub fn body(&self) -> RotatingBody {
        RotatingBody { origin_m: [0.0; 3], axis: [0.0, 0.0, 1.0], omega_rad_s: self.omega_rad_s, ramp_s: self.ramp_s }
    }

    pub fn analytic(&self) -> Analytic { Analytic::new(self.r_inner_m, self.r_outer_m, self.omega_rad_s) }

    pub fn reynolds(&self) -> f64 {
        self.omega_rad_s.abs() * self.r_inner_m * (self.r_outer_m - self.r_inner_m) * self.density_kg_m3 / self.wcsph.viscosity_pa_s
    }

    /// Time step from the acoustic (u_max = ω R1), viscous and body-force criteria (the last only with a film: without it there is no gravity).
    pub fn derive(&self) -> Result<Derived, String> {
        self.validate()?;
        let prm = &self.wcsph;
        let dp = self.spacing_m;
        let h = prm.h_ratio * dp;
        let c0 = self.sound_speed_m_s;
        let u_max = self.omega_rad_s.abs() * self.r_inner_m;
        if u_max > 0.1 * c0 { return Err(format!("couette: wall speed {u_max} m/s exceeds 0.1 c0; raise sound_speed_m_s")); }
        let dt_acoustic = prm.cfl * h / (c0 + u_max);
        let dt_viscous = prm.viscous_cfl * h * h * self.density_kg_m3 / prm.viscosity_pa_s;
        let dt_body = if self.film.is_some() { 0.25 * (h / prm.gravity_m_s2).sqrt() } else { f64::INFINITY };
        let dt = dt_acoustic.min(dt_viscous).min(dt_body);
        let steps = (prm.end_time_s / dt).ceil() as u64;
        if self.film.is_some() {
            let samples = ((1.0 - self.average_from_s / prm.end_time_s) * steps as f64 / self.sample_every_steps as f64) as u64;
            if samples > film::MAX_WINDOW_SAMPLES { return Err(format!("couette.film: {samples} samples in the averaging window, each read to the host; the bound is {}: raise sample_every_steps", film::MAX_WINDOW_SAMPLES)); }
        }
        Ok(Derived {
            h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: self.density_kg_m3 * dp.powi(3), wall_volume_m3: dp.powi(3),
            dt_s: prm.end_time_s / steps as f64, dt_acoustic_s: dt_acoustic, dt_viscous_s: dt_viscous, dt_body_force_s: dt_body,
            steps, depth_m: 0.0, pressure_scale_pa: 0.0, residual_velocity_threshold_m_s: 0.0,
        })
    }
}

type DynErr = Box<dyn std::error::Error>;

/// Run the case on the device and measure the V-COU acceptance quantities. `mem_free_at_start` is the
/// cuMemGetInfo free value at context start (peak memory = it minus the minimum free observed).
pub fn run(gpu: &Gpu, case: &CouetteCase, mem_free_at_start: usize) -> Result<serde_json::Value, DynErr> {
    if let Some(f) = &case.film { return film::run(gpu, case, f, mem_free_at_start); }
    let geo = case.geometry()?;
    let d = case.derive()?;
    let rho0 = case.density_kg_m3;
    let rho_init = vec![rho0; geo.fluid.len()];
    let body = case.body();
    let maps = if case.wcsph.exact_wall_map { crate::wall_map::build_maps_with_sparse(&case.wall_shapes(), case.spacing_m, d.h_m, case.wcsph.viscosity_form, case.wcsph.wall_map_sparse)? } else { Vec::new() };
    let mut solver = Solver::from_particles_with_maps(gpu, &geo.fluid, &rho_init, &geo.walls, &geo.wall, geo.domain, geo.length_z_m,
        &[body], rho0, d, case.wcsph.clone(), maps)?;
    let mem_after_alloc = gpu.ctx.mem_get_info()?.0;
    let an = case.analytic();
    let mu = case.wcsph.viscosity_pa_s;
    let scale = case.omega_rad_s.abs() * case.r_inner_m;
    let t_an = an.torque_per_length(mu);
    eprintln!("couette: {} fluid + {} wall particles ({} across the gap), dt = {:.3e} s, {} steps to t = {} s, Re = {:.4}",
        solver.n_fluid, solver.n_wall(), case.gap_particles(), d.dt_s, d.steps, case.wcsph.end_time_s, case.reynolds());
    let every_hist = (d.steps / 200).max(1);
    let avg_from_step = (case.average_from_s / d.dt_s).ceil() as u64;
    let nr = case.sample_radii_m.len();
    let half = case.spacing_m; // radial bin half-width
    let (mut sum_num, mut sum_an, mut cnt) = (vec![0.0f64; nr], vec![0.0f64; nr], vec![0u64; nr]);
    let (mut tq_in, mut tq_out, mut n_tq) = (0.0f64, 0.0f64, 0u64);
    let mut history = Vec::new();
    let mut min_free = mem_after_alloc;
    let wall = std::time::Instant::now();
    let axis = body.unit_axis();
    let mut umax = 0.0;
    let mut deepest = f64::NEG_INFINITY; // M1-080: farthest any oil was behind a wall surface, at the history samples
    for k in 1..=d.steps {
        let sample = k >= avg_from_step && (k - avg_from_step) % case.sample_every_steps == 0;
        let hist = k % every_hist == 0 || k == d.steps;
        solver.record_loads = sample || hist;
        umax = solver.step(gpu)?;
        let t_io = std::time::Instant::now();
        if solver.record_loads {
            let l = solver.wall_loads(gpu)?;
            let (ti, to) = (l[1].torque_about(body.origin_m, axis), l[0].torque_about(body.origin_m, axis));
            if sample { tq_in += ti; tq_out += to; n_tq += 1; }
            if hist {
                history.push(json!([solver.time_s, umax, ti / geo.length_z_m, to / geo.length_z_m]));
                min_free = min_free.min(gpu.ctx.mem_get_info()?.0);
                if case.wcsph.exact_wall_map {
                    deepest = solver.snapshot(gpu)?.pos.iter().map(|x| x[0].hypot(x[1])).fold(deepest, |m, r| m.max(case.r_inner_m - r).max(r - case.r_outer_m));
                }
            }
        }
        if sample {
            let snap = solver.snapshot(gpu)?;
            for (x, v) in snap.pos.iter().zip(&snap.vel) {
                let r = (x[0] * x[0] + x[1] * x[1]).sqrt();
                let ut = (x[0] * v[1] - x[1] * v[0]) / r;
                for (q, &rs) in case.sample_radii_m.iter().enumerate() {
                    if (r - rs).abs() <= half { sum_num[q] += ut; sum_an[q] += an.u_theta(r); cnt[q] += 1; }
                }
            }
        }
        solver.timers.io_s += t_io.elapsed().as_secs_f64();
    }
    gpu.stream.synchronize()?;
    let wall_s = wall.elapsed().as_secs_f64();
    let mut profile = Vec::new();
    let mut profile_ok = true;
    let mut max_err: f64 = 0.0;
    for q in 0..nr {
        let rs = case.sample_radii_m[q];
        let c = cnt[q].max(1) as f64;
        let (num, ana) = (sum_num[q] / c, sum_an[q] / c);
        let err = (num - ana) / scale;
        let ok = cnt[q] > 0 && err.abs() <= case.profile_tolerance;
        profile_ok &= ok;
        max_err = max_err.max(err.abs());
        profile.push(json!({ "radius_m": rs, "bin_half_width_m": half, "samples": cnt[q], "u_theta_measured_m_s": num,
            "u_theta_analytic_bin_mean_m_s": ana, "u_theta_analytic_at_radius_m_s": an.u_theta(rs), "error_over_omega_r1": err, "pass": ok }));
    }
    let n_tq = n_tq.max(1) as f64;
    let (tin, tout) = (tq_in / n_tq / geo.length_z_m, tq_out / n_tq / geo.length_z_m);
    // The fluid resists the inner rotation: its torque on the inner cylinder is −sign(ω) T/L.
    let sgn = case.omega_rad_s.signum();
    let torque_err = (-sgn * tin - t_an) / t_an;
    let torque_ok = torque_err.abs() <= case.torque_tolerance;
    let snap = solver.snapshot(gpu)?;
    let inside = snap.pos.iter().filter(|x| { let r = (x[0] * x[0] + x[1] * x[1]).sqrt(); x.iter().all(|v| v.is_finite()) && r > case.r_inner_m && r < case.r_outer_m }).count();
    let rho_range = snap.rho.iter().fold((f64::MAX, f64::MIN), |(a, b), &r| (a.min(r), b.max(r)));
    let peak = mem_free_at_start.saturating_sub(min_free);
    let mut rec = json!({
        "case_kind": "rotating_cylinder_couette",
        "solver": "Riemann WCSPH (acoustic Riemann p*/u*, limiter per params), Wendland C2, linear EOS, Morris viscosity, symplectic Euler; periodic z",
        "wall_model": (["rotated dummy-particle rings (wall_layers each side); inner rings group 1 moved rigidly by the prescribed rotation each step before the neighbour rebuild; ghost velocity per params.wall_velocity (mirror 2 v_w - u_i | shepard 2 v_w - u~ | extrapolated v_w - (d_j/d_i)(u_i - v_w)); rho_w = rho_i, p_w = p_i (gravity off, no wall acceleration term)", crate::wcsph::wall_density_note(&case.wcsph), crate::wcsph::wall_dissipation_note(&case.wcsph), crate::wcsph::no_penetration_note(&case.wcsph)].concat()),
        "body": body,
        "derived": d,
        "params": case.wcsph,
        "analytic": { "A_1_s": an.a, "B_m2_s": an.b, "torque_per_length_n": t_an, "formula": "u = A r + B/r; T/L = 4 pi mu omega R1^2 R2^2/(R2^2-R1^2)" },
        "reynolds": case.reynolds(),
        "reynolds_definition": "omega R1 (R2 - R1) / nu",
        "gap_particles": case.gap_particles(),
        "axial_layers": geo.nz,
        "length_z_m": geo.length_z_m,
        "fluid_particles": solver.n_fluid,
        "wall_particles": solver.n_wall(),
        "inner_wall_particles": geo.wall.groups.iter().filter(|&&g| g == 1).count(),
        "steps": solver.steps_done,
        "simulated_time_s": solver.time_s,
        "averaging_window_s": [case.average_from_s, case.wcsph.end_time_s],
        "averaging_samples": n_tq as u64,
        "wall_time_s": wall_s,
        "performance": solver.timers.report(solver.steps_done, solver.n_fluid as u64, solver.particles.count as u64, wall_s, case.wcsph.guard_interval_steps, &format!("{:?}", case.wcsph.precision).to_lowercase()),
        "device_memory": {
            "method": "cuMemGetInfo free at context start minus minimum free observed (after allocation and every history sample); includes CUDA module/context overhead",
            "peak_used_bytes": peak,
            "after_allocation_bytes": mem_free_at_start.saturating_sub(mem_after_alloc),
        },
        "history_columns": ["t_s", "max_speed_m_s", "inner_torque_per_length_n", "outer_torque_per_length_n"],
        "history": history,
        "final_max_speed_m_s": umax,
        "final_density_range_kg_m3": [rho_range.0, rho_range.1],
        "final_fluid_inside_gap": inside,
        "profile": profile,
        "torque": {
            "inner_per_length_n": tin, "outer_per_length_n": tout, "analytic_magnitude_n": t_an,
            "inner_relative_error": torque_err, "outer_over_inner": tout / tin,
            "method": "time mean over the averaging window of sum over fluid-wall pairs of (r_wall x F_pair).z, F_pair = -m_i a_ij (pressure + viscous), f64",
        },
        "acceptance": {
            "profile_max_abs_error_over_omega_r1": max_err, "profile_tolerance": case.profile_tolerance, "profile_ok": profile_ok,
            "torque_relative_error": torque_err, "torque_tolerance": case.torque_tolerance, "torque_ok": torque_ok,
            "fluid_conserved_inside_gap": inside == solver.n_fluid as usize,
            "pass": profile_ok && torque_ok && inside == solver.n_fluid as usize,
        },
    });
    crate::wcsph::name_viscosity(&mut rec, &case.wcsph);
    if let Some(t) = solver.no_penetration_totals(gpu)? { rec["no_penetration"] = json!(t); }
    if let Some(g) = solver.wall_map_guard_report(gpu)? { rec["wall_map_guard"] = g; }
    if let Some(m) = solver.wall_map_report() { rec["wall_model"] = m["model"].clone(); rec["wall_map"] = m; rec["wall_map"]["deepest_oil_in_a_wall_spacings"] = json!(deepest / case.spacing_m); }
    if let Some(t) = solver.tension_totals(gpu)? { rec["tension_control_last_load_step"] = json!(t); }
    Ok(rec)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn case() -> CouetteCase { serde_json::from_value(serde_json::from_str::<serde_json::Value>(include_str!("../../../cases/couette/couette.json")).unwrap()["couette"].clone()).unwrap() }

    #[test]
    fn analytic_profile_boundary_values_and_torque() {
        let (r1, r2, w, mu) = (0.01, 0.02, 2.0, 0.5);
        let a = Analytic::new(r1, r2, w);
        assert!((a.u_theta(r1) - w * r1).abs() < 1e-15);
        assert!(a.u_theta(r2).abs() < 1e-15);
        // Shear stress tau = mu r d(u/r)/dr = -2 mu B / r^2; torque per length = |tau| 2 pi r^2, same at any r.
        for r in [r1, 0.015, r2] {
            let t = 2.0 * mu * a.b / (r * r) * 2.0 * PI * r * r;
            assert!((t - a.torque_per_length(mu)).abs() < 1e-12);
        }
        let want = 4.0 * PI * mu * w * r1 * r1 * r2 * r2 / (r2 * r2 - r1 * r1);
        assert!((a.torque_per_length(mu) - want).abs() < 1e-15);
        // It satisfies the steady azimuthal momentum equation d/dr(1/r d(r u)/dr) = 0 (finite difference).
        let f = |r: f64| { let e = 1e-6; ((r + e) * a.u_theta(r + e) - (r - e) * a.u_theta(r - e)) / (2.0 * e) / r };
        let e = 1e-4;
        assert!(((f(0.015 + e) - f(0.015 - e)) / (2.0 * e)).abs() < 1e-3);
    }

    #[test]
    fn bundled_case_geometry() {
        let c = case();
        c.validate().unwrap();
        let g = c.geometry().unwrap();
        assert!(c.gap_particles() >= 15);
        assert_eq!(g.walls.len(), g.wall.groups.len());
        assert!(g.wall.depths.iter().all(|&d| d > 0.0 && d < c.wcsph.wall_layers as f64 * c.spacing_m));
        let r = |x: &[f64; 3]| (x[0] * x[0] + x[1] * x[1]).sqrt();
        assert!(g.fluid.iter().all(|x| r(x) > c.r_inner_m && r(x) < c.r_outer_m && x[2] > 0.0 && x[2] < g.length_z_m));
        for (w, &grp) in g.walls.iter().zip(&g.wall.groups) {
            if grp == 1 { assert!(r(w) < c.r_inner_m) } else { assert!(r(w) > c.r_outer_m) }
        }
        // Ring volume ≈ dp^3 per particle: total count matches the annulus volume within 1%.
        let vol = PI * (c.r_outer_m.powi(2) - c.r_inner_m.powi(2)) * g.length_z_m;
        assert!((g.fluid.len() as f64 * c.spacing_m.powi(3) / vol - 1.0).abs() < 0.01);
        let d = c.derive().unwrap();
        assert!(d.dt_s <= d.dt_viscous_s && d.dt_s <= d.dt_acoustic_s);
        assert!(c.reynolds() < 10.0);
    }

    /// M1-118: the film block is absent from a ring case, and nothing else of the case moved: the record of M1-002, made before it, has the same keys and numbers.
    #[test]
    fn a_ring_case_without_a_film_is_as_before() {
        let (c, old): (_, serde_json::Value) = (case(), serde_json::from_str(include_str!("../../../validation/runs/M1-002/run_record.json")).unwrap());
        let keys = |v: &serde_json::Value| v.as_object().unwrap().keys().filter(|k| *k != "wcsph").cloned().collect::<Vec<_>>();
        assert_eq!(keys(&serde_json::to_value(&c).unwrap()), keys(&old["case"]));
        let (g, d) = (c.geometry().unwrap(), c.derive().unwrap());
        assert_eq!((g.fluid.len() as u64, g.walls.len() as u64, d.steps), (old["couette"]["fluid_particles"].as_u64().unwrap(), old["couette"]["wall_particles"].as_u64().unwrap(), old["couette"]["steps"].as_u64().unwrap()));
        assert_eq!((g.fluid.clone(), g.velocity.len(), d.dt_body_force_s), (ring_points(&(0..20).map(|k| 0.01 + (k as f64 + 0.5) * ((0.02 - 0.01) / 20.0)).collect::<Vec<_>>(), 0.0005, 12), 0, f64::INFINITY));
        assert_eq!(c.wall_shapes().len(), 2);
        for (change, why) in [(("gravity", 9.81), "gravity off"), (("r_outer", 0.0), "r_outer_m must exceed"), (("profile", 0.0), "profile_tolerance must be finite and > 0")] {
            let mut c = case();
            match change { ("gravity", v) => c.wcsph.gravity_m_s2 = v, ("r_outer", v) => c.r_outer_m = v, (_, v) => c.profile_tolerance = v }
            assert!(c.validate().unwrap_err().contains(why));
        }
    }

    #[test]
    fn sample_radius_near_wall_rejected() {
        let mut c = case();
        c.sample_radii_m[0] = c.r_inner_m + c.spacing_m;
        assert!(c.validate().unwrap_err().contains("kernel support"));
    }
}
