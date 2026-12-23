//! Fixed-radius GPU neighbour search on device-resident positions (M0-002).
//!
//! Upstream: CUB `DeviceRadixSort::SortPairs` from the CUDA 12.8 toolkit (CCCL) sorts particle
//! indices by grid cell; `kernels/neighbours.cu` marks cell ranges and traverses the 27 adjacent
//! cells. cuNSearch 9575b429 was evaluated and not used (see validation/runs/M0-002/README.md).
//!
//! Cutoff convention: j is a neighbour of i iff `j != i` and `((dx*dx + dy*dy) + dz*dz) <= h*h`
//! with `dx = x[j] - x[i]` evaluated in f64 without FMA (r <= h, inclusive). [`oracle_neighbours`]
//! evaluates the identical expression on the host.
//!
//! Identity: the search knows a particle by its index in the SoA buffers of [`DeviceParticles`]; only an index
//! array is sorted, positions stay in place. Between the sort and the lists the solver may move particles and
//! rename the visited order ([`crate::cell_order`], M1-115); their ids then lie in the particle pool.
use std::ffi::c_void;

use cudarc::driver::{CudaFunction, CudaSlice, DevicePtr, DevicePtrMut, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;

use crate::timing::Stage;
use crate::{DeviceParticles, Gpu, BLOCK_SIZE};

pub const NEIGHBOURS_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/neighbours.ptx"));
/// Upstream used for the grid sort, recorded in run records.
pub const UPSTREAM: &str = "CUB DeviceRadixSort (CUDA 12.8 toolkit CCCL); cuNSearch 9575b429 evaluated, not used";
/// Cell edge = radius * (1 + CELL_PAD): rounding in the cell computation can then never place two
/// particles within the radius more than one cell apart.
const CELL_PAD: f64 = 1e-6;
/// Upper bound on grid cells (cell_start/cell_end memory: 8 bytes per cell).
pub const MAX_CELLS: u64 = 1 << 26;
/// Upper bound on list entries (capacity * max_neighbours, 4 bytes each = 2 GiB).
pub const MAX_LIST_ENTRIES: u64 = 1 << 29;
/// Upper bound on pooled list entries (u32 offsets; 4 bytes each = 16 GiB).
pub const MAX_POOL_ENTRIES: u64 = u32::MAX as u64;
/// Largest `max_neighbours` of the pooled layout (per-thread buffer, PS_POOLED_MAX_NB in kernels/neighbours.cu).
pub const POOLED_MAX_NEIGHBOURS: u32 = 256;
/// The exhaustive host oracle is O(n^2): only for small verification cases.
pub const ORACLE_MAX_PARTICLES: usize = 20_000;

extern "C" {
    fn ps_cub_sort_pairs_temp_bytes(n: u32, end_bit: i32, bytes: *mut usize) -> i32;
    fn ps_cub_sort_pairs(
        temp: *mut c_void, bytes: usize, keys_in: *const u32, keys_out: *mut u32, vals_in: *const u32,
        vals_out: *mut u32, n: u32, end_bit: i32, stream: *mut c_void,
    ) -> i32;
}

/// Smallest 10-bit dyadic rational `k * 2^e >= threshold` with `k in [512, 1024)` (M1-115 Tier-1 Step 2).
/// Guarantees `cell == (cell as f32) as f64` (0 ULP `f64 <-> f32` error) and `dcx * cell_f32` is 0-ULP exact
/// for `dcx in {-1, 0, +1}` with relative overhead <= 2^-9 (< 0.2%).
pub fn dyadic_cell_f32(threshold: f64) -> Result<f64, NeighbourError> {
    if !(threshold.is_finite() && threshold > 0.0) {
        return Err(NeighbourError::InvalidRadius(threshold));
    }
    const BITS: i32 = 10;
    let bits = threshold.to_bits();
    let raw_exp = ((bits >> 52) & 0x7ff) as i32;
    let exp = if raw_exp == 0 {
        threshold.log2().floor() as i32 + 1
    } else {
        raw_exp - 1022
    };
    let e = exp - BITS;
    let step = 2.0f64.powi(e);
    let mut k = (threshold / step).ceil() as u64;
    let mut cell = (k as f64) * step;
    while cell < threshold {
        k += 1;
        cell = (k as f64) * step;
    }
    if k >= (1u64 << BITS) {
        let step2 = 2.0f64.powi(e + 1);
        cell = ((1u64 << (BITS - 1)) as f64) * step2;
    }
    debug_assert_eq!(cell, (cell as f32) as f64);
    debug_assert!(cell >= threshold);
    Ok(cell)
}

/// Axis-aligned grid domain. Particles outside are clamped into boundary cells (still correct).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Domain {
    pub min: [f64; 3],
    pub max: [f64; 3],
}

