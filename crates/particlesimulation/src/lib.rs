//! Tank case parsing, fill planning and the CUDA fill launch (M0-001); GPU neighbour search (M0-002);
//! WCSPH solver (M1-001).
pub mod case;
pub mod cell_order;
pub mod collector;
pub mod couette;
pub mod dam_break;
pub mod film;
pub mod gear_sump;
pub mod kinematics;
pub mod neighbours;
pub mod pool;
pub mod saved_state;
pub mod scene;
pub mod tank_drain;
pub mod timing;
pub mod wall_map;
pub mod wcsph;

use serde::{Deserialize, Serialize};
use std::sync::Arc;

use cudarc::driver::{CudaContext, CudaSlice, CudaStream, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;

pub const TANK_FILL_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/tank_fill.ptx"));
pub const CODE_REVISION: &str = env!("PS_GIT_REV");
/// Threads per block for the fill launch.
pub const BLOCK_SIZE: u32 = 256;
/// Relative tolerance when counting whole cells (absorbs decimal round-off, e.g. 0.04/0.01).
const CELL_EPS: f64 = 1e-9;

/// Tank case in SI units.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TankCase {
    pub tank_length_x_m: f64,
    pub tank_width_y_m: f64,
    pub tank_height_m: f64,
    pub fill_height_m: f64,
    pub spacing_m: f64,
    pub density_kg_m3: f64,
    /// Explicit allocation limit, checked before any device allocation.
    pub max_particles: u64,
    /// Liquid and solver controls (M1-001); absent = defaults, used only when the run advances.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub wcsph: Option<wcsph::WcsphParams>,
}

/// Lattice dimensions derived from a validated case.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct FillPlan {
    pub nx: u32,
    pub ny: u32,
    pub nz: u32,
    pub count: u32,
}

#[derive(Debug, Clone, PartialEq)]
pub enum CaseError {
    NonpositiveSpacing(f64),
    FillOutsideTank { fill: f64, height: f64 },
    InvalidDimension(&'static str, f64),
    AllocationLimit { count: u64, limit: u64 },
}

impl std::fmt::Display for CaseError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            CaseError::NonpositiveSpacing(s) => write!(f, "spacing_m must be > 0 (got {s}); set a positive particle spacing in metres"),
            CaseError::FillOutsideTank { fill, height } => write!(f, "fill_height_m = {fill} lies outside the tank; set 0 <= fill_height_m <= tank_height_m ({height})"),
            CaseError::InvalidDimension(name, v) => write!(f, "{name} must be a finite positive number (got {v})"),
            CaseError::AllocationLimit { count, limit } => write!(f, "case needs {count} particles, above max_particles = {limit}; increase spacing_m or raise max_particles"),
        }
    }
}
impl std::error::Error for CaseError {}

fn cells(extent: f64, spacing: f64) -> u64 {
    let n = (extent / spacing * (1.0 + CELL_EPS)).floor();
    if n >= u64::MAX as f64 { u64::MAX } else { n as u64 }
}

fn positive(name: &'static str, v: f64) -> Result<(), CaseError> {
    if v.is_finite() && v > 0.0 { Ok(()) } else { Err(CaseError::InvalidDimension(name, v)) }
}

impl TankCase {
    /// Validate inputs and compute the lattice, enforcing the allocation limit.
    pub fn plan(&self) -> Result<FillPlan, CaseError> {
        if !(self.spacing_m > 0.0) || !self.spacing_m.is_finite() {
            return Err(CaseError::NonpositiveSpacing(self.spacing_m));
        }
        positive("tank_length_x_m", self.tank_length_x_m)?;
        positive("tank_width_y_m", self.tank_width_y_m)?;
        positive("tank_height_m", self.tank_height_m)?;
        positive("density_kg_m3", self.density_kg_m3)?;
        if !(self.fill_height_m >= 0.0 && self.fill_height_m <= self.tank_height_m) {
            return Err(CaseError::FillOutsideTank { fill: self.fill_height_m, height: self.tank_height_m });
        }
        let (nx, ny, nz) = (
            cells(self.tank_length_x_m, self.spacing_m),
            cells(self.tank_width_y_m, self.spacing_m),
            cells(self.fill_height_m, self.spacing_m),
        );
        let count = nx.saturating_mul(ny).saturating_mul(nz);
        // Device indexing is u32; the explicit limit can never exceed that.
        let limit = self.max_particles.min(u32::MAX as u64);
        if count > limit {
            return Err(CaseError::AllocationLimit { count, limit: self.max_particles });
        }
        Ok(FillPlan { nx: nx as u32, ny: ny as u32, nz: nz as u32, count: count as u32 })
    }
    /// Tank interior as the neighbour-grid domain.
    pub fn domain(&self) -> neighbours::Domain {
        neighbours::Domain { min: [0.0; 3], max: [self.tank_length_x_m, self.tank_width_y_m, self.tank_height_m] }
    }
    /// Total initial mass: count * density * spacing^3.
    pub fn mass_kg(&self, plan: &FillPlan) -> f64 {
        plan.count as f64 * self.density_kg_m3 * self.spacing_m.powi(3)
    }
}

