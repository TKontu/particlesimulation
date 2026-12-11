//! Riemann WCSPH on one CUDA device (M1-001): Wendland C2 kernel, linear equation of state,
//! continuity density, low-dissipation Riemann pressure flux, Morris viscosity, gravity,
//! stationary dummy-particle walls, fixed time step from acoustic/advective/viscous/body-force
//! criteria, optional velocity relaxation to reach rest. See kernels/wcsph.cu for the pair formulas
//! and validation/runs/M1-001/NOTES.md for what carries over from the SPHinXsys 2D dam break.
//!
//! [`Solver::step`] is the seam M1 step 2 (moving bodies) extends; the CLI `run` path is its
//! production caller. Every step rebuilds the M0-002 neighbour lists on the same device buffers.
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

use cudarc::driver::{CudaFunction, CudaSlice, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;

use crate::neighbours::{Domain, NeighbourSearch};
use crate::{DeviceParticles, FillPlan, Gpu, TankCase, BLOCK_SIZE};

pub const WCSPH_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wcsph.ptx"));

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
    /// Zhang et al. low-dissipation limiter on the Riemann pressure dissipation (false: full
    /// acoustic dissipation, beta = 1; see kernels/wcsph.cu and validation/runs/M1-001/NOTES.md).
    pub riemann_dissipation_limiter: bool,
    /// Initialise density hydrostatically (rho = rho0 + rho0 g (H - z) / c0^2) instead of rho0.
    pub hydrostatic_init: bool,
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
            hydrostatic_init: true,
            riemann_dissipation_limiter: false,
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

/// Linear (Tait gamma = 1) equation of state, zero background pressure.
pub fn eos_pressure(rho: f64, rho0: f64, c0: f64) -> f64 { c0 * c0 * (rho - rho0) }
pub fn eos_density(p: f64, rho0: f64, c0: f64) -> f64 { rho0 + p / (c0 * c0) }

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
    let dt_viscous = if prm.viscosity_pa_s > 0.0 { 0.125 * h * h * rho0 / prm.viscosity_pa_s } else { f64::INFINITY };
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
    f_rates: CudaFunction,
    f_int: CudaFunction,
    pub steps_done: u64,
    pub time_s: f64,
}

