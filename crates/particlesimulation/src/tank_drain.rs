//! Filling and draining tank (M1-011, decision 0007 item 2): an open-top box tank with fixed-flow emitters
//! ([`crate::pool::Emitter`]) and gravity drains through holes in its walls ([`crate::pool::Outlet`]), checked
//! against Torricelli (steady head h = (Q / (Cd A))² / 2g; the comparison lives in validation/runs/M1-011).
//!
//! The emitters, outlets, gauges, maximum hold-up and steady-state controls are general case data
//! (decision 0006); only the housing (a box with an open top) is specific to this case kind until the
//! general case schema (M1-013) replaces the `"tank_drain"` block.
//!
//! Outflow is not prescribed: the outlet is a hole cut out of the dummy-particle wall, and liquid leaves through
//! it under its own head. A run reports the inventory over time, the per-step ledger closure, the outflow
//! against the supply, the time-averaged head in the steady window and a verdict: `steady`, `flooding` (the
//! inventory exceeded the declared maximum hold-up: the run stops, its numbers are not to be used) or
//! `not_steady`.
//!
//! Optional `slot` (M1-033, [`SlotGeometry`]): the same pool, ledger and outlet on a quasi-2-D slab (y vertical, z
//! periodic) with a back-bevelled sharp-edged slot in the floor and the outlet plane (the sink) in the air below it.
//!
//! Production caller: the CLI `run` path (`main.rs`) for a case file with a `"tank_drain"` block.
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::collections::HashSet;

use crate::neighbours::Domain;
use crate::pool::{DevicePool, Emitter, LevelGauge, Outlet, Parking, PoolLayout, PARK_PAD_CELLS};
use crate::wcsph::{eos_density, Derived, Solver, WallGeometry, WcsphParams};
use crate::Gpu;

/// Steady-state test over the last `window_s` of the run.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SteadyControls {
    pub window_s: f64,
    /// Steady when |Q_out − Q_in| / Q_in ≤ this over the window.
    pub outflow_tolerance: f64,
    /// and |V_end − V_start| over the window ≤ this × mean inventory.
    pub inventory_drift_tolerance: f64,
}

/// Sharp-edged slot in the floor of a quasi-2-D tank (M1-033). With it the case is read as: x across the tank, y
/// vertical (floor y = 0, gravity −y), z the periodic slab axis. The one outlet gives the slot (centre x, half extent
/// along x) and the sink plane (centre y < −floor_thickness_m, normal −y); particles fall freely from the slot to the
/// sink. The floor is cut back at 45° below its top layer (slot half-width + depth), so the edge is one lattice layer
/// thick at every spacing and the plate is the same body at every spacing.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SlotGeometry {
    /// Floor thickness [m]: a whole number of spacings, at least `wall_layers`.
    pub floor_thickness_m: f64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TankDrainCase {
    /// Absent (default): the box tank below. Present: the quasi-2-D slot tank (then emitters may be empty, gauge
    /// counts are reported raw and no steady window is formed).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub slot: Option<SlotGeometry>,
    /// Interior [0, x] × [0, y] × [0, z]; the floor is z = 0, the top is open.
    pub tank_size_m: [f64; 3],
    pub spacing_m: f64,
    pub density_kg_m3: f64,
    pub sound_speed_m_s: f64,
    /// Initial liquid level above the floor [m] (0 = start empty).
    pub initial_fill_m: f64,
    /// Fluid slots of the pool (initial liquid + room for the hold-up).
    pub pool_capacity: u32,
    /// Allocation limit on fluid slots + wall particles, checked before any device work.
    pub max_particles: u64,
    pub emitters: Vec<Emitter>,
    pub outlets: Vec<Outlet>,
    pub gauges: Vec<LevelGauge>,
    /// Declared maximum realistic hold-up [m³] (decision 0006): exceeding it flags flooding and stops the run.
    pub max_holdup_m3: f64,
    /// z of the head reference: head = gauge level − this (the outlet plane for a free discharge) [m].
    pub head_reference_z_m: f64,
    pub steady: SteadyControls,
    /// Ledger and gauge readback interval [steps] (the ledger itself closes on the device every step).
    pub ledger_interval_steps: u32,
    /// Declared tolerance on the per-step ledger residual in kg (the particle-count residual must be 0).
    pub ledger_tolerance_kg: f64,
    /// Solver controls; gravity acts along −z; end_time_s is the run end.
    pub wcsph: WcsphParams,
}

/// Initial state: active liquid, wall particles, the wall particles cut for the outlets.
pub struct InitialState {
    pub fluid: Vec<[f64; 3]>,
    pub walls: Vec<[f64; 3]>,
    pub hole_particles: usize,
    pub domain: Domain,
    pub bounds: Domain,
    pub parking: Parking,
    /// Periodic length along z (0: none).
    pub period_z_m: f64,
}

