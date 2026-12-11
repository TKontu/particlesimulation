//! Planar collector (M1-004): a rectangular opening in a plane with a collection-direction normal.
//! A fluid particle is captured when its segment from the position before a step to the position
//! after it crosses the plane in the collection direction (signed distance d0 < 0, d1 >= 0) and the
//! crossing point lies inside the rectangle. Each captured particle is removed once: flagged, parked
//! far outside the neighbour grid (so it neither interacts nor is anyone's neighbour) and skipped by the
//! integrator and by later capture tests. The device decision (kernels/collector.cu, compiled without
//! FMA) is mirrored bit for bit by [`Collector::captures`].
//!
//! Collection is active only in the observation window [`Collector::observation_start_s`, run end]:
//! before it the collector neither removes nor counts (so remaining + captured = initial holds exactly
//! in particle count).
//!
//! Production caller: `wcsph::Solver::step` (device capture) driven by `gear_sump::run`, which writes
//! the cumulative CSV ([`write_curve_csv`]) and the mass balance ([`MassBalance`]) for the CLI `run` path.
use serde::{Deserialize, Serialize};

use cudarc::driver::{CudaFunction, CudaSlice, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;

use crate::{Gpu, BLOCK_SIZE};

pub const COLLECTOR_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/collector.ptx"));

/// Collector opening and observation controls of a case (`"collector"` block of a gear_sump case).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Collector {
    /// Centre of the rectangular opening [m].
    pub centre_m: [f64; 3],
    /// Collection direction (normal of the opening plane; normalised on use).
    pub normal: [f64; 3],
    /// First in-plane axis of the rectangle (its component along the normal is removed, then normalised);
    /// the second axis is normal × axis_u.
    pub axis_u: [f64; 3],
    /// Half extents along axis_u and normal × axis_u [m].
    pub half_extents_m: [f64; 2],
    /// Start of the observation window [s] (settling time before it); the window ends at the run end time.
    pub observation_start_s: f64,
    /// CSV row interval [s] (a row at the window start, then every interval, and at the end).
    pub csv_interval_s: f64,
    /// Declared tolerance on |remaining + captured − initial| mass [kg] (count balance must be exact).
    pub mass_balance_tolerance_kg: f64,
}

/// Orthonormal frame of the opening: unit normal n, in-plane unit axes u and v = n × u.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct Frame {
    pub n: [f64; 3],
    pub u: [f64; 3],
    pub v: [f64; 3],
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 { (a[0] * b[0] + a[1] * b[1]) + a[2] * b[2] }
fn unit(a: [f64; 3]) -> Option<[f64; 3]> {
    let l = dot(a, a).sqrt();
    (l.is_finite() && l > 0.0).then(|| [a[0] / l, a[1] / l, a[2] / l])
}

impl Collector {
    pub fn validate(&self) -> Result<(), String> {
        if !self.centre_m.iter().all(|v| v.is_finite()) { return Err("collector.centre_m must be finite".into()); }
        if !self.half_extents_m.iter().all(|v| v.is_finite() && *v > 0.0) { return Err("collector.half_extents_m must be finite and > 0".into()); }
        if !(self.observation_start_s >= 0.0 && self.observation_start_s.is_finite()) { return Err("collector.observation_start_s must be finite and >= 0".into()); }
        if !(self.csv_interval_s > 0.0 && self.csv_interval_s.is_finite()) { return Err("collector.csv_interval_s must be finite and > 0".into()); }
        if !(self.mass_balance_tolerance_kg >= 0.0 && self.mass_balance_tolerance_kg.is_finite()) { return Err("collector.mass_balance_tolerance_kg must be finite and >= 0".into()); }
        self.frame().map(|_| ())
    }