fn cfg(n: u32) -> LaunchConfig {
    LaunchConfig { grid_dim: (n.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

type DynErr = Box<dyn std::error::Error>;

impl Solver {
    /// Fill the tank on the device (M0-001 kernel), append wall particles, allocate all state.
    pub fn new(gpu: &Gpu, case: &TankCase, plan: &FillPlan, prm: WcsphParams) -> Result<Self, DynErr> {
        let d = derive(case, &prm)?;
        let fluid = gpu.fill(plan, case.spacing_m)?;
        let mut pos = gpu.read_back(&fluid)?;
        drop(fluid);
        let walls = wall_positions(case, prm.wall_layers);
        let total = plan.count as u64 + walls.len() as u64;
        if total > case.max_particles.min(u32::MAX as u64) {
            return Err(format!("fluid + wall particles = {total} exceed max_particles = {}", case.max_particles).into());
        }
        let rho0 = case.density_kg_m3;
        let g = prm.gravity_m_s2;
        let rho_init: Vec<f64> = pos.iter().map(|x| {
            if prm.hydrostatic_init { eos_density(rho0 * g * (d.depth_m - x[2]), rho0, d.c0_m_s) } else { rho0 }
        }).collect();
        pos.extend_from_slice(&walls);
        let particles = gpu.upload(&pos)?;
        let n = particles.count;
        let mut search = NeighbourSearch::new(gpu, solver_domain(case, prm.wall_layers), d.support_m, prm.max_neighbours, n)?;
        search.update(gpu, &particles)?;
        let nf = (plan.count as usize).max(1);
        let s = &gpu.stream;
        let module = gpu.ctx.load_module(Ptx::from_src(WCSPH_PTX))?;
        let rho = if plan.count > 0 { s.clone_htod(&rho_init)? } else { s.alloc_zeros(1)? };
        Ok(Self {
            particles, n_fluid: plan.count, search, d, rho0,
            vx: s.alloc_zeros(nf)?, vy: s.alloc_zeros(nf)?, vz: s.alloc_zeros(nf)?, rho,
            ax: s.alloc_zeros(nf)?, ay: s.alloc_zeros(nf)?, az: s.alloc_zeros(nf)?, drho: s.alloc_zeros(nf)?,
            max_u2: s.alloc_zeros(1)?, non_finite: s.alloc_zeros(1)?,
            f_rates: module.load_function("ps_wcsph_rates")?,
            f_int: module.load_function("ps_wcsph_integrate")?,
            prm, steps_done: 0, time_s: 0.0,
        })
    }

    /// Velocity factor for the step starting at `self.time_s` (1.0 = relaxation off).
    pub fn damping_factor(&self) -> f64 {
        if self.prm.damping_time_s > 0.0 && self.time_s < self.prm.damping_end_s {
            (-self.d.dt_s / self.prm.damping_time_s).exp()
        } else {
            1.0
        }
    }

    /// Advance one step: neighbour rebuild on the live buffers, rates, kick-drift. Returns max |u|
    /// over fluid after the step. Neighbour overflow and non-finite state are errors.
    pub fn step(&mut self, gpu: &Gpu) -> Result<f64, DynErr> {
        let n = self.n_fluid;
        if n == 0 { return Ok(0.0); }
        self.search.update(gpu, &self.particles)?;
        let s = gpu.stream.clone();
        let (h, alpha, m, vw, rho0, c0, mu, gz) = (self.d.h_m, wendland_alpha(self.d.h_m), self.d.particle_mass_kg,
            self.d.wall_volume_m3, self.rho0, self.d.c0_m_s, self.prm.viscosity_pa_s, -self.prm.gravity_m_s2);
        let (dt, damp) = (self.d.dt_s, self.damping_factor());
        let max_nb = self.search.max_neighbours;
        let limiter: i32 = self.prm.riemann_dissipation_limiter.into();
        s.memset_zeros(&mut self.max_u2)?;
        s.memset_zeros(&mut self.non_finite)?;
        let p = &mut self.particles;
        // SAFETY: argument order/types match kernels/wcsph.cu; fluid buffers hold >= n_fluid entries,
        // positions and neighbour lists hold >= count (fluid + wall) entries.
        unsafe {
            let mut b = s.launch_builder(&self.f_rates);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho)
                .arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&max_nb)
                .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&rho0).arg(&c0).arg(&mu).arg(&gz).arg(&limiter)
                .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho);
            b.launch(cfg(n))?;
            let mut b = s.launch_builder(&self.f_int);
            b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                .arg(&mut self.rho).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&self.drho)
                .arg(&n).arg(&dt).arg(&damp).arg(&mut self.max_u2).arg(&mut self.non_finite);
            b.launch(cfg(n))?;
        }
        let bad = s.clone_dtoh(&self.non_finite)?[0];
        let umax = f64::from_bits(s.clone_dtoh(&self.max_u2)?[0]).sqrt();
        self.steps_done += 1;
        self.time_s = self.steps_done as f64 * dt;
        if bad > 0 {
            return Err(format!("{bad} fluid particles became non-finite at step {}", self.steps_done).into());
        }
        if umax > 0.1 * c0 {
            return Err(format!("max |u| = {umax} m/s exceeds 0.1 c0 = {} m/s at step {}: sound speed assumption broken", 0.1 * c0, self.steps_done).into());
        }
        Ok(umax)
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

    pub fn pressure(&self, rho: f64) -> f64 { eos_pressure(rho, self.rho0, self.d.c0_m_s) }
}

#[cfg(test)]
mod tests {
    use super::*;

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

    #[test]
    fn shepard_sample_of_uniform_field() {
        let pos = vec![[0.0, 0.0, 0.0], [0.01, 0.0, 0.0]];
        let v = sample_pressure([0.005, 0.0, 0.0], &pos, &[5.0, 5.0], &[1000.0, 1000.0], 1e-3, 0.013).unwrap();
        assert!((v - 5.0).abs() < 1e-12);
        assert!(sample_pressure([1.0, 0.0, 0.0], &pos, &[5.0, 5.0], &[1000.0, 1000.0], 1e-3, 0.013).is_none());
    }
}