impl TankDrainCase {
    pub fn validate(&self) -> Result<(), String> {
        for (n, v) in [("spacing_m", self.spacing_m), ("density_kg_m3", self.density_kg_m3), ("sound_speed_m_s", self.sound_speed_m_s),
                       ("max_holdup_m3", self.max_holdup_m3), ("steady.window_s", self.steady.window_s),
                       ("steady.outflow_tolerance", self.steady.outflow_tolerance), ("steady.inventory_drift_tolerance", self.steady.inventory_drift_tolerance),
                       ("wcsph.end_time_s", self.wcsph.end_time_s), ("wcsph.cfl", self.wcsph.cfl), ("wcsph.h_ratio", self.wcsph.h_ratio),
                       ("wcsph.viscosity_pa_s", self.wcsph.viscosity_pa_s), ("wcsph.viscous_cfl", self.wcsph.viscous_cfl), ("wcsph.gravity_m_s2", self.wcsph.gravity_m_s2)] {
            if !(v.is_finite() && v > 0.0) { return Err(format!("tank_drain.{n} must be finite and > 0 (got {v})")); }
        }
        if !self.tank_size_m.iter().all(|v| v.is_finite() && *v > 0.0) { return Err("tank_drain.tank_size_m must be positive".into()); }
        if !(self.initial_fill_m >= 0.0 && self.initial_fill_m < self.tank_size_m[self.vertical()]) { return Err("tank_drain.initial_fill_m must lie in [0, tank height)".into()); }
        if self.ledger_interval_steps == 0 { return Err("tank_drain.ledger_interval_steps must be >= 1".into()); }
        if !(self.ledger_tolerance_kg >= 0.0 && self.ledger_tolerance_kg.is_finite()) { return Err("tank_drain.ledger_tolerance_kg must be finite and >= 0".into()); }
        if !self.head_reference_z_m.is_finite() { return Err("tank_drain.head_reference_z_m must be finite".into()); }
        if (self.emitters.is_empty() && self.slot.is_none()) || self.outlets.is_empty() { return Err("tank_drain needs at least one emitter and one outlet".into()); }
        if self.gauges.is_empty() { return Err("tank_drain needs at least one level gauge".into()); }
        if (self.wcsph.wall_layers as f64) * self.spacing_m < 2.0 * self.wcsph.h_ratio * self.spacing_m - 1e-12 {
            return Err("tank_drain: wall_layers do not cover the support 2h".into());
        }
        let (dp, t) = (self.spacing_m, self.tank_size_m);
        for e in &self.emitters {
            e.validate(dp)?;
            if !(0..3).all(|d| e.centre_m[d] > 0.0 && e.centre_m[d] < t[d]) { return Err("tank_drain: an emitter centre lies outside the tank interior".into()); }
        }
        for o in &self.outlets { o.validate()?; }
        for g in &self.gauges { g.validate()?; }
        if let Some(s) = &self.slot { self.validate_slot(s)?; }
        if self.steady.window_s >= self.wcsph.end_time_s || self.steady.window_s.is_nan() || self.wcsph.end_time_s.is_nan() { return Err("tank_drain: steady.window_s must be shorter than wcsph.end_time_s".into()); }
        Ok(())
    }

    fn validate_slot(&self, s: &SlotGeometry) -> Result<(), String> {
        let (dp, t) = (self.spacing_m, self.tank_size_m);
        let whole = |v: f64| (v / dp - (v / dp).round()).abs() < 1e-6 * (v / dp).abs().max(1.0);
        if !(s.floor_thickness_m.is_finite() && whole(s.floor_thickness_m) && s.floor_thickness_m >= (self.wcsph.wall_layers as f64 - 1e-6) * dp) {
            return Err("tank_drain.slot: floor_thickness_m must be a whole number of spacings and at least wall_layers".into());
        }
        if !(whole(t[0]) && whole(t[2]) && t[2] >= 3.0 * 2.0 * self.wcsph.h_ratio * dp * (1.0 + 1e-5)) {
            return Err("tank_drain.slot: tank x and z must be whole numbers of spacings, and the periodic z above 3 supports".into());
        }
        let [o] = &self.outlets[..] else { return Err("tank_drain.slot takes exactly one outlet".into()) };
        if o.normal != [0.0, -1.0, 0.0] || o.axis_u != [1.0, 0.0, 0.0] { return Err("tank_drain.slot: the outlet needs normal -y and axis_u +x".into()); }
        if o.centre_m[1] >= -s.floor_thickness_m || o.centre_m[1].is_nan() || s.floor_thickness_m.is_nan() { return Err("tank_drain.slot: the outlet plane must lie below the floor".into()); }
        if o.hole_depth_m != 0.0 { return Err("tank_drain.slot: hole_depth_m must be 0 (the slot and its bevel are cut from the slot geometry)".into()); }
        if (o.centre_m[2] - 0.5 * t[2]).abs() > 1e-9 || (o.half_extents_m[1] - 0.5 * t[2]).abs() > 1e-9 { return Err("tank_drain.slot: the outlet must span the whole periodic z".into()); }
        let (lo, hi) = (o.centre_m[0] - o.half_extents_m[0], o.centre_m[0] + o.half_extents_m[0]);
        if !(lo > 0.0 && hi < t[0] && whole(lo) && whole(hi)) { return Err("tank_drain.slot: the slot edges must lie on lattice faces inside the floor".into()); }
        Ok(())
    }

    /// Index of the vertical axis (floor at 0, gravity along its negative direction).
    pub fn vertical(&self) -> usize { if self.slot.is_some() { 1 } else { 2 } }
    pub fn particle_volume_m3(&self) -> f64 { self.spacing_m.powi(3) }
    pub fn particle_mass_kg(&self) -> f64 { self.density_kg_m3 * self.particle_volume_m3() }
    pub fn tank_area_m2(&self) -> f64 { self.tank_size_m[0] * self.tank_size_m[3 - self.vertical()] }
    pub fn supply_m3_s(&self) -> f64 { self.emitters.iter().map(|e| e.flow_m3_s).sum() }

    /// Speed scale at the lowest point: free fall from the tank top (with a slot: down to the sink plane), or liquid that leaves an
    /// emitter at v_e and falls from its highest emitting point, v² = v_e² + 2 g h (M1-061). Energy has no direction: a jet that points
    /// up or sideways arrives with the same speed, so the rule is the same for every emitter normal.
    pub fn speed_scale(&self) -> f64 {
        let (up, two_g) = (self.vertical(), 2.0 * self.wcsph.gravity_m_s2);
        let low = if self.slot.is_some() { self.outlets[0].centre_m[1] } else { self.head_reference_z_m.min(0.0) };
        let fall = two_g * (self.tank_size_m[up] - low);
        self.emitters.iter().filter_map(|e| {
            let top = e.points(self.spacing_m).ok()?.iter().map(|p| p[up]).fold(f64::MIN, f64::max);
            Some(e.speed(self.spacing_m).ok()?.powi(2) + two_g * (top - low).max(0.0))
        }).fold(fall, f64::max).sqrt()
    }

