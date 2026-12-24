//! Dam break (M1-012, decision 0007 item 3): the Lobovský et al. (2014) H = 300 mm tank as a quasi-2-D slab.
//!
//! Geometry (validation/data/dam_break/README.md, draft geometry): x horizontal along the tank, y vertical
//! (gravity −y), z the periodic slab axis (`slab_layers` lattice layers, no walls in z), so the flow is 2-D in
//! x–y. A closed box [0, Lx] × [0, Ly] of dummy wall particles (`wall_layers` thick, floor, lid and both end
//! walls) holds a water column [0, a] × [0, H] released at t = 0 (instant gate removal). M1-030: the column may
//! start elsewhere (`column_origin_m`) and with a uniform velocity (`initial_velocity_m_s`).
//!
//! Probes: wall pressure gauges on the x–y plane (Shepard mean of the fluid pressure over the gauge line along
//! z, kernels/probes.cu) and the surge front (max x of fluid with y < `front_band_m`), both read back every
//! `probe_interval_steps` steps and streamed to a CSV (bounded: one row of 1 + 1 + n_probes numbers per
//! sample). The comparison against the accepted metric is validation/runs/M1-012/compare.py.
//!
//! M1-118, both absent by default: `falling_cubes` starts a field of small cubes of liquid above the column (the start of
//! validation/runs/M1-093/fall), `state_times_s` writes all fluid with z, velocity and pressure at given times.
//!
//! Production caller: the CLI `run` path (`main.rs`) for a case file with a `"dam_break"` block.
use cudarc::driver::{CudaFunction, CudaSlice, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::io::Write;

use crate::neighbours::Domain;
use crate::wcsph::{box_wall_geometry, eos_density, Derived, Snapshot, Solver, WallGeometry, WcsphParams};
use crate::{Gpu, BLOCK_SIZE};

pub const PROBES_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/probes.ptx"));

/// A wall pressure gauge at (x, y) on the slab plane.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PressureProbe {
    pub name: String,
    pub x_m: f64,
    pub y_m: f64,
    /// M1-019: sensing-face diameter [m]. When set, an additional area-averaged reading of this gauge is written
    /// (column `pa_<name>_pa`): kernel interpolation at equal-area quadrature points on a disk of this diameter on
    /// the wall plane x = x_m, centred at (y_m, slab mid-plane), averaged. Lobovský et al. (2014) §2.5.2: 4.2 mm.
    /// Absent (default): no area column, output unchanged.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sensor_diameter_m: Option<f64>,
}

/// Equal-area quadrature on a disk of radius r in the (y, z) plane: points of a square grid of pitch r/2 inside the
/// disk (13 points, symmetric). Offsets (dy, dz) [m].
pub fn disk_quadrature(r: f64) -> Vec<[f64; 2]> {
    let mut v = Vec::new();
    for i in -2i32..=2 { for j in -2i32..=2 { if i * i + j * j <= 4 { v.push([i as f64 * 0.5 * r, j as f64 * 0.5 * r]); } } }
    v
}

/// M1-118: cubes of liquid that fall onto the column, which is then a bath. Places, speeds and the small offset are those of
/// validation/runs/M1-093/fall/main.rs.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FallingCubes {
    /// Lower left corner (x, y) of the field, a multiple of `spacing_m`; along the slab it starts at z = 0.
    pub origin_m: [f64; 2],
    /// Cubes along x, y and z.
    pub count: [u32; 3],
    /// Edge of a cube and free space between two cubes [particle spacings].
    pub edge_spacings: u32,
    pub gap_spacings: u32,
    /// Velocity (x, y) of every cube at t = 0.
    pub velocity_m_s: [f64; 2],
    /// Every particle, also of the column, starts up to this far from its lattice place along each axis [spacings]. The numbers are fixed
    /// (SplitMix64 from [`START_SEED`]), so that a case has one start.
    pub start_jitter_spacings: f64,
}

/// Seed of the start offsets, as in validation/runs/M1-093/fall.
pub const START_SEED: u64 = 93;

/// SplitMix64, even numbers in [-1, 1).
fn split_mix(mut seed: u64) -> impl FnMut() -> f64 {
    move || {
        seed = seed.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = seed;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64 * 2.0 - 1.0
    }
}

impl FallingCubes {
    /// Cells the field takes along x, y and z, with the free space behind the last cube.
    fn cells(&self) -> [u64; 3] { self.count.map(|c| c as u64 * (self.edge_spacings as u64 + self.gap_spacings as u64)) }

    /// Whether the lattice cell (i, j, k) belongs to a cube.
    fn holds(&self, cell: [i64; 3], dp: f64) -> bool {
        let pitch = self.edge_spacings as i64 + self.gap_spacings as i64;
        let from = [(self.origin_m[0] / dp).round() as i64, (self.origin_m[1] / dp).round() as i64, 0];
        (0..3).all(|q| { let c = cell[q] - from[q]; c >= 0 && c / pitch < self.count[q] as i64 && c % pitch < self.edge_spacings as i64 })
    }

    fn validate(&self, case: &DamBreakCase) -> Result<(), String> {
        let (dp, t) = (case.spacing_m, case.tank_size_m);
        let no = |why: String| Err(format!("dam_break.falling_cubes: {why}"));
        let on_lattice = |v: f64| (v / dp - (v / dp).round()).abs() < 1e-6;
        if !self.origin_m.iter().all(|v| v.is_finite() && *v >= 0.0 && on_lattice(*v)) { return no(format!("origin_m = {:?} must be finite, >= 0 and a multiple of spacing_m", self.origin_m)); }
        if self.edge_spacings == 0 || self.count.contains(&0) { return no("edge_spacings and count must be >= 1".into()); }
        if !self.velocity_m_s.iter().all(|v| v.is_finite()) { return no("velocity_m_s must be finite".into()); }
        if !(0.0..0.5).contains(&self.start_jitter_spacings) { return no(format!("start_jitter_spacings = {} must be >= 0 and below 0.5", self.start_jitter_spacings)); }
        let n = self.cells();
        for q in 0..2 {
            if self.origin_m[q] + (n[q] - self.gap_spacings as u64) as f64 * dp > t[q] + 1e-9 { return no("the field must fit in the tank".into()); }
        }
        if n[2] > case.slab_layers as u64 { return no(format!("{} layers along the slab, which has {}: a cube would touch its own image", n[2], case.slab_layers)); }
        if self.origin_m[1] < case.column_origin_m.map_or(0.0, |o| o[1]) + case.column_m[1] - 1e-9 { return no("the field must start above the column".into()); }
        if case.wcsph.hydrostatic_init { return no("needs wcsph.hydrostatic_init = false: that start takes the pressure from the depth below the top of the column".into()); }
        Ok(())
    }

    /// Speed of the highest cube after a free fall to the floor.
    fn speed_at_floor(&self, case: &DamBreakCase) -> f64 {
        let top = self.origin_m[1] + self.cells()[1] as f64 * case.spacing_m;
        (self.velocity_m_s.iter().map(|v| v * v).sum::<f64>() + 2.0 * case.wcsph.gravity_m_s2 * top).sqrt()
    }
}

/// M1-118: largest total of the states a case may ask for with `state_times_s`.
pub const MAX_STATE_BYTES: u64 = 2_000_000_000;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamBreakCase {
    /// Tank interior [0, Lx] × [0, Ly] (x along the tank, y up).
    pub tank_size_m: [f64; 2],
    /// Water column [0, a] × [0, H] at t = 0.
    pub column_m: [f64; 2],
    /// M1-030: lower left corner (x, y) of the column, a multiple of `spacing_m`. Absent (default): [0, 0], output unchanged.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub column_origin_m: Option<[f64; 2]>,
    /// M1-030: uniform velocity (x, y) of the column at t = 0. Absent (default): at rest, output unchanged.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub initial_velocity_m_s: Option<[f64; 2]>,
    pub spacing_m: f64,
    /// Lattice layers along the periodic z axis (slab thickness = slab_layers × spacing_m).
    pub slab_layers: u32,
    pub density_kg_m3: f64,
    pub sound_speed_m_s: f64,
    pub probes: Vec<PressureProbe>,
    /// Front tracker band: fluid with y below this counts towards the front [m].
    pub front_band_m: f64,
    /// Probe readback interval [steps]; the output rate is 1 / (interval × dt).
    pub probe_interval_steps: u32,
    /// Times [s] at which a frame CSV (one z layer) is written when frames are requested.
    #[serde(default)]
    pub frame_times_s: Vec<f64>,
    /// M1-118: cubes of liquid falling onto the column. Absent (default): the start is unchanged.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub falling_cubes: Option<FallingCubes>,
    /// M1-118: times [s], ascending, at which all fluid is written beside the probe CSV ([`write_state`]): at the first step at or after each
    /// time. Times after the end of the run are not written; the record counts both. Absent (default): no file, no read-back, record unchanged.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub state_times_s: Vec<f64>,
    /// Allocation limit on fluid + wall particles, checked before any device work.
    pub max_particles: u64,
    /// Solver controls; gravity acts along −y; end_time_s is the run end.
    pub wcsph: WcsphParams,
}