    pub fn frame(&self) -> Result<Frame, String> {
        let n = unit(self.normal).ok_or("collector.normal must be a finite nonzero vector")?;
        let a = self.axis_u;
        let an = dot(a, n);
        let u = unit([a[0] - an * n[0], a[1] - an * n[1], a[2] - an * n[2]]).ok_or("collector.axis_u must not be parallel to the normal")?;
        let v = [n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0]];
        Ok(Frame { n, u, v })
    }

    /// Capture decision for one step segment p0 → p1 (same operations and order as ps_collector_capture).
    pub fn captures(&self, f: &Frame, p0: [f64; 3], p1: [f64; 3]) -> bool {
        let c = self.centre_m;
        let d0 = ((p0[0] - c[0]) * f.n[0] + (p0[1] - c[1]) * f.n[1]) + (p0[2] - c[2]) * f.n[2];
        let d1 = ((p1[0] - c[0]) * f.n[0] + (p1[1] - c[1]) * f.n[1]) + (p1[2] - c[2]) * f.n[2];
        if !(d0 < 0.0 && d1 >= 0.0) { return false; }
        let t = d0 / (d0 - d1);
        let r = [(p0[0] + t * (p1[0] - p0[0])) - c[0], (p0[1] + t * (p1[1] - p0[1])) - c[1], (p0[2] + t * (p1[2] - p0[2])) - c[2]];
        let su = (r[0] * f.u[0] + r[1] * f.u[1]) + r[2] * f.u[2];
        let sv = (r[0] * f.v[0] + r[1] * f.v[1]) + r[2] * f.v[2];
        su.abs() <= self.half_extents_m[0] && sv.abs() <= self.half_extents_m[1]
    }

    /// The four corners of the opening (for rendering and records).
    pub fn corners(&self) -> Result<[[f64; 3]; 4], String> {
        let f = self.frame()?;
        let (a, b, c) = (self.half_extents_m[0], self.half_extents_m[1], self.centre_m);
        let p = |s: f64, t: f64| std::array::from_fn(|k| c[k] + s * a * f.u[k] + t * b * f.v[k]);
        Ok([p(-1.0, -1.0), p(1.0, -1.0), p(1.0, 1.0), p(-1.0, 1.0)])
    }
}

/// Mass accounting of a run with a collector: particle counts and kilograms.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct MassBalance {
    pub initial_count: u64,
    pub remaining_count: u64,
    pub captured_count: u64,
    pub mass_per_particle_kg: f64,
    pub initial_mass_kg: f64,
    pub remaining_mass_kg: f64,
    pub captured_mass_kg: f64,
    /// remaining + captured − initial [kg].
    pub mass_balance_error_kg: f64,
    /// remaining + captured − initial [particles] (exact: must be 0).
    pub count_balance_error: i64,
    pub tolerance_kg: f64,
    pub pass: bool,
}

impl MassBalance {
    /// `remaining`: active finite fluid particles; `captured`: removed by the collector.
    pub fn new(initial: u64, remaining: u64, captured: u64, mass_per_particle: f64, tolerance_kg: f64) -> Self {
        let (mi, mr, mc) = (initial as f64 * mass_per_particle, remaining as f64 * mass_per_particle, captured as f64 * mass_per_particle);
        let err = (mr + mc) - mi;
        let cerr = remaining as i64 + captured as i64 - initial as i64;
        MassBalance {
            initial_count: initial, remaining_count: remaining, captured_count: captured, mass_per_particle_kg: mass_per_particle,
            initial_mass_kg: mi, remaining_mass_kg: mr, captured_mass_kg: mc, mass_balance_error_kg: err, count_balance_error: cerr,
            tolerance_kg, pass: cerr == 0 && err.abs() <= tolerance_kg,
        }
    }
}

/// Cumulative capture CSV: header `t_s,captured_count,captured_mass_kg`, one row per sample.
pub fn write_curve_csv(path: &std::path::Path, rows: &[(f64, u64)], mass_per_particle: f64) -> std::io::Result<()> {
    use std::io::Write;
    if let Some(d) = path.parent() { if !d.as_os_str().is_empty() { std::fs::create_dir_all(d)?; } }
    let mut f = std::io::BufWriter::new(std::fs::File::create(path)?);
    writeln!(f, "t_s,captured_count,captured_mass_kg")?;
    for &(t, n) in rows { writeln!(f, "{t:.6},{n},{:.9e}", n as f64 * mass_per_particle)?; }
    f.flush()
}