/// Host reference: expected cell centres, same ordering as the kernel.
pub fn expected_positions(plan: &FillPlan, spacing: f64) -> Vec<[f64; 3]> {
    let c = |i: u32| (i as f64 + 0.5) * spacing;
    let mut v = Vec::with_capacity(plan.count as usize);
    for k in 0..plan.nz {
        for j in 0..plan.ny {
            for i in 0..plan.nx {
                v.push([c(i), c(j), c(k)]);
            }
        }
    }
    v
}

/// Particle positions resident on the device (SoA). Consumed by `neighbours::NeighbourSearch`.
pub struct DeviceParticles {
    pub x: CudaSlice<f64>,
    pub y: CudaSlice<f64>,
    pub z: CudaSlice<f64>,
    pub count: u32,
}

pub struct Gpu {
    pub ctx: Arc<CudaContext>,
    pub stream: Arc<CudaStream>,
}

impl Gpu {
    pub fn new(ordinal: usize) -> Result<Self, Box<dyn std::error::Error>> {
        let ctx = CudaContext::new(ordinal)?;
        let stream = ctx.default_stream();
        Ok(Self { ctx, stream })
    }
    pub fn device_name(&self) -> String {
        self.ctx.name().unwrap_or_else(|e| format!("unknown ({e})"))
    }
    /// Launch the CUDA C++ fill kernel into fresh device buffers.
    pub fn fill(&self, plan: &FillPlan, spacing: f64) -> Result<DeviceParticles, Box<dyn std::error::Error>> {
        let n = plan.count as usize;
        // alloc_zeros of 0 elements is avoided: keep at least one slot, report `count`.
        let alloc = n.max(1);
        let mut x = self.stream.alloc_zeros::<f64>(alloc)?;
        let mut y = self.stream.alloc_zeros::<f64>(alloc)?;
        let mut z = self.stream.alloc_zeros::<f64>(alloc)?;
        if n > 0 {
            let module = self.ctx.load_module(Ptx::from_src(TANK_FILL_PTX))?;
            let f = module.load_function("tank_fill")?;
            let cfg = LaunchConfig {
                grid_dim: (plan.count.div_ceil(BLOCK_SIZE), 1, 1),
                block_dim: (BLOCK_SIZE, 1, 1),
                shared_mem_bytes: 0,
            };
            let mut b = self.stream.launch_builder(&f);
            b.arg(&mut x).arg(&mut y).arg(&mut z).arg(&plan.nx).arg(&plan.ny).arg(&plan.count).arg(&spacing);
            // SAFETY: argument types/order match kernels/tank_fill.cu; buffers hold >= count elements.
            unsafe { b.launch(cfg)? };
            self.stream.synchronize()?;
        }
        Ok(DeviceParticles { x, y, z, count: plan.count })
    }
    /// Upload host positions into fresh device buffers (verification fixtures).
    pub fn upload(&self, pos: &[[f64; 3]]) -> Result<DeviceParticles, Box<dyn std::error::Error>> {
        let col = |d: usize| -> Vec<f64> { if pos.is_empty() { vec![0.0] } else { pos.iter().map(|p| p[d]).collect() } };
        let count = u32::try_from(pos.len())?;
        Ok(DeviceParticles {
            x: self.stream.clone_htod(&col(0))?,
            y: self.stream.clone_htod(&col(1))?,
            z: self.stream.clone_htod(&col(2))?,
            count,
        })
    }
    /// Overwrite one particle's position in place on the live device buffers.
    pub fn set_position(&self, p: &mut DeviceParticles, id: u32, v: [f64; 3]) -> Result<(), Box<dyn std::error::Error>> {
        if id >= p.count {
            return Err(format!("particle id {id} out of range (count {})", p.count).into());
        }
        let i = id as usize;
        self.stream.memcpy_htod(&[v[0]], &mut p.x.slice_mut(i..i + 1))?;
        self.stream.memcpy_htod(&[v[1]], &mut p.y.slice_mut(i..i + 1))?;
        self.stream.memcpy_htod(&[v[2]], &mut p.z.slice_mut(i..i + 1))?;
        Ok(())
    }
    /// PCI bus id (domain:bus:device) for run records.
    pub fn pci_bus_id(&self) -> String {
        use cudarc::driver::sys::CUdevice_attribute::*;
        let a = |k| self.ctx.attribute(k).unwrap_or(-1);
        format!("{:08x}:{:02x}:{:02x}.0", a(CU_DEVICE_ATTRIBUTE_PCI_DOMAIN_ID), a(CU_DEVICE_ATTRIBUTE_PCI_BUS_ID), a(CU_DEVICE_ATTRIBUTE_PCI_DEVICE_ID))
    }
    pub fn read_back(&self, p: &DeviceParticles) -> Result<Vec<[f64; 3]>, Box<dyn std::error::Error>> {
        let n = p.count as usize;
        let (x, y, z) = (self.stream.clone_dtoh(&p.x)?, self.stream.clone_dtoh(&p.y)?, self.stream.clone_dtoh(&p.z)?);
        Ok((0..n).map(|i| [x[i], y[i], z[i]]).collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    pub(crate) fn reference() -> TankCase {
        TankCase {
            tank_length_x_m: 0.04,
            tank_width_y_m: 0.04,
            tank_height_m: 0.04,
            fill_height_m: 0.02,
            spacing_m: 0.01,
            density_kg_m3: 1000.0,
            max_particles: 1_000_000,
            wcsph: None,
        }
    }

    #[test]
    fn reference_case_count_and_mass() {
        let c = reference();
        let p = c.plan().unwrap();
        assert_eq!((p.nx, p.ny, p.nz, p.count), (4, 4, 2, 32));
        assert!((c.mass_kg(&p) - 0.032).abs() < 1e-12);
    }

    #[test]
    fn zero_fill_gives_zero() {
        let c = TankCase { fill_height_m: 0.0, ..reference() };
        let p = c.plan().unwrap();
        assert_eq!(p.count, 0);
        assert_eq!(c.mass_kg(&p), 0.0);
    }

    #[test]
    fn rejects_nonpositive_spacing() {
        for s in [0.0, -0.01] {
            let e = TankCase { spacing_m: s, ..reference() }.plan().unwrap_err();
            assert!(matches!(e, CaseError::NonpositiveSpacing(_)));
            assert!(e.to_string().contains("spacing_m"));
        }
    }

    #[test]
    fn rejects_fill_outside_tank() {
        for f in [-0.001, 0.05] {
            let e = TankCase { fill_height_m: f, ..reference() }.plan().unwrap_err();
            assert!(matches!(e, CaseError::FillOutsideTank { .. }));
            assert!(e.to_string().contains("fill_height_m"));
        }
    }

    #[test]
    fn allocation_limit_checked() {
        let e = TankCase { max_particles: 31, ..reference() }.plan().unwrap_err();
        assert_eq!(e, CaseError::AllocationLimit { count: 32, limit: 31 });
        // Huge lattice must be rejected without overflow or allocation.
        let e = TankCase { spacing_m: 1e-9, max_particles: u64::MAX, ..reference() }.plan().unwrap_err();
        assert!(matches!(e, CaseError::AllocationLimit { .. }));
    }

    #[test]
    fn expected_positions_reference() {
        let c = reference();
        let pos = expected_positions(&c.plan().unwrap(), c.spacing_m);
        assert_eq!(pos.len(), 32);
        assert_eq!(pos[0], [0.005, 0.005, 0.005]);
        assert!((pos[31][0] - 0.035).abs() < 1e-15 && (pos[31][2] - 0.015).abs() < 1e-15);
    }
}