pub struct InitialState {
    pub fluid: Vec<[f64; 3]>,
    /// Velocity per fluid particle with `falling_cubes`; else empty, and `initial_velocity_m_s` holds for all.
    pub velocities: Vec<[f64; 3]>,
    pub walls: Vec<[f64; 3]>,
    pub domain: Domain,
    pub period_z_m: f64,
}

impl DamBreakCase {
    pub fn validate(&self) -> Result<(), String> {
        for (n, v) in [("spacing_m", self.spacing_m), ("density_kg_m3", self.density_kg_m3), ("sound_speed_m_s", self.sound_speed_m_s),
                       ("front_band_m", self.front_band_m), ("wcsph.end_time_s", self.wcsph.end_time_s), ("wcsph.cfl", self.wcsph.cfl),
                       ("wcsph.h_ratio", self.wcsph.h_ratio), ("wcsph.gravity_m_s2", self.wcsph.gravity_m_s2), ("wcsph.viscous_cfl", self.wcsph.viscous_cfl)] {
            if !(v.is_finite() && v > 0.0) { return Err(format!("dam_break.{n} must be finite and > 0 (got {v})")); }
        }
        if !(self.wcsph.viscosity_pa_s.is_finite() && self.wcsph.viscosity_pa_s >= 0.0) { return Err("dam_break.wcsph.viscosity_pa_s must be >= 0".into()); }
        crate::wcsph::validate_run_controls(&self.wcsph)?;
        let (t, c) = (self.tank_size_m, self.column_m);
        if !(t.iter().chain(c.iter()).all(|v| v.is_finite() && *v > 0.0)) { return Err("dam_break: tank_size_m and column_m must be positive".into()); }
        if c[0] > t[0] || c[1] > t[1] { return Err("dam_break: the water column must fit in the tank".into()); }
        if let Some(o) = self.column_origin_m {
            let on_lattice = |v: f64| (v / self.spacing_m - (v / self.spacing_m).round()).abs() < 1e-6;
            if !o.iter().all(|v| v.is_finite() && *v >= 0.0 && on_lattice(*v)) {
                return Err(format!("dam_break: column_origin_m = {o:?} must be finite, >= 0 and a multiple of spacing_m"));
            }
            if (0..2).any(|k| o[k] + c[k] > t[k] + 1e-9) { return Err("dam_break: the water column at column_origin_m must fit in the tank".into()); }
        }
        if self.initial_velocity_m_s.is_some_and(|v| !v.iter().all(|x| x.is_finite())) { return Err("dam_break: initial_velocity_m_s must be finite".into()); }
        if let Some(f) = &self.falling_cubes { f.validate(self)?; }
        if !self.state_times_s.iter().all(|t| t.is_finite() && *t >= 0.0) || !self.state_times_s.is_sorted() { return Err("dam_break: state_times_s must be finite, >= 0 and ascending".into()); }
        if (self.wcsph.wall_layers as f64) * self.spacing_m < 2.0 * self.wcsph.h_ratio * self.spacing_m - 1e-12 {
            return Err("dam_break: wall_layers do not cover the support 2h".into());
        }
        // The neighbour grid needs at least 3 cells of edge >= support along the period.
        if (self.slab_layers as f64) < 3.0 * 2.0 * self.wcsph.h_ratio * (1.0 + 1e-9) {
            return Err(format!("dam_break: slab_layers = {} must be >= 3 supports (6 h_ratio = {})", self.slab_layers, 6.0 * self.wcsph.h_ratio));
        }
        if self.probe_interval_steps == 0 { return Err("dam_break.probe_interval_steps must be >= 1".into()); }
        if self.probes.is_empty() { return Err("dam_break needs at least one pressure probe".into()); }
        for p in &self.probes {
            if let Some(dm) = p.sensor_diameter_m { if !(dm.is_finite() && dm > 0.0) { return Err(format!("dam_break: probe {} sensor_diameter_m must be > 0", p.name)); } }
            if !(p.x_m >= 0.0 && p.x_m <= t[0] && p.y_m >= 0.0 && p.y_m <= t[1]) { return Err(format!("dam_break: probe {} lies outside the tank", p.name)); }
        }
        Ok(())
    }

    /// Speed scale: free fall from the column height, sqrt(2 g H).
    pub fn speed_scale(&self) -> f64 { (2.0 * self.wcsph.gravity_m_s2 * self.column_m[1]).sqrt() }

    /// Time step from acoustic (u_max = 0.1 c0), viscous and body-force criteria (as tank_drain).
    pub fn derive(&self) -> Result<Derived, String> {
        self.validate()?;
        let prm = &self.wcsph;
        let dp = self.spacing_m;
        let h = prm.h_ratio * dp;
        let c0 = self.sound_speed_m_s;
        let u = self.speed_scale();
        // The surge front runs at about 2 sqrt(g H) = 1.41 sqrt(2 g H): the guard u <= 0.1 c0 needs c0 >= 15 sqrt(2 g H).
        if c0 < 15.0 * u { return Err(format!("dam_break: sound_speed_m_s = {c0} is below 15 x sqrt(2 g H) = {} m/s", 15.0 * u)); }
        // M1-030: an initial speed comes on top of that front speed (1.5 sqrt(2 g H)) in the same 0.1 c0 limit.
        if let Some([vx, vy]) = self.initial_velocity_m_s {
            let v = vx.hypot(vy);
            if v + 1.5 * u > 0.1 * c0 { return Err(format!("dam_break: initial speed {v} + 1.5 x sqrt(2 g H) = {} m/s exceeds 0.1 c0 = {} m/s", v + 1.5 * u, 0.1 * c0)); }
        }
        if let Some(v) = self.falling_cubes.as_ref().map(|f| f.speed_at_floor(self)) {
            if v > 0.1 * c0 { return Err(format!("dam_break: the falling cubes reach {v} m/s, above 0.1 c0 = {} m/s", 0.1 * c0)); }
        }
        let g = prm.gravity_m_s2;
        let dt_acoustic = prm.cfl * h / (c0 + prm.speed_guard_fraction * c0); // u_max = guard speed (0.1 c0 default)
        let dt_viscous = if prm.viscosity_pa_s > 0.0 { prm.viscous_cfl * h * h * self.density_kg_m3 / prm.viscosity_pa_s } else { f64::INFINITY };
        let dt_body = 0.25 * (h / g).sqrt();
        let dt = dt_acoustic.min(dt_viscous).min(dt_body);
        let steps = (prm.end_time_s / dt).ceil() as u64;
        // One state per step at most, with room for how a time is rounded.
        if let Some(q) = self.state_times_s.windows(2).find(|q| q[1] - q[0] < 2.0 * dt) { return Err(format!("dam_break: state_times_s {} and {} lie closer than two time steps ({dt} s each)", q[0], q[1])); }
        Ok(Derived {
            h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: self.density_kg_m3 * dp.powi(3), wall_volume_m3: dp.powi(3),
            dt_s: prm.end_time_s / steps as f64, dt_acoustic_s: dt_acoustic, dt_viscous_s: dt_viscous, dt_body_force_s: dt_body,
            steps, depth_m: self.column_m[1], pressure_scale_pa: self.density_kg_m3 * g * self.column_m[1], residual_velocity_threshold_m_s: 0.0,
        })
    }