    /// Time step from acoustic (u_max = 0.1 c0), viscous and body-force criteria (as gear_sump).
    pub fn derive(&self) -> Result<Derived, String> {
        self.validate()?;
        let prm = &self.wcsph;
        let dp = self.spacing_m;
        let h = prm.h_ratio * dp;
        let c0 = self.sound_speed_m_s;
        let u = self.speed_scale();
        if c0 < 10.0 * u { return Err(format!("tank_drain: sound_speed_m_s = {c0} is below 10 x the speed scale {u} m/s")); }
        let g = prm.gravity_m_s2;
        let dt_acoustic = prm.cfl * h / (c0 + 0.1 * c0);
        let dt_viscous = prm.viscous_cfl * h * h * self.density_kg_m3 / prm.viscosity_pa_s;
        let dt_body = 0.25 * (h / g).sqrt();
        let dt = dt_acoustic.min(dt_viscous).min(dt_body);
        let steps = (prm.end_time_s / dt).ceil() as u64;
        Ok(Derived {
            h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: self.particle_mass_kg(), wall_volume_m3: dp.powi(3),
            dt_s: prm.end_time_s / steps as f64, dt_acoustic_s: dt_acoustic, dt_viscous_s: dt_viscous, dt_body_force_s: dt_body,
            steps, depth_m: self.initial_fill_m, pressure_scale_pa: self.density_kg_m3 * g * self.tank_size_m[self.vertical()], residual_velocity_threshold_m_s: 0.0,
        })
    }

