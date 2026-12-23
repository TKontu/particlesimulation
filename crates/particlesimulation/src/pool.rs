//! Particle pool with slot reuse, explicit particle ids, fixed-flow emitters, drains, a per-step mass ledger
//! and level gauges (M1-011; decisions 0006 and 0007 item 2).
//!
//! - **Pool.** The fluid part of the solver buffers is a pool of `capacity` slots. A slot is active when its
//!   removal flag (`Solver::removed`) is 0. Inactive slots are parked outside the neighbour grid and skipped by
//!   the integrator (the M1-004 removal path). Free slots sit on a device stack; emission pops (LIFO: drained
//!   slots are reused first). The slots drained in one step are pushed together in descending slot index, so
//!   the order does not depend on GPU scheduling and two runs reuse the same slots (M1-023). The collector
//!   frees no slots: a captured particle's slot stays inactive, and so does that of an excluded one.
//! - **Excluded oil** (M1-081, [`DevicePool::exclude_runaways`], scene cases with circulation): a particle above the speed limit leaves the
//!   pool in the step in which it passes and is counted on its own line of the ledger.
//! - **Identity.** `ids[slot]` is a u64 drawn from a monotone counter at every activation, so an id is never
//!   reused even when its slot is. The buffer index is storage, the id is identity.
//! - **Emitter** ([`Emitter`]): a rectangle on the fluid lattice with a prescribed volume flow Q (and linear
//!   ramp). Particles leave the plane along its normal at u = Q / (n_u n_v dp²); a whole lattice layer is
//!   emitted each time the accumulated travel reaches dp, offset by the overshoot. The supply therefore
//!   equals ρ0 Q exactly per layer period, independent of the time step. The schedule is host-side (no
//!   readback); the device counts what it actually activated (and any deficit when the pool is empty).
//! - **Drain** ([`Outlet`]): a rectangular outlet plane with an outflow normal. The case cuts the wall
//!   particles of the hole; liquid leaves through it driven by its own head (no prescribed outflow).
//!   A particle whose step segment crosses the plane inside the rectangle leaves the pool. The segment starts at
//!   x − dt u, or with particle shifting at the stored position before the step (M1-045). The decision is
//!   the M1-004 collector rule ([`crate::collector::Collector::captures`]), mirrored bit for bit.
//! - **Ledger.** After every step a block-reduced count of active slots (independent of the counters) is
//!   compared on the device with the counters: (Δ active) − (emitted − drained − captured) per step. The
//!   maximum |residual| and the number of non-closing steps accumulate on the device and are read every
//!   `ledger_interval_steps` (bounded readback: a few dozen bytes).
//!
//! Production caller: `wcsph::Solver::step` (emit before the neighbour rebuild, drain and ledger after the
//! integrator) driven by `tank_drain::run`, the CLI `run` path for a case with a `"tank_drain"` block, and by
//! `scene::run` for a `"scene"` with a `"circulation"` block (window in a fixed tank, [`ReturnFlow`]; M1-050).
use serde::{Deserialize, Serialize};

use cudarc::driver::{CudaFunction, CudaSlice, DeviceRepr, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;

use crate::collector::{Collector, Frame};
use crate::neighbours::Domain;
use crate::{Gpu, BLOCK_SIZE};

pub const POOL_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/pool.ptx"));

const C_FREE_TOP: usize = 0;
const C_NEXT_ID: usize = 1;
const C_EMITTED: usize = 2;
const C_DRAINED: usize = 3;
const C_DEFICIT: usize = 4;
const C_EXCLUDED: usize = 5;

/// Values per row of the log of excluded particles: step, id, position, velocity (kernels/pool.cu: EXCLUDED_ROW).
pub const EXCLUDED_ROW: usize = 8;
/// Rows of that log on the device (64 B each, 1 MiB). When it is full the count stays exact and further particles have no row.
pub const EXCLUDED_LOG: usize = 16_384;
/// A run fails when more than this share of the initial oil has been excluded (operator ruling of 2026-12-14).
pub const EXCLUDED_LIMIT_PERCENT: u64 = 1;

/// Whether `excluded` particles are strictly more than [`EXCLUDED_LIMIT_PERCENT`] of `initial`, in whole numbers. Caller: `wcsph::Solver::step`.
pub fn too_much_excluded(excluded: u64, initial: u64) -> bool { excluded * 100 > initial * EXCLUDED_LIMIT_PERCENT }

/// Slots per thread block of ps_pool_push_freed (kernels/pool.cu): 256 mask words of 32 slots.
const GROUP_SLOTS: u32 = 32 * BLOCK_SIZE;

/// Maximum outlets packed into constant memory for `ps_pool_drain_and_count` (`kernels/pool.cu: PS_MAX_POOL_OUTLETS`).
const PS_MAX_POOL_OUTLETS: usize = 4;
/// Maximum gauges packed into constant memory for `ps_pool_gauges_multi` (`kernels/pool.cu: PS_MAX_POOL_GAUGES`).
const PS_MAX_POOL_GAUGES: usize = 8;

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct PoolOutletDesc {
    cx: f64, cy: f64, cz: f64,
    nx: f64, ny: f64, nz: f64,
    ux: f64, uy: f64, uz: f64,
    wx: f64, wy: f64, wz: f64,
    ha: f64, hb: f64,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct PoolOutletPack {
    count: u32,
    pad0: u32,
    outlets: [PoolOutletDesc; PS_MAX_POOL_OUTLETS],
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct PoolGaugeDesc {
    lx: f64, ly: f64, lz: f64,
    hx: f64, hy: f64, hz: f64,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct PoolGaugePack {
    count: u32,
    pad0: u32,
    gauges: [PoolGaugeDesc; PS_MAX_POOL_GAUGES],
}

const _: () = assert!(std::mem::size_of::<PoolOutletDesc>() == 112);
const _: () = assert!(std::mem::size_of::<PoolOutletPack>() == 456);
const _: () = assert!(std::mem::size_of::<PoolGaugeDesc>() == 48);
const _: () = assert!(std::mem::size_of::<PoolGaugePack>() == 392);

// SAFETY: plain #[repr(C)] POD structs matching PoolOutletPack / PoolGaugePack in kernels/pool.cu.
unsafe impl DeviceRepr for PoolOutletPack {}
unsafe impl DeviceRepr for PoolGaugePack {}

/// Relative tolerance for "extent is a whole number of lattice spacings".
const LATTICE_EPS: f64 = 1e-6;

/// Fixed-flow emitter: rectangle (centre, normal = emission direction, in-plane axis u, half extents) with a
/// prescribed volume flow and a linear ramp from 0 over `ramp_s`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Emitter {
    pub centre_m: [f64; 3],
    pub normal: [f64; 3],
    pub axis_u: [f64; 3],
    /// Half extents along u and v = n × u [m]; 2·half / spacing must be a whole number.
    pub half_extents_m: [f64; 2],
    /// Prescribed volume flow at full rate [m³/s].
    pub flow_m3_s: f64,
    #[serde(default)]
    pub ramp_s: f64,
}

/// Drain outlet: rectangle in the outlet plane, normal = outflow direction. `hole_depth_m`: wall particles
/// on the inflow side of the plane within this depth and inside the rectangle are removed (the hole).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Outlet {
    pub centre_m: [f64; 3],
    pub normal: [f64; 3],
    pub axis_u: [f64; 3],
    pub half_extents_m: [f64; 2],
    pub hole_depth_m: f64,
    /// Half extents of the capture rectangle in the outlet plane [m] (default: the hole). Liquid that clings to
    /// the outer face of the wall and creeps sideways before it crosses the plane is still outflow, so a case
    /// may capture over the whole footprint below the hole's wall; it must cover the hole.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub capture_half_extents_m: Option<[f64; 2]>,
}

/// Return of counted outflow to the liquid (M1-050): an emitter rectangle (as [`Emitter`]) without a flow of its own. Its
/// flow is (liquid counted at the outlets and not yet returned) / `averaging_s`, a first-order lag, at most `max_flow_m3_s`.
/// It returns whole lattice layers and never more than was counted.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnFlow {
    pub centre_m: [f64; 3],
    pub normal: [f64; 3],
    pub axis_u: [f64; 3],
    /// Half extents along u and v = n × u [m]; 2·half / spacing must be a whole number.
    pub half_extents_m: [f64; 2],
    /// Upper bound on the flow [m³/s]; with the area it bounds the speed at the plane.
    pub max_flow_m3_s: f64,
    /// Averaging time of the flow [s]; also the mean delay of the returned liquid.
    pub averaging_s: f64,
}

impl ReturnFlow {
    /// The emitter at its largest flow.
    pub fn emitter(&self) -> Emitter {
        Emitter { centre_m: self.centre_m, normal: self.normal, axis_u: self.axis_u, half_extents_m: self.half_extents_m, flow_m3_s: self.max_flow_m3_s, ramp_s: 0.0 }
    }
    pub fn validate(&self, dp: f64) -> Result<(), String> {
        if !(self.averaging_s.is_finite() && self.averaging_s > 0.0) { return Err("return.averaging_s must be finite and > 0".into()); }
        self.emitter().validate(dp).map_err(|e| format!("return: {e}"))
    }
}

/// Level gauge: an axis-aligned box; level = min z + (active particles in the box) · dp³ / (box x·y area).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LevelGauge {
    pub name: String,
    pub min_m: [f64; 3],
    pub max_m: [f64; 3],
}