    /// Water column lattice, closed box of wall particles, z-periodic domain.
    pub fn initial_state(&self) -> Result<InitialState, String> {
        self.validate()?;
        let dp = self.spacing_m;
        let n = |e: f64| (e / dp * (1.0 + 1e-9)).floor() as i64;
        let (nx, ny) = (n(self.tank_size_m[0]), n(self.tank_size_m[1]));
        let (ax, ay) = (n(self.column_m[0]), n(self.column_m[1]));
        let [ox, oy] = self.column_origin_m.unwrap_or([0.0; 2]).map(|v| (v / dp).round() as i64);
        let nz = self.slab_layers as i64;
        let l = self.wcsph.wall_layers as i64;
        let (mut fluid, mut velocities, mut walls) = (Vec::new(), Vec::new(), Vec::new());
        let mut random = split_mix(START_SEED);
        let rest = self.initial_velocity_m_s.map_or([0.0; 3], |v| [v[0], v[1], 0.0]);
        for k in 0..nz {
            for j in -l..ny + l {
                for i in -l..nx + l {
                    let p = [(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp];
                    let interior = i >= 0 && i < nx && j >= 0 && j < ny;
                    if !interior { if !self.wcsph.exact_wall_map { walls.push(p); } continue; }
                    let in_column = i >= ox && i < ox + ax && j >= oy && j < oy + ay;
                    let Some(cubes) = &self.falling_cubes else { if in_column { fluid.push(p); } continue; };
                    if in_column || cubes.holds([i, j, k], dp) {
                        let mut q = p.map(|v| v + cubes.start_jitter_spacings * dp * random());
                        q[2] = q[2].rem_euclid(nz as f64 * dp);
                        fluid.push(q);
                        velocities.push(if in_column { rest } else { [cubes.velocity_m_s[0], cubes.velocity_m_s[1], 0.0] });
                    }
                }
            }
        }
        let total = fluid.len() as u64 + walls.len() as u64;
        if total > self.max_particles.min(u32::MAX as u64) { return Err(format!("dam_break needs {total} particles, above max_particles = {}", self.max_particles)); }
        let bytes = self.state_times_s.len() as u64 * state_bytes(fluid.len() as u64);
        if bytes > MAX_STATE_BYTES { return Err(format!("dam_break: {} states of {} particles take {bytes} bytes, above the limit of {MAX_STATE_BYTES}", self.state_times_s.len(), fluid.len())); }
        let pad = l as f64 * dp;
        let period = nz as f64 * dp;
        let t = self.tank_size_m;
        Ok(InitialState { fluid, velocities, walls, domain: Domain { min: [-pad, -pad, 0.0], max: [t[0] + pad, t[1] + pad, period] }, period_z_m: period })
    }
}

/// Probe kernel and its small device buffers.
pub struct DeviceProbes {
    f: CudaFunction,
    px: CudaSlice<f64>,
    py: CudaSlice<f64>,
    out: CudaSlice<f64>,
    front: CudaSlice<u64>,
    n: u32,
}

/// Area-averaged sensors (M1-019): quadrature points and the device kernel.
pub struct DeviceAreaProbes {
    f: CudaFunction,
    qx: CudaSlice<f64>,
    qy: CudaSlice<f64>,
    qz: CudaSlice<f64>,
    out: CudaSlice<f64>,
    /// Quadrature points per sensor, in case.probes order (0 for a gauge without a diameter).
    counts: Vec<usize>,
    period_z: f64,
}

impl DeviceAreaProbes {
    pub fn new(gpu: &Gpu, probes: &[PressureProbe], period_z: f64) -> Result<Self, DynErr> {
        let module = gpu.ctx.load_module(Ptx::from_src(PROBES_PTX))?;
        let (mut qx, mut qy, mut qz, mut counts) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for p in probes {
            let pts = p.sensor_diameter_m.map(|d| disk_quadrature(0.5 * d)).unwrap_or_default();
            counts.push(pts.len());
            for o in pts { qx.push(p.x_m); qy.push(p.y_m + o[0]); qz.push(0.5 * period_z + o[1]); }
        }
        let s = &gpu.stream;
        let n = qx.len().max(1);
        Ok(Self { f: module.load_function("ps_dam_break_area_probes")?, qx: s.clone_htod(&pad(qx, n))?, qy: s.clone_htod(&pad(qy, n))?,
                  qz: s.clone_htod(&pad(qz, n))?, out: s.alloc_zeros(2 * n)?, counts, period_z })
    }

    pub fn any(&self) -> bool { self.counts.iter().any(|&c| c > 0) }

    /// Area-averaged pressure per gauge (None: no diameter, or no fluid near any point of the face).
    pub fn read(&mut self, gpu: &Gpu, solver: &Solver, rho0: f64) -> Result<Vec<Option<f64>>, DynErr> {
        let np: usize = self.counts.iter().sum();
        if np == 0 { return Ok(vec![None; self.counts.len()]); }
        let s = &gpu.stream;
        s.memset_zeros(&mut self.out)?;
        let (p, rho, removed) = solver.fluid_buffers();
        let nf = solver.n_fluid;
        let (c0, m, h) = (solver.d.c0_m_s, solver.d.particle_mass_kg, solver.d.h_m);
        let npu = u32::try_from(np)?;
        let cfg = LaunchConfig { grid_dim: (nf.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 };
        // SAFETY: argument order/types match ps_dam_break_area_probes; fluid buffers hold >= n_fluid entries, point buffers np.
        unsafe {
            let mut b = s.launch_builder(&self.f);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(rho).arg(removed).arg(&nf).arg(&rho0).arg(&c0).arg(&m).arg(&h).arg(&self.period_z)
                .arg(&self.qx).arg(&self.qy).arg(&self.qz).arg(&npu).arg(&mut self.out);
            b.launch(cfg)?;
        }
        let out = s.clone_dtoh(&self.out)?;
        Ok(area_average(&out, &self.counts))
    }
}

fn pad(mut v: Vec<f64>, n: usize) -> Vec<f64> { v.resize(n, 0.0); v }

/// Per-gauge mean over its quadrature points of the Shepard ratio (host side, tested). A point with no fluid in its
/// support reads 0 Pa gauge (air); a gauge with no wet point reads None.
pub fn area_average(out: &[f64], counts: &[usize]) -> Vec<Option<f64>> {
    let mut k = 0;
    counts.iter().map(|&c| {
        let pts = &out[2 * k..2 * (k + c)];
        k += c;
        let wet = pts.chunks(2).any(|q| q[1] > 0.0);
        (c > 0 && wet).then(|| pts.chunks(2).map(|q| if q[1] > 0.0 { q[0] / q[1] } else { 0.0 }).sum::<f64>() / c as f64)
    }).collect()
}

/// One probe reading: pressures [Pa] (None: no fluid in the gauge support) and the front x [m] (None: no fluid in the band).
#[derive(Debug, Clone, PartialEq)]
pub struct Reading {
    pub pressure_pa: Vec<Option<f64>>,
    pub front_x_m: Option<f64>,
}

impl DeviceProbes {
    pub fn new(gpu: &Gpu, probes: &[PressureProbe]) -> Result<Self, DynErr> {
        let module = gpu.ctx.load_module(Ptx::from_src(PROBES_PTX))?;
        let s = &gpu.stream;
        let xs: Vec<f64> = probes.iter().map(|p| p.x_m).collect();
        let ys: Vec<f64> = probes.iter().map(|p| p.y_m).collect();
        Ok(Self { f: module.load_function("ps_dam_break_probes")?, px: s.clone_htod(&xs)?, py: s.clone_htod(&ys)?,
                  out: s.alloc_zeros(2 * probes.len())?, front: s.alloc_zeros(1)?, n: u32::try_from(probes.len())? })
    }