#[derive(Debug)]
pub enum NeighbourError {
    InvalidRadius(f64),
    InvalidDomain(Domain),
    TooManyCells { cells: u64, limit: u64 },
    ListTooLarge { entries: u64, limit: u64 },
    CapacityExceeded { count: u32, capacity: u32 },
    /// Some particle has more neighbours than `max_neighbours`: lists would be truncated.
    Overflow { max_count: u32, max_neighbours: u32 },
    /// Pooled layout: `entries_per_particle` is 0, or `max_neighbours` exceeds [`POOLED_MAX_NEIGHBOURS`].
    InvalidPool { entries_per_particle: u32, max_neighbours: u32 },
    /// Pooled layout: the particles need more list entries than the pool holds.
    PoolExhausted { demand: u64, entries: u64, capacity: u32 },
    Cuda(String),
}

impl std::fmt::Display for NeighbourError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        use NeighbourError::*;
        match self {
            InvalidRadius(h) => write!(f, "support radius must be finite and > 0 (got {h})"),
            InvalidDomain(d) => write!(f, "invalid neighbour grid domain {d:?}"),
            TooManyCells { cells, limit } => write!(f, "neighbour grid needs {cells} cells, above {limit}; increase the radius"),
            ListTooLarge { entries, limit } => write!(f, "neighbour lists need {entries} entries, above {limit}; use fewer particles, or fewer entries per particle (wcsph.max_neighbours for the stored list, wcsph.neighbour_pool_entries for the pooled one)"),
            CapacityExceeded { count, capacity } => write!(f, "{count} particles exceed search capacity {capacity}"),
            Overflow { max_count, max_neighbours } => write!(f, "a particle has {max_count} neighbours, above max_neighbours = {max_neighbours}; raise it (lists were not truncated silently)"),
            InvalidPool { entries_per_particle, max_neighbours } => write!(f, "pooled neighbour lists need entries per particle >= 1 (got {entries_per_particle}) and max_neighbours <= {POOLED_MAX_NEIGHBOURS} (got {max_neighbours}); set wcsph.neighbour_pool_entries (--neighbour-pool) to 0 for the stored list"),
            PoolExhausted { demand, entries, capacity } => write!(f, "neighbour pool exhausted: {demand} entries needed, {entries} available; raise wcsph.neighbour_pool_entries (--neighbour-pool) to at least {} per particle, or set it to 0 for the stored list (lists were not truncated silently)", demand.div_ceil((*capacity).max(1) as u64)),
            Cuda(e) => write!(f, "CUDA error in neighbour search: {e}"),
        }
    }
}
impl std::error::Error for NeighbourError {}
impl From<cudarc::driver::DriverError> for NeighbourError {
    fn from(e: cudarc::driver::DriverError) -> Self { NeighbourError::Cuda(e.to_string()) }
}

/// Which neighbours wall particles (ids >= the given first wall id) get (M1-014). Fluid lists are unchanged.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WallLists {
    /// Every particle gets its full list (default; the oracle comparison).
    All,
    /// Walls get only their fluid neighbours: the wall kernels (ghost velocity, Adami pressure) read nothing else.
    FluidOnly(u32),
    /// Walls get no list (count 0): no wall kernel runs this step.
    Skip(u32),
}

impl WallLists {
    fn args(self) -> (u32, u32) {
        match self { WallLists::All => (u32::MAX, 0), WallLists::FluidOnly(w) => (w, 1), WallLists::Skip(w) => (w, 2) }
    }
}