fn as_collector(c: [f64; 3], n: [f64; 3], u: [f64; 3], h: [f64; 2]) -> Collector {
    Collector { centre_m: c, normal: n, axis_u: u, half_extents_m: h, observation_start_s: 0.0, csv_interval_s: 1.0, mass_balance_tolerance_kg: 0.0 }
}

fn whole(extent: f64, dp: f64) -> Option<u32> {
    let k = extent / dp;
    let r = k.round();
    (r >= 1.0 && (k - r).abs() <= LATTICE_EPS * r.max(1.0)).then_some(r as u32)
}

impl Emitter {
    fn collector(&self) -> Collector { as_collector(self.centre_m, self.normal, self.axis_u, self.half_extents_m) }
    pub fn frame(&self) -> Result<Frame, String> { self.collector().frame().map_err(|e| e.replace("collector", "emitter")) }

    pub fn validate(&self, dp: f64) -> Result<(), String> {
        if !self.centre_m.iter().all(|v| v.is_finite()) { return Err("emitter.centre_m must be finite".into()); }
        if !(self.flow_m3_s.is_finite() && self.flow_m3_s > 0.0) { return Err("emitter.flow_m3_s must be finite and > 0".into()); }
        if !(self.ramp_s.is_finite() && self.ramp_s >= 0.0) { return Err("emitter.ramp_s must be finite and >= 0".into()); }
        self.frame()?;
        self.lattice(dp).map(|_| ())
    }

    /// Lattice counts (n_u, n_v) across the rectangle.
    pub fn lattice(&self, dp: f64) -> Result<(u32, u32), String> {
        match (whole(2.0 * self.half_extents_m[0], dp), whole(2.0 * self.half_extents_m[1], dp)) {
            (Some(a), Some(b)) => Ok((a, b)),
            _ => Err(format!("emitter: 2 * half_extents_m {:?} must be whole multiples of spacing {dp}", self.half_extents_m)),
        }
    }

    /// Inlet area n_u n_v dp² [m²].
    pub fn area(&self, dp: f64) -> Result<f64, String> { let (a, b) = self.lattice(dp)?; Ok(a as f64 * b as f64 * dp * dp) }

    /// Emission speed at full flow [m/s].
    pub fn speed(&self, dp: f64) -> Result<f64, String> { Ok(self.flow_m3_s / self.area(dp)?) }

    /// Flow at time t (linear ramp).
    pub fn flow_at(&self, t: f64) -> f64 {
        if self.ramp_s > 0.0 && t < self.ramp_s { self.flow_m3_s * (t / self.ramp_s).max(0.0) } else { self.flow_m3_s }
    }

    /// Lattice points of one layer, in the emitter plane.
    pub fn points(&self, dp: f64) -> Result<Vec<[f64; 3]>, String> {
        let f = self.frame()?;
        let (nu, nv) = self.lattice(dp)?;
        let (a, b, c) = (self.half_extents_m[0], self.half_extents_m[1], self.centre_m);
        let mut v = Vec::with_capacity((nu * nv) as usize);
        for j in 0..nv {
            for i in 0..nu {
                let (s, t) = (-a + (i as f64 + 0.5) * dp, -b + (j as f64 + 0.5) * dp);
                v.push(std::array::from_fn(|k| c[k] + s * f.u[k] + t * f.v[k]));
            }
        }
        Ok(v)
    }
}

/// Host-side emission schedule (one per emitter). Deterministic: depends only on t, dt and the emitter.
#[derive(Debug, Clone, PartialEq)]
pub struct EmissionSchedule {
    /// Travel since the last emitted layer [m].
    pub travel_m: f64,
    pub layers: u64,
}

impl EmissionSchedule {
    pub fn new() -> Self { EmissionSchedule { travel_m: 0.0, layers: 0 } }

    /// Advance over the step [t, t + dt]; returns the offsets along the normal of the layers to emit this step
    /// (overshoot beyond dp, so a layer sits where a continuous stream would be).
    pub fn advance(&mut self, e: &Emitter, dp: f64, area: f64, t: f64, dt: f64) -> Vec<f64> {
        // Mid-step flow (exact for the linear ramp except across its end).
        self.advance_flow(e.flow_at(t + 0.5 * dt), dp, area, dt)
    }

    /// [`Self::advance`] at a given flow [m³/s].
    pub fn advance_flow(&mut self, flow: f64, dp: f64, area: f64, dt: f64) -> Vec<f64> {
        self.travel_m += flow / area * dt;
        let mut out = Vec::new();
        while self.travel_m >= dp {
            self.travel_m -= dp;
            out.push(self.travel_m);
            self.layers += 1;
        }
        out
    }