    /// Liquid lattice below the initial fill, box walls (floor and sides, `wall_layers` thick, up to the tank top)
    /// without the outlet holes, and the neighbour-grid domain (padded along +x for parking).
    pub fn initial_state(&self) -> Result<InitialState, String> {
        self.validate()?;
        if let Some(s) = &self.slot { return self.initial_state_slot(s); }
        let dp = self.spacing_m;
        let n = |e: f64| (e / dp * (1.0 + 1e-9)).floor() as i64;
        let (nx, ny, nz) = (n(self.tank_size_m[0]), n(self.tank_size_m[1]), n(self.tank_size_m[2]));
        let nfill = n(self.initial_fill_m);
        let l = self.wcsph.wall_layers as i64;
        let at = |i: i64, j: i64, k: i64| [(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp];
        let frames: Vec<_> = self.outlets.iter().map(|o| o.frame()).collect::<Result<_, _>>()?;
        let (mut fluid, mut walls, mut holes) = (Vec::new(), Vec::new(), 0usize);
        for k in -l..nz {
            for j in -l..ny + l {
                for i in -l..nx + l {
                    let p = at(i, j, k);
                    let interior = i >= 0 && i < nx && j >= 0 && j < ny && k >= 0;
                    if interior { if k < nfill { fluid.push(p); } continue; }
                    if self.outlets.iter().zip(&frames).any(|(o, f)| o.in_hole(f, p)) { holes += 1; continue; }
                    walls.push(p);
                }
            }
        }
        if holes == 0 { return Err("tank_drain: the outlets cut no wall particle (check centre, normal and hole_depth_m)".into()); }
        self.check_counts(fluid.len(), walls.len())?;
        let pad = l as f64 * dp;
        let support = 2.0 * self.wcsph.h_ratio * dp;
        let t = self.tank_size_m;
        let bounds = Domain { min: [-pad; 3], max: [t[0] + pad, t[1] + pad, t[2] + pad] };
        let mut domain = bounds;
        domain.max[0] += PARK_PAD_CELLS * support * (1.0 + 1e-6);
        let parking = Parking::new(&domain, support);
        Ok(InitialState { fluid, walls, hole_particles: holes, domain, bounds, parking, period_z_m: 0.0 })
    }

    fn check_counts(&self, fluid: usize, walls: usize) -> Result<(), String> {
        if fluid as u64 > self.pool_capacity as u64 { return Err(format!("tank_drain: initial liquid {fluid} exceeds pool_capacity {}", self.pool_capacity)); }
        let total = self.pool_capacity as u64 + walls as u64;
        if total > self.max_particles.min(u32::MAX as u64) { return Err(format!("tank_drain needs {total} slots, above max_particles = {}", self.max_particles)); }
        Ok(())
    }

    /// [`TankDrainCase::initial_state`] of the slot tank: liquid lattice up to the fill, side walls, bevelled floor,
    /// and a grid that reaches below the sink plane.
    fn initial_state_slot(&self, s: &SlotGeometry) -> Result<InitialState, String> {
        let dp = self.spacing_m;
        let n = |e: f64| (e / dp * (1.0 + 1e-9)).floor() as i64;
        let t = self.tank_size_m;
        let (nx, ny, nz, nfill, nt) = (n(t[0]), n(t[1]), n(t[2]), n(self.initial_fill_m), n(s.floor_thickness_m));
        let l = self.wcsph.wall_layers as i64;
        let o = &self.outlets[0];
        let (mut fluid, mut walls, mut holes) = (Vec::new(), Vec::new(), 0usize);
        for k in 0..nz {
            for j in -nt..ny {
                for i in -l..nx + l {
                    let p = [(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp];
                    if j >= 0 && i >= 0 && i < nx { if j < nfill { fluid.push(p); } continue; }
                    // 45 degree back bevel: layer -1 has the slot width, each layer below is one spacing wider per side.
                    if j < 0 && (p[0] - o.centre_m[0]).abs() < o.half_extents_m[0] + (-j - 1) as f64 * dp { holes += 1; continue; }
                    walls.push(p);
                }
            }
        }
        self.check_counts(fluid.len(), walls.len())?;
        let pad = l as f64 * dp;
        let support = 2.0 * self.wcsph.h_ratio * dp;
        let bounds = Domain { min: [-pad, o.centre_m[1] - pad, 0.0], max: [t[0] + pad, t[1] + pad, t[2]] };
        // Drained slots are not refilled here, so most of the pool ends up parked. The default parking clamps all of
        // them into one cell column (cost per step ~ parked^2); instead they get one grid cell each beyond the tank.
        let mut parking = Parking::new(&bounds, support);
        let per_column = (parking.ny * parking.nz) as f64;
        let pitch = parking.cell * 1.001;
        parking.x0 = bounds.max[0] + PARK_PAD_CELLS * parking.cell;
        parking.dx = pitch / per_column;
        let mut domain = bounds;
        domain.max[0] = parking.x0 + pitch * ((self.pool_capacity as f64 / per_column).ceil() + 1.0);
        Ok(InitialState { fluid, walls, hole_particles: holes, domain, bounds, parking, period_z_m: t[2] })
    }

    /// Wall particles removed for the outlets that a fluid particle at the hole's centre line would see
    /// (diagnostic: the realised hole is whole lattice columns).
    pub fn outlet_area_m2(&self) -> f64 { self.outlets.iter().map(|o| o.area()).sum() }
}

/// Steady-window statistics from the ledger samples.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct SteadyWindow {
    pub window_s: [f64; 2],
    pub samples: usize,
    pub supply_m3_s: f64,
    pub outflow_m3_s: f64,
    pub outflow_over_supply: f64,
    pub inventory_start_m3: f64,
    pub inventory_end_m3: f64,
    pub inventory_mean_m3: f64,
    pub inventory_drift_over_mean: f64,
    /// Per gauge: mean level over the window [m] and its sample standard deviation.
    pub gauge_mean_level_m: Vec<f64>,
    pub gauge_level_std_m: Vec<f64>,
    /// Mean of the gauge means minus head_reference_z_m [m].
    pub head_m: f64,
    /// Q_in / (A_outlet sqrt(2 g head)): the discharge coefficient this run implies (information).
    pub implied_cd: f64,
    pub steady: bool,
}

/// One ledger sample: t, ledger counters, gauge counts.
#[derive(Debug, Clone, Serialize)]
pub struct Sample {
    pub t_s: f64,
    pub active: u64,
    pub emitted: u64,
    pub drained: u64,
    pub gauges: Vec<u64>,
}

pub fn steady_window(case: &TankDrainCase, samples: &[Sample]) -> Option<SteadyWindow> {
    let last = samples.last()?;
    let t0 = last.t_s - case.steady.window_s;
    let w: Vec<&Sample> = samples.iter().filter(|s| s.t_s >= t0 - 1e-12).collect();
    if w.len() < 2 { return None; }
    let (a, b) = (w[0], w[w.len() - 1]);
    let vp = case.particle_volume_m3();
    let dt = b.t_s - a.t_s;
    let q_in = (b.emitted - a.emitted) as f64 * vp / dt;
    let q_out = (b.drained - a.drained) as f64 * vp / dt;
    let inv: Vec<f64> = w.iter().map(|s| s.active as f64 * vp).collect();
    let inv_mean = inv.iter().sum::<f64>() / inv.len() as f64;
    let ng = case.gauges.len();
    let mut means = Vec::with_capacity(ng);
    let mut stds = Vec::with_capacity(ng);
    for k in 0..ng {
        let lv: Vec<f64> = w.iter().map(|s| case.gauges[k].level(s.gauges[k], vp)).collect();
        let m = lv.iter().sum::<f64>() / lv.len() as f64;
        let var = lv.iter().map(|x| (x - m).powi(2)).sum::<f64>() / (lv.len() as f64 - 1.0).max(1.0);
        means.push(m);
        stds.push(var.sqrt());
    }
    let head = means.iter().sum::<f64>() / ng as f64 - case.head_reference_z_m;
    let drift = (inv[inv.len() - 1] - inv[0]) / inv_mean;
    let ratio = q_out / q_in;
    let g = case.wcsph.gravity_m_s2;
    Some(SteadyWindow {
        window_s: [a.t_s, b.t_s], samples: w.len(), supply_m3_s: q_in, outflow_m3_s: q_out, outflow_over_supply: ratio,
        inventory_start_m3: inv[0], inventory_end_m3: inv[inv.len() - 1], inventory_mean_m3: inv_mean, inventory_drift_over_mean: drift,
        gauge_mean_level_m: means, gauge_level_std_m: stds, head_m: head,
        implied_cd: q_in / (case.outlet_area_m2() * (2.0 * g * head).sqrt()),
        steady: (ratio - 1.0).abs() <= case.steady.outflow_tolerance && drift.abs() <= case.steady.inventory_drift_tolerance,
    })
}

type DynErr = Box<dyn std::error::Error>;

/// Active fluid (x, y, z, speed, id) for a frame CSV.
pub(crate) fn write_frame(dir: &std::path::Path, name: &str, t: f64, pos: &[[f64; 3]], vel: &[[f64; 3]], ids: &[u64], removed: &[u32]) -> Result<(), DynErr> {
    use std::io::Write;
    std::fs::create_dir_all(dir)?;
    let mut f = std::io::BufWriter::new(std::fs::File::create(dir.join(format!("{name}.csv")))?);
    writeln!(f, "# t_s={t}")?;
    writeln!(f, "id,x,y,z,speed")?;
    for i in 0..pos.len() {
        if removed[i] != 0 { continue; }
        let (p, v) = (pos[i], vel[i]);
        writeln!(f, "{},{:.6e},{:.6e},{:.6e},{:.4e}", ids[i], p[0], p[1], p[2], (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt())?;
    }
    Ok(())
}

/// `DevicePool::drain_lookback_steps` of the slot tank's sink: at 1 to 2 m/s about 0.6 to 1.2 spacings of fall, against a
/// shift of at most 0.05 spacings per step.
const SINK_LOOKBACK_STEPS: f64 = 50.0;

/// Build the solver with the pool attached (also used by the GPU tests).
pub fn build_solver(gpu: &Gpu, case: &TankDrainCase) -> Result<(Solver, InitialState, Derived), DynErr> {
    let st = case.initial_state()?;
    let d = case.derive()?;
    let rho0 = case.density_kg_m3;
    let g = case.wcsph.gravity_m_s2;
    let n0 = u32::try_from(st.fluid.len())?;
    let cap = case.pool_capacity;
    let (parking, up) = (st.parking, case.vertical());
    let mut slots = st.fluid.clone();
    slots.extend((n0..cap).map(|i| parking.position(i)));
    let rho_init: Vec<f64> = (0..cap as usize).map(|i| {
        if i < st.fluid.len() && case.wcsph.hydrostatic_init { eos_density(rho0 * g * (case.initial_fill_m - st.fluid[i][up]), rho0, d.c0_m_s) } else { rho0 }
    }).collect();
    let wg = WallGeometry { groups: vec![0; st.walls.len()], normals: vec![[0.0; 3]; st.walls.len()], depths: vec![0.0; st.walls.len()] };
    let mut solver = Solver::from_particles(gpu, &slots, &rho_init, &st.walls, &wg, st.domain, st.period_z_m, &[], rho0, d, case.wcsph.clone())?;
    solver.gravity = [0.0; 3];
    solver.gravity[up] = -g;
    let layout = PoolLayout::new(n0, cap)?;
    let mut pool = DevicePool::new(gpu, &layout, n0, parking, st.bounds, case.spacing_m, rho0, &case.emitters, &case.outlets, &case.gauges)?;
    if case.slot.is_some() { pool.drain_lookback_steps = SINK_LOOKBACK_STEPS; }
    solver.attach_pool(gpu, &layout, pool)?;
    Ok((solver, st, d))
}

/// Ids of the active slots are unique; returns (active, unique, duplicates).
pub fn id_check(ids: &[u64], removed: &[u32]) -> (usize, usize) {
    let mut seen = HashSet::new();
    let mut dup = 0usize;
    let mut act = 0usize;
    for (i, &r) in removed.iter().enumerate() {
        if r != 0 { continue; }
        act += 1;
        if !seen.insert(ids[i]) { dup += 1; }
    }
    (act, dup)
}

/// Run the case on the device. `frames`: directory for start/mid/end CSV frames of the active liquid.
pub fn run(gpu: &Gpu, case: &TankDrainCase, mem_free_at_start: usize, frames: Option<&std::path::Path>) -> Result<serde_json::Value, DynErr> {
    let (mut solver, st, d) = build_solver(gpu, case)?;
    let mem_after_alloc = gpu.ctx.mem_get_info()?.0;
    let n0 = st.fluid.len();
    let cap = case.pool_capacity as usize;
    let vp = case.particle_volume_m3();
    let m = case.particle_mass_kg();
    eprintln!("tank_drain: {} initial liquid in {} slots + {} wall particles ({} cut for outlets), dt = {:.3e} s, {} steps to t = {} s",
        n0, cap, st.walls.len(), st.hole_particles, d.dt_s, d.steps, case.wcsph.end_time_s);
    let frame_at = |name: &str, solver: &Solver| -> Result<(), DynErr> {
        if let Some(dir) = frames {
            let snap = solver.snapshot(gpu)?;
            let (ids, rem) = solver.pool_ids(gpu)?.ok_or("pool")?;
            write_frame(dir, name, solver.time_s, &snap.pos, &snap.vel, &ids, &rem)?;
        }
        Ok(())
    };
    frame_at("frame_0_start", &solver)?;
    let every = case.ledger_interval_steps as u64;
    let mut samples: Vec<Sample> = Vec::new();
    let g0 = solver.gauge_counts(gpu)?;
    samples.push(Sample { t_s: 0.0, active: n0 as u64, emitted: 0, drained: 0, gauges: g0 });
    let mut min_free = mem_after_alloc;
    let mut flooding_at: Option<f64> = None;
    let mut umax_seen: f64 = 0.0;
    let mut frame_marks: Vec<(u64, &str)> = vec![(d.steps / 4, "frame_1_q1"), (d.steps / 2, "frame_2_mid"), (3 * d.steps / 4, "frame_3_q3")];
    let wall = std::time::Instant::now();
    for k in 1..=d.steps {
        let sample = k % every == 0 || k == d.steps;
        if sample { solver.force_guard = true; }
        let umax = match solver.step(gpu) {
            Ok(u) => u,
            Err(e) => { let _ = frame_at("frame_error", &solver); return Err(e); }
        };
        umax_seen = umax_seen.max(umax);
        if let Some(pos) = frame_marks.iter().position(|f| f.0 == k) { let (_, nm) = frame_marks.remove(pos); frame_at(nm, &solver)?; }
        if sample {
            let t_io = std::time::Instant::now();
            let l = solver.ledger(gpu)?;
            let gc = solver.gauge_counts(gpu)?;
            samples.push(Sample { t_s: solver.time_s, active: l.active, emitted: l.emitted, drained: l.drained, gauges: gc });
            min_free = min_free.min(gpu.ctx.mem_get_info()?.0);
            solver.timers.io_s += t_io.elapsed().as_secs_f64();
            if l.emit_deficit > 0 { return Err(format!("pool exhausted at t = {} s: {} particles could not be emitted (raise pool_capacity)", solver.time_s, l.emit_deficit).into()); }
            if l.active as f64 * vp > case.max_holdup_m3 { flooding_at = Some(solver.time_s); break; }
            if k % (every * 50) == 0 {
                eprintln!("tank_drain t = {:.3} s: inventory {} ({:.4e} m3), emitted {}, drained {}, ledger max |res| {}", solver.time_s, l.active, l.active as f64 * vp, l.emitted, l.drained, l.max_abs_residual);
            }
        }
    }
    gpu.stream.synchronize()?;
    let wall_s = wall.elapsed().as_secs_f64();
    frame_at("frame_4_end", &solver)?;
    let led = solver.ledger(gpu)?;
    let (ids, rem) = solver.pool_ids(gpu)?.ok_or("pool")?;
    let (act, dup) = id_check(&ids, &rem);
    let snap = solver.snapshot(gpu)?;
    let finite = (0..cap).filter(|&i| rem[i] == 0 && snap.pos[i].iter().chain(snap.vel[i].iter()).all(|x| x.is_finite()) && snap.rho[i].is_finite()).count();
    let window = if flooding_at.is_none() && case.slot.is_none() { steady_window(case, &samples) } else { None };
    let steady = window.as_ref().is_some_and(|w| w.steady);
    let verdict = if flooding_at.is_some() { "flooding" } else if case.slot.is_some() { "not_assessed" } else if steady { "steady" } else { "not_steady" };
    let ledger_kg = led.max_abs_residual as f64 * m;
    let ledger_ok = led.max_abs_residual == 0 && led.steps_checked == solver.steps_done && ledger_kg <= case.ledger_tolerance_kg;
    let ids_ok = dup == 0 && act as u64 == led.active;
    let peak = mem_free_at_start.saturating_sub(min_free);
    let after_alloc = mem_free_at_start.saturating_sub(mem_after_alloc);
    let n_total = cap + st.walls.len();
    let pass = ledger_ok && ids_ok && finite == act && led.max_escaped == 0 && led.emit_deficit == 0;
    // Neighbour-list bytes per particle: max_neighbours slots, or the pool's entries plus a 4 B offset (M1-014).
    let list_b = case.wcsph.list_pool_entries().map_or(4 * case.wcsph.max_neighbours as usize, |k| 4 * k.min(case.wcsph.max_neighbours) as usize + 4);
    // Stored start of the step for the drain test, only with particle shifting in the box tank (M1-045).
    let start_b = solver.pool.as_ref().map_or(0, |p| p.step_start_bytes_per_slot());
    Ok(json!({
        "case_kind": "tank_drain",
        "solver": "Riemann WCSPH (acoustic Riemann p*/u*, limiter per params), Wendland C2, linear EOS, viscosity per params.viscosity_form, symplectic Euler; gravity -z",
        "wall_model": if case.slot.is_some() { "dummy particles on the fluid lattice: side walls and a floor with a slot, cut back at 45 degrees below the top floor layer; z periodic, gravity -y; stationary, ghost velocity per params.wall_velocity; free fall from the slot to the outlet plane" } else { "dummy particles on the fluid lattice: open-top box, wall_layers thick (floor and sides up to the tank top), stationary, ghost velocity per params.wall_velocity; outlet holes = wall particles inside the outlet rectangle within hole_depth_m on the inflow side of the outlet plane, removed" },
        "pool_model": "fluid slots = pool; inactive slots parked outside the neighbour grid (x clamped into an empty padded cell column, y/z spread over the cells), skipped by the integrator; free-slot stack on the device (LIFO), slots drained in one step pushed in descending slot index (lowest reused first); ids from a monotone u64 counter at every activation (ids never reused; separate from the buffer index)",
        "emitter_model": "lattice layer of the emitter rectangle emitted each time the accumulated travel Q(t)/A_in dt reaches dp, offset by the overshoot, velocity Q(t)/A_in along the normal, density rho0; supply = rho0 Q exactly per layer period",
        "drain_model": if case.slot.is_some() { "free fall to the outlet plane; a particle beyond the plane and moving away from it leaves the pool when its path at its present velocity over the last 50 steps crosses the plane inside the rectangle (50 steps, not 1, so that particle shifting cannot carry it past the plane unseen)" } else if start_b > 0 { "outflow not prescribed: liquid leaves through the hole under its own head; a particle whose step segment (stored position before the step, x) crosses the outlet plane in the outflow direction inside the rectangle leaves the pool, whether its velocity or particle shifting moved it (M1-004 collector rule, -fmad=false, host mirror Outlet::drains)" } else { "outflow not prescribed: liquid leaves through the hole under its own head; a particle whose step segment (x - dt u, x) crosses the outlet plane in the outflow direction inside the rectangle leaves the pool (M1-004 collector rule, -fmad=false, host mirror Outlet::drains)" },
        "ledger_definition": "every step on the device: residual = (active_after - active_before) - (emitted - drained - captured) in particles; active counted by an independent block reduction over the removal flags; kg = particles * particle mass",
        "derived": d,
        "params": case.wcsph,
        "initial_liquid_particles": n0,
        "pool_capacity": cap,
        "wall_particles": st.walls.len(),
        "outlet_hole_wall_particles_removed": st.hole_particles,
        "outlet_area_m2": case.outlet_area_m2(),
        "tank_area_m2": case.tank_area_m2(),
        "particle_volume_m3": vp,
        "particle_mass_kg": m,
        "supply_m3_s": case.supply_m3_s(),
        "emitters": case.emitters.iter().map(|e| json!({"definition": e, "lattice": e.lattice(case.spacing_m).ok(), "area_m2": e.area(case.spacing_m).ok(), "speed_m_s": e.speed(case.spacing_m).ok()})).collect::<Vec<_>>(),
        "steps": solver.steps_done,
        "simulated_time_s": solver.time_s,
        "wall_time_s": wall_s,
        "performance": solver.timers.report(solver.steps_done, cap as u64, n_total as u64, wall_s, case.wcsph.guard_interval_steps, &format!("{:?}", case.wcsph.precision).to_lowercase()),
        "device_memory": {
            "method": "cuMemGetInfo free at context start minus minimum free observed (after allocation and at every ledger sample); includes CUDA module/context overhead",
            "peak_used_bytes": peak,
            "after_allocation_bytes": after_alloc,
            "slots_plus_walls": n_total,
            "measured_bytes_per_slot_or_wall_particle": after_alloc as f64 / n_total as f64,
            "model_bytes_per_particle": {
                "every_particle_fluid_or_wall": 24 + 16 + 4 + list_b + 8,
                "neighbour_list_part": list_b,
                "per_fluid_slot_extra": 64 + 4 + 96 + 8 + 4 + start_b,
                "per_fluid_slot_extra_terms": if start_b > 0 { "state and rates 64, removal flag 4, wall loads 96, id 8, free-stack entry 4, start of the step 24 (no collector)" } else { "state and rates 64, removal flag 4, wall loads 96, id 8, free-stack entry 4 (no collector)" },
                "note": "M1-007 model plus the pool's id and free stack (12 B per slot) and, not in the sum, 1 bit per slot marking the slots drained in a step; neighbour_list_part follows the layout in performance.neighbour_lists: 4 * max_neighbours stored, 4 * entries per particle + 4 pooled (M1-024); it is the largest part",
            },
        },
        "ledger": {
            "state": led,
            "interval_steps": every,
            "max_abs_residual_particles": led.max_abs_residual,
            "max_abs_residual_kg": ledger_kg,
            "tolerance_kg": case.ledger_tolerance_kg,
            "tolerance_particles": 0,
            "steps_checked": led.steps_checked,
            "closes_every_step": ledger_ok,
        },
        "samples_columns": ["t_s", "active", "emitted", "drained", "gauge counts..."],
        "samples": samples.iter().map(|s| { let mut v = vec![json!(s.t_s), json!(s.active), json!(s.emitted), json!(s.drained)]; v.extend(s.gauges.iter().map(|g| json!(g))); v }).collect::<Vec<_>>(),
        "gauges": case.gauges,
        "ids": {
            "active_slots": act,
            "duplicate_ids_among_active": dup,
            "next_id": led.next_id,
            "activations_exceed_capacity": led.next_id > cap as u64,
            "note": "next_id = initial particles + emitted; above the capacity, slots have necessarily been reused",
        },
        "steady_window": window,
        "flooding": {
            "max_holdup_m3": case.max_holdup_m3,
            "flagged": flooding_at.is_some(),
            "flagged_at_s": flooding_at,
            "max_inventory_m3": led.max_active as f64 * vp,
            "rule": "flagged (and the run stopped) when the inventory at a ledger sample exceeds max_holdup_m3; its numbers are not to be used",
        },
        "verdict": verdict,
        "stability": {
            "max_speed_over_run_m_s": umax_seen,
            "speed_limit_0_1_c0_m_s": 0.1 * d.c0_m_s,
            "finite_active": finite,
            "max_escaped_active": led.max_escaped,
        },
        "acceptance": {
            "ledger_closes_every_step": ledger_ok,
            "ids_unique": ids_ok,
            "no_non_finite": finite == act,
            "no_escaped": led.max_escaped == 0,
            "no_emit_deficit": led.emit_deficit == 0,
            "pass": pass,
            "note": "run integrity only; the Torricelli comparison is validation/runs/M1-011/compare.py against TOLERANCES.md",
        },
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    pub(crate) fn bundled(name: &str) -> TankDrainCase {
        let text = std::fs::read_to_string(std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../cases/tank_drain").join(name)).unwrap();
        let v: serde_json::Value = serde_json::from_str(&text).unwrap();
        serde_json::from_value(v["tank_drain"].clone()).unwrap()
    }

    #[test]
    fn bundled_cases_validate_and_cut_the_hole() {
        for name in ["tank_drain_q55.json", "tank_drain_q70.json", "tank_drain_q85.json", "tank_drain_flood.json"] {
            let c = bundled(name);
            let st = c.initial_state().unwrap_or_else(|e| panic!("{name}: {e}"));
            let d = c.derive().unwrap();
            assert!(d.steps > 0);
            // The hole: whole lattice columns through all floor layers (6 x 6 x 3 at 2 mm, 12 mm square, 3 layers).
            assert_eq!(st.hole_particles, 6 * 6 * 3, "{name}");
            assert!(st.walls.iter().all(|w| !(w[2] < 0.0 && (w[0] - 0.012).abs() < 0.006 && (w[1] - 0.02).abs() < 0.006)));
            // The parking column is beyond every real particle by the pad.
            let xmax = st.walls.iter().chain(&st.fluid).map(|p| p[0]).fold(f64::MIN, f64::max);
            assert!(st.domain.max[0] - xmax >= PARK_PAD_CELLS * d.support_m);
        }
    }

    #[test]
    fn speed_scale_adds_the_fall_to_the_emitter_speed() {
        // 160 mL/s through 12 x 12 mm, 96 mm above the outlet plane: v^2 = v_e^2 + 2 g h.
        let mut c = bundled("tank_drain_flood.json");
        let (g, ve) = (c.wcsph.gravity_m_s2, 1.6e-4 / 1.44e-4);
        let want = (ve * ve + 2.0 * g * 0.096f64).sqrt();
        assert!((c.speed_scale() - want).abs() < 1e-12 && want > 1.76, "{} {want}", c.speed_scale());
        c.derive().unwrap();
        c.sound_speed_m_s = 15.0;
        assert!(c.derive().is_err());
        c.sound_speed_m_s = 18.0;
        // The speed at the lowest point does not depend on the direction: up and sideways give the same, from the highest emitting point.
        c.emitters[0].normal = [0.0, 0.0, 1.0];
        assert!((c.speed_scale() - want).abs() < 1e-12);
        (c.emitters[0].normal, c.emitters[0].axis_u, c.emitters[0].centre_m[2]) = ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], 0.085);
        assert!((c.speed_scale() - want).abs() < 1e-12); // highest lattice row 5 mm above the centre, height 0.096 as before
        // A slow emitter: free fall from the tank top stays the larger one.
        let slow = bundled("tank_drain_q55.json");
        assert!((slow.speed_scale() - (2.0 * g * 0.106f64).sqrt()).abs() < 1e-12);
    }

    /// Slot tank (M1-033): 20 mm slot, 5 or 10 particles across, 12 mm floor, sink at y = -40 mm.
    fn slot_case(across: u32) -> TankDrainCase {
        let dp = 0.02 / across as f64;
        let mut c = bundled("tank_drain_q55.json");
        let lz = 10.0 * dp;
        (c.spacing_m, c.tank_size_m, c.initial_fill_m, c.sound_speed_m_s) = (dp, [0.14, 0.26, lz], 0.24, 28.0);
        (c.pool_capacity, c.max_particles, c.emitters, c.max_holdup_m3) = (7 * 12 * across * across * 10, 3_000_000, vec![], 1.0);
        c.slot = Some(SlotGeometry { floor_thickness_m: 0.012 });
        c.outlets = vec![Outlet { centre_m: [0.07, -0.04, 0.5 * lz], normal: [0.0, -1.0, 0.0], axis_u: [1.0, 0.0, 0.0],
            half_extents_m: [0.01, 0.5 * lz], hole_depth_m: 0.0, capture_half_extents_m: Some([0.2, 0.5 * lz]) }];
        c
    }

    #[test]
    fn slot_edge_is_one_layer_and_the_plate_keeps_its_shape() {
        for across in [5u32, 10, 40] {
            let c = slot_case(across);
            let (dp, d) = (c.spacing_m, c.derive().unwrap());
            let st = c.initial_state().unwrap();
            assert_eq!(st.fluid.len() as u32, c.pool_capacity);
            assert!((c.outlet_area_m2() - 0.02 * 10.0 * dp).abs() < 1e-15 && (c.tank_area_m2() - 0.14 * 10.0 * dp).abs() < 1e-15);
            // The 45 degree bevel at every spacing: no wall inside half-width + depth of the layer's top face, wall right outside.
            for w in st.walls.iter().filter(|w| w[1] < 0.0) {
                let top = -w[1] - 0.5 * dp;
                assert!((w[0] - 0.07).abs() > 0.01 + top, "{across}: {w:?}");
            }
            let edge = |k: f64| st.walls.iter().filter(|w| (w[1] + (k + 0.5) * dp).abs() < 1e-9).map(|w| (w[0] - 0.07).abs()).fold(f64::MAX, f64::min);
            assert!((edge(0.0) - 0.01 - 0.5 * dp).abs() < 1e-9 && (edge(1.0) - 0.01 - 1.5 * dp).abs() < 1e-9);
            assert!((st.walls.iter().map(|w| w[1]).fold(f64::MAX, f64::min) + 0.012 - 0.5 * dp).abs() < 1e-9);
            // Grid and bounds reach below the sink.
            assert!(st.bounds.min[1] < -0.04 && st.domain.min[1] < -0.04 && st.period_z_m == c.tank_size_m[2]);
            // Parked slots: inside the grid, out of reach of the tank and of each other.
            let n = c.pool_capacity.min(3000);
            let q: Vec<_> = (0..n).map(|i| st.parking.position(i)).collect();
            assert!(q.iter().all(|p| p[0] > st.bounds.max[0] + 2.0 * d.support_m));
            assert!(st.parking.position(c.pool_capacity - 1)[0] < st.domain.max[0]);
            for i in 0..q.len() { for j in 0..i {
                let dz = q[i][2] - q[j][2];
                let dz = dz - st.period_z_m * (dz / st.period_z_m).round();
                assert!((q[i][0] - q[j][0]).powi(2) + (q[i][1] - q[j][1]).powi(2) + dz * dz > d.support_m.powi(2), "{i} {j}");
            } }
        }
    }

    #[test]
    fn m1_033_cases_validate() {
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../validation/runs/M1-033/cases");
        let mut n = 0;
        for f in std::fs::read_dir(dir).unwrap() {
            let f = f.unwrap().path();
            let v: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&f).unwrap()).unwrap();
            let c: TankDrainCase = serde_json::from_value(v["tank_drain"].clone()).unwrap();
            let (st, d) = (c.initial_state().unwrap(), c.derive().unwrap());
            println!("{}: {} liquid, {} slots, {} walls, {} steps", f.file_name().unwrap().to_string_lossy(), st.fluid.len(), c.pool_capacity, st.walls.len(), d.steps);
            n += 1;
        }
        assert_eq!(n, 7);
    }

    #[test]
    fn slot_case_rejects_bad_geometry_and_old_cases_do_not_change() {
        let ok = slot_case(5);
        ok.validate().unwrap();
        let bad = |f: &dyn Fn(&mut TankDrainCase)| { let mut c = ok.clone(); f(&mut c); c.validate().is_err() };
        assert!(bad(&|c| c.outlets[0].centre_m[1] = -0.01)); // sink inside the floor
        assert!(bad(&|c| c.outlets[0].centre_m[0] = 0.071)); // edges off the lattice faces
        assert!(bad(&|c| c.slot = Some(SlotGeometry { floor_thickness_m: 0.011 })));
        assert!(bad(&|c| c.outlets[0].hole_depth_m = 0.004));
        assert!(bad(&|c| c.sound_speed_m_s = f64::NAN));
        assert!(bad(&|c| c.slot = None)); // no emitter without a slot
        let c = bundled("tank_drain_q55.json");
        assert!(c.slot.is_none() && c.vertical() == 2);
        assert!(serde_json::to_value(&c).unwrap().get("slot").is_none());
    }

    #[test]
    fn steady_window_statistics() {
        let c = bundled("tank_drain_q70.json");
        let vp = c.particle_volume_m3();
        // Constant inventory 1000, supply and drain both 100 per 0.1 s: outflow = supply, no drift.
        let s: Vec<Sample> = (0..=40).map(|k| Sample { t_s: 0.1 * k as f64, active: 1000, emitted: 100 * k, drained: 100 * k, gauges: vec![80 * 20; c.gauges.len()] }).collect();
        let w = steady_window(&c, &s).unwrap();
        assert!((w.outflow_over_supply - 1.0).abs() < 1e-12 && w.inventory_drift_over_mean == 0.0 && w.steady);
        assert!((w.supply_m3_s - 1000.0 * vp).abs() < 1e-15);
        let lvl = c.gauges[0].level(1600, vp);
        assert!((w.head_m - (lvl - c.head_reference_z_m)).abs() < 1e-12, "{} {}", w.head_m, lvl);
        // Outflow 10 % short: not steady.
        let s2: Vec<Sample> = s.iter().map(|x| Sample { drained: x.drained * 9 / 10, ..x.clone() }).collect();
        assert!(!steady_window(&c, &s2).unwrap().steady);
    }

    #[test]
    fn duplicate_ids_are_detected() {
        assert_eq!(id_check(&[5, 6, 7, 6], &[0, 0, 0, 1]), (3, 0)); // the inactive slot's stale id does not count
        assert_eq!(id_check(&[5, 6, 7, 6], &[0, 0, 0, 0]), (4, 1));
    }
}