/// Device-resident neighbour lists, rebuilt in place by [`NeighbourSearch::update`].
pub struct NeighbourSearch {
    pub radius: f64,
    pub max_neighbours: u32,
    pub capacity: u32,
    // Read by the mirror-point kernel of `wcsph::Solver` (M1-074): origin, cell, cell_z, dims, sorted_vals, cell_start, cell_end.
    pub(crate) origin: [f64; 3],
    pub(crate) cell: f64,
    /// z cell edge (= cell unless periodic in z).
    pub(crate) cell_z: f64,
    /// Periodic length along z (0 = not periodic). See kernels/neighbours.cu.
    pub period_z: f64,
    pub(crate) dims: [u32; 3],
    end_bit: i32,
    /// Hash output, which the sort leaves as it is (read by `cell_order::CellOrder::look`); then free until the next build (scratch of `CellOrder::run`).
    pub(crate) keys: CudaSlice<u32>,
    pub(crate) vals: CudaSlice<u32>,
    pub(crate) sorted_keys: CudaSlice<u32>,
    pub(crate) sorted_vals: CudaSlice<u32>,
    pub(crate) cell_start: CudaSlice<u32>,
    pub(crate) cell_end: CudaSlice<u32>,
    temp: CudaSlice<u8>,
    temp_bytes: usize,
    /// True neighbour count per particle id.
    pub counts: CudaSlice<u32>,
    /// Stored layout: `max_neighbours` slots per particle id; first `counts[i]` are valid (unordered).
    /// Pooled layout (M1-014 step 3): `counts[i]` ids from `offsets[i]`, in the same order as the stored layout.
    pub list: CudaSlice<u32>,
    /// First pool entry per particle id (pooled layout; one unused element otherwise).
    pub offsets: CudaSlice<u32>,
    /// [entries claimed by the last build, largest demand of a build that did not fit (0 = none)].
    pool_state: CudaSlice<u64>,
    /// Pool size in entries; None = stored layout.
    pool_entries: Option<u64>,
    /// Largest pool use seen at the overflow checks (entries).
    pub pool_used: u64,
    /// Device maximum over all builds (M1-022): [largest demand in entries, time of that build (f64 bits)].
    pool_peak: CudaSlice<u64>,
    /// Time the next build is stamped with [s] (M1-022; set by `wcsph::Solver::step`).
    pub build_time_s: f64,
    /// Largest true neighbour count of a particle over all checked builds (M1-022; run record, `wcsph::Solver::step`).
    pub longest_list: u32,
    max_count: CudaSlice<u32>,
    n: u32,
    f_hash: CudaFunction,
    f_fill: CudaFunction,
    f_bounds: CudaFunction,
    f_nb: CudaFunction,
    f_nb32: CudaFunction,
    f_peak: CudaFunction,
    /// Wall list policy (M1-014; production caller: `wcsph::Solver`). Default [`WallLists::All`].
    pub wall_lists: WallLists,
    /// FP32 distance test (`ps_neighbours_f32`, M1-007); false: the FP64 oracle-identical test.
    pub use_f32: bool,
    /// When true, `update` does not read the overflow flag back; the device keeps the largest count since the
    /// last [`NeighbourSearch::check_overflow`], which the caller must run (Solver: every guard readback).
    pub defer_overflow_check: bool,
    /// Listless mode (M1-115 Tier-1 Step 2): allocates no `list`, `counts`, `offsets` or `pool_state` buffers;
    /// `list_timed` skips neighbour-list construction so the solver traverses cell ranges directly.
    listless: bool,
}