    /// Flow [m³/s] of a [`ReturnFlow`] after `counted` particles have left, for layers of `n_layer` particles. The travel
    /// since the last layer counts as returned, so the layers never exceed the count while the flow is refreshed at
    /// least once per `averaging_s`.
    pub fn return_flow(&self, r: &ReturnFlow, counted: u64, n_layer: u32, dp: f64) -> f64 {
        let returned = (self.layers as f64 + self.travel_m / dp) * n_layer as f64;
        ((counted as f64 - returned).max(0.0) * dp.powi(3) / r.averaging_s).min(r.max_flow_m3_s)
    }
}

impl Default for EmissionSchedule { fn default() -> Self { Self::new() } }

impl Outlet {
    fn collector(&self) -> Collector { as_collector(self.centre_m, self.normal, self.axis_u, self.capture()) }
    /// Capture rectangle half extents.
    pub fn capture(&self) -> [f64; 2] { self.capture_half_extents_m.unwrap_or(self.half_extents_m) }
    pub fn frame(&self) -> Result<Frame, String> { self.collector().frame().map_err(|e| e.replace("collector", "outlet")) }
    pub fn validate(&self) -> Result<(), String> {
        let c = self.collector();
        c.validate().map_err(|e| e.replace("collector", "outlet"))?;
        if !(self.hole_depth_m.is_finite() && self.hole_depth_m >= 0.0) { return Err("outlet.hole_depth_m must be finite and >= 0".into()); }
        if !self.half_extents_m.iter().all(|v| v.is_finite() && *v > 0.0) { return Err("outlet.half_extents_m must be finite and > 0".into()); }
        let c = self.capture();
        if !(c[0] >= self.half_extents_m[0] && c[1] >= self.half_extents_m[1]) { return Err("outlet.capture_half_extents_m must cover the hole".into()); }
        Ok(())
    }
    /// Geometric hole area [m²].
    pub fn area(&self) -> f64 { 4.0 * self.half_extents_m[0] * self.half_extents_m[1] }
    /// Drain decision for one step segment p0 → p1 (the device rule of ps_pool_drain with p0 = the stored start
    /// of the step with particle shifting on, else x − dt u).
    pub fn drains(&self, f: &Frame, p0: [f64; 3], p1: [f64; 3]) -> bool { self.collector().captures(f, p0, p1) }
    /// Whether a wall particle at p belongs to the hole: inside the rectangle (projected) and within
    /// hole_depth on the inflow side of the plane (signed distance d in [−hole_depth, 0]).
    pub fn in_hole(&self, f: &Frame, p: [f64; 3]) -> bool {
        let c = self.centre_m;
        let r = [p[0] - c[0], p[1] - c[1], p[2] - c[2]];
        let d = (r[0] * f.n[0] + r[1] * f.n[1]) + r[2] * f.n[2];
        let su = (r[0] * f.u[0] + r[1] * f.u[1]) + r[2] * f.u[2];
        let sv = (r[0] * f.v[0] + r[1] * f.v[1]) + r[2] * f.v[2];
        d <= 0.0 && d >= -self.hole_depth_m && su.abs() <= self.half_extents_m[0] && sv.abs() <= self.half_extents_m[1]
    }
}

impl LevelGauge {
    pub fn validate(&self) -> Result<(), String> {
        if !(0..3).all(|d| self.min_m[d].is_finite() && self.max_m[d].is_finite() && self.max_m[d] > self.min_m[d]) {
            return Err(format!("gauge {}: max_m must exceed min_m on every axis", self.name));
        }
        Ok(())
    }
    pub fn area(&self) -> f64 { (self.max_m[0] - self.min_m[0]) * (self.max_m[1] - self.min_m[1]) }
    pub fn level(&self, count: u64, particle_volume: f64) -> f64 { self.min_m[2] + count as f64 * particle_volume / self.area() }
    /// [`Self::level`] for a case whose vertical axis is y (the scene case).
    pub fn level_y(&self, count: u64, particle_volume: f64) -> f64 {
        self.min_m[1] + count as f64 * particle_volume / ((self.max_m[0] - self.min_m[0]) * (self.max_m[2] - self.min_m[2]))
    }
}

/// Parking of inactive slots: x beyond the grid (clamped into the last x cell column, which must hold no
/// real particle: the domain is padded by [`PARK_PAD_CELLS`] cells), spaced park_dx > support apart along x,
/// spread over the y/z cells so a parked slot has O(P / (ny nz)) candidates in its own cell column.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct Parking {
    pub x0: f64,
    pub dx: f64,
    pub y0: f64,
    pub z0: f64,
    pub cell: f64,
    pub ny: u32,
    pub nz: u32,
}

/// Empty grid cells added beyond the real particles along +x so parked slots are never in a real particle's
/// 27-cell neighbourhood.
pub const PARK_PAD_CELLS: f64 = 3.0;

impl Parking {
    /// For a neighbour-grid domain (already padded) and support radius.
    pub fn new(domain: &Domain, support: f64) -> Self {
        let cell = support * (1.0 + 1e-6);
        let n = |d: usize| (((domain.max[d] - domain.min[d]) / cell).floor() as u32).max(1);
        Parking { x0: domain.max[0] + 1.0, dx: 10.0 * support, y0: domain.min[1], z0: domain.min[2], cell, ny: n(1), nz: n(2) }
    }
    /// Same formula as `park` in kernels/pool.cu.
    pub fn position(&self, i: u32) -> [f64; 3] {
        [self.x0 + i as f64 * self.dx, self.y0 + ((i % self.ny) as f64 + 0.5) * self.cell, self.z0 + (((i / self.ny) % self.nz) as f64 + 0.5) * self.cell]
    }
}

/// Initial pool layout for `n_active` particles in `capacity` slots: active slots [0, n_active), the rest
/// parked; ids 0..n_active; the free stack pops the lowest free index first.
pub struct PoolLayout {
    pub removed: Vec<u32>,
    pub ids: Vec<u64>,
    pub free_stack: Vec<u32>,
}

impl PoolLayout {
    pub fn new(n_active: u32, capacity: u32) -> Result<Self, String> {
        if n_active > capacity { return Err(format!("pool: {n_active} initial particles exceed capacity {capacity}")); }
        let removed = (0..capacity).map(|i| u32::from(i >= n_active)).collect();
        let ids = (0..capacity as u64).map(|i| if i < n_active as u64 { i } else { u64::MAX }).collect();
        let free_stack = (n_active..capacity).rev().collect();
        Ok(PoolLayout { removed, ids, free_stack })
    }
}

/// Ledger state read back from the device.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct LedgerState {
    pub active: u64,
    pub emitted: u64,
    pub drained: u64,
    pub captured: u64,
    /// Taken out above the speed limit (M1-081); 0 unless [`DevicePool::exclude_runaways`] is on.
    pub excluded: u64,
    pub emit_deficit: u64,
    pub free_slots: u64,
    pub next_id: u64,
    /// Largest per-step |Δ active − (emitted − drained − captured − excluded)| [particles] so far.
    pub max_abs_residual: u64,
    pub steps_not_closing: u64,
    pub steps_checked: u64,
    pub min_active: u64,
    pub max_active: u64,
    /// Largest number of active particles outside the domain box seen on any step.
    pub max_escaped: u64,
}