fn cfg(n: u32) -> LaunchConfig {
    LaunchConfig { grid_dim: (n.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

type DynErr = Box<dyn std::error::Error>;

/// Device side of one collector: previous-position buffers, capture x positions, the captured counter.
/// Removal flags live in the solver (`Solver::removed`), which the integrator reads.
pub struct DeviceCollector {
    pub collector: Collector,
    pub frame: Frame,
    /// Parking: x = park_x0 + i * park_dx (far outside the grid, spacing above the support).
    pub park_x0: f64,
    pub park_dx: f64,
    /// When false the collector neither tests nor removes (before the observation window).
    pub active: bool,
    pub px: CudaSlice<f64>,
    pub py: CudaSlice<f64>,
    pub pz: CudaSlice<f64>,
    pub cap_x: CudaSlice<f64>,
    pub captured: CudaSlice<u32>,
    f_capture: CudaFunction,
}

impl DeviceCollector {
    /// `n_fluid` previous-position slots; parked particles start at `park_x0` with spacing `park_dx`.
    pub fn new(gpu: &Gpu, collector: Collector, n_fluid: u32, park_x0: f64, park_dx: f64) -> Result<Self, DynErr> {
        collector.validate()?;
        let frame = collector.frame()?;
        let s = &gpu.stream;
        let n = (n_fluid as usize).max(1);
        let module = gpu.ctx.load_module(Ptx::from_src(COLLECTOR_PTX))?;
        Ok(Self {
            collector, frame, park_x0, park_dx, active: false,
            px: s.alloc_zeros(n)?, py: s.alloc_zeros(n)?, pz: s.alloc_zeros(n)?, cap_x: s.alloc_zeros(n)?, captured: s.alloc_zeros(1)?,
            f_capture: module.load_function("ps_collector_capture")?,
        })
    }

    /// Capture test on the device for `n` fluid particles: previous positions in px/py/pz, current
    /// positions and velocities given. Flags, parks and counts captured particles.
    #[allow(clippy::too_many_arguments)]
    pub fn capture(&mut self, gpu: &Gpu, x: &mut CudaSlice<f64>, y: &mut CudaSlice<f64>, z: &mut CudaSlice<f64>,
                   vx: &mut CudaSlice<f64>, vy: &mut CudaSlice<f64>, vz: &mut CudaSlice<f64>, removed: &mut CudaSlice<u32>, n: u32) -> Result<(), DynErr> {
        let (c, f, h) = (self.collector.centre_m, self.frame, self.collector.half_extents_m);
        let geo = [c, f.n, f.u, f.v];
        // SAFETY: argument order/types match ps_collector_capture; px/py/pz/cap_x/removed/velocities hold
        // >= n entries, positions >= n.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_capture);
            b.arg(&self.px).arg(&self.py).arg(&self.pz).arg(x).arg(y).arg(z).arg(vx).arg(vy).arg(vz)
                .arg(removed).arg(&mut self.cap_x).arg(&n);
            for v in &geo { for k in v { b.arg(k); } }
            b.arg(&h[0]).arg(&h[1]).arg(&self.park_x0).arg(&self.park_dx).arg(&mut self.captured);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    pub fn captured_count(&self, gpu: &Gpu) -> Result<u64, DynErr> { Ok(gpu.stream.clone_dtoh(&self.captured)?[0] as u64) }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Horizontal opening y = 0.047 m, collection direction +y, 20 mm along x, 10 mm half extent along z.
    pub(crate) fn opening() -> Collector {
        Collector { centre_m: [0.067, 0.047, 0.01], normal: [0.0, 1.0, 0.0], axis_u: [1.0, 0.0, 0.0], half_extents_m: [0.01, 0.01],
                    observation_start_s: 0.1, csv_interval_s: 0.005, mass_balance_tolerance_kg: 1e-12 }
    }

    #[test]
    fn frame_is_orthonormal_and_right_handed() {
        let c = Collector { normal: [0.0, 2.0, 0.0], axis_u: [1.0, 0.5, 0.0], ..opening() };
        let f = c.frame().unwrap();
        assert_eq!(f.n, [0.0, 1.0, 0.0]);
        assert_eq!(f.u, [1.0, 0.0, 0.0]); // the normal component of axis_u is removed
        assert_eq!(f.v, [0.0, 0.0, -1.0]); // n × u
        assert!(Collector { axis_u: [0.0, 3.0, 0.0], ..opening() }.validate().is_err());
        assert!(Collector { half_extents_m: [0.0, 0.01], ..opening() }.validate().is_err());
        let k = c.corners().unwrap();
        assert!((k[2][0] - 0.077).abs() < 1e-15 && (k[2][2] - 0.0).abs() < 1e-15);
    }

    #[test]
    fn one_step_traversal_is_captured_and_nearby_misses_are_not() {
        let c = opening();
        let f = c.frame().unwrap();
        // Traverses the opening in one step, upward (collection direction).
        assert!(c.captures(&f, [0.067, 0.0465, 0.01], [0.0675, 0.0476, 0.012]));
        // Reaching the plane exactly counts (d1 = 0); starting on it does not (d0 = 0 is not below).
        assert!(c.captures(&f, [0.06, 0.046, 0.01], [0.06, 0.047, 0.01]));
        assert!(!c.captures(&f, [0.06, 0.047, 0.01], [0.06, 0.048, 0.01]));
        // Crossing the plane just outside the rectangle (x beyond 0.077, z beyond 0.02).
        assert!(!c.captures(&f, [0.0771, 0.0465, 0.01], [0.0771, 0.0475, 0.01]));
        assert!(!c.captures(&f, [0.07, 0.0465, 0.0201], [0.07, 0.0475, 0.0201]));
        // The crossing point decides, not the end point: ends beyond x = 0.077, crossing at 0.0768 (in) / 0.078 (out).
        assert!(c.captures(&f, [0.0750, 0.0465, 0.01], [0.0786, 0.0475, 0.01]));
        assert!(!c.captures(&f, [0.0760, 0.0465, 0.01], [0.0800, 0.0475, 0.01]));
        // Against the collection direction.
        assert!(!c.captures(&f, [0.067, 0.0475, 0.01], [0.067, 0.0465, 0.01]));
        // Short of the plane, and moving within the plane's lower side.
        assert!(!c.captures(&f, [0.067, 0.0460, 0.01], [0.067, 0.04699, 0.01]));
        assert!(!c.captures(&f, [0.060, 0.0460, 0.01], [0.070, 0.0460, 0.01]));
        // Tilted opening: same decision in a rotated frame.
        let s = std::f64::consts::FRAC_1_SQRT_2;
        let t = Collector { normal: [s, s, 0.0], axis_u: [s, -s, 0.0], centre_m: [0.0; 3], ..opening() };
        let tf = t.frame().unwrap();
        assert!(t.captures(&tf, [-0.001, -0.001, 0.0], [0.001, 0.001, 0.0]));
        assert!(!t.captures(&tf, [0.001, 0.001, 0.0], [-0.001, -0.001, 0.0]));
        assert!(!t.captures(&tf, [0.009, -0.011, 0.0], [0.011, -0.009, 0.0])); // crossing 14.1 mm along u
    }

    #[test]
    fn mass_balance_after_removal() {
        let m = 9.0e-7;
        let b = MassBalance::new(38_248, 38_000, 248, m, 1e-12);
        assert!(b.pass && b.count_balance_error == 0, "{b:?}");
        assert!((b.captured_mass_kg - 248.0 * m).abs() < 1e-18);
        assert!(b.mass_balance_error_kg.abs() <= 1e-12);
        // A lost (or double-counted) particle breaks the exact count balance.
        assert!(!MassBalance::new(38_248, 38_000, 247, m, 1.0).pass);
        assert!(!MassBalance::new(38_248, 38_000, 249, m, 1.0).pass);
        // Zero capture.
        let z = MassBalance::new(100, 100, 0, m, 0.0);
        assert!(z.pass && z.captured_mass_kg == 0.0 && z.mass_balance_error_kg == 0.0);
    }

    #[test]
    fn curve_csv_has_header_and_kg_column() {
        let dir = std::env::temp_dir().join(format!("ps_collector_csv_{}", std::process::id()));
        let p = dir.join("c.csv");
        write_curve_csv(&p, &[(0.1, 0), (0.105, 3)], 9.0e-7).unwrap();
        let s = std::fs::read_to_string(&p).unwrap();
        assert_eq!(s, "t_s,captured_count,captured_mass_kg\n0.100000,0,0.000000000e0\n0.105000,3,2.700000000e-6\n");
        std::fs::remove_dir_all(dir).unwrap();
    }
}