fn cfg(n: u32) -> LaunchConfig {
    LaunchConfig { grid_dim: (n.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

impl NeighbourSearch {
    /// Allocate all search memory up front for at most `capacity` particles (stored layout).
    pub fn new(gpu: &Gpu, domain: Domain, radius: f64, max_neighbours: u32, capacity: u32) -> Result<Self, NeighbourError> {
        Self::with_layout(gpu, domain, radius, max_neighbours, capacity, None)
    }

    /// [`NeighbourSearch::new`] with a list layout (M1-014 step 3; production caller: `wcsph::Solver::from_particles`).
    /// `pool`: None = `max_neighbours` slots per particle; Some(k) = one shared pool of `capacity * k` entries, k being
    /// the mean list length it must hold. `max_neighbours` stays the per-particle limit in both.
    pub fn with_layout(gpu: &Gpu, domain: Domain, radius: f64, max_neighbours: u32, capacity: u32, pool: Option<u32>) -> Result<Self, NeighbourError> {
        if !(radius.is_finite() && radius > 0.0) {
            return Err(NeighbourError::InvalidRadius(radius));
        }
        if !(0..3).all(|d| domain.min[d].is_finite() && domain.max[d].is_finite() && domain.max[d] >= domain.min[d]) {
            return Err(NeighbourError::InvalidDomain(domain));
        }
        let cell = radius * (1.0 + CELL_PAD);
        let mut dims = [0u32; 3];
        let mut cells: u64 = 1;
        for d in 0..3 {
            let k = ((domain.max[d] - domain.min[d]) / cell).floor() + 1.0;
            if k > MAX_CELLS as f64 {
                return Err(NeighbourError::TooManyCells { cells: u64::MAX, limit: MAX_CELLS });
            }
            dims[d] = k as u32;
            cells = cells.saturating_mul(k as u64);
        }
        if cells > MAX_CELLS {
            return Err(NeighbourError::TooManyCells { cells, limit: MAX_CELLS });
        }
        if let Some(k) = pool {
            if k == 0 || max_neighbours > POOLED_MAX_NEIGHBOURS {
                return Err(NeighbourError::InvalidPool { entries_per_particle: k, max_neighbours });
            }
        }
        // A pool larger than the stored list could never be used.
        let entries = capacity as u64 * pool.map_or(max_neighbours, |k| k.min(max_neighbours)) as u64;
        let limit = if pool.is_some() { MAX_POOL_ENTRIES } else { MAX_LIST_ENTRIES };
        if entries > limit {
            return Err(NeighbourError::ListTooLarge { entries, limit });
        }
        let end_bit = (64 - (cells.max(2) - 1).leading_zeros()) as i32;
        let cap = (capacity as usize).max(1);
        let s = &gpu.stream;
        let mut temp_bytes = 0usize;
        gpu.ctx.bind_to_thread()?;
        // SAFETY: size query only; no device memory is touched.
        cub_check(unsafe { ps_cub_sort_pairs_temp_bytes(cap as u32, end_bit, &mut temp_bytes) })?;
        let module = gpu.ctx.load_module(Ptx::from_src(NEIGHBOURS_PTX))?;
        Ok(Self {
            radius,
            max_neighbours,
            capacity,
            origin: domain.min,
            cell,
            cell_z: cell,
            period_z: 0.0,
            dims,
            end_bit,
            keys: s.alloc_zeros(cap)?,
            vals: s.alloc_zeros(cap)?,
            sorted_keys: s.alloc_zeros(cap)?,
            sorted_vals: s.alloc_zeros(cap)?,
            cell_start: s.alloc_zeros(cells as usize)?,
            cell_end: s.alloc_zeros(cells as usize)?,
            temp: s.alloc_zeros(temp_bytes.max(1))?,
            temp_bytes,
            counts: s.alloc_zeros(cap)?,
            list: s.alloc_zeros((entries as usize).max(1))?,
            offsets: s.alloc_zeros(if pool.is_some() { cap } else { 1 })?,
            pool_state: s.alloc_zeros(2)?,
            pool_entries: pool.map(|_| entries),
            pool_used: 0,
            pool_peak: s.alloc_zeros(2)?,
            build_time_s: 0.0,
            longest_list: 0,
            max_count: s.alloc_zeros(1)?,
            n: 0,
            f_hash: module.load_function("ps_cell_hash")?,
            f_fill: module.load_function("ps_fill_u32")?,
            f_bounds: module.load_function("ps_cell_bounds")?,
            f_nb: module.load_function(if pool.is_some() { "ps_neighbours_pooled" } else { "ps_neighbours" })?,
            f_peak: module.load_function("ps_pool_peak")?,
            f_nb32: module.load_function(if pool.is_some() { "ps_neighbours_pooled_f32" } else { "ps_neighbours_f32" })?,
            wall_lists: WallLists::All,
            use_f32: false,
            defer_overflow_check: false,
            listless: false,
        })
    }

    /// Listless search layout (M1-115 Tier-1 Step 2; production caller: `wcsph::Solver::from_particles_with_maps`).
    /// Uses the caller-chosen `cell_edge` (10-bit dyadic `>= 2h + 2 * speed_guard * c0 * dt`) and allocates no
    /// `list`, `counts`, `offsets`, or `pool_state` arrays (`0` neighbour-list pool entries).
    pub fn new_listless(gpu: &Gpu, domain: Domain, radius: f64, cell_edge: f64, max_neighbours: u32, capacity: u32) -> Result<Self, NeighbourError> {
        if !(radius.is_finite() && radius > 0.0) {
            return Err(NeighbourError::InvalidRadius(radius));
        }
        if !(cell_edge.is_finite() && cell_edge >= radius) {
            return Err(NeighbourError::InvalidRadius(cell_edge));
        }
        if !(0..3).all(|d| domain.min[d].is_finite() && domain.max[d].is_finite() && domain.max[d] >= domain.min[d]) {
            return Err(NeighbourError::InvalidDomain(domain));
        }
        let cell = cell_edge;
        let mut dims = [0u32; 3];
        let mut cells: u64 = 1;
        for d in 0..3 {
            let k = ((domain.max[d] - domain.min[d]) / cell).floor() + 1.0;
            if k > MAX_CELLS as f64 {
                return Err(NeighbourError::TooManyCells { cells: u64::MAX, limit: MAX_CELLS });
            }
            dims[d] = k as u32;
            cells = cells.saturating_mul(k as u64);
        }
        if cells > MAX_CELLS {
            return Err(NeighbourError::TooManyCells { cells, limit: MAX_CELLS });
        }
        let end_bit = (64 - (cells.max(2) - 1).leading_zeros()) as i32;
        let cap = (capacity as usize).max(1);
        let s = &gpu.stream;
        let mut temp_bytes = 0usize;
        gpu.ctx.bind_to_thread()?;
        // SAFETY: size query only; no device memory is touched.
        cub_check(unsafe { ps_cub_sort_pairs_temp_bytes(cap as u32, end_bit, &mut temp_bytes) })?;
        let module = gpu.ctx.load_module(Ptx::from_src(NEIGHBOURS_PTX))?;
        Ok(Self {
            radius,
            max_neighbours,
            capacity,
            origin: domain.min,
            cell,
            cell_z: cell,
            period_z: 0.0,
            dims,
            end_bit,
            keys: s.alloc_zeros(cap)?,
            vals: s.alloc_zeros(cap)?,
            sorted_keys: s.alloc_zeros(cap)?,
            sorted_vals: s.alloc_zeros(cap)?,
            cell_start: s.alloc_zeros(cells as usize)?,
            cell_end: s.alloc_zeros(cells as usize)?,
            temp: s.alloc_zeros(temp_bytes.max(1))?,
            temp_bytes,
            counts: s.alloc_zeros(1)?,
            list: s.alloc_zeros(1)?,
            offsets: s.alloc_zeros(1)?,
            pool_state: s.alloc_zeros(1)?,
            pool_entries: None,
            pool_used: 0,
            pool_peak: s.alloc_zeros(1)?,
            build_time_s: 0.0,
            longest_list: 0,
            max_count: s.alloc_zeros(1)?,
            n: 0,
            f_hash: module.load_function("ps_cell_hash")?,
            f_fill: module.load_function("ps_fill_u32")?,
            f_bounds: module.load_function("ps_cell_bounds")?,
            f_nb: module.load_function("ps_neighbours")?,
            f_peak: module.load_function("ps_pool_peak")?,
            f_nb32: module.load_function("ps_neighbours_f32")?,
            wall_lists: WallLists::All,
            use_f32: true,
            defer_overflow_check: true,
            listless: true,
        })
    }

    /// True when the search uses the listless layout (`0` neighbour-list pool entries).
    pub fn is_listless(&self) -> bool { self.listless }

    /// The `neighbour_lists` block of a run record (M1-024; callers: `wcsph::Solver::from_particles`, `main::run`).
    pub fn layout_report(&self) -> serde_json::Value {
        if self.listless {
            return serde_json::json!({
                "layout": "listless_float4",
                "entries_per_particle": 0,
                "entries": 0,
                "max_neighbours": self.max_neighbours,
                "cell_edge_m": self.cell,
            });
        }
        let stored = self.capacity as u64 * self.max_neighbours as u64;
        let entries = self.pool_entries.unwrap_or(stored);
        serde_json::json!({ "layout": if self.pool_entries.is_some() { "pooled" } else { "stored" },
            "entries_per_particle": entries / self.capacity.max(1) as u64, "entries": entries, "max_neighbours": self.max_neighbours })
    }

    /// Pool size in entries (None: stored layout).
    pub fn pool_entries(&self) -> Option<u64> { self.pool_entries }

    /// Largest pool demand [entries] over all builds since the last [`NeighbourSearch::reset_pool_peak`] and the
    /// `build_time_s` of the first build that reached it (M1-022; production caller: `wcsph::Solver`). Includes builds
    /// that did not fit; (0, 0.0) in the stored layout.
    pub fn pool_peak(&self, gpu: &Gpu) -> Result<(u64, f64), NeighbourError> {
        if self.pool_entries.is_none() { return Ok((0, 0.0)); }
        let p = gpu.stream.clone_dtoh(&self.pool_peak)?;
        Ok((p[0], f64::from_bits(p[1])))
    }

    /// Restart [`NeighbourSearch::pool_peak`] (production caller: `wcsph::Solver::from_particles`, after the initial build).
    pub fn reset_pool_peak(&mut self, gpu: &Gpu) -> Result<(), NeighbourError> {
        Ok(gpu.stream.memset_zeros(&mut self.pool_peak)?)
    }

    pub fn grid_dims(&self) -> [u32; 3] { self.dims }

    /// z cell edge [m] (= `cell` unless periodic in z; production caller: `wcsph::Solver::from_particles_with_maps`).
    pub fn cell_z(&self) -> f64 { self.cell_z }

    /// Make z periodic over [domain.min z, + period) (M1-002 Couette; production caller:
    /// `wcsph::Solver::from_particles`). Needs at least 3 cells of edge >= radius along the period, and
    /// must be called before the first update. The z cell count is re-derived so cells tile the period.
    pub fn set_periodic_z(&mut self, period: f64) -> Result<(), NeighbourError> {
        let nz = if self.listless {
            if !(period.is_finite() && period >= 3.0 * self.radius) {
                return Err(NeighbourError::InvalidDomain(Domain { min: self.origin, max: [self.origin[0], self.origin[1], self.origin[2] + period] }));
            }
            ((period / self.cell).floor() as u32).max(3)
        } else {
            let nz = (period / self.cell).floor();
            if !(period.is_finite() && nz >= 3.0) {
                return Err(NeighbourError::InvalidDomain(Domain { min: self.origin, max: [self.origin[0], self.origin[1], self.origin[2] + period] }));
            }
            nz as u32
        };
        let cells = self.dims[0] as u64 * self.dims[1] as u64 * nz as u64;
        if cells > self.cell_start.len() as u64 {
            return Err(NeighbourError::TooManyCells { cells, limit: self.cell_start.len() as u64 });
        }
        self.dims[2] = nz;
        self.cell_z = period / nz as f64;
        self.period_z = period;
        Ok(())
    }

    /// Rebuild the lists from the current positions on the same live device buffers. This is the
    /// seam the M1 time stepper will call each step (unwired beyond the CLI by design until M1).
    /// All work is enqueued on `gpu.stream`; only the 4-byte max count is read back.
    pub fn update(&mut self, gpu: &Gpu, p: &DeviceParticles) -> Result<(), NeighbourError> {
        self.update_timed(gpu, p, None)
    }

    /// Read the largest neighbour count (and pool demand) since the last check back, reset it, and fail on overflow.
    pub fn check_overflow(&mut self, gpu: &Gpu) -> Result<(), NeighbourError> {
        if self.listless { return Ok(()); }
        let max_count = gpu.stream.clone_dtoh(&self.max_count)?[0];
        gpu.stream.memset_zeros(&mut self.max_count)?;
        self.longest_list = self.longest_list.max(max_count);
        if max_count > self.max_neighbours {
            return Err(NeighbourError::Overflow { max_count, max_neighbours: self.max_neighbours });
        }
        if let Some(entries) = self.pool_entries {
            let st = gpu.stream.clone_dtoh(&self.pool_state)?;
            gpu.stream.memset_zeros(&mut self.pool_state)?;
            if st[1] > 0 { return Err(NeighbourError::PoolExhausted { demand: st[1], entries, capacity: self.capacity }); }
            self.pool_used = self.pool_used.max(st[0]);
        }
        Ok(())
    }

    /// [`NeighbourSearch::update`] with the stage marks of the hash, the sort and the list on `timers` (M1-007).
    pub fn update_timed(&mut self, gpu: &Gpu, p: &DeviceParticles, mut timers: Option<&mut crate::timing::StepTimers>) -> Result<(), NeighbourError> {
        self.sort_timed(gpu, p, timers.as_deref_mut())?;
        self.list_timed(gpu, p, timers)
    }

    /// First half of an update: the visited order `sorted_vals`, cell by cell. Production caller besides [`NeighbourSearch::update_timed`]:
    /// `wcsph::Solver::step`, which may move the particles before the second half.
    pub fn sort_timed(&mut self, gpu: &Gpu, p: &DeviceParticles, mut timers: Option<&mut crate::timing::StepTimers>) -> Result<(), NeighbourError> {
        if p.count > self.capacity {
            return Err(NeighbourError::CapacityExceeded { count: p.count, capacity: self.capacity });
        }
        let n = p.count;
        self.n = n;
        if n == 0 {
            return Ok(());
        }
        let s = gpu.stream.clone();
        let [nx, ny, nz] = self.dims;
        let [ox, oy, oz] = self.origin;
        let cells = (nx as u64 * ny as u64 * nz as u64) as u32;
        // SAFETY (all launches): argument types/order match kernels/neighbours.cu; every buffer holds
        // at least the element count the kernel indexes (n <= capacity, cells, capacity*max_nb).
        unsafe {
            let mut b = s.launch_builder(&self.f_hash);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&n).arg(&ox).arg(&oy).arg(&oz).arg(&self.cell).arg(&self.cell_z)
                .arg(&nx).arg(&ny).arg(&nz).arg(&mut self.keys).arg(&mut self.vals);
            b.launch(cfg(n))?;
            let empty = u32::MAX;
            let mut b = s.launch_builder(&self.f_fill);
            b.arg(&mut self.cell_start).arg(&cells).arg(&empty);
            b.launch(cfg(cells))?;
        }
        if let Some(t) = timers.as_deref_mut() { t.mark(&s, Stage::NeighbourHash)?; }
        {
            let (kin, _a) = self.keys.device_ptr(&s);
            let (vin, _b) = self.vals.device_ptr(&s);
            let (kout, _c) = self.sorted_keys.device_ptr_mut(&s);
            let (vout, _d) = self.sorted_vals.device_ptr_mut(&s);
            let (tmp, _e) = self.temp.device_ptr_mut(&s);
            gpu.ctx.bind_to_thread()?;
            // SAFETY: pointers are live device allocations of >= n elements (temp: temp_bytes,
            // queried for capacity >= n); the sort is ordered on the same stream as the kernels.
            cub_check(unsafe {
                ps_cub_sort_pairs(tmp as *mut c_void, self.temp_bytes, kin as *const u32, kout as *mut u32,
                    vin as *const u32, vout as *mut u32, n, self.end_bit, s.cu_stream() as *mut c_void)
            })?;
        }
        if let Some(t) = timers.as_deref_mut() { t.mark(&s, Stage::NeighbourSort)?; }
        Ok(())
    }

    /// Second half: cell ranges and lists from the visited order of [`NeighbourSearch::sort_timed`], for particles in the same cells as then.
    pub fn list_timed(&mut self, gpu: &Gpu, p: &DeviceParticles, mut timers: Option<&mut crate::timing::StepTimers>) -> Result<(), NeighbourError> {
        let n = self.n;
        if n == 0 { return Ok(()); }
        let s = gpu.stream.clone();
        if self.listless {
            if let Some(t) = timers.as_deref_mut() { t.mark(&s, Stage::NeighbourList)?; }
            return Ok(());
        }
        let [nx, ny, nz] = self.dims;
        let [ox, oy, oz] = self.origin;
        if !self.defer_overflow_check { s.memset_zeros(&mut self.max_count)?; s.memset_zeros(&mut self.pool_state)?; }
        // The claim cursor restarts with every build; the demand of a failed build stays until check_overflow.
        if self.pool_entries.is_some() { s.memset_zeros(&mut self.pool_state.slice_mut(0..1))?; }
        let h2 = self.radius * self.radius;
        // SAFETY: as in `sort_timed`.
        unsafe {
            let mut b = s.launch_builder(&self.f_bounds);
            b.arg(&self.sorted_keys).arg(&n).arg(&mut self.cell_start).arg(&mut self.cell_end);
            b.launch(cfg(n))?;
            let (wall_from, wall_mode) = self.wall_lists.args();
            let mut b = s.launch_builder(if self.use_f32 { &self.f_nb32 } else { &self.f_nb });
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&n).arg(&self.sorted_vals).arg(&self.cell_start).arg(&self.cell_end)
                .arg(&ox).arg(&oy).arg(&oz).arg(&self.cell).arg(&self.cell_z).arg(&self.period_z).arg(&nx).arg(&ny).arg(&nz).arg(&h2)
                .arg(&self.max_neighbours).arg(&mut self.counts).arg(&mut self.list).arg(&mut self.max_count)
                .arg(&wall_from).arg(&wall_mode);
            if let Some(entries) = &self.pool_entries { b.arg(&mut self.offsets).arg(&mut self.pool_state).arg(entries); }
            b.launch(cfg(n))?;
            if self.pool_entries.is_some() {
                let mut b = s.launch_builder(&self.f_peak);
                b.arg(&self.pool_state).arg(&mut self.pool_peak).arg(&self.build_time_s);
                b.launch(LaunchConfig { grid_dim: (1, 1, 1), block_dim: (1, 1, 1), shared_mem_bytes: 0 })?;
            }
        }
        if let Some(t) = timers.as_deref_mut() { t.mark(&s, Stage::NeighbourList)?; }
        if self.defer_overflow_check { return Ok(()); }
        self.check_overflow(gpu)
    }

    /// Copy the lists of the last update to the host, each sorted ascending (verification only).
    pub fn read_lists(&self, gpu: &Gpu) -> Result<Vec<Vec<u32>>, NeighbourError> {
        let n = self.n as usize;
        if n == 0 {
            return Ok(Vec::new());
        }
        let counts = gpu.stream.clone_dtoh(&self.counts)?;
        let list = gpu.stream.clone_dtoh(&self.list)?;
        let offsets = gpu.stream.clone_dtoh(&self.offsets)?;
        let m = self.max_neighbours as usize;
        Ok((0..n).map(|i| {
            let o = if self.pool_entries.is_some() { offsets[i] as usize } else { i * m };
            let mut v = list[o..o + counts[i] as usize].to_vec();
            v.sort_unstable();
            v
        }).collect())
    }
}

fn cub_check(code: i32) -> Result<(), NeighbourError> {
    if code == 0 { Ok(()) } else { Err(NeighbourError::Cuda(format!("CUB SortPairs returned cudaError {code}"))) }
}

/// The distance test shared by the kernel and the oracle (same f64 expression, no FMA).
#[inline]
pub fn within(pi: [f64; 3], pj: [f64; 3], h: f64) -> bool {
    let (dx, dy, dz) = (pj[0] - pi[0], pj[1] - pi[1], pj[2] - pi[2]);
    // Separate multiplies and adds: Rust never contracts these into FMA.
    (dx * dx + dy * dy) + dz * dz <= h * h
}

/// Exhaustive host oracle, ascending ids, self excluded. Panics above [`ORACLE_MAX_PARTICLES`].
pub fn oracle_neighbours(pos: &[[f64; 3]], h: f64) -> Vec<Vec<u32>> {
    assert!(pos.len() <= ORACLE_MAX_PARTICLES, "exhaustive oracle is confined to <= {ORACLE_MAX_PARTICLES} particles");
    (0..pos.len())
        .map(|i| (0..pos.len()).filter(|&j| j != i && within(pos[i], pos[j], h)).map(|j| j as u32).collect())
        .collect()
}

/// Number of particles whose neighbour set differs.
pub fn count_mismatches(got: &[Vec<u32>], want: &[Vec<u32>]) -> usize {
    let len_diff = got.len().abs_diff(want.len());
    len_diff + got.iter().zip(want).filter(|(g, w)| g != w).count()
}

#[cfg(test)]
mod tests {
    use super::*;

    /// M1-024: list errors name what was needed and the option that changes it.
    #[test]
    fn list_errors_name_the_demand_and_the_option() {
        let e = NeighbourError::PoolExhausted { demand: 1290, entries: 1280, capacity: 10 }.to_string();
        for w in ["1290", "1280", "at least 129", "wcsph.neighbour_pool_entries", "--neighbour-pool"] { assert!(e.contains(w), "{w}: {e}"); }
        let e = NeighbourError::InvalidPool { entries_per_particle: 100, max_neighbours: 512 }.to_string();
        for w in ["512", "256", "wcsph.neighbour_pool_entries", "0 for the stored list"] { assert!(e.contains(w), "{w}: {e}"); }
    }

    #[test]
    fn cutoff_is_inclusive_and_self_excluded() {
        // Dyadic values: 0.5 is exact, so r == h exactly.
        let pos = [[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [0.0, 0.5 + 1e-12, 0.0]];
        let nb = oracle_neighbours(&pos, 0.5);
        assert_eq!(nb[0], vec![1]);
        assert_eq!(nb[1], vec![0]);
        assert!(nb[2].is_empty());
    }

    #[test]
    fn mismatch_counting() {
        assert_eq!(count_mismatches(&[vec![1], vec![0]], &[vec![1], vec![0]]), 0);
        assert_eq!(count_mismatches(&[vec![1], vec![]], &[vec![1], vec![0]]), 1);
        assert_eq!(count_mismatches(&[vec![1]], &[vec![1], vec![0]]), 1);
    }

    #[test]
    #[should_panic(expected = "confined")]
    fn oracle_refuses_large_inputs() {
        oracle_neighbours(&vec![[0.0; 3]; ORACLE_MAX_PARTICLES + 1], 1.0);
    }
}