fn cfg(n: u32) -> LaunchConfig {
    LaunchConfig { grid_dim: (n.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

type DynErr = Box<dyn std::error::Error>;

struct DeviceEmitter {
    e: Emitter,
    frame: Frame,
    area: f64,
    n: u32,
    px: CudaSlice<f64>,
    py: CudaSlice<f64>,
    pz: CudaSlice<f64>,
    sched: EmissionSchedule,
    /// Flow set from outside (a return, [`DevicePool::update_return`]) instead of the emitter's own.
    flow: Option<f64>,
}

struct DeviceOutlet { o: Outlet, frame: Frame }

/// Device side of the pool (ids, free stack, counters, ledger) with its emitters, outlets and gauges.
pub struct DevicePool {
    pub capacity: u32,
    pub ids: CudaSlice<u64>,
    pub free_stack: CudaSlice<u32>,
    /// Slots freed in the current step: one bit per slot, and their number per group of `GROUP_SLOTS` slots.
    freed_mask: CudaSlice<u32>,
    freed_group: CudaSlice<u32>,
    cnt: CudaSlice<u64>,
    count: CudaSlice<u64>,
    led: CudaSlice<u64>,
    gauge_out: CudaSlice<u64>,
    pub parking: Parking,
    /// Box outside which an active particle counts as escaped.
    pub bounds: Domain,
    pub spacing: f64,
    pub rho0: f64,
    emitters: Vec<DeviceEmitter>,
    outlets: Vec<DeviceOutlet>,
    pub gauges: Vec<LevelGauge>,
    /// Steps the drain test looks back along a particle's velocity (M1-033). 1 (default): the step's own path, from
    /// `start` with particle shifting on. Larger values take no stored start and catch a particle that shifting carried
    /// across the plane on a following step; only for outlets in free fall, where every particle just beyond the plane
    /// came through it (`tank_drain::build_solver` with a slot).
    pub drain_lookback_steps: f64,
    /// Slot positions at the start of the step (24 B per slot, M1-045); allocated only with particle shifting on.
    start: Option<[CudaSlice<f64>; 3]>,
    /// `start` holds the current step (set by `save_step_start`, cleared by `drain_and_ledger`).
    start_saved: bool,
    /// Rows of the excluded particles (M1-081), [`EXCLUDED_ROW`] values each; none: runaways are not taken out.
    excluded: Option<CudaSlice<f64>>,
    /// Particles the pool started with.
    pub initial: u64,
    /// Cached ledger state from the batched guard readback on `steps_done` (invalidated on any pool mutation or restore).
    cached_ledger: Option<(u64, LedgerState)>,
    f_exclude: CudaFunction,
    f_emit: CudaFunction,
    f_commit: CudaFunction,
    f_drain: CudaFunction,
    f_drain_count: CudaFunction,
    f_push: CudaFunction,
    f_count: CudaFunction,
    f_ledger: CudaFunction,
    #[allow(dead_code)]
    f_gauge: CudaFunction,
    f_gauges_multi: CudaFunction,
}

impl DevicePool {
    /// `layout` must match the solver's removal flags (set by the caller with [`crate::wcsph::Solver::attach_pool`]).
    #[allow(clippy::too_many_arguments)]
    pub fn new(gpu: &Gpu, layout: &PoolLayout, n_active: u32, parking: Parking, bounds: Domain, spacing: f64, rho0: f64,
               emitters: &[Emitter], outlets: &[Outlet], gauges: &[LevelGauge]) -> Result<Self, DynErr> {
        let s = &gpu.stream;
        let capacity = u32::try_from(layout.removed.len())?;
        let module = gpu.ctx.load_module(Ptx::from_src(POOL_PTX))?;
        let mut cnt = vec![0u64; 8];
        cnt[C_FREE_TOP] = layout.free_stack.len() as u64;
        cnt[C_NEXT_ID] = n_active as u64;
        let mut led = vec![0u64; 16];
        led[0] = n_active as u64;
        led[7] = u64::MAX;
        let stack: Vec<u32> = { let mut v = layout.free_stack.clone(); v.resize(capacity.max(1) as usize, 0); v };
        let mut em = Vec::new();
        for e in emitters {
            e.validate(spacing)?;
            let pts = e.points(spacing)?;
            em.push(DeviceEmitter {
                e: e.clone(), frame: e.frame()?, area: e.area(spacing)?, n: u32::try_from(pts.len())?,
                px: s.clone_htod(&pts.iter().map(|p| p[0]).collect::<Vec<_>>())?,
                py: s.clone_htod(&pts.iter().map(|p| p[1]).collect::<Vec<_>>())?,
                pz: s.clone_htod(&pts.iter().map(|p| p[2]).collect::<Vec<_>>())?,
                sched: EmissionSchedule::new(), flow: None,
            });
        }
        let mut ou = Vec::new();
        for o in outlets { o.validate()?; ou.push(DeviceOutlet { o: o.clone(), frame: o.frame()? }); }
        for g in gauges { g.validate()?; }
        Ok(DevicePool {
            capacity,
            ids: s.clone_htod(&layout.ids)?, free_stack: s.clone_htod(&stack)?,
            freed_mask: s.alloc_zeros(capacity.div_ceil(32).max(1) as usize)?, freed_group: s.alloc_zeros(capacity.div_ceil(GROUP_SLOTS).max(1) as usize)?,
            cnt: s.clone_htod(&cnt)?, count: s.alloc_zeros(2)?, led: s.clone_htod(&led)?, gauge_out: s.alloc_zeros(gauges.len().max(1))?,
            parking, bounds, spacing, rho0, emitters: em, outlets: ou, gauges: gauges.to_vec(), drain_lookback_steps: 1.0, start: None, start_saved: false,
            excluded: None, initial: n_active as u64, cached_ledger: None,
            f_exclude: module.load_function("ps_pool_exclude")?,
            f_emit: module.load_function("ps_pool_emit")?, f_commit: module.load_function("ps_pool_emit_commit")?,
            f_drain: module.load_function("ps_pool_drain")?,
            f_drain_count: module.load_function("ps_pool_drain_and_count")?,
            f_push: module.load_function("ps_pool_push_freed")?, f_count: module.load_function("ps_pool_count")?,
            f_ledger: module.load_function("ps_pool_ledger")?, f_gauge: module.load_function("ps_pool_gauge")?,
            f_gauges_multi: module.load_function("ps_pool_gauges_multi")?,
        })
    }

    /// Emit the layers due over [t, t + dt] (before the neighbour rebuild of the step).
    #[allow(clippy::too_many_arguments)]
    pub fn emit(&mut self, gpu: &Gpu, t: f64, dt: f64, x: &mut CudaSlice<f64>, y: &mut CudaSlice<f64>, z: &mut CudaSlice<f64>,
                vx: &mut CudaSlice<f64>, vy: &mut CudaSlice<f64>, vz: &mut CudaSlice<f64>, rho: &mut CudaSlice<f64>,
                removed: &mut CudaSlice<u32>) -> Result<u64, DynErr> {
        self.cached_ledger = None;
        let s = gpu.stream.clone();
        let mut requested = 0u64;
        for de in &mut self.emitters {
            let flow = de.flow.unwrap_or_else(|| de.e.flow_at(t + 0.5 * dt));
            let offs = de.sched.advance_flow(flow, self.spacing, de.area, dt);
            if offs.is_empty() { continue; }
            let speed = flow / de.area;
            let n = de.frame.n;
            let (u, v, w) = (speed * n[0], speed * n[1], speed * n[2]);
            for off in offs {
                let (ox, oy, oz) = (off * n[0], off * n[1], off * n[2]);
                // SAFETY: argument order/types match ps_pool_emit; px/py/pz hold n entries, slot buffers >= capacity,
                // the free stack never holds an index >= capacity.
                unsafe {
                    let mut b = s.launch_builder(&self.f_emit);
                    b.arg(&de.px).arg(&de.py).arg(&de.pz).arg(&de.n).arg(&ox).arg(&oy).arg(&oz).arg(&u).arg(&v).arg(&w).arg(&self.rho0)
                        .arg(&mut *x).arg(&mut *y).arg(&mut *z).arg(&mut *vx).arg(&mut *vy).arg(&mut *vz).arg(&mut *rho)
                        .arg(&mut *removed).arg(&mut self.ids).arg(&self.free_stack).arg(&self.cnt);
                    b.launch(cfg(de.n))?;
                    let mut c = s.launch_builder(&self.f_commit);
                    c.arg(&de.n).arg(&mut self.cnt);
                    c.launch(cfg(1))?;
                }
                requested += de.n as u64;
            }
        }
        Ok(requested)
    }

    /// Set emitter `k` to return what the outlets have counted (`counted` = [`LedgerState::drained`]); returns its new flow
    /// [m³/s]. Host only. Call it with 0 before the first step, then at every ledger readback. Caller: `scene::run`.
    pub fn update_return(&mut self, k: usize, r: &ReturnFlow, counted: u64) -> f64 {
        let (dp, de) = (self.spacing, &mut self.emitters[k]);
        let q = de.sched.return_flow(r, counted, de.n, dp);
        de.flow = Some(q);
        q
    }

    /// Whether the drain test needs the stored start of the step when particle shifting is on.
    pub(crate) fn uses_step_start(&self) -> bool { !self.outlets.is_empty() && self.drain_lookback_steps == 1.0 }

    /// Allocate the step-start buffers if the drain test will use them. Caller: `wcsph::Solver::attach_pool`.
    pub fn reserve_step_start(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        if self.uses_step_start() && self.start.is_none() {
            let (s, n) = (&gpu.stream, self.capacity.max(1) as usize);
            self.start = Some([s.alloc_zeros(n)?, s.alloc_zeros(n)?, s.alloc_zeros(n)?]);
        }
        Ok(())
    }

    /// Mutable access to step-start buffers for fused `ps_listless_bounds_and_pack` (M1-115 Priority #3, Fusion 3A).
    /// Caller: `wcsph::Solver::launch_listless_bounds_and_pack`.
    pub(crate) fn step_start_buffers_mut(&mut self, gpu: &Gpu) -> Result<Option<&mut [CudaSlice<f64>; 3]>, DynErr> {
        if !self.uses_step_start() { return Ok(None); }
        self.reserve_step_start(gpu)?;
        Ok(self.start.as_mut())
    }

    pub(crate) fn mark_step_start_saved(&mut self) { self.start_saved = true; }
    pub(crate) fn is_step_start_saved(&self) -> bool { self.start_saved }

    /// Device pointers for fused runaway exclusion inside `ps_wcsph_integrate_exclude` (M1-115 Priority #3, Fusion 3C).
    /// Caller: `wcsph::Solver::step`.
    #[allow(clippy::type_complexity)]
    pub(crate) fn exclude_args_mut(&mut self) -> Option<(&CudaSlice<u64>, Parking, &mut CudaSlice<f64>, u64, &mut CudaSlice<u64>)> {
        self.cached_ledger = None;
        let log = self.excluded.as_mut()?;
        let rows = (log.len() / EXCLUDED_ROW) as u64;
        Some((&self.ids, self.parking, log, rows, &mut self.cnt))
    }

    /// Raw device slices for `ps_pack_guard_status` (M1-115 Priority #3, Opt 3E). Caller: `wcsph::Solver::step`.
    pub(crate) fn status_slices(&self) -> (&CudaSlice<u64>, &CudaSlice<u64>) { (&self.cnt, &self.led) }

    /// Decode a [`LedgerState`] from raw `cnt[0..8]`, `led[0..10]`, and `captured`. Caller: `wcsph::Solver::step`.
    pub(crate) fn decode_ledger(c: &[u64], l: &[u64], cap: u64) -> LedgerState {
        LedgerState {
            active: l[0], emitted: c[C_EMITTED], drained: c[C_DRAINED], captured: cap, excluded: c[C_EXCLUDED], emit_deficit: c[C_DEFICIT],
            free_slots: c[C_FREE_TOP], next_id: c[C_NEXT_ID], max_abs_residual: l[4], steps_not_closing: l[5], steps_checked: l[6],
            min_active: l[7], max_active: l[8], max_escaped: l[9],
        }
    }

    pub(crate) fn cache_ledger(&mut self, step: u64, state: LedgerState) { self.cached_ledger = Some((step, state)); }
    pub(crate) fn cached_ledger(&self, step: u64) -> Option<LedgerState> { self.cached_ledger.and_then(|(s, st)| (s == step).then_some(st)) }

    /// Device bytes of the step-start buffers (0 when not allocated). Caller: the memory record of `tank_drain::run`.
    pub fn step_start_bytes_per_slot(&self) -> usize { if self.start.is_some() { 24 } else { 0 } }

    /// Store the slot positions before the integrator moves them; the next `drain_and_ledger` tests from them. Call it
    /// after `emit` and only with particle shifting on. Caller: `wcsph::Solver::step`.
    pub fn save_step_start(&mut self, gpu: &Gpu, x: &CudaSlice<f64>, y: &CudaSlice<f64>, z: &CudaSlice<f64>) -> Result<(), DynErr> {
        if !self.uses_step_start() { return Ok(()); }
        self.reserve_step_start(gpu)?;
        let k = self.capacity as usize;
        if let Some(start) = self.start.as_mut() {
            for (src, dst) in [x, y, z].into_iter().zip(start.iter_mut()) { gpu.stream.memcpy_dtod(&src.slice(..k), &mut dst.slice_mut(..k))?; }
            self.start_saved = true;
        }
        Ok(())
    }

    /// Take particles above the speed limit out from now on, with a log of `rows` particles (M1-081; [`EXCLUDED_LOG`] in production).
    /// Caller: `scene::build_solver`.
    pub fn exclude_runaways(&mut self, gpu: &Gpu, rows: usize) -> Result<(), DynErr> {
        self.excluded = Some(gpu.stream.alloc_zeros(rows.max(1) * EXCLUDED_ROW)?);
        Ok(())
    }
    /// Whether [`Self::exclude_runaways`] is on. Caller: `wcsph::Solver::step`.
    pub fn excludes(&self) -> bool { self.excluded.is_some() }

    /// Take out what is above the limit after the kick and drift of step `step`. Caller: `wcsph::Solver::step`.
    #[allow(clippy::too_many_arguments)]
    pub fn exclude(&mut self, gpu: &Gpu, step: u64, u2_limit: f64, x: &mut CudaSlice<f64>, y: &mut CudaSlice<f64>, z: &mut CudaSlice<f64>,
                   vx: &mut CudaSlice<f64>, vy: &mut CudaSlice<f64>, vz: &mut CudaSlice<f64>, removed: &mut CudaSlice<u32>) -> Result<(), DynErr> {
        self.cached_ledger = None;
        let Some(log) = self.excluded.as_mut() else { return Ok(()) };
        let (pk, rows) = (self.parking, (log.len() / EXCLUDED_ROW) as u64);
        // SAFETY: argument order/types match ps_pool_exclude; slot buffers and ids hold >= capacity entries, log `rows` rows, cnt 8.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_exclude);
            b.arg(x).arg(y).arg(z).arg(vx).arg(vy).arg(vz).arg(removed).arg(&self.ids).arg(&self.capacity).arg(&u2_limit).arg(&step)
                .arg(&pk.x0).arg(&pk.dx).arg(&pk.y0).arg(&pk.z0).arg(&pk.cell).arg(&pk.ny).arg(&pk.nz).arg(log).arg(&rows).arg(&mut self.cnt);
            b.launch(cfg(self.capacity))?;
        }
        Ok(())
    }

    /// Particles excluded so far (a readback of the counters). Caller: `wcsph::Solver::step`, at its guard readback.
    pub fn excluded_count(&self, gpu: &Gpu) -> Result<u64, DynErr> { Ok(gpu.stream.clone_dtoh(&self.cnt)?[C_EXCLUDED]) }

    /// Rows of the excluded particles, [`EXCLUDED_ROW`] values each, by step and then id (on the device the order within a step is
    /// arbitrary). Fewer than the count when the log is full. Callers: `scene::circulation_report`, `saved_state`.
    pub fn excluded_rows(&self, gpu: &Gpu) -> Result<Vec<[f64; EXCLUDED_ROW]>, DynErr> {
        let Some(log) = &self.excluded else { return Ok(Vec::new()) };
        let used = (self.excluded_count(gpu)? as usize).min(log.len() / EXCLUDED_ROW);
        let v = gpu.stream.clone_dtoh(log)?;
        let mut rows: Vec<[f64; EXCLUDED_ROW]> = v.chunks_exact(EXCLUDED_ROW).take(used).map(|r| std::array::from_fn(|k| r[k])).collect();
        rows.sort_by(|a, b| a[0].total_cmp(&b[0]).then(a[1].total_cmp(&b[1])));
        Ok(rows)
    }
    /// Take back what [`Self::excluded_rows`] gave; the counters must be restored first. Caller: `saved_state`.
    pub fn set_excluded_rows(&mut self, gpu: &Gpu, rows: &[f64]) -> Result<(), DynErr> {
        match self.excluded.as_mut() {
            Some(log) if !rows.is_empty() => Ok(gpu.stream.memcpy_htod(rows, &mut log.slice_mut(..rows.len()))?),
            _ => Ok(()),
        }
    }

    /// Drain test after the integrator, then count active slots and close the step's ledger on the device.
    /// `captured`: the collector's counter, if the solver has one.
    #[allow(clippy::too_many_arguments)]
    pub fn drain_and_ledger(&mut self, gpu: &Gpu, dt: f64, x: &mut CudaSlice<f64>, y: &mut CudaSlice<f64>, z: &mut CudaSlice<f64>,
                            vx: &mut CudaSlice<f64>, vy: &mut CudaSlice<f64>, vz: &mut CudaSlice<f64>, removed: &mut CudaSlice<u32>,
                            captured: Option<&CudaSlice<u32>>) -> Result<(), DynErr> {
        self.cached_ledger = None;
        let s = gpu.stream.clone();
        let cap = self.capacity;
        let pk = self.parking;
        let reach = dt * self.drain_lookback_steps;
        let start = self.start.as_ref().filter(|_| std::mem::take(&mut self.start_saved));
        let null: u64 = 0;
        let (lo, hi) = (self.bounds.min, self.bounds.max);
        let fused = !self.outlets.is_empty() && self.outlets.len() <= PS_MAX_POOL_OUTLETS;
        if !self.outlets.is_empty() { s.memset_zeros(&mut self.freed_group)?; }
        if fused {
            let mut pack = PoolOutletPack { count: self.outlets.len() as u32, pad0: 0, outlets: [PoolOutletDesc::default(); PS_MAX_POOL_OUTLETS] };
            for (k, o) in self.outlets.iter().enumerate() {
                let (c, f, h) = (o.o.centre_m, o.frame, o.o.capture());
                pack.outlets[k] = PoolOutletDesc {
                    cx: c[0], cy: c[1], cz: c[2],
                    nx: f.n[0], ny: f.n[1], nz: f.n[2],
                    ux: f.u[0], uy: f.u[1], uz: f.u[2],
                    wx: f.v[0], wy: f.v[1], wz: f.v[2],
                    ha: h[0], hb: h[1],
                };
            }
            // SAFETY: argument order/types match ps_pool_drain_and_count; slot buffers hold >= capacity entries,
            // freed_mask/freed_group cover capacity, count has 2 entries, start pointers are all null or capacity.
            unsafe {
                let mut b = s.launch_builder(&self.f_drain_count);
                b.arg(&mut *x).arg(&mut *y).arg(&mut *z).arg(&mut *vx).arg(&mut *vy).arg(&mut *vz);
                match start { Some([a, c, d]) => { b.arg(a).arg(c).arg(d); } None => { b.arg(&null).arg(&null).arg(&null); } }
                b.arg(&mut *removed).arg(&cap).arg(&reach).arg(&pack)
                    .arg(&pk.x0).arg(&pk.dx).arg(&pk.y0).arg(&pk.z0).arg(&pk.cell).arg(&pk.ny).arg(&pk.nz)
                    .arg(&mut self.freed_mask).arg(&mut self.freed_group).arg(&mut self.cnt)
                    .arg(&lo[0]).arg(&lo[1]).arg(&lo[2]).arg(&hi[0]).arg(&hi[1]).arg(&hi[2]).arg(&mut self.count);
                b.launch(cfg(cap))?;
            }
        } else {
            for o in &self.outlets {
                let (c, f, h) = (o.o.centre_m, o.frame, o.o.capture());
                let geo = [c, f.n, f.u, f.v];
                // SAFETY: argument order/types match ps_pool_drain; slot buffers hold >= capacity entries,
                // freed_mask one bit and freed_group one counter per GROUP_SLOTS of them; the start pointers are all null
                // or hold capacity entries.
                unsafe {
                    let mut b = s.launch_builder(&self.f_drain);
                    b.arg(&mut *x).arg(&mut *y).arg(&mut *z).arg(&mut *vx).arg(&mut *vy).arg(&mut *vz);
                    match start { Some([a, c, d]) => { b.arg(a).arg(c).arg(d); } None => { b.arg(&null).arg(&null).arg(&null); } }
                    b.arg(&mut *removed).arg(&cap).arg(&reach);
                    for v in &geo { for k in v { b.arg(k); } }
                    b.arg(&h[0]).arg(&h[1]).arg(&pk.x0).arg(&pk.dx).arg(&pk.y0).arg(&pk.z0).arg(&pk.cell).arg(&pk.ny).arg(&pk.nz)
                        .arg(&mut self.freed_mask).arg(&mut self.freed_group).arg(&mut self.cnt);
                    b.launch(cfg(cap))?;
                }
            }
        }
        if !self.outlets.is_empty() {
            let words = cap.div_ceil(32);
            // SAFETY: argument order/types match ps_pool_push_freed; freed_mask holds `words` entries and one block
            // covers one freed_group entry. The free stack has capacity entries and cannot overflow: a slot is marked
            // only when it turns inactive, so it is on the stack at most once.
            unsafe {
                let mut b = s.launch_builder(&self.f_push);
                b.arg(&mut self.freed_mask).arg(&self.freed_group).arg(&words).arg(&mut self.free_stack).arg(&self.cnt);
                b.launch(cfg(words))?;
            }
        }
        // SAFETY: ps_pool_count / ps_pool_ledger argument order/types match; count has 2 entries, led 16, cnt 8.
        unsafe {
            if !fused {
                let mut b = s.launch_builder(&self.f_count);
                b.arg(&*x).arg(&*y).arg(&*z).arg(&*removed).arg(&cap).arg(&lo[0]).arg(&lo[1]).arg(&lo[2]).arg(&hi[0]).arg(&hi[1]).arg(&hi[2]).arg(&mut self.count);
                b.launch(cfg(cap))?;
            }
            let mut l = s.launch_builder(&self.f_ledger);
            l.arg(&mut self.count).arg(&self.cnt);
            match captured { Some(c) => { l.arg(c); } None => { l.arg(&null); } }
            l.arg(&mut self.led);
            l.launch(cfg(1))?;
        }
        Ok(())
    }

    /// Ledger and counters (one small readback).
    pub fn ledger(&self, gpu: &Gpu, captured: Option<&CudaSlice<u32>>) -> Result<LedgerState, DynErr> {
        let c = gpu.stream.clone_dtoh(&self.cnt)?;
        let l = gpu.stream.clone_dtoh(&self.led)?;
        let cap = match captured { Some(v) => gpu.stream.clone_dtoh(v)?[0] as u64, None => 0 };
        Ok(Self::decode_ledger(&c, &l, cap))
    }

    /// Active-particle counts in each gauge box (fused up to 8 gauges per pass, one readback).
    pub fn gauge_counts(&mut self, gpu: &Gpu, x: &CudaSlice<f64>, y: &CudaSlice<f64>, z: &CudaSlice<f64>, removed: &CudaSlice<u32>) -> Result<Vec<u64>, DynErr> {
        if self.gauges.is_empty() { return Ok(Vec::new()); }
        let s = gpu.stream.clone();
        s.memset_zeros(&mut self.gauge_out)?;
        let cap = self.capacity;
        for (chunk_idx, chunk) in self.gauges.chunks(PS_MAX_POOL_GAUGES).enumerate() {
            let base = chunk_idx * PS_MAX_POOL_GAUGES;
            let mut pack = PoolGaugePack { count: chunk.len() as u32, pad0: 0, gauges: [PoolGaugeDesc::default(); PS_MAX_POOL_GAUGES] };
            for (k, g) in chunk.iter().enumerate() {
                pack.gauges[k] = PoolGaugeDesc {
                    lx: g.min_m[0], ly: g.min_m[1], lz: g.min_m[2],
                    hx: g.max_m[0], hy: g.max_m[1], hz: g.max_m[2],
                };
            }
            let mut out = self.gauge_out.slice_mut(base..base + chunk.len());
            // SAFETY: ps_pool_gauges_multi argument order/types match; out holds chunk.len() entries.
            unsafe {
                let mut b = s.launch_builder(&self.f_gauges_multi);
                b.arg(x).arg(y).arg(z).arg(removed).arg(&cap).arg(&pack).arg(&mut out);
                b.launch(cfg(cap))?;
            }
        }
        let mut v = s.clone_dtoh(&self.gauge_out)?;
        v.truncate(self.gauges.len());
        Ok(v)
    }

    /// Ids, counters and ledger: with `free_stack`, [`Self::schedules`] and [`Self::excluded_rows`] all a step reads from the one before (M1-063;
    /// the freed-slot marks, the count and the step start are used up within a step). Caller: `saved_state`.
    pub fn carried_u64(&mut self) -> [&mut CudaSlice<u64>; 3] {
        self.cached_ledger = None;
        [&mut self.ids, &mut self.cnt, &mut self.led]
    }

    /// Emission schedules and set flows as [travel, layers, flow is set, flow] per emitter, floats as bits. Caller: `saved_state`.
    pub fn schedules(&self) -> Vec<u64> {
        self.emitters.iter().flat_map(|d| [d.sched.travel_m.to_bits(), d.sched.layers, d.flow.is_some() as u64, d.flow.unwrap_or(0.0).to_bits()]).collect()
    }
    /// Take back what [`Self::schedules`] gave.
    pub fn set_schedules(&mut self, v: &[u64]) {
        for (d, s) in self.emitters.iter_mut().zip(v.chunks_exact(4)) {
            d.sched = EmissionSchedule { travel_m: f64::from_bits(s[0]), layers: s[1] };
            d.flow = (s[2] != 0).then(|| f64::from_bits(s[3]));
        }
    }

    pub fn emitters(&self) -> impl Iterator<Item = (&Emitter, &EmissionSchedule)> { self.emitters.iter().map(|d| (&d.e, &d.sched)) }
    pub fn outlets(&self) -> impl Iterator<Item = &Outlet> { self.outlets.iter().map(|d| &d.o) }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn emitter() -> Emitter {
        Emitter { centre_m: [0.045, 0.03, 0.13], normal: [0.0, 0.0, -1.0], axis_u: [1.0, 0.0, 0.0], half_extents_m: [0.006, 0.006], flow_m3_s: 9.0e-5, ramp_s: 0.0 }
    }

    #[test]
    fn emitter_lattice_area_and_points() {
        let e = emitter();
        assert_eq!(e.lattice(0.002).unwrap(), (6, 6));
        assert!((e.area(0.002).unwrap() - 1.44e-4).abs() < 1e-18);
        let p = e.points(0.002).unwrap();
        assert_eq!(p.len(), 36);
        assert!(p.iter().all(|q| (q[2] - 0.13).abs() < 1e-15 && (q[0] - 0.045).abs() < 0.006 && (q[1] - 0.03).abs() < 0.006));
        // Not a whole number of spacings.
        assert!(Emitter { half_extents_m: [0.0055, 0.006], ..e.clone() }.validate(0.002).is_err());
        assert!(Emitter { flow_m3_s: 0.0, ..e }.validate(0.002).is_err());
    }

    /// The schedule delivers exactly Q·t (within one layer) for any dt, and ramps linearly.
    #[test]
    fn schedule_supplies_prescribed_flow() {
        let (e, dp) = (emitter(), 0.002);
        let area = e.area(dp).unwrap();
        let n_layer = 36.0;
        for dt in [3.3e-5f64, 1.0e-4, 7.7e-4] {
            let mut s = EmissionSchedule::new();
            let steps = (1.0 / dt).round() as u64;
            let mut emitted = 0.0;
            for k in 0..steps {
                for off in s.advance(&e, dp, area, k as f64 * dt, dt) { assert!((0.0..dp).contains(&off)); emitted += n_layer; }
            }
            let t = steps as f64 * dt;
            let expected = e.flow_m3_s * t / dp.powi(3);
            assert!((emitted - expected).abs() <= n_layer + 1e-9, "dt {dt}: {emitted} vs {expected}");
        }
        // Ramp: half the flow at half the ramp time.
        let r = Emitter { ramp_s: 0.2, ..emitter() };
        assert!((r.flow_at(0.1) - 0.5 * r.flow_m3_s).abs() < 1e-18 && r.flow_at(0.3) == r.flow_m3_s && r.flow_at(0.0) == 0.0);
    }

    /// M1-050: the return follows the counted outflow with the stated lag and never overtakes it.
    #[test]
    fn return_follows_the_count_and_never_exceeds_it() {
        let (dp, n) = (0.002, 36u32);
        let e = emitter();
        let r = ReturnFlow { centre_m: e.centre_m, normal: e.normal, axis_u: e.axis_u, half_extents_m: e.half_extents_m, max_flow_m3_s: 4e-4, averaging_s: 0.05 };
        r.validate(dp).unwrap();
        assert!(ReturnFlow { averaging_s: 0.0, ..r.clone() }.validate(dp).is_err() && ReturnFlow { max_flow_m3_s: 0.0, ..r.clone() }.validate(dp).is_err());
        let area = r.emitter().area(dp).unwrap();
        // Refreshed every 50 steps, and at the limit (once per averaging time).
        for (dt, every) in [(1e-5, 50u64), (1e-3, 50)] {
            let (mut s, mut flow) = (EmissionSchedule::new(), 0.0);
            let per_s = 1e-4 / dp.powi(3); // 100 mL/s from 0 to 1 s, then nothing
            let steps = (2.0 / dt) as u64;
            for k in 0..steps {
                let counted = |k: u64| (per_s * (k as f64 * dt).min(1.0)) as u64;
                if k % every == 0 { flow = s.return_flow(&r, counted(k), n, dp); }
                s.advance_flow(flow, dp, area, dt);
                assert!(s.layers * n as u64 <= counted(k + 1), "dt {dt} step {k}: {} layers for {}", s.layers, counted(k + 1));
                if k == steps / 2 - 1 && every as f64 * dt < 0.01 {
                    let owed = counted(k) as f64 - (s.layers as f64 + s.travel_m / dp) * n as f64;
                    assert!((owed / per_s - 0.05).abs() < 0.002, "lag {} s", owed / per_s);
                }
            }
            assert!(s.layers * n as u64 + 2 * n as u64 > per_s as u64, "dt {dt}: {} of {per_s} returned", s.layers * n as u64);
        }
        // Nothing counted: nothing returned. A burst: the cap.
        assert_eq!(EmissionSchedule::new().return_flow(&r, 0, n, dp), 0.0);
        assert_eq!(EmissionSchedule::new().return_flow(&r, 1_000_000, n, dp), 4e-4);
    }

    #[test]
    fn outlet_hole_and_drain_decision() {
        let o = Outlet { centre_m: [0.02, 0.03, -0.006], normal: [0.0, 0.0, -1.0], axis_u: [1.0, 0.0, 0.0], half_extents_m: [0.006, 0.006], hole_depth_m: 0.006, capture_half_extents_m: None };
        let f = o.frame().unwrap();
        // Floor wall particles (z in (-0.006, 0)) inside the rectangle are cut; outside it or below the plane are not.
        assert!(o.in_hole(&f, [0.021, 0.031, -0.001]));
        assert!(o.in_hole(&f, [0.015, 0.025, -0.005]));
        assert!(!o.in_hole(&f, [0.027, 0.031, -0.001]));
        assert!(!o.in_hole(&f, [0.021, 0.031, -0.007]));
        assert!(!o.in_hole(&f, [0.021, 0.031, 0.001]));
        // Downward crossing of the outlet plane inside the rectangle drains; upward or outside does not.
        assert!(o.drains(&f, [0.02, 0.03, -0.0059], [0.02, 0.03, -0.0061]));
        assert!(!o.drains(&f, [0.02, 0.03, -0.0061], [0.02, 0.03, -0.0059]));
        assert!(!o.drains(&f, [0.03, 0.03, -0.0059], [0.03, 0.03, -0.0061]));
        assert_eq!(o.area(), 1.44e-4);
        // A wider capture rectangle drains a particle creeping under the floor; the hole is unchanged.
        let w = Outlet { capture_half_extents_m: Some([0.04, 0.04]), ..o.clone() };
        let wf = w.frame().unwrap();
        assert!(w.drains(&wf, [0.03, 0.03, -0.0059], [0.03, 0.03, -0.0061]));
        assert!(!w.in_hole(&wf, [0.027, 0.031, -0.001]) && w.in_hole(&wf, [0.021, 0.031, -0.001]));
        assert_eq!(w.area(), 1.44e-4);
        assert!(Outlet { capture_half_extents_m: Some([0.005, 0.04]), ..o }.validate().is_err());
    }

    #[test]
    fn pool_layout_and_parking() {
        let l = PoolLayout::new(3, 6).unwrap();
        assert_eq!(l.removed, vec![0, 0, 0, 1, 1, 1]);
        assert_eq!(&l.ids[..3], &[0, 1, 2]);
        assert_eq!(l.free_stack, vec![5, 4, 3]); // top (last) = lowest free index
        assert!(PoolLayout::new(7, 6).is_err());
        let d = Domain { min: [-0.006, -0.006, -0.006], max: [0.08, 0.066, 0.15] };
        let p = Parking::new(&d, 0.006);
        let a = p.position(0);
        let b = p.position(1);
        assert!(a[0] > d.max[0] + 0.5 && (b[0] - a[0] - 0.06).abs() < 1e-12);
        assert!(a[1] > d.min[1] && a[1] < d.max[1] && a[2] > d.min[2] && a[2] < d.max[2]);
        assert!((0..10_000).all(|i| { let q = p.position(i); q[1] < d.max[1] && q[2] < d.max[2] }));
    }

    #[test]
    fn exactly_one_percent_may_be_excluded() {
        for (excluded, initial, fails) in [(0, 0, false), (0, 50, false), (1, 100, false), (1, 99, true), (2, 100, true), (171, 17_199, false), (172, 17_199, true), (3440, 344_000, false), (3441, 344_000, true)] {
            assert_eq!(too_much_excluded(excluded, initial), fails, "{excluded} of {initial}");
        }
    }

    #[test]
    fn gauge_level() {
        let g = LevelGauge { name: "side".into(), min_m: [0.0, 0.0, 0.0], max_m: [0.06, 0.012, 0.14] };
        // 180 particles of 8e-9 m³ fill one 2 mm layer of a 60 x 12 mm box.
        assert!((g.level(180, 8e-9) - 0.002).abs() < 1e-15);
        assert!(LevelGauge { max_m: [0.0, 0.012, 0.14], ..g }.validate().is_err());
    }
}