    /// Sample the solver's current state (one launch, one readback of 2 n_probes + 1 numbers).
    pub fn read(&mut self, gpu: &Gpu, solver: &Solver, rho0: f64, front_band: f64) -> Result<Reading, DynErr> {
        let s = &gpu.stream;
        s.memset_zeros(&mut self.out)?;
        s.memset_zeros(&mut self.front)?;
        let (p, rho, removed) = solver.fluid_buffers();
        let nf = solver.n_fluid;
        let (c0, m, h) = (solver.d.c0_m_s, solver.d.particle_mass_kg, solver.d.h_m);
        let cfg = LaunchConfig { grid_dim: (nf.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 };
        // SAFETY: argument order/types match ps_dam_break_probes; fluid buffers hold >= n_fluid entries, probe buffers n.
        unsafe {
            let mut b = s.launch_builder(&self.f);
            b.arg(&p.x).arg(&p.y).arg(rho).arg(removed).arg(&nf).arg(&rho0).arg(&c0).arg(&m).arg(&h)
                .arg(&self.px).arg(&self.py).arg(&self.n).arg(&front_band).arg(&mut self.out).arg(&mut self.front);
            b.launch(cfg)?;
        }
        let out = s.clone_dtoh(&self.out)?;
        let bits = s.clone_dtoh(&self.front)?[0];
        Ok(reading_from(&out, bits))
    }
}

/// Shepard ratio per probe and the front from the raw kernel output (host side, tested).
pub fn reading_from(out: &[f64], front_bits: u64) -> Reading {
    let pressure_pa = out.chunks(2).map(|c| (c[1] > 0.0).then(|| c[0] / c[1])).collect();
    Reading { pressure_pa, front_x_m: (front_bits != 0).then(|| f64::from_bits(front_bits)) }
}

type DynErr = Box<dyn std::error::Error>;

pub fn build_solver(gpu: &Gpu, case: &DamBreakCase) -> Result<(Solver, InitialState, Derived), DynErr> {
    let st = case.initial_state()?;
    let d = case.derive()?;
    let (rho0, g, hcol) = (case.density_kg_m3, case.wcsph.gravity_m_s2, case.column_origin_m.map_or(0.0, |o| o[1]) + case.column_m[1]);
    let rho_init: Vec<f64> = st.fluid.iter().map(|p| {
        if case.wcsph.hydrostatic_init { eos_density(rho0 * g * (hcol - p[1]), rho0, d.c0_m_s) } else { rho0 }
    }).collect();
    let nw = st.walls.len();
    let plan = |ext: f64| (ext / case.spacing_m * (1.0 + 1e-9)).floor() * case.spacing_m; // as initial_state
    let (normals, depths) = if case.wcsph.wall_no_penetration { box_wall_geometry(&st.walls, [plan(case.tank_size_m[0]), plan(case.tank_size_m[1]), f64::INFINITY]) }
        else { (vec![[0.0; 3]; nw], vec![0.0; nw]) };
    let wg = WallGeometry { groups: vec![0; nw], normals, depths };
    // M1-080: the box without wall particles, endless along the slab axis.
    let maps = if case.wcsph.exact_wall_map {
        let space = crate::wall_map::WallShape::Outside { lo: [0.0, 0.0, f64::NEG_INFINITY], hi: [plan(case.tank_size_m[0]), plan(case.tank_size_m[1]), f64::INFINITY] };
        crate::wall_map::build_maps_with_sparse(&[(0, space)], case.spacing_m, d.h_m, case.wcsph.viscosity_form, case.wcsph.wall_map_sparse)?
    } else { Vec::new() };
    let mut solver = Solver::from_particles_with_maps(gpu, &st.fluid, &rho_init, &st.walls, &wg, st.domain, st.period_z_m, &[], rho0, d, case.wcsph.clone(), maps)?;
    solver.gravity = [0.0, -g, 0.0];
    if !st.velocities.is_empty() { solver.set_velocities(gpu, &st.velocities)?; }
    else if let Some([vx, vy]) = case.initial_velocity_m_s { solver.set_velocities(gpu, &vec![[vx, vy, 0.0]; st.fluid.len()])?; }
    Ok((solver, st, d))
}

/// Fluid of the first z layer (x, y, |u|, p) for a frame CSV.
fn write_frame(dir: &std::path::Path, t: f64, solver: &Solver, gpu: &Gpu, dp: f64) -> Result<(), DynErr> {
    std::fs::create_dir_all(dir)?;
    let snap = solver.snapshot(gpu)?;
    let mut f = std::io::BufWriter::new(std::fs::File::create(dir.join(format!("frame_t{:.3}.csv", t)))?);
    writeln!(f, "# t_s={t}; fluid of the first z layer (z < spacing)")?;
    writeln!(f, "x,y,speed,p")?;
    for i in 0..snap.pos.len() {
        let (p, v) = (snap.pos[i], snap.vel[i]);
        if p[2] >= dp { continue; }
        writeln!(f, "{:.5e},{:.5e},{:.4e},{:.4e}", p[0], p[1], (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt(), solver.pressure(snap.rho[i]))?;
    }
    Ok(())
}

/// Size of one state file of `n` particles.
pub fn state_bytes(n: u64) -> u64 { 16 + 28 * n }

/// M1-118: all fluid at one time in the form of validation/runs/M1-093/fall, which the readers of M1-093 and M1-096 know: f64 number of particles,
/// f64 time [s], then f32 x y z u v w p per particle, little endian. Place in the file = particle number, the same in every state of a run.
pub fn write_state(f: impl Write, t: f64, snap: &Snapshot, pressure: impl Fn(f64) -> f64) -> std::io::Result<()> {
    let mut f = std::io::BufWriter::new(f);
    for v in [snap.pos.len() as f64, t] { f.write_all(&v.to_le_bytes())?; }
    for ((x, u), rho) in snap.pos.iter().zip(&snap.vel).zip(&snap.rho) {
        for v in x.iter().chain(u).chain([&pressure(*rho)]) { f.write_all(&(*v as f32).to_le_bytes())?; }
    }
    f.flush()
}

/// The states of `state_times_s`, one read back and written at a time, as `state_NNNN.bin` (NNNN: place of the time in the case file).
struct StateOutput { dir: std::path::PathBuf, times: Vec<f64>, written: Vec<f64>, seconds: f64 }

/// Whether the state for time `want` is due at time `t`: at the first step at or after it. The small room is for the rounding of a time that is a whole number of steps.
fn state_due(want: f64, t: f64, dt: f64) -> bool { t >= want - 1e-6 * dt }

impl StateOutput {
    /// Folder of the states: beside the probe CSV, `x_probes.csv` -> `x_states`.
    fn folder(probe_csv: &std::path::Path) -> std::path::PathBuf {
        let stem = probe_csv.file_stem().and_then(|s| s.to_str()).unwrap_or("dam_break");
        probe_csv.with_file_name(format!("{}_states", stem.strip_suffix("_probes").unwrap_or(stem)))
    }

    /// None without times. An existing folder is refused, so that states of two runs never mix.
    fn new(case: &DamBreakCase, probe_csv: &std::path::Path) -> Result<Option<Self>, DynErr> {
        if case.state_times_s.is_empty() { return Ok(None); }
        let dir = Self::folder(probe_csv);
        std::fs::create_dir(&dir).map_err(|e| format!("folder of the states {}: {e}", dir.display()))?;
        Ok(Some(Self { dir, times: case.state_times_s.clone(), written: Vec::new(), seconds: 0.0 }))
    }

    /// Writes the next state if it is due. Returns the seconds it took.
    fn write_if_due(&mut self, gpu: &Gpu, solver: &Solver) -> Result<f64, DynErr> {
        let n = self.written.len();
        if !self.times.get(n).is_some_and(|want| state_due(*want, solver.time_s, solver.d.dt_s)) { return Ok(0.0); }
        let start = std::time::Instant::now();
        let f = std::fs::File::create(self.dir.join(format!("state_{n:04}.bin")))?;
        write_state(f, solver.time_s, &solver.snapshot(gpu)?, |rho| solver.pressure(rho))?;
        self.written.push(solver.time_s);
        Ok(start.elapsed().as_secs_f64())
    }

    fn report(&self, particles: u64) -> serde_json::Value {
        json!({
            "definition": "state_NNNN.bin: f64 number of particles, f64 time [s], then f32 x y z u v w p per fluid particle, little endian; NNNN is the place of the time in state_times_s; written at the first step at or after it; place in the file = particle number",
            "path": self.dir.display().to_string(), "asked": self.times.len(), "written": self.written.len(), "times_s": self.written,
            "bytes": self.written.len() as u64 * state_bytes(particles),
            "seconds_per_save_mean": self.seconds / self.written.len().max(1) as f64, "seconds_note": "inside the step loop (the state at t = 0 lies before it), over the states written",
        })
    }
}

/// Stop diagnosis (M1-016; M1-017: centred on the first guard-exceeding particle when recorded, else the fastest
/// fluid particle, all z layers) and every fluid particle within a box of
/// +/- `STOP_BOX_DP` spacings around it in x and y (all z), as `stop_box_t*.csv` (x, y, z, u, v, w, speed, p).
/// Bounded: about (2 * 12 + 1)^2 * slab_layers rows. Returns a one-line summary of the fast particle.
pub const STOP_BOX_DP: f64 = 12.0;
pub fn write_stop_box(dir: &std::path::Path, t: f64, solver: &Solver, gpu: &Gpu, case: &DamBreakCase) -> Result<String, DynErr> {
    std::fs::create_dir_all(dir)?;
    let snap = solver.snapshot(gpu)?;
    let sp = |v: [f64; 3]| (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    // M1-017: centre on the first particle that crossed the speed guard (recorded on the device every step) when
    // known and finite; otherwise on the fastest particle at the snapshot (M1-016 behaviour).
    let finite = |i: usize| snap.pos[i].iter().all(|c| c.is_finite());
    let first = solver.first_exceed.filter(|&(i, _)| (i as usize) < snap.pos.len() && finite(i as usize));
    let Some(k) = first.map(|(i, _)| i as usize).or_else(|| (0..snap.pos.len()).filter(|&i| finite(i))
        .max_by(|&a, &b| sp(snap.vel[a]).total_cmp(&sp(snap.vel[b])))) else { return Ok("no finite particle".into()); };
    let who = match first { Some((_, step)) => format!("first guard-exceeding particle (crossed at step {step})"), None => "fastest particle".into() };
    let (c, half) = (snap.pos[k], STOP_BOX_DP * case.spacing_m);
    let [lx, ly] = case.tank_size_m;
    let wall_dist = [c[0], lx - c[0], c[1]].into_iter().fold(f64::INFINITY, f64::min);
    let summary = format!("{who} {k} at ({:.4}, {:.4}, {:.4}) m, |u| {:.3} m/s, u ({:.3}, {:.3}, {:.3}), p {:.0} Pa, nearest wall (x = 0, x = {lx}, y = 0) {:.4} m, ceiling {:.3} m",
        c[0], c[1], c[2], sp(snap.vel[k]), snap.vel[k][0], snap.vel[k][1], snap.vel[k][2], solver.pressure(snap.rho[k]), wall_dist, ly);
    let mut f = std::io::BufWriter::new(std::fs::File::create(dir.join(format!("stop_box_t{:.4}.csv", t)))?);
    writeln!(f, "# t_s={t}; {summary}; fluid within +/-{STOP_BOX_DP} dp in x and y of it, all z; column `fastest` marks that particle")?;
    writeln!(f, "x,y,z,u,v,w,speed,p,fastest")?;
    for i in 0..snap.pos.len() {
        let (p, v) = (snap.pos[i], snap.vel[i]);
        if (p[0] - c[0]).abs() > half || (p[1] - c[1]).abs() > half { continue; }
        writeln!(f, "{:.5e},{:.5e},{:.5e},{:.4e},{:.4e},{:.4e},{:.4e},{:.4e},{}", p[0], p[1], p[2], v[0], v[1], v[2], sp(v), solver.pressure(snap.rho[i]), u8::from(i == k))?;
    }
    Ok(summary)
}

/// Run the case. `probe_csv`: where the probe history is streamed; `frames`: directory for frame CSVs.
pub fn run(gpu: &Gpu, case: &DamBreakCase, mem_free_at_start: usize, probe_csv: &std::path::Path, frames: Option<&std::path::Path>) -> Result<serde_json::Value, DynErr> {
    let (mut solver, st, d) = build_solver(gpu, case)?;
    let mem_after_alloc = gpu.ctx.mem_get_info()?.0;
    let mut probes = DeviceProbes::new(gpu, &case.probes)?;
    let mut area = DeviceAreaProbes::new(gpu, &case.probes, st.period_z_m)?;
    let area_on = area.any();
    let rho0 = case.density_kg_m3;
    let every = case.probe_interval_steps as u64;
    let rate_hz = 1.0 / (every as f64 * d.dt_s);
    eprintln!("dam_break: {} fluid + {} wall particles ({} z layers), c0 = {} m/s, dt = {:.3e} s, {} steps to t = {} s, probes at {:.0} Hz",
        st.fluid.len(), st.walls.len(), case.slab_layers, d.c0_m_s, d.dt_s, d.steps, case.wcsph.end_time_s, rate_hz);
    if let Some(dir) = probe_csv.parent() { if !dir.as_os_str().is_empty() { std::fs::create_dir_all(dir)?; } }
    let mut csv = std::io::BufWriter::new(std::fs::File::create(probe_csv)?);
    write!(csv, "t_s,front_x_m")?;
    for p in &case.probes { write!(csv, ",p_{}_pa", p.name)?; }
    for p in case.probes.iter().filter(|p| p.sensor_diameter_m.is_some()) { write!(csv, ",pa_{}_pa", p.name)?; }
    writeln!(csv)?;
    let fmt = |v: Option<f64>| v.map(|x| format!("{x:.6e}")).unwrap_or_default();
    let has_area: Vec<bool> = case.probes.iter().map(|p| p.sensor_diameter_m.is_some()).collect();
    let write_row = |csv: &mut std::io::BufWriter<std::fs::File>, t: f64, r: &Reading, a: &[Option<f64>]| -> std::io::Result<()> {
        write!(csv, "{t:.7e},{}", fmt(r.front_x_m))?;
        for p in &r.pressure_pa { write!(csv, ",{}", fmt(*p))?; }
        for (v, on) in a.iter().zip(&has_area) { if *on { write!(csv, ",{}", fmt(*v))?; } }
        writeln!(csv)
    };
    let mut read_area = |solver: &Solver| -> Result<Vec<Option<f64>>, DynErr> { if area_on { area.read(gpu, solver, rho0) } else { Ok(Vec::new()) } };
    let r0 = probes.read(gpu, &solver, rho0, case.front_band_m)?;
    write_row(&mut csv, 0.0, &r0, &read_area(&solver)?)?;
    let mut rows = 1u64;
    let mut frame_times: Vec<f64> = case.frame_times_s.clone();
    frame_times.sort_by(f64::total_cmp);
    let mut next_frame = 0usize;
    if let Some(dir) = frames { if frame_times.first().is_some_and(|t| *t <= 0.0) { write_frame(dir, 0.0, &solver, gpu, case.spacing_m)?; next_frame = 1; } }
    let mut states = StateOutput::new(case, probe_csv)?;
    if let Some(s) = &mut states { s.write_if_due(gpu, &solver)?; }
    let (mut umax_seen, mut min_free) = (0f64, mem_after_alloc);
    let mut peak_p = vec![0f64; case.probes.len()];
    let mut peak_area = vec![0f64; case.probes.len()];
    let mut front_reached_wall_s: Option<f64> = None;
    let wall = std::time::Instant::now();
    for k in 1..=d.steps {
        let umax = match solver.step(gpu) {
            Ok(u) => u,
            Err(e) => {
                // M1-015: a stop leaves the state of the failing step as a frame (one z layer) for diagnosis
                // (where the fast particles are: a run-up jet or a scattered bulk instability).
                if let Some(dir) = frames { let _ = write_frame(&dir.join("at_stop"), solver.time_s, &solver, gpu, case.spacing_m); }
                if let Some(dir) = frames {
                    match write_stop_box(&dir.join("at_stop"), solver.time_s, &solver, gpu, case) {
                        Ok(m) => eprintln!("dam_break stop at t = {:.4} s: {m}", solver.time_s),
                        Err(w) => eprintln!("dam_break stop box not written: {w}"),
                    }
                }
                return Err(e);
            }
        };
        umax_seen = umax_seen.max(umax);
        if k % every == 0 || k == d.steps {
            let t_io = std::time::Instant::now();
            let r = probes.read(gpu, &solver, rho0, case.front_band_m)?;
            let a = read_area(&solver)?;
            write_row(&mut csv, solver.time_s, &r, &a)?;
            rows += 1;
            for (pk, v) in peak_p.iter_mut().zip(&r.pressure_pa) { if let Some(v) = v { *pk = pk.max(*v); } }
            for (pk, v) in peak_area.iter_mut().zip(&a) { if let Some(v) = v { *pk = pk.max(*v); } }
            if front_reached_wall_s.is_none() && r.front_x_m.is_some_and(|x| x >= case.tank_size_m[0] - case.spacing_m) { front_reached_wall_s = Some(solver.time_s); }
            solver.timers.io_s += t_io.elapsed().as_secs_f64();
        }
        if let Some(dir) = frames {
            while next_frame < frame_times.len() && solver.time_s >= frame_times[next_frame] - 0.5 * d.dt_s {
                write_frame(dir, frame_times[next_frame], &solver, gpu, case.spacing_m)?;
                next_frame += 1;
            }
        }
        if let Some(s) = &mut states {
            let took = s.write_if_due(gpu, &solver)?;
            s.seconds += took;
            solver.timers.io_s += took;
        }
        if k % 5000 == 0 {
            min_free = min_free.min(gpu.ctx.mem_get_info()?.0);
            eprintln!("dam_break t = {:.3} s, max |u| {:.3} m/s, peak p {:?}", solver.time_s, umax_seen, peak_p);
        }
    }
    gpu.stream.synchronize()?;
    csv.flush()?;
    let wall_s = wall.elapsed().as_secs_f64();
    let n_total = st.fluid.len() + st.walls.len();
    let n_area = has_area.iter().filter(|b| **b).count();
    let bytes_per_row = 16 + 14 * (1 + case.probes.len() + n_area);
    let mut rec = json!({
        "case_kind": "dam_break",
        "solver": "Riemann WCSPH (acoustic Riemann p*/u*, limiter per params), Wendland C2, linear EOS, viscosity per params.viscosity_form, symplectic Euler; gravity -y; periodic z slab (quasi-2-D)",
        "wall_model": (["dummy particles on the fluid lattice: closed box (floor, lid, end walls), wall_layers thick, stationary, ghost velocity per params.wall_velocity; none along z (periodic)", crate::wcsph::wall_density_note(&case.wcsph), crate::wcsph::no_penetration_note(&case.wcsph)].concat()),
        "gate_model": "instant removal at t = 0 (the experiment's gate takes ~0.1 s: known bias, delays the real front)",
        "probe_model": "pressure: Shepard mean of fluid p = c0^2 (rho - rho0) with weight W(r_xy) V_j over the gauge line along z (kernels/probes.cu); a gauge on the wall sees fluid on one side only. front: max x of fluid with y < front_band_m",
        "derived": d,
        "params": case.wcsph,
        "fluid_particles": st.fluid.len(),
        "wall_particles": st.walls.len(),
        "slab_thickness_m": st.period_z_m,
        "probe_output": {
            "path": probe_csv.display().to_string(),
            "interval_steps": every,
            "rate_hz": rate_hz,
            "rows": rows,
            "approx_bytes": rows as usize * bytes_per_row,
            "bound": "one row of (2 + n_probes) numbers per sample; rows = steps / interval + 1",
        },
        "front_reached_far_wall_s": front_reached_wall_s,
        "max_probe_pressure_pa": case.probes.iter().zip(&peak_p).map(|(p, v)| json!({"name": p.name, "max_pa": v})).collect::<Vec<_>>(),
        "steps": solver.steps_done,
        "simulated_time_s": solver.time_s,
        "wall_time_s": wall_s,
        "performance": solver.timers.report(solver.steps_done, st.fluid.len() as u64, n_total as u64, wall_s, case.wcsph.guard_interval_steps, &format!("{:?}", case.wcsph.precision).to_lowercase()),
        "device_memory": {
            "method": "cuMemGetInfo free at context start minus minimum free observed (after allocation and every 5000 steps)",
            "peak_used_bytes": mem_free_at_start.saturating_sub(min_free),
            "after_allocation_bytes": mem_free_at_start.saturating_sub(mem_after_alloc),
            "particles": n_total,
        },
        "stability": { "max_speed_over_run_m_s": umax_seen, "speed_guard_m_s": case.wcsph.speed_guard_fraction * d.c0_m_s },
        "note": "run integrity only (the run errors on non-finite state, neighbour overflow or |u| > speed_guard_fraction c0); the metric comparison is validation/runs/M1-012/compare.py",
    });
    if let Some(s) = &states { rec["saved_states"] = s.report(st.fluid.len() as u64); }
    if let Some(t) = solver.no_penetration_totals(gpu)? { rec["no_penetration"] = json!(t); }
    if let Some(g) = solver.wall_map_guard_report(gpu)? { rec["wall_map_guard"] = g; }
    if let Some(m) = solver.wall_map_report() { rec["wall_model"] = m["model"].clone(); rec["wall_map"] = m; }
    if let Some(t) = solver.tension_totals(gpu)? { rec["tension_control_last_load_step"] = json!(t); }
    if area_on {
        // Additive (M1-019): present only when a gauge has sensor_diameter_m.
        rec["area_probe_model"] = json!("pa_<name>: mean over 13 equal-area points (square grid of pitch r/2 inside the disk) on the sensing face (disk of sensor_diameter_m on the wall plane x = x_m, centred at y_m and the slab mid-plane) of the Shepard interpolation of fluid p with weight W(r) V_j, r 3-D (z periodic); a point with no fluid in its 2h support reads 0 Pa (kernels/probes.cu ps_dam_break_area_probes). Sensor geometry: Lobovsky et al. 2014 section 2.5.2");
        rec["max_area_probe_pressure_pa"] = json!(case.probes.iter().zip(&peak_area).zip(&has_area).filter(|(_, on)| **on)
            .map(|((p, v), _)| json!({"name": p.name, "diameter_m": p.sensor_diameter_m, "max_pa": v})).collect::<Vec<_>>());
    }
    Ok(rec)
}

#[cfg(test)]
mod tests {
    use super::*;

    pub(crate) fn bundled(name: &str) -> DamBreakCase {
        let text = std::fs::read_to_string(std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../cases/dam_break").join(name)).unwrap();
        let v: serde_json::Value = serde_json::from_str(&text).unwrap();
        serde_json::from_value(v["dam_break"].clone()).unwrap()
    }

    #[test]
    fn lobovsky_case_geometry() {
        let c = bundled("lobovsky_h300.json");
        let st = c.initial_state().unwrap();
        let d = c.derive().unwrap();
        let dp = c.spacing_m;
        // 600 x 300 mm column at 5 mm: 120 x 60 per layer.
        let per_layer = ((c.column_m[0] / dp).round() * (c.column_m[1] / dp).round()) as usize;
        assert_eq!(st.fluid.len(), per_layer * c.slab_layers as usize);
        assert!(st.fluid.iter().all(|p| p[0] < c.column_m[0] && p[1] < c.column_m[1] && p[0] > 0.0 && p[1] > 0.0));
        // No wall particle inside the tank; every fluid particle inside.
        assert!(st.walls.iter().all(|w| w[0] < 0.0 || w[0] > c.tank_size_m[0] || w[1] < 0.0 || w[1] > c.tank_size_m[1]));
        assert!(st.walls.iter().chain(&st.fluid).all(|p| p[2] >= 0.0 && p[2] < st.period_z_m));
        // Probe output at >= 20 kHz (the experiment's sampling rate).
        assert!(1.0 / (c.probe_interval_steps as f64 * d.dt_s) >= 20_000.0, "dt = {}", d.dt_s);
        assert_eq!(c.probes[0].name, "s1");
        assert!((c.probes[0].x_m - 1.61).abs() < 1e-12 && (c.probes[0].y_m - 0.003).abs() < 1e-12);
    }

    #[test]
    fn variants_differ_only_in_the_scheme_option() {
        let base = bundled("lobovsky_h300.json");
        let lim = bundled("lobovsky_h300_limiter.json");
        assert!(lim.wcsph.riemann_dissipation_limiter && !base.wcsph.riemann_dissipation_limiter);
        let mut l2 = lim.clone();
        l2.wcsph.riemann_dissipation_limiter = false;
        assert_eq!(l2, base);
        // c0 = 80 m/s: the impact run-up jet passes 0.1 c0 = 5 m/s at c0 = 50 (R18 run log); only c0 differs.
        let c80 = bundled("lobovsky_h300_limiter_c80.json");
        assert_eq!(DamBreakCase { sound_speed_m_s: lim.sound_speed_m_s, ..c80.clone() }, lim);
        let dl = bundled("lobovsky_h300_limiter_delta.json");
        assert_eq!(dl.wcsph.density_diffusion_delta, 0.1);
        let mut d2 = dl.clone();
        d2.wcsph.density_diffusion_delta = 0.0;
        assert_eq!(d2, lim);
        let dc = bundled("lobovsky_h300_limiter_delta_c80.json");
        assert_eq!(DamBreakCase { sound_speed_m_s: dl.sound_speed_m_s, ..dc }, dl);
        assert!(1.0 / (c80.probe_interval_steps as f64 * c80.derive().unwrap().dt_s) >= 20_000.0);
        // M1-015: shifting and guard variants differ from limiter + delta only in those options.
        for (name, a, g) in [("lobovsky_h300_limiter_delta_shift.json", 2.0, 0.1), ("lobovsky_h300_limiter_delta_shift_g02.json", 2.0, 0.2),
                             ("lobovsky_h300_limiter_delta_g02.json", 0.0, 0.2)] {
            let v = bundled(name);
            assert_eq!((v.wcsph.particle_shifting, v.wcsph.speed_guard_fraction), (a, g), "{name}");
            let mut v2 = v.clone();
            v2.wcsph.particle_shifting = 0.0;
            v2.wcsph.speed_guard_fraction = 0.1;
            assert_eq!(v2, dl, "{name}");
        }
        // M1-016: wall treatment variants differ from limiter + delta (+/- shifting) only in the wall pressure options.
        use crate::wcsph::WallPressure;
        for (sh, base) in [("", &dl), ("_shift", &bundled("lobovsky_h300_limiter_delta_shift.json"))] {
            for (suf, m, nn) in [("adami", WallPressure::Adami, false), ("adami_nn", WallPressure::Adami, true), ("pairnn", WallPressure::Pair, true)] {
                let name = format!("lobovsky_h300_limiter_delta{sh}_{suf}.json");
                let v = bundled(&name);
                assert_eq!((v.wcsph.wall_pressure, v.wcsph.wall_pressure_non_negative), (m, nn), "{name}");
                let mut v2 = v.clone();
                v2.wcsph.wall_pressure = WallPressure::Pair;
                v2.wcsph.wall_pressure_non_negative = false;
                assert_eq!(&v2, base, "{name}");
            }
        }
        // M1-017: tensile control / sound speed variants differ from their M1-016 base only in those options.
        for (name, base, floor, c0) in [
            ("lobovsky_h300_limiter_delta_shift_pairnn_tc0.json", "lobovsky_h300_limiter_delta_shift_pairnn.json", Some(0.0), 50.0),
            ("lobovsky_h300_limiter_delta_shift_pairnn_tc10k.json", "lobovsky_h300_limiter_delta_shift_pairnn.json", Some(-1.0e4), 50.0),
            ("lobovsky_h300_limiter_delta_shift_pairnn_c80.json", "lobovsky_h300_limiter_delta_shift_pairnn.json", None, 80.0),
            ("lobovsky_h300_limiter_delta_shift_pairnn_tc0_c80.json", "lobovsky_h300_limiter_delta_shift_pairnn.json", Some(0.0), 80.0),
            ("lobovsky_h300_limiter_delta_shift_adami_nn_tc0.json", "lobovsky_h300_limiter_delta_shift_adami_nn.json", Some(0.0), 50.0)] {
            let v = bundled(name);
            assert_eq!((v.wcsph.tensile_pressure_floor_pa, v.sound_speed_m_s), (floor, c0), "{name}");
            v.validate().unwrap();
            let mut v2 = v.clone();
            v2.wcsph.tensile_pressure_floor_pa = None;
            v2.sound_speed_m_s = 50.0;
            assert_eq!(v2, bundled(base), "{name}");
        }
        // The default guard keeps the M1-012 time step; a 0.2 guard shortens it by (1.1 / 1.2).
        let (d1, d2) = (dl.derive().unwrap(), bundled("lobovsky_h300_limiter_delta_g02.json").derive().unwrap());
        assert!((d1.dt_acoustic_s / d2.dt_acoustic_s - 1.2 / 1.1).abs() < 1e-12);
    }

    #[test]
    fn validation_rejects_thin_slab_and_slow_sound() {
        let c = bundled("lobovsky_h300.json");
        assert!(DamBreakCase { slab_layers: 8, ..c.clone() }.validate().is_err());
        assert!(DamBreakCase { sound_speed_m_s: 20.0, ..c.clone() }.derive().is_err());
        assert!(DamBreakCase { probe_interval_steps: 0, ..c }.validate().is_err());
    }

    /// M1-030: a moving block away from the origin (validation/runs/M1-030). Absent fields change nothing.
    #[test]
    fn column_origin_and_initial_velocity_are_additive() {
        let c = bundled("lobovsky_h300_limiter_delta_shift_pairnn_tc0.json");
        let txt = serde_json::to_string(&c).unwrap();
        assert!(!txt.contains("column_origin_m") && !txt.contains("initial_velocity_m_s"), "default serialisation unchanged");
        let base = c.initial_state().unwrap();
        let with = |o: Option<[f64; 2]>, v: Option<[f64; 2]>| {
            let mut j = serde_json::to_value(&c).unwrap();
            if let Some(o) = o { j["column_origin_m"] = json!(o); }
            if let Some(v) = v { j["initial_velocity_m_s"] = json!(v); }
            serde_json::from_value::<DamBreakCase>(j).unwrap()
        };
        // An explicit zero origin is the default lattice, bit for bit; an offset moves the block by whole cells.
        assert_eq!(with(Some([0.0, 0.0]), None).initial_state().unwrap().fluid, base.fluid);
        let m = with(Some([0.5, 0.1]), Some([2.0, 0.0]));
        let st = m.initial_state().unwrap();
        assert_eq!((st.fluid.len(), &st.walls), (base.fluid.len(), &base.walls));
        for (a, b) in st.fluid.iter().zip(&base.fluid) {
            assert!((a[0] - b[0] - 0.5).abs() < 1e-12 && (a[1] - b[1] - 0.1).abs() < 1e-12 && a[2] == b[2]);
        }
        let back: DamBreakCase = serde_json::from_str(&serde_json::to_string(&m).unwrap()).unwrap();
        assert_eq!(back, m);
        // Outside the tank (1.61 x 0.6 m, column 0.6 x 0.3 m), negative, non-finite, off the lattice.
        for o in [[1.02, 0.0], [0.0, 0.305], [-0.005, 0.0], [f64::NAN, 0.0], [0.0, f64::INFINITY], [0.0012, 0.0]] {
            assert!(DamBreakCase { column_origin_m: Some(o), ..c.clone() }.validate().is_err(), "{o:?}");
        }
        with(Some([1.01, 0.3]), None).validate().unwrap();
        // Speed plus the front speed of the fall, 1.5 sqrt(2 g H) = 3.64 m/s here, must stay within 0.1 c0 = 5 m/s.
        with(None, Some([1.3, 0.0])).derive().unwrap();
        for v in [[1.4, 0.0], [-1.4, 0.0], [1.0, 1.0], [f64::NAN, 0.0]] {
            assert!(DamBreakCase { initial_velocity_m_s: Some(v), ..c.clone() }.derive().is_err(), "{v:?}");
        }
        assert_eq!(with(None, Some([1.3, 0.0])).derive().unwrap().dt_s, c.derive().unwrap().dt_s);
    }

    /// The 4 mm case of M1-093 and M1-096 as a dam_break case: the bath is the column, the cubes are `falling_cubes`.
    fn fall_4mm() -> DamBreakCase {
        let text = std::fs::read_to_string(std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../validation/runs/M1-096/cases/fall_shift_first_term_two_sided.json")).unwrap();
        let old: serde_json::Value = serde_json::from_str(&text).unwrap();
        let mut cubes = old["cubes"].clone();
        cubes["start_jitter_spacings"] = old["start_jitter_spacings"].clone();
        let mut wcsph = old["wcsph"].clone();
        (wcsph["hydrostatic_init"], wcsph["wall_velocity"], wcsph["exact_wall_map"]) = (json!(false), json!("mirror"), json!(true));
        serde_json::from_value(json!({
            "tank_size_m": old["tank_size_m"], "column_m": [old["tank_size_m"][0], old["bath_depth_m"]], "falling_cubes": cubes, "spacing_m": old["spacing_m"], "slab_layers": old["slab_layers"],
            "density_kg_m3": old["density_kg_m3"], "sound_speed_m_s": old["sound_speed_m_s"], "probes": [{"name": "floor", "x_m": 0.15, "y_m": 0.0}], "front_band_m": 0.01, "probe_interval_steps": 100,
            "state_times_s": (0..=400).map(|k| k as f64 * 0.005).collect::<Vec<f64>>(), "max_particles": 100_000, "wcsph": wcsph})).unwrap()
    }

    fn start_as_state(c: &DamBreakCase) -> Vec<u8> {
        let st = c.initial_state().unwrap();
        let snap = Snapshot { rho: vec![c.density_kg_m3; st.fluid.len()], pos: st.fluid, vel: st.velocities };
        let mut b = Vec::new();
        write_state(&mut b, 0.0, &snap, |rho| crate::wcsph::eos_pressure(rho, c.density_kg_m3, c.sound_speed_m_s)).unwrap();
        b
    }

    /// M1-118: the start is the first state that the program of M1-093 wrote, byte for byte: the same places, speeds, pressures and numbering.
    /// The checksum is that of state_0000.bin of M1-096 (SHA-256 209681b9..., the same file in both runs of M1-093); the file itself is compared where the data folder is.
    #[test]
    fn falling_cubes_start_as_in_m1_093() {
        let c = fall_4mm();
        let b = start_as_state(&c);
        assert_eq!(b.len() as u64, state_bytes(18_496));
        assert_eq!(b.iter().fold(0xCBF2_9CE4_8422_2325u64, |h, x| (h ^ *x as u64).wrapping_mul(0x0100_0000_01B3)), 0x817B_6263_5B7F_3F1E);
        let raw = "/work/particlesimulation-data/validation/runs/M1-096/raw/fall_fall_shift_first_term_two_sided/state_0000.bin";
        match std::fs::read(raw) {
            Ok(f) => assert!(f == b, "{raw}"),
            Err(e) => eprintln!("not compared with the raw file {raw}: {e}"),
        }
        let d = c.derive().unwrap();
        assert_eq!((d.steps, c.initial_state().unwrap().walls.len()), (146_667, 0));
        // 400 states at the end of equal parts there, the first step at or after each time here: the same steps.
        for (n, want) in c.state_times_s.iter().enumerate() {
            let step = (n as u64 * d.steps).div_ceil(400);
            assert!(state_due(*want, step as f64 * d.dt_s, d.dt_s), "state {n}");
            assert!(step == 0 || !state_due(*want, (step - 1) as f64 * d.dt_s, d.dt_s), "state {n} one step earlier");
        }
    }

    #[test]
    fn falling_cubes_that_cannot_run_are_refused() {
        let c = fall_4mm();
        let with = |change: &dyn Fn(&mut DamBreakCase, &mut FallingCubes)| {
            let (mut c, mut f) = (c.clone(), c.falling_cubes.clone().unwrap());
            change(&mut c, &mut f);
            c.falling_cubes = Some(f);
            c.derive().err().unwrap_or_default()
        };
        assert_eq!(with(&|_, _| ()), "");
        assert!(with(&|_, f| f.origin_m[0] = 0.0622).contains("multiple of spacing_m"));
        assert!(with(&|_, f| f.origin_m[1] = 0.060).contains("above the column"));
        assert!(with(&|_, f| f.origin_m[0] = f64::NAN).contains("origin_m"));
        assert!(with(&|_, f| f.count[0] = 11).contains("fit in the tank"));
        assert!(with(&|_, f| f.count[2] = 3).contains("its own image"));
        assert!(with(&|_, f| f.count[1] = 0).contains(">= 1"));
        assert!(with(&|_, f| f.edge_spacings = 0).contains(">= 1"));
        assert!(with(&|_, f| f.start_jitter_spacings = 0.5).contains("start_jitter_spacings"));
        assert!(with(&|_, f| f.velocity_m_s = [0.0, -9.9]).contains("above 0.1 c0"));
        assert!(with(&|_, f| f.velocity_m_s[0] = f64::INFINITY).contains("velocity_m_s"));
        assert!(with(&|c, _| c.wcsph.hydrostatic_init = true).contains("hydrostatic_init = false"));
    }

    /// M1-118: without the two options the case file, the start and the record keys are as before.
    #[test]
    fn states_and_cubes_are_additive() {
        let c = bundled("lobovsky_h300.json");
        let text = serde_json::to_string(&c).unwrap();
        assert!(!text.contains("falling_cubes") && !text.contains("state_times_s"), "default serialisation unchanged");
        assert!(c.initial_state().unwrap().velocities.is_empty());
        assert!(StateOutput::new(&c, std::path::Path::new("/no/such/folder/x_probes.csv")).unwrap().is_none(), "no folder is made");
        let f = fall_4mm();
        let back: DamBreakCase = serde_json::from_str(&serde_json::to_string(&f).unwrap()).unwrap();
        // serde_json may read a decimal one unit in the last place off; `state_due` leaves room for far more.
        assert!(back.state_times_s.len() == 401 && back.state_times_s.iter().zip(&f.state_times_s).all(|(a, b)| (a - b).abs() < 1e-15));
        assert_eq!(DamBreakCase { state_times_s: f.state_times_s.clone(), ..back }, f);
        // The bath alone is the plain column: the cubes and the offset come only with the option.
        let plain = DamBreakCase { falling_cubes: None, state_times_s: vec![], ..f.clone() }.initial_state().unwrap();
        assert_eq!((plain.fluid.len(), plain.fluid[0]), (14_400, [0.002, 0.002, 0.002]));
        let still = DamBreakCase { falling_cubes: Some(FallingCubes { start_jitter_spacings: 0.0, ..f.falling_cubes.clone().unwrap() }), ..f }.initial_state().unwrap();
        let bath: Vec<[f64; 3]> = still.fluid.iter().zip(&still.velocities).filter(|(_, v)| **v == [0.0; 3]).map(|(x, _)| *x).collect();
        assert_eq!(bath, plain.fluid);
        assert_eq!(still.velocities.iter().filter(|v| **v == [1.0, -3.0, 0.0]).count(), 4 * 8 * 2 * 64);
    }

    #[test]
    fn state_file_and_its_times() {
        let snap = Snapshot { pos: vec![[0.1, 0.2, 0.3], [1.0, 2.0, 3.0]], vel: vec![[4.0, 5.0, 6.0], [-4.0, -5.0, -6.0]], rho: vec![1001.0, 999.0] };
        let mut b = Vec::new();
        write_state(&mut b, 0.25, &snap, |rho| 10.0 * (rho - 1000.0)).unwrap();
        assert_eq!(b.len() as u64, state_bytes(2));
        let f8 = |k: usize| f64::from_le_bytes(b[8 * k..8 * k + 8].try_into().unwrap());
        assert_eq!((f8(0), f8(1)), (2.0, 0.25));
        let f4: Vec<f32> = b[16..].chunks(4).map(|q| f32::from_le_bytes(q.try_into().unwrap())).collect();
        assert_eq!(f4, [0.1, 0.2, 0.3, 4.0, 5.0, 6.0, 10.0, 1.0, 2.0, 3.0, -4.0, -5.0, -6.0, -10.0]);
        // A full disk is an error, not a short file.
        struct Full;
        impl Write for Full {
            fn write(&mut self, _: &[u8]) -> std::io::Result<usize> { Err(std::io::Error::other("full")) }
            fn flush(&mut self) -> std::io::Result<()> { Ok(()) }
        }
        assert!(write_state(Full, 0.25, &snap, |rho| rho).is_err());
        assert_eq!(StateOutput::folder(std::path::Path::new("out/record_probes.csv")), std::path::Path::new("out/record_states"));
        assert_eq!(StateOutput::folder(std::path::Path::new("other.csv")), std::path::Path::new("other_states"));
        let c = bundled("lobovsky_h300.json");
        let dt = c.derive().unwrap().dt_s;
        let with = |t: Vec<f64>| DamBreakCase { state_times_s: t, ..c.clone() };
        with(vec![0.0, 2.1 * dt, 99.0]).derive().unwrap();
        for t in [vec![-0.1], vec![f64::NAN], vec![0.2, 0.1], vec![0.1, 0.1], vec![0.1, 0.1 + dt]] { assert!(with(t.clone()).derive().is_err(), "{t:?}"); }
        let many = with((0..1200).map(|k| k as f64 * 1e-3).collect());
        many.derive().unwrap();
        assert!(many.initial_state().err().unwrap().contains("above the limit"));
    }

    #[test]
    fn disk_quadrature_is_symmetric_and_inside() {
        let q = disk_quadrature(2.1e-3);
        assert_eq!(q.len(), 13);
        assert!(q.iter().all(|o| (o[0] * o[0] + o[1] * o[1]).sqrt() <= 2.1e-3 + 1e-15));
        let (sy, sz): (f64, f64) = (q.iter().map(|o| o[0]).sum(), q.iter().map(|o| o[1]).sum());
        assert!(sy.abs() < 1e-15 && sz.abs() < 1e-15);
    }

    #[test]
    fn area_average_means_point_ratios_and_dry_points_read_zero() {
        // Gauge 0: two points, ratios 100 and 300 -> 200. Gauge 1: none. Gauge 2: one wet (50), one dry -> 25. Gauge 3: all dry.
        let out = [200.0, 2.0, 300.0, 1.0, 50.0, 1.0, 0.0, 0.0, 0.0, 0.0];
        assert_eq!(area_average(&out, &[2, 0, 2, 1]), vec![Some(200.0), None, Some(25.0), None]);
    }

    #[test]
    fn sensor_diameter_is_additive() {
        let c = bundled("lobovsky_h300.json");
        assert!(c.probes.iter().all(|p| p.sensor_diameter_m.is_none()));
        let txt = serde_json::to_string(&c.probes[0]).unwrap();
        assert!(!txt.contains("sensor_diameter_m"), "default serialisation unchanged: {txt}");
        let mut c2 = c.clone();
        c2.probes[0].sensor_diameter_m = Some(-1.0);
        assert!(c2.validate().is_err());
        c2.probes[0].sensor_diameter_m = Some(4.2e-3);
        c2.validate().unwrap();
    }

    #[test]
    fn reading_is_the_shepard_ratio() {
        let r = reading_from(&[200.0, 2.0, 0.0, 0.0], 1.25f64.to_bits());
        assert_eq!(r.pressure_pa, vec![Some(100.0), None]);
        assert_eq!(r.front_x_m, Some(1.25));
        assert_eq!(reading_from(&[1.0, 1.0], 0).front_x_m, None);
    }
}
