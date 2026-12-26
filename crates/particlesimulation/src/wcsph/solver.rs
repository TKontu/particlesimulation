//! Device-resident WCSPH solver: construction, stepping, attachments, and host queries.
use cudarc::driver::{CudaFunction, CudaSlice, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;

use crate::cell_order::{self, CellOrder};
use crate::collector::{Collector, DeviceCollector};
use crate::kinematics::RotatingBody;
use crate::neighbours::{Domain, NeighbourSearch, WallLists};
use crate::pool::{DevicePool, PoolLayout};
use crate::timing::Stage;
use crate::wall_map::{GuardTotals, WallMap};
use crate::{DeviceParticles, FillPlan, Gpu, TankCase, BLOCK_SIZE};

use super::device_types::{
    add_load, body_spans, cfg, BodyLoads, BodySplit, Carried, DeviceMaps, DynErr, ListlessState,
    MapData, RatesPass, Snapshot, WallGeometry, WallLoad, WallLoadReduceScratch,
    GUARD_STATUS_WORDS, SHARED_CAP0, WALL_LOAD_REDUCE_MAX_BLOCKS,
};
use super::oracles::{density_reset_due, eos_density, eos_pressure};
use super::params::{Precision, ViscosityForm, WallPressure, WallVelocity, WcsphParams};
use super::validate::{derive, solver_domain, validate_run_controls, wall_positions, Derived};
use super::WCSPH_PTX;

/// Device-resident solver state. Positions of fluid then wall particles share one SoA buffer set.
pub struct Solver {
    pub particles: DeviceParticles,
    pub n_fluid: u32,
    pub search: NeighbourSearch,
    /// Pool demand of the initial build [entries] (M1-022; 0 in the stored layout).
    pub(super) initial_pool_demand: u64,
    pub prm: WcsphParams,
    pub d: Derived,
    pub(super) rho0: f64,
    pub(super) vx: CudaSlice<f64>,
    pub(super) vy: CudaSlice<f64>,
    pub(super) vz: CudaSlice<f64>,
    pub(super) rho: CudaSlice<f64>,
    pub(super) ax: CudaSlice<f64>,
    pub(super) ay: CudaSlice<f64>,
    pub(super) az: CudaSlice<f64>,
    pub(super) drho: CudaSlice<f64>,
    pub(super) max_u2: CudaSlice<u64>,
    pub(super) non_finite: CudaSlice<u32>,
    /// M1-017: first particle over the speed guard since the last readback: [id, step], 0xffffffff = none.
    pub(super) first_over: CudaSlice<u32>,
    /// The first exceeding particle (id, step) read at the guard readback that stopped the run.
    pub first_exceed: Option<(u32, u64)>,
    /// Per fluid particle: 1 once removed by the collector (M1-004), else 0. Removed particles are parked
    /// outside the neighbour grid and not advanced.
    pub(super) removed: CudaSlice<u32>,
    /// Optional planar collector (M1-004), tested after every step while `collector.active`.
    pub collector: Option<DeviceCollector>,
    /// Optional particle pool with emitters, drains and the per-step ledger (M1-011). When present the fluid
    /// slots [0, n_fluid) are the pool: emission runs before the neighbour rebuild, drain and ledger after the
    /// integrator (and after the collector).
    pub pool: Option<DevicePool>,
    /// Particle state in cell order (M1-115); present with `prm.reorder_every` and a pool.
    pub cell_order: Option<CellOrder>,
    /// Wall particle velocity (index j - n_fluid), group (0 stationary, 1 moving body), rest positions.
    pub(super) wvx: CudaSlice<f64>,
    pub(super) wvy: CudaSlice<f64>,
    pub(super) wvz: CudaSlice<f64>,
    pub(super) wall_group: CudaSlice<u32>,
    pub(super) wx0: CudaSlice<f64>,
    pub(super) wy0: CudaSlice<f64>,
    pub(super) wz0: CudaSlice<f64>,
    /// 12 * n_fluid per-fluid wall loads (written only when `record_loads`).
    pub(super) wall_load: CudaSlice<f64>,
    /// Bounded O(blocks) GPU reduction scratch for `wall_loads` / `wall_loads_by_body` (M1-115 Priority #3, Opt 3E).
    pub(super) wall_load_reduce: std::cell::RefCell<WallLoadReduceScratch>,
    /// Contiguous 24-word (192 B) packed guard/pool status buffer (M1-115 Priority #3, Opt 3E).
    pub(super) guard_status: CudaSlice<u64>,
    /// Walls without wall particles (M1-080).
    pub(super) wall_maps: Option<DeviceMaps>,
    /// Cell-sorted dyadic-cell float4 listless traversal state (M1-115 Tier-1 Step 2); None when `listless_float4` is false.
    pub(super) listless: Option<ListlessState>,
    /// True only for thin periodic-z `listless_float4` cases where `cell_z < cell_threshold`, so post-drift
    /// shifting re-sorts and re-packs at `x(t + dt)` instead of relying on the widened cell margin (M1-115 A112).
    pub(super) listless_rehash_before_shift: bool,
    /// Per-body split of the moving-body loads (M1-018); present with two or more bodies.
    pub(super) body_split: Option<BodySplit>,
    /// Wall normals into the fluid (current and rest; extrapolated mode, M1-056) and depths below the surface (extrapolated mode).
    pub(super) wnx: CudaSlice<f64>,
    pub(super) wny: CudaSlice<f64>,
    pub(super) wnz: CudaSlice<f64>,
    pub(super) wnx0: CudaSlice<f64>,
    pub(super) wny0: CudaSlice<f64>,
    pub(super) wnz0: CudaSlice<f64>,
    pub(super) wdepth: CudaSlice<f64>,
    /// Per-wall ghost velocity (Shepard mode).
    pub(super) gvx: CudaSlice<f64>,
    pub(super) gvy: CudaSlice<f64>,
    pub(super) gvz: CudaSlice<f64>,
    /// Prescribed wall-particle acceleration (group 1; zero for group 0).
    pub(super) wax: CudaSlice<f64>,
    pub(super) way: CudaSlice<f64>,
    pub(super) waz: CudaSlice<f64>,
    pub(super) f_ghost: CudaFunction,
    pub(super) f_rates: CudaFunction,
    pub(super) f_rates_bodies: CudaFunction,
    pub(super) f_density_rate: CudaFunction,
    pub(super) f_kick: CudaFunction,
    pub(super) f_reset: CudaFunction,
    pub(super) f_reset_two_sided: CudaFunction,
    pub(super) f_sum: CudaFunction,
    /// Kernel sum over rest of each liquid particle (used by density reset and pinch relief; one entry if off).
    pub(super) ksum: CudaSlice<f64>,
    /// True once `ksum` has been populated at least once (M1-121: guards airborne-droplet density relaxation).
    pub(super) ksum_valid: bool,
    /// M1-096: Marrone free-surface flags (one entry if density_reset_two_sided is off).
    pub(super) surface: CudaSlice<u32>,
    pub(super) f_surface: CudaFunction,
    pub(super) f_surface_map: CudaFunction,
    pub(super) f_int: CudaFunction,
    pub(super) f_int_exclude: CudaFunction,
    pub(super) f_reduce_loads_s1: CudaFunction,
    pub(super) f_reduce_loads_s2: CudaFunction,
    pub(super) f_pack_guard_status: CudaFunction,
    pub(super) f_kin: CudaFunction,
    pub(super) f_shift: CudaFunction,
    pub(super) f_apply_shift: CudaFunction,
    pub(super) f_wall_p: CudaFunction,
    /// Per-wall pressure (Adami mode, M1-016).
    pub(super) pw: CudaSlice<f64>,
    /// Prescribed motions of the moving wall groups: `bodies[k]` moves group k + 1 (empty: all walls
    /// stationary). M1-013: N bodies, one kinematics launch each over `body_spans[k]`.
    pub bodies: Vec<RotatingBody>,
    /// Wall index span [first, last + 1) holding each body's group (bounds the per-body launch; a case
    /// builder that appends bodies one after another makes the total work O(n_wall)).
    pub(super) body_spans: Vec<(u32, u32)>,
    /// Periodic length along z (0 = not periodic).
    pub period_z: f64,
    /// When true, the next steps write per-fluid wall loads for [`Solver::wall_loads`].
    pub record_loads: bool,
    /// Gravity vector [m/s²]; `from_particles` sets (0, 0, −prm.gravity_m_s2) (M1-001 convention),
    /// a case may point it elsewhere (M1-003 gear sump: −y).
    pub gravity: [f64; 3],
    pub steps_done: u64,
    pub time_s: f64,
    /// Base time and step for resumed runs whose step size changed (`--allow-other-cfl`).
    /// Zero for fresh or same-dt runs, preserving exact `steps_done as f64 * dt` arithmetic.
    pub time_offset_s: f64,
    pub step_offset: u64,
    /// Per-stage timers (M1-007); written into the run record's `performance` block by the run loops.
    pub timers: crate::timing::StepTimers,
    /// Set by the run loop to force a guard readback on the next step (e.g. a history sample); cleared by `step`.
    pub force_guard: bool,
    /// Max |u| over the steps up to the last guard readback since the one before (see [`Solver::step`]).
    pub(super) last_umax: f64,
}


impl Solver {
    /// Fill the tank on the device (M0-001 kernel), append wall particles, allocate all state.
    pub fn new(gpu: &Gpu, case: &TankCase, plan: &FillPlan, prm: WcsphParams) -> Result<Self, DynErr> {
        let d = derive(case, &prm)?;
        let fluid = gpu.fill(plan, case.spacing_m)?;
        let pos = gpu.read_back(&fluid)?;
        drop(fluid);
        let plan_m = |ext: f64| (ext / case.spacing_m * (1.0 + 1e-9)).floor() * case.spacing_m; // as wall_positions
        let walls = if prm.exact_wall_map { Vec::new() } else { wall_positions(case, prm.wall_layers) };
        let total = plan.count as u64 + walls.len() as u64;
        if total > case.max_particles.min(u32::MAX as u64) {
            return Err(format!("fluid + wall particles = {total} exceed max_particles = {}", case.max_particles).into());
        }
        let rho0 = case.density_kg_m3;
        let g = prm.gravity_m_s2;
        let rho_init: Vec<f64> = pos.iter().map(|x| {
            if prm.hydrostatic_init { eos_density(rho0 * g * (d.depth_m - x[2]), rho0, d.c0_m_s) } else { rho0 }
        }).collect();
        let groups = vec![0u32; walls.len()];
        if prm.wall_velocity == WallVelocity::Extrapolated {
            return Err("wcsph.wall_velocity = extrapolated needs wall normals; the tank walls provide none (use mirror)".into());
        }
        let geo = WallGeometry { groups, normals: vec![[0.0; 3]; walls.len()], depths: vec![0.0; walls.len()] };
        // M1-080: the side walls go on above the rim of the tank, where no liquid of this case comes.
        let maps = if prm.exact_wall_map {
            let space = crate::wall_map::WallShape::Outside { lo: [0.0; 3], hi: [plan_m(case.tank_length_x_m), plan_m(case.tank_width_y_m), f64::INFINITY] };
            crate::wall_map::build_maps_with_sparse(&[(0, space)], case.spacing_m, d.h_m, prm.viscosity_form, prm.wall_map_sparse)?
        } else { Vec::new() };
        Self::from_particles_with_maps(gpu, &pos, &rho_init, &walls, &geo, solver_domain(case, prm.wall_layers), 0.0, &[], rho0, d, prm, maps)
    }

    /// General constructor: fluid positions and initial density, wall particles with their group
    /// (0 = stationary, k >= 1 = moved by `bodies[k - 1]`), normals and depths, neighbour-grid domain and optional z period
    /// (`period_z` > 0: positions must lie in [domain.min z, + period_z)). Wall positions are the
    /// bodies' rest poses at t = 0.
    #[allow(clippy::too_many_arguments)]
    pub fn from_particles(gpu: &Gpu, fluid: &[[f64; 3]], rho_init: &[f64], walls: &[[f64; 3]], wg: &WallGeometry,
                          domain: Domain, period_z: f64, bodies: &[RotatingBody], rho0: f64, d: Derived,
                          prm: WcsphParams) -> Result<Self, DynErr> {
        Self::from_particles_with_maps(gpu, fluid, rho_init, walls, wg, domain, period_z, bodies, rho0, d, prm, Vec::new())
    }

    /// [`Solver::from_particles`] with the exact-wall maps of the case (M1-080): with [`WcsphParams::exact_wall_map`] there must be maps and no wall
    /// particle, without it no map. A case that cannot give maps is refused here.
    #[allow(clippy::too_many_arguments)]
    pub fn from_particles_with_maps(gpu: &Gpu, fluid: &[[f64; 3]], rho_init: &[f64], walls: &[[f64; 3]], wg: &WallGeometry,
                          domain: Domain, period_z: f64, bodies: &[RotatingBody], rho0: f64, d: Derived,
                          prm: WcsphParams, maps: Vec<WallMap>) -> Result<Self, DynErr> {
        validate_run_controls(&prm)?;
        if prm.exact_wall_map == maps.is_empty() {
            return Err(if maps.is_empty() { "wcsph.exact_wall_map: this case gives no wall map (it is there for the plain tank, the dam break, couette and scenes without gears)" } else { "wall maps need wcsph.exact_wall_map" }.into());
        }
        if prm.exact_wall_map {
            if !walls.is_empty() { return Err("wcsph.exact_wall_map takes the place of all wall particles; this case has both".into()); }
            for m in &maps {
                if m.group as usize > bodies.len() { return Err(format!("wall map of group {} needs a body (have {})", m.group, bodies.len()).into()); }
                if period_z > 0.0 && m.dims[2] != 1 { return Err("wcsph.exact_wall_map: along a periodic axis the walls must not change".into()); }
                if m.is_sparse() != prm.wall_map_sparse { return Err("wall map storage (dense vs sparse) does not match wcsph.wall_map_sparse".into()); }
                if (prm.viscosity_form == ViscosityForm::MonaghanCentral) != m.has_central() { return Err("wall map built for the other viscosity form (wall_map::build_maps_for)".into()); }
                if (2.0 * d.h_m - d.support_m).abs() > 1e-12 * d.h_m || (m.spacing - d.wall_volume_m3.cbrt()).abs() > 1e-9 * m.spacing { return Err("wall map of another spacing".into()); }
            }
        }
        let groups = &wg.groups[..];
        if rho_init.len() != fluid.len() || groups.len() != walls.len() || wg.normals.len() != walls.len() || wg.depths.len() != walls.len() {
            return Err("from_particles: rho_init/fluid or wall geometry/walls length mismatch".into());
        }
        if prm.wall_dissipation_normal_only && wg.normals.iter().any(|n| ((n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt() - 1.0).abs() > 1e-9) {
            return Err("wcsph.wall_dissipation_normal_only needs a unit normal at every wall particle; this case gives none".into());
        }
        for b in bodies { b.validate()?; }
        let body_spans = body_spans(groups, bodies.len())?;
        let n_fluid = u32::try_from(fluid.len())?;
        let mut pos = fluid.to_vec();
        pos.extend_from_slice(walls);
        let particles = gpu.upload(&pos)?;
        let n = particles.count;
        let use_listless = prm.use_fast_f32_wall_map();
        let (mut search, listless_rehash_before_shift) = if use_listless {
            let cell_threshold = d.support_m + 2.0 * prm.speed_guard_fraction * d.c0_m_s * d.dt_s;
            let cell_edge = crate::neighbours::dyadic_cell_f32(cell_threshold)?;
            let mut search = NeighbourSearch::new_listless(gpu, domain, d.support_m, cell_edge, prm.max_neighbours, n)?;
            if period_z > 0.0 { search.set_periodic_z(period_z)?; }
            let rehash = period_z > 0.0 && search.cell_z() < cell_threshold;
            (search, rehash)
        } else {
            let mut search = NeighbourSearch::with_layout(gpu, domain, d.support_m, prm.max_neighbours, n, prm.list_pool_entries())?;
            if period_z > 0.0 { search.set_periodic_z(period_z)?; }
            (search, false)
        };
        search.use_f32 = prm.precision == Precision::F32;
        search.defer_overflow_check = true; // enforced at every guard readback in `step`
        search.wall_lists = WallLists::FluidOnly(u32::try_from(fluid.len())?); // M1-014: wall kernels read fluid only
        search.update(gpu, &particles)?;
        search.check_overflow(gpu)?; // M1-010: the initial build is checked before any step runs (N > 1)
        // M1-022: kept apart from the step builds, which skip wall lists when no wall kernel reads them.
        let initial_pool_demand = search.pool_peak(gpu)?.0;
        search.reset_pool_peak(gpu)?;
        let mut timers = crate::timing::StepTimers::new(&gpu.ctx)?;
        timers.neighbour_lists = search.layout_report();
        let nf = fluid.len().max(1);
        let nw = walls.len().max(1);
        let s = &gpu.stream;
        let module = gpu.ctx.load_module(Ptx::from_src(WCSPH_PTX))?;
        let f32 = if prm.precision == Precision::F32 { "_f32" } else { "" };
        let surf_flags = if prm.density_reset_two_sided { nf } else { 1 };
        let rho = if !fluid.is_empty() { s.clone_htod(rho_init)? } else { s.alloc_zeros(1)? };
        let col = |k: usize| -> Vec<f64> { if walls.is_empty() { vec![0.0] } else { walls.iter().map(|p| p[k]).collect() } };
        let grp: Vec<u32> = if groups.is_empty() { vec![0] } else { groups.to_vec() };
        let ncol = |k: usize| -> Vec<f64> { if walls.is_empty() { vec![0.0] } else { wg.normals.iter().map(|p| p[k]).collect() } };
        let dep: Vec<f64> = if walls.is_empty() { vec![0.0] } else { wg.depths.clone() };
        Ok(Self {
            particles, n_fluid, search, d, rho0,
            vx: s.alloc_zeros(nf)?, vy: s.alloc_zeros(nf)?, vz: s.alloc_zeros(nf)?, rho,
            ax: s.alloc_zeros(nf)?, ay: s.alloc_zeros(nf)?, az: s.alloc_zeros(nf)?, drho: s.alloc_zeros(nf)?,
            max_u2: s.alloc_zeros(1)?, non_finite: s.alloc_zeros(1)?,
            first_over: s.clone_htod(&[u32::MAX, u32::MAX])?, first_exceed: None, removed: s.alloc_zeros(nf)?, collector: None, pool: None, cell_order: None,
            wvx: s.alloc_zeros(nw)?, wvy: s.alloc_zeros(nw)?, wvz: s.alloc_zeros(nw)?, wall_group: s.clone_htod(&grp)?,
            wx0: s.clone_htod(&col(0))?, wy0: s.clone_htod(&col(1))?, wz0: s.clone_htod(&col(2))?,
            wall_load: s.alloc_zeros(12 * nf)?,
            wall_load_reduce: {
                let n_blocks = n_fluid.div_ceil(BLOCK_SIZE).clamp(1, WALL_LOAD_REDUCE_MAX_BLOCKS);
                let n_slots = 2 + if bodies.len() > 1 { bodies.len() } else { 0 };
                std::cell::RefCell::new(WallLoadReduceScratch {
                    partial: s.alloc_zeros(n_blocks as usize * n_slots * 6)?,
                    out: s.alloc_zeros(n_slots * 6)?,
                    n_blocks,
                })
            },
            guard_status: s.alloc_zeros(GUARD_STATUS_WORDS)?,
            wall_maps: if maps.is_empty() { None } else { Some(DeviceMaps::new(gpu, maps, nf, bodies.len() + 1, &prm)?) },
            listless: if use_listless { Some(ListlessState::new(gpu, nf, &prm)?) } else { None },
            listless_rehash_before_shift,
            body_split: if bodies.len() > 1 {
                Some(BodySplit { owner: s.alloc_zeros(nf)?, count: s.alloc_zeros(1)?, key: s.alloc_zeros(2 * SHARED_CAP0)?,
                    load: s.alloc_zeros(6 * SHARED_CAP0)?, cap: SHARED_CAP0, used: 0 })
            } else { None },
            wnx: s.clone_htod(&ncol(0))?, wny: s.clone_htod(&ncol(1))?, wnz: s.clone_htod(&ncol(2))?,
            wnx0: s.clone_htod(&ncol(0))?, wny0: s.clone_htod(&ncol(1))?, wnz0: s.clone_htod(&ncol(2))?, wdepth: s.clone_htod(&dep)?,
            gvx: s.alloc_zeros(nw)?, gvy: s.alloc_zeros(nw)?, gvz: s.alloc_zeros(nw)?,
            wax: s.alloc_zeros(nw)?, way: s.alloc_zeros(nw)?, waz: s.alloc_zeros(nw)?,
            f_ghost: module.load_function("ps_wall_ghost_velocity")?,
            f_rates: module.load_function(&format!("ps_wcsph_rates{f32}"))?,
            f_rates_bodies: module.load_function(&format!("ps_wcsph_rates_bodies{f32}"))?,
            f_density_rate: module.load_function(&format!("ps_wcsph_density_rate{f32}"))?,
            f_kick: module.load_function("ps_wcsph_kick")?,
            f_reset: module.load_function(match prm.precision { Precision::F64 => "ps_density_reset", Precision::F32 => "ps_density_reset_f32" })?,
            f_reset_two_sided: module.load_function("ps_density_reset_two_sided")?,
            f_sum: module.load_function(match prm.precision { Precision::F64 => "ps_kernel_sum", Precision::F32 => "ps_kernel_sum_f32" })?,
            ksum: s.alloc_zeros(if prm.density_reset_two_sided || prm.wall_map_pinch_relief || prm.wall_map_ksum_splash_gate || (prm.exact_wall_map && prm.density_reset_interval_steps > 0) { nf } else { 1 })?,
            ksum_valid: false,
            surface: s.alloc_zeros(surf_flags)?,
            f_surface: module.load_function(&format!("ps_surface_flags{f32}"))?,
            f_surface_map: module.load_function(&format!("ps_surface_flags_map{f32}"))?,
            f_int: module.load_function("ps_wcsph_integrate")?,
            f_int_exclude: module.load_function("ps_wcsph_integrate_exclude")?,
            f_reduce_loads_s1: module.load_function("ps_reduce_wall_loads_stage1")?,
            f_reduce_loads_s2: module.load_function("ps_reduce_wall_loads_stage2")?,
            f_pack_guard_status: module.load_function("ps_pack_guard_status")?,
            f_kin: module.load_function("ps_wall_kinematics")?,
            f_shift: module.load_function(match (prm.exact_wall_map, prm.precision == Precision::F32) {
                (true, false) => "ps_particle_shift_map",
                (false, false) => "ps_particle_shift",
                (true, true) => "ps_particle_shift_map_f32",
                (false, true) => "ps_particle_shift_f32",
            })?,
            f_apply_shift: module.load_function("ps_apply_shift")?,
            f_wall_p: module.load_function("ps_wall_pressure")?, pw: s.alloc_zeros(nw)?,
            gravity: [0.0, 0.0, -prm.gravity_m_s2],
            bodies: bodies.to_vec(), body_spans, period_z, record_loads: false,
            prm, initial_pool_demand, steps_done: 0, time_s: 0.0, time_offset_s: 0.0, step_offset: 0,
            timers, force_guard: false, last_umax: 0.0,
        })
    }

    /// Attach a planar collector (inactive until `collector.active` is set). Captured particles are parked
    /// at x = domain max x + 1 m + i · 10 · support, outside the neighbour grid.
    pub fn attach_collector(&mut self, gpu: &Gpu, c: Collector, domain_max_x: f64) -> Result<(), DynErr> {
        // It keeps the step start and the parking place by slot, and they are not moved.
        if self.prm.reorder_every > 0 { return Err("wcsph.reorder_every does not go with a collector".into()); }
        self.collector = Some(DeviceCollector::new(gpu, c, self.n_fluid, domain_max_x + 1.0, 10.0 * self.d.support_m)?);
        Ok(())
    }

    /// Attach a particle pool (M1-011): the fluid slots become pool slots with the layout's removal flags (the
    /// caller placed inactive slots at their parking positions) and ids.
    pub fn attach_pool(&mut self, gpu: &Gpu, layout: &PoolLayout, mut pool: DevicePool) -> Result<(), DynErr> {
        if layout.removed.len() != self.n_fluid as usize || pool.capacity != self.n_fluid {
            return Err(format!("pool capacity {} must equal the solver's fluid slots {}", pool.capacity, self.n_fluid).into());
        }
        if self.n_fluid > 0 { gpu.stream.memcpy_htod(&layout.removed, &mut self.removed)?; }
        if self.prm.particle_shifting > 0.0 { pool.reserve_step_start(gpu)?; }
        if self.prm.reorder_every > 0 { self.cell_order = Some(CellOrder::new(gpu, self.particles.count, self.n_fluid)?); }
        self.pool = Some(pool);
        Ok(())
    }

    /// Particle ids of the fluid slots and their removal flags (pool runs; verification and frames).
    #[allow(clippy::type_complexity)] // public API returning optional (particle_ids, removed_flags)
    pub fn pool_ids(&self, gpu: &Gpu) -> Result<Option<(Vec<u64>, Vec<u32>)>, DynErr> {
        let Some(p) = &self.pool else { return Ok(None) };
        Ok(Some((gpu.stream.clone_dtoh(&p.ids)?, self.removed_flags(gpu)?)))
    }

    /// Active-particle counts in the pool's gauge boxes.
    pub fn gauge_counts(&mut self, gpu: &Gpu) -> Result<Vec<u64>, DynErr> {
        let p = self.pool.as_mut().ok_or("no pool attached")?;
        let q = &self.particles;
        p.gauge_counts(gpu, &q.x, &q.y, &q.z, &self.removed)
    }

    /// Ledger state of the pool (uses cached batched guard readback when on the same step, else one small readback).
    pub fn ledger(&self, gpu: &Gpu) -> Result<crate::pool::LedgerState, DynErr> {
        let p = self.pool.as_ref().ok_or("no pool attached")?;
        if let Some(cached) = p.cached_ledger(self.steps_done) {
            return Ok(cached);
        }
        p.ledger(gpu, self.collector.as_ref().map(|c| &c.captured))
    }

    /// Removal flags of the fluid particles (1 = removed by the collector).
    pub fn removed_flags(&self, gpu: &Gpu) -> Result<Vec<u32>, DynErr> {
        let mut v = gpu.stream.clone_dtoh(&self.removed)?;
        v.truncate(self.n_fluid as usize);
        Ok(v)
    }

    /// Number of wall particles (all groups).
    pub fn n_wall(&self) -> u32 { self.particles.count - self.n_fluid }

    /// Deterministic 2-stage GPU reduction of `wall_load` (+ optional `body_split`) downloading `<= 240 B` D2H.
    fn reduce_wall_loads_gpu(&self, gpu: &Gpu, with_body_split: bool) -> Result<Vec<f64>, DynErr> {
        let n_bodies_split: u32 = if with_body_split && self.body_split.is_some() {
            u32::try_from(self.bodies.len())?
        } else {
            0
        };
        let n_slots = 2 + n_bodies_split as usize;
        if self.n_fluid == 0 {
            return Ok(vec![0.0; n_slots * 6]);
        }
        let s = &gpu.stream;
        let mut scratch = self.wall_load_reduce.borrow_mut();
        let WallLoadReduceScratch { partial, out, n_blocks } = &mut *scratch;
        let n_blocks = *n_blocks;
        let null: u64 = 0;
        let cfg_s1 = LaunchConfig { grid_dim: (n_blocks, 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 };
        let cfg_s2 = LaunchConfig { grid_dim: (1, 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 };
        let has_split = with_body_split && self.body_split.is_some();
        let zero_shared: u32 = 0;
        // SAFETY: argument order/types match ps_reduce_wall_loads_stage1/stage2; partial holds >= n_blocks * n_slots * 6,
        // out holds >= n_slots * 6, wall_load holds 12 * n_fluid, owner holds n_fluid. Shared-contact records
        // (`body_split.used > 0`) are summed deterministically after host sorting in `wall_loads_by_body`.
        unsafe {
            let mut b1 = s.launch_builder(&self.f_reduce_loads_s1);
            b1.arg(&self.wall_load);
            if has_split {
                let split = self.body_split.as_ref().expect("body_split");
                b1.arg(&split.owner);
            } else {
                b1.arg(&null);
            }
            b1.arg(&self.n_fluid).arg(&n_bodies_split).arg(&mut *partial);
            b1.launch(cfg_s1)?;

            let mut b2 = s.launch_builder(&self.f_reduce_loads_s2);
            b2.arg(&*partial).arg(&n_blocks).arg(&n_bodies_split);
            b2.arg(&null).arg(&null).arg(&zero_shared).arg(&mut *out);
            b2.launch(cfg_s2)?;
        }
        Ok(s.clone_dtoh(&out.slice(..n_slots * 6))?)
    }

    /// Fluid loads of the last step taken with `record_loads` set: [stationary, all moving bodies together].
    pub fn wall_loads(&self, gpu: &Gpu) -> Result<[WallLoad; 2], DynErr> {
        let out = self.reduce_wall_loads_gpu(gpu, false)?;
        let slot = |k: usize| WallLoad {
            force_n: [out[6 * k], out[6 * k + 1], out[6 * k + 2]],
            moment_origin_nm: [out[6 * k + 3], out[6 * k + 4], out[6 * k + 5]],
        };
        let mut l = [slot(0), slot(1)];
        for (g, f) in self.guard_loads(gpu)?.iter().enumerate() { add_load(&mut l[g.min(1)], f); }
        Ok(l)
    }

    /// As [`Solver::wall_loads`], plus the load on each moving body (M1-018). Production caller: `scene::run`.
    /// With one body its load is the moving total; with more the bodies add up to it to summation round-off.
    pub fn wall_loads_by_body(&self, gpu: &Gpu) -> Result<BodyLoads, DynErr> {
        let out = self.reduce_wall_loads_gpu(gpu, self.body_split.is_some())?;
        let slot = |k: usize| WallLoad {
            force_n: [out[6 * k], out[6 * k + 1], out[6 * k + 2]],
            moment_origin_nm: [out[6 * k + 3], out[6 * k + 4], out[6 * k + 5]],
        };
        let mut stationary = slot(0);
        let mut moving_total = slot(1);
        let mut bodies = if self.body_split.is_some() {
            (0..self.bodies.len()).map(|b| slot(2 + b)).collect()
        } else {
            vec![moving_total; self.bodies.len()]
        };
        if let Some(b) = self.body_split.as_ref().filter(|b| b.used > 0) {
            let key = gpu.stream.clone_dtoh(&b.key.slice(..2 * b.used))?;
            let load = gpu.stream.clone_dtoh(&b.load.slice(..6 * b.used))?;
            let mut order: Vec<usize> = (0..b.used).collect();
            order.sort_unstable_by_key(|&r| (key[2 * r], key[2 * r + 1]));
            for r in order {
                let target = &mut bodies[key[2 * r + 1] as usize - 1];
                for q in 0..3 {
                    target.force_n[q] += load[6 * r + q];
                    target.moment_origin_nm[q] += load[6 * r + 3 + q];
                }
            }
        }
        for (g, f) in self.guard_loads(gpu)?.iter().enumerate() {
            if g == 0 { add_load(&mut stationary, f); } else { add_load(&mut moving_total, f); add_load(&mut bodies[g - 1], f); }
        }
        Ok(BodyLoads { stationary, moving_total, bodies })
    }

    /// Force and moment of the guard (M1-087) in the last step, per wall group; empty without it.
    fn guard_loads(&self, gpu: &Gpu) -> Result<Vec<WallLoad>, DynErr> {
        let Some(g) = self.wall_maps.as_ref().and_then(|m| m.guard.as_ref()) else { return Ok(Vec::new()) };
        Ok(gpu.stream.clone_dtoh(&g.now)?.as_chunks::<6>().0.iter().map(|q| WallLoad { force_n: [q[0], q[1], q[2]], moment_origin_nm: [q[3], q[4], q[5]] }).collect())
    }

    /// (particle, body) records of fluid particles loading several bodies in the last load step, and the list's
    /// capacity (None: fewer than two bodies). Production caller: `scene::run`, for the record.
    pub fn shared_contacts(&self) -> Option<(usize, usize)> { self.body_split.as_ref().map(|b| (b.used, b.cap)) }

    /// Velocity factor for the step starting at `self.time_s` (1.0 = relaxation off).
    pub fn damping_factor(&self) -> f64 {
        if self.prm.damping_time_s > 0.0 && self.time_s < self.prm.damping_end_s {
            (-self.d.dt_s / self.prm.damping_time_s).exp()
        } else {
            1.0
        }
    }

    /// Whether the step about to run reads the guard back: every `guard_interval_steps`, when loads are
    /// recorded or `force_guard` is set, and on the case's last step.
    pub fn guard_due(&self) -> bool {
        let k = self.steps_done + 1;
        self.force_guard || self.record_loads || k.is_multiple_of(self.prm.guard_interval_steps as u64) || k >= self.d.steps
    }

    /// Advance one step: moving-wall kinematics at the step start time t (pose and velocity of each
    /// moving wall group), neighbour rebuild on the live buffers, density reset if due ([`density_reset_due`]),
    /// rates, kick-drift (with
    /// `density_rate_from_new_velocity`: rates, kick, density rate again, density and drift). Returns max |u| over the fluid
    /// across the steps since the previous guard readback, read on the steps where [`Solver::guard_due`]
    /// holds; on other steps it returns the value of the last readback. With `guard_interval_steps` = 1 this is
    /// max |u| after every step (the earlier behaviour). Neighbour overflow, non-finite state and
    /// max |u| > 0.1 c0 are errors when read back (at most `guard_interval_steps` - 1 steps late). With a pool that takes runaways out
    /// (M1-081) the last one is replaced: they leave in their step, and more than 1 % of the initial oil is the error.
    pub fn step(&mut self, gpu: &Gpu) -> Result<f64, DynErr> {
        let n = self.n_fluid;
        if n == 0 { return Ok(0.0); }
        let s = gpu.stream.clone();
        let nw = self.n_wall();
        let guard = self.guard_due();
        self.force_guard = false;
        let reset = density_reset_due(self.prm.density_reset_interval_steps, self.steps_done);
        cell_order::check(self.prm.reorder_every, self.cell_order.is_some())?;
        let look = cell_order::look_due(self.prm.reorder_every, self.cell_order.as_ref().and_then(|c| c.last), self.steps_done);
        self.timers.begin(&s, guard, reset || look)?;
        for (bi, b) in self.bodies.iter().enumerate() {
            let (k0, k1) = self.body_spans[bi];
            if k1 <= k0 { continue; }
            let group = bi as u32 + 1;
            let t = self.time_s;
            let r = b.rotation_matrix(t);
            let o = b.origin_m;
            let w = b.angular_velocity(t);
            let al = b.angular_acceleration(t);
            let p = &mut self.particles;
            // SAFETY: argument order/types match ps_wall_kinematics; wall buffers hold n_wall entries,
            // positions hold n_fluid + n_wall; [k0, k1) lies within [0, n_wall).
            unsafe {
                let mut k = s.launch_builder(&self.f_kin);
                k.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.wvx).arg(&mut self.wvy).arg(&mut self.wvz)
                    .arg(&self.wx0).arg(&self.wy0).arg(&self.wz0).arg(&self.wall_group)
                    .arg(&mut self.wnx).arg(&mut self.wny).arg(&mut self.wnz).arg(&self.wnx0).arg(&self.wny0).arg(&self.wnz0)
                    .arg(&n).arg(&k0).arg(&k1).arg(&group);
                for row in &r { for v in row { k.arg(v); } }
                k.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&w[0]).arg(&w[1]).arg(&w[2])
                    .arg(&al[0]).arg(&al[1]).arg(&al[2]).arg(&mut self.wax).arg(&mut self.way).arg(&mut self.waz);
                k.launch(cfg(k1 - k0))?;
            }
        }
        if let Some(pool) = self.pool.as_mut() {
            let p = &mut self.particles;
            pool.emit(gpu, self.time_s, self.d.dt_s, &mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.rho, &mut self.removed)?;
        }
        self.timers.mark(&s, Stage::WallKinematics)?;
        // M1-014: wall lists only when a wall kernel (Shepard ghost velocity, Adami pressure) reads them this step.
        let wall_kernels = nw > 0 && (self.prm.wall_velocity == WallVelocity::Shepard || self.prm.wall_pressure == WallPressure::Adami);
        self.search.wall_lists = if wall_kernels { WallLists::FluidOnly(n) } else { WallLists::Skip(n) };
        self.search.build_time_s = self.time_s;
        self.search.sort_timed(gpu, &self.particles, Some(&mut self.timers))?;
        if look {
            let lost = self.cell_order.as_mut().map_or(Ok(false), |c| c.look(gpu, &self.search, n, &self.removed, self.steps_done))?;
            if lost {
                self.launch_cell_order(gpu)?;
                if let Some(ll) = self.listless.as_mut() {
                    ll.balsara_valid = false;
                }
            }
            self.timers.mark(&s, Stage::CellOrder)?;
        }
        self.search.list_timed(gpu, &self.particles, Some(&mut self.timers))?;
        self.launch_listless_bounds_and_pack(gpu, true)?;
        let c0 = self.d.c0_m_s;
        let (dt, damp) = (self.d.dt_s, self.damping_factor());
        // M1-064: on the new lists and before anything reads the density, so forces, loads and both rates of this step see the reset.
        if reset {
            self.launch_density_reset(gpu)?;
            self.launch_listless_update_rho(gpu)?;
            self.timers.mark(&s, Stage::DensityReset)?;
        }
        if (self.prm.wall_map_pinch_relief || self.prm.wall_map_ksum_splash_gate) && !reset && (!self.ksum_valid || self.steps_done.is_multiple_of(10)) {
            self.launch_lattice_sum_with_lat(gpu, false, false)?;
        }
        self.launch_ghost_velocity(gpu)?;
        if self.prm.wall_pressure == WallPressure::Adami && nw > 0 { self.launch_wall_pressure(gpu)?; }
        let collect = self.collector.as_ref().is_some_and(|c| c.active);
        if collect {
            let c = self.collector.as_mut().expect("collector");
            let p = &self.particles;
            let k = n as usize;
            s.memcpy_dtod(&p.x.slice(..k), &mut c.px.slice_mut(..k))?;
            s.memcpy_dtod(&p.y.slice(..k), &mut c.py.slice_mut(..k))?;
            s.memcpy_dtod(&p.z.slice(..k), &mut c.pz.slice_mut(..k))?;
        }
        if self.prm.particle_shifting > 0.0 {
            if let Some(pool) = self.pool.as_mut() {
                if !pool.is_step_start_saved() {
                    pool.save_step_start(gpu, &self.particles.x, &self.particles.y, &self.particles.z)?;
                }
            }
        }
        self.timers.mark(&s, Stage::RateInputs)?;
        self.launch_rates(gpu)?;
        // M1-060: kick first, then the density rate from the new velocity (and the ghost velocities that follow from it).
        let new_order = self.prm.density_rate_from_new_velocity;
        if new_order {
            if self.listless.is_some() {
                self.launch_listless_kick_and_update_vel(gpu, dt, damp)?;
            } else {
                // SAFETY: argument order/types match ps_wcsph_kick; all buffers hold >= n_fluid entries.
                unsafe {
                    let mut b = s.launch_builder(&self.f_kick);
                    b.arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&n).arg(&dt).arg(&damp).arg(&self.removed);
                    b.launch(cfg(n))?;
                }
            }
            self.timers.mark(&s, Stage::Kick)?;
            self.launch_ghost_velocity(gpu)?;
            self.launch_rates_once(gpu, RatesPass::DensityRate)?;
            self.timers.mark(&s, Stage::SecondDensityRate)?;
            self.launch_map_rates(gpu, RatesPass::DensityRate)?;
        }
        let kicked: i32 = new_order.into();
        let pinch_relax_alpha = if self.prm.wall_map_pinch_relief && self.ksum_valid {
            (dt * c0 / self.d.h_m).min(0.1)
        } else {
            0.0
        };
        let p = &mut self.particles;
        let u2_limit = (self.prm.speed_guard_fraction * c0).powi(2);
        let step_u64 = self.steps_done + 1;
        let step_no = step_u64.min(u32::MAX as u64 - 1) as u32;
        let excludes = self.pool.as_ref().is_some_and(|pool| pool.excludes());
        if excludes {
            let pool = self.pool.as_mut().expect("pool");
            let (ids, pk, log, rows, cnt) = pool.exclude_args_mut().expect("exclude args");
            // SAFETY: argument order/types match ps_wcsph_integrate_exclude; fluid/pool buffers hold >= n_fluid entries.
            unsafe {
                let mut b = s.launch_builder(&self.f_int_exclude);
                b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                    .arg(&mut self.rho).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&self.drho)
                    .arg(&n).arg(&dt).arg(&damp).arg(&self.period_z).arg(&mut self.max_u2).arg(&mut self.non_finite).arg(&mut self.removed)
                    .arg(&u2_limit).arg(&kicked)
                    .arg(&self.ksum).arg(&pinch_relax_alpha).arg(&self.rho0)
                    .arg(ids).arg(&step_u64)
                    .arg(&pk.x0).arg(&pk.dx).arg(&pk.y0).arg(&pk.z0).arg(&pk.cell).arg(&pk.ny).arg(&pk.nz)
                    .arg(log).arg(&rows).arg(cnt);
                b.launch(cfg(n))?;
            }
        } else {
            // SAFETY: argument order/types match ps_wcsph_integrate; fluid buffers hold >= n_fluid entries, first_over 2.
            unsafe {
                let mut b = s.launch_builder(&self.f_int);
                b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                    .arg(&mut self.rho).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&self.drho)
                    .arg(&n).arg(&dt).arg(&damp).arg(&self.period_z).arg(&mut self.max_u2).arg(&mut self.non_finite).arg(&mut self.removed)
                    .arg(&u2_limit).arg(&step_no).arg(&mut self.first_over).arg(&kicked)
                    .arg(&self.ksum).arg(&pinch_relax_alpha).arg(&self.rho0);
                b.launch(cfg(n))?;
            }
        }
        self.timers.mark(&s, Stage::Integrate)?;
        if self.prm.particle_shifting > 0.0
            && (self.steps_done + 1).is_multiple_of(self.prm.shift_interval_steps as u64)
        {
            if self.listless_rehash_before_shift {
                self.search.sort_timed(gpu, &self.particles, None)?;
                self.launch_listless_bounds_and_pack(gpu, false)?;
            } else {
                self.launch_listless_repack_pos(gpu)?;
            }
            let applied = self.launch_shift(gpu, true)?;
            if !applied {
                let p = &mut self.particles;
                // SAFETY: argument order/types match ps_apply_shift; shift buffers (ax/ay/az) hold n_fluid entries.
                unsafe {
                    let mut b = s.launch_builder(&self.f_apply_shift);
                    b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&self.ax).arg(&self.ay).arg(&self.az).arg(&n).arg(&self.period_z);
                    b.launch(cfg(n))?;
                }
                self.timers.mark(&s, Stage::Shift)?;
            }
        }
        self.launch_map_guard(gpu)?;
        let p = &mut self.particles;
        if collect {
            let c = self.collector.as_mut().expect("collector");
            c.capture(gpu, &mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.removed, n)?;
        }
        if let Some(pool) = self.pool.as_mut() {
            let cap = self.collector.as_ref().map(|c| &c.captured);
            pool.drain_and_ledger(gpu, dt, &mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.removed, cap)?;
        }
        self.timers.mark(&s, Stage::Collector)?;
        self.timers.end();
        self.steps_done += 1;
        self.time_s = self.time_offset_s + (self.steps_done - self.step_offset) as f64 * dt;
        if !guard { return Ok(self.last_umax); }
        // Guard readback: pack non_finite, max_u2, optional pool cnt/led/captured, and first_over into 192 B
        // and reset non_finite, max_u2, and (when !excludes) first_over on GPU in a single 1-thread launch.
        let t_guard = std::time::Instant::now();
        let null: u64 = 0;
        let reset_first_over: i32 = (!excludes).into();
        // SAFETY: argument order/types match ps_pack_guard_status; guard_status holds 24 u64 words.
        unsafe {
            let mut b = s.launch_builder(&self.f_pack_guard_status);
            b.arg(&mut self.non_finite).arg(&mut self.max_u2);
            if let Some(pool) = self.pool.as_ref() {
                let (cnt, led) = pool.status_slices();
                b.arg(cnt).arg(led);
            } else {
                b.arg(&null).arg(&null);
            }
            if let Some(c) = self.collector.as_ref() {
                b.arg(&c.captured);
            } else {
                b.arg(&null);
            }
            if !excludes {
                b.arg(&mut self.first_over);
            } else {
                b.arg(&null);
            }
            b.arg(&reset_first_over).arg(&mut self.guard_status);
            b.launch(cfg(1))?;
        }
        let gs = s.clone_dtoh(&self.guard_status)?;
        let bad = gs[0] as u32;
        let umax = f64::from_bits(gs[1]).sqrt();
        if let Some(pool) = self.pool.as_mut() {
            let cached = crate::pool::DevicePool::decode_ledger(&gs[2..10], &gs[10..20], gs[20]);
            pool.cache_ledger(self.steps_done, cached);
        }
        let overflow = self.search.check_overflow(gpu);
        if let Some(entries) = self.search.pool_entries() {
            let (max_step_demand, max_step_time_s) = self.search.pool_peak(gpu)?;
            self.timers.neighbour_pool = Some(crate::timing::NeighbourPoolUse { entries, used_at_readbacks: self.search.pool_used,
                initial_demand: self.initial_pool_demand, max_step_demand, max_step_time_s, longest_list: self.search.longest_list });
        }
        self.timers.guard_readback_s += t_guard.elapsed().as_secs_f64();
        self.timers.guard_readbacks += 1;
        self.timers.collect()?;
        self.last_umax = umax;
        overflow?;
        if bad > 0 {
            return Err(format!("{bad} fluid particles became non-finite at step {}", self.steps_done).into());
        }
        let fr = self.prm.speed_guard_fraction;
        // M1-081: where runaways are taken out, the run goes on until too much oil is gone. `umax` contains their last speed.
        if let Some(pool) = self.pool.as_ref().filter(|_| excludes) {
            let (gone, n0) = (gs[2 + 5], pool.initial);
            if crate::pool::too_much_excluded(gone, n0) {
                return Err(format!("run failed at step {}: {gone} of {n0} oil particles passed the speed limit {fr} c0 = {} m/s and were taken out, {:.3} %, above {} % of the initial oil",
                    self.steps_done, fr * c0, 100.0 * gone as f64 / n0 as f64, crate::pool::EXCLUDED_LIMIT_PERCENT).into());
            }
        }
        if !excludes && umax > fr * c0 {
            let fo0 = gs[21] as u32;
            let fo1 = gs[22] as u32;
            self.first_exceed = (fo0 != u32::MAX).then_some((fo0, fo1 as u64));
            let first = self.first_exceed.map(|(i, k)| format!("; first exceeding particle {i} at step {k}")).unwrap_or_default();
            return Err(format!("max |u| = {umax} m/s exceeds {fr} c0 = {} m/s at step {}{first}: sound speed assumption broken", fr * c0, self.steps_done).into());
        }
        Ok(umax)
    }


    /// What the guard did since the start, per wall group; None without it. The device adds in any order, so the last digits may differ between equal runs.
    /// Production caller: [`Solver::wall_map_guard_report`].
    pub fn guard_totals(&self, gpu: &Gpu) -> Result<Option<Vec<GuardTotals>>, DynErr> {
        let Some(g) = self.wall_maps.as_ref().and_then(|m| m.guard.as_ref()) else { return Ok(None) };
        Ok(Some(gpu.stream.clone_dtoh(&g.totals)?.as_chunks::<9>().0.iter().map(|q| GuardTotals { uses: q[0] as u64, impulse_n_s: [q[1], q[2], q[3]],
            moment_origin_nm_s: [q[4], q[5], q[6]], energy_j: q[7], moved_m: q[8] }).collect()))
    }

    /// Sums of the guard and its uses per particle in one list, for a saved state; None without it. Production caller: `scene::run_with`.
    pub fn guard_state(&self, gpu: &Gpu) -> Result<Option<Vec<f64>>, DynErr> {
        let Some(g) = self.wall_maps.as_ref().and_then(|m| m.guard.as_ref()) else { return Ok(None) };
        let mut v = gpu.stream.clone_dtoh(&g.totals)?;
        v.extend(gpu.stream.clone_dtoh(&g.touched)?.into_iter().map(f64::from));
        Ok(Some(v))
    }

    /// Put back what [`Solver::guard_state`] gave. Production caller: `scene::run_with`.
    pub fn restore_guard(&mut self, gpu: &Gpu, state: &[f64]) -> Result<(), DynErr> {
        match self.wall_maps.as_mut().and_then(|m| m.guard.as_mut()) {
            Some(g) if state.len() == g.totals.len() + g.touched.len() => {
                let (sums, uses) = state.split_at(g.totals.len());
                gpu.stream.memcpy_htod(sums, &mut g.totals)?;
                Ok(gpu.stream.memcpy_htod(&uses.iter().map(|v| *v as u32).collect::<Vec<_>>(), &mut g.touched)?)
            }
            _ => Err("saved state: sums of the guard at the wall map do not fit the case".into()),
        }
    }

    /// The guard's block of a run record (M1-087); None without it. Production callers: the run records of scene, couette, dam break and tank.
    pub fn wall_map_guard_report(&self, gpu: &Gpu) -> Result<Option<serde_json::Value>, DynErr> {
        let Some(t) = self.guard_totals(gpu)? else { return Ok(None) };
        let g = self.wall_maps.as_ref().and_then(|m| m.guard.as_ref()).expect("guard");
        let touched = gpu.stream.clone_dtoh(&g.touched)?;
        let uses: u64 = t.iter().map(|q| q.uses).sum();
        Ok(Some(serde_json::json!({
            "definition": "after each step liquid behind the surface of the wall map goes back onto it and loses the part of its velocity relative to the wall that points into it; sums since the start, per wall group (0 = not moving); the force and moment of a step are in the wall loads of that step",
            "totals": t, "uses": uses, "uses_per_step": uses as f64 / self.steps_done.max(1) as f64,
            "share_of_liquid_per_step": uses as f64 / (self.steps_done.max(1) as f64 * self.n_fluid.max(1) as f64),
            "liquid_particles_ever_put_back": touched.iter().take(self.n_fluid as usize).filter(|v| **v > 0).count(),
            "most_uses_of_one_particle": touched.iter().max()})))
    }


    /// The exact-wall maps of this run for its record (M1-080); None without the option. Production callers: the run records of scene, couette, dam break and tank.
    pub fn wall_map_report(&self) -> Option<serde_json::Value> {
        let mut v = self.wall_map_sizes()?;
        let use_half = self.prm.use_fast_f32_wall_map();
        if self.prm.wall_map_sparse {
            let m = self.wall_maps.as_ref()?;
            let mut total_data = 0u64;
            let mut total_table = 0u64;
            let mut total_dense_eq = 0u64;
            for (k, entry) in v["maps"].as_array_mut()?.iter_mut().enumerate() {
                let meta = m.maps[k].sparse_meta.expect("sparse_meta");
                let data_bytes = m.data[k].bytes();
                let table_bytes = meta.table_bytes;
                let dense_eq_bytes = m.maps[k].dims.iter().map(|d| *d as u64).product::<u64>()
                    * crate::wall_map::FIELDS as u64
                    * if use_half { 2 } else { 4 };
                let total = data_bytes + table_bytes;
                total_data += data_bytes;
                total_table += table_bytes;
                total_dense_eq += dense_eq_bytes;
                entry["bytes"] = total.into();
                entry["sparse"] = serde_json::json!({
                    "brick_edge": crate::wall_map::sparse::BRICK_EDGE,
                    "brick_dims": meta.brick_dims,
                    "allocated_bricks": meta.allocated_bricks,
                    "active_bricks": meta.active_bricks,
                    "total_bricks": meta.total_bricks,
                    "table_bytes": table_bytes,
                    "data_bytes": data_bytes,
                    "dense_equivalent_bytes": dense_eq_bytes,
                    "compression_ratio": if total > 0 { dense_eq_bytes as f64 / total as f64 } else { 1.0 },
                });
            }
            let total_sparse = total_data + total_table;
            v["bytes"] = total_sparse.into();
            v["sparse"] = serde_json::json!({
                "brick_edge": crate::wall_map::sparse::BRICK_EDGE,
                "table_bytes": total_table,
                "data_bytes": total_data,
                "dense_equivalent_bytes": total_dense_eq,
                "compression_ratio": if total_sparse > 0 { total_dense_eq as f64 / total_sparse as f64 } else { 1.0 },
                "bound_bricks_per_body": crate::wall_map::sparse::MAX_SPARSE_BRICKS,
            });
            if use_half {
                v["stored_as"] = "IEEE half floats, rounded to nearest even (M1-115)".into();
            }
            return Some(v);
        }
        if use_half { // the bytes that lie on the device
            let bytes: Vec<u64> = self.wall_maps.as_ref()?.data.iter().map(MapData::bytes).collect();
            for (map, b) in v["maps"].as_array_mut()?.iter_mut().zip(&bytes) { map["bytes"] = (*b).into(); }
            v["bytes"] = bytes.iter().sum::<u64>().into();
            v["stored_as"] = "IEEE half floats, rounded to nearest even (M1-115)".into();
        }
        Some(v)
    }

    /// The record of the maps in single precision; [`Solver::wall_map_report`] puts the sizes of half floats in.
    fn wall_map_sizes(&self) -> Option<serde_json::Value> {
        let m = self.wall_maps.as_ref()?;
        let bytes = |m: &WallMap| m.dims.iter().map(|d| *d as u64).product::<u64>() * crate::wall_map::FIELDS as u64 * 4;
        let mut v = serde_json::json!({"model": crate::wall_map::WALL_MODEL, "maps": m.maps.iter().map(|m| serde_json::json!({"wall_group": m.group, "nodes": m.dims, "node_distance_m": m.step, "bytes": bytes(m)})).collect::<Vec<_>>(),
            "bytes": m.maps.iter().map(bytes).sum::<u64>(), "bytes_per_liquid_particle_for_sums": if m.sums.len() > 1 { 32 } else { 0 }, "bound_nodes_per_body": crate::wall_map::MAX_MAP_NODES});
        // Only with the option: without it a record is as before.
        if !m.reach.is_empty() {
            v["reach_test"] = serde_json::json!({"definition": "reads of a map that cannot change any number are skipped (M1-115); one byte per block of cells",
                "cells_per_block_edge": m.reach.iter().map(|t| 1u32 << t.shift).max(), "bytes": m.reach.iter().map(|t| t.bits.len() as u64).sum::<u64>()});
        }
        if !m.central.is_empty() {
            v["central_viscosity"] = serde_json::json!({"viscosity_form": self.prm.viscosity_form, "definition": "friction of the wall -(20 mu/rho) K (u - v_w), K = integral of |W'|/r e e over the wall, in place of the mirror friction of the model text; its moment is taken at the particle (M1-118)",
                "numbers_per_node": crate::wall_map::CENTRAL_FIELDS, "bytes": m.central.iter().map(|c| c.num_bytes() as u64).sum::<u64>()});
        }
        Some(v)
    }


    /// Densities after a reset of the current state (verification, tests/density_reset.rs): rebuilds the neighbour lists, resets and
    /// reads back. No time advance.
    pub fn density_reset_preview(&mut self, gpu: &Gpu) -> Result<Vec<f64>, DynErr> {
        self.search.update(gpu, &self.particles)?;
        self.launch_listless_bounds_and_pack(gpu, false)?;
        self.launch_density_reset(gpu)?;
        self.launch_listless_update_rho(gpu)?;
        let mut v = gpu.stream.clone_dtoh(&self.rho)?;
        v.truncate(self.n_fluid as usize);
        Ok(v)
    }

    /// Kernel sums over rest of the current state (verification, tests/gpu_wall_map*.rs): rebuilds the neighbour lists,
    /// runs `launch_lattice_sum(gpu, false)` and reads back. No time advance.
    pub fn kernel_sum_preview(&mut self, gpu: &Gpu) -> Result<Vec<f64>, DynErr> {
        self.search.update(gpu, &self.particles)?;
        self.launch_listless_bounds_and_pack(gpu, false)?;
        self.launch_lattice_sum(gpu, false)?;
        let mut v = gpu.stream.clone_dtoh(&self.ksum)?;
        v.resize(self.n_fluid as usize, 0.0);
        Ok(v)
    }


    /// Put the particles in cell order now, without a step, and build the lists for their new places (verification, tests/gpu_cell_order.rs, M1-115).
    pub fn put_in_cell_order(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        self.search.sort_timed(gpu, &self.particles, None)?;
        self.launch_cell_order(gpu)?;
        if let Some(ll) = self.listless.as_mut() { ll.balsara_valid = false; }
        self.search.list_timed(gpu, &self.particles, None)?;
        self.launch_listless_bounds_and_pack(gpu, false)
    }

    /// Accelerations the next step would use (verification, tests/gpu_wcsph.rs, M1-017): rebuilds the neighbour
    /// lists, runs the wall pressure (adami) and rates kernels and reads back. No time advance.
    pub fn rates_preview(&mut self, gpu: &Gpu) -> Result<Vec<[f64; 3]>, DynErr> {
        self.search.update(gpu, &self.particles)?;
        self.launch_listless_bounds_and_pack(gpu, false)?;
        if self.prm.wall_pressure == WallPressure::Adami && self.n_wall() > 0 { self.launch_wall_pressure(gpu)?; }
        self.launch_rates(gpu)?;
        let s = &gpu.stream;
        let (a, b, c) = (s.clone_dtoh(&self.ax)?, s.clone_dtoh(&self.ay)?, s.clone_dtoh(&self.az)?);
        Ok((0..self.n_fluid as usize).map(|i| [a[i], b[i], c[i]]).collect())
    }

    /// Density rates [kg/(m^3 s)] of the last rates launch, after a step those the step applied (verification, tests/gpu_wall_density.rs, M1-047).
    pub fn density_rates(&self, gpu: &Gpu) -> Result<Vec<f64>, DynErr> {
        let mut v = gpu.stream.clone_dtoh(&self.drho)?;
        v.truncate(self.n_fluid as usize);
        Ok(v)
    }


    /// Wall pressures the next step would use in Adami mode (verification, tests/gpu_wcsph.rs): rebuilds the
    /// neighbour lists, runs `ps_wall_pressure` and reads back (index = wall id - n_fluid). No time advance.
    pub fn wall_pressure_preview(&mut self, gpu: &Gpu) -> Result<Vec<f64>, DynErr> {
        self.search.wall_lists = WallLists::FluidOnly(self.n_fluid);
        self.search.update(gpu, &self.particles)?;
        if self.n_wall() == 0 { return Ok(Vec::new()); }
        self.launch_wall_pressure(gpu)?;
        Ok(gpu.stream.clone_dtoh(&self.pw)?)
    }

    /// Shifts the next step would apply to the current state (verification, tests/gpu_wcsph.rs): rebuilds the
    /// neighbour lists, runs `ps_particle_shift` and reads back. Does not move particles or advance time.
    pub fn shift_preview(&mut self, gpu: &Gpu) -> Result<Vec<[f64; 3]>, DynErr> {
        self.search.update(gpu, &self.particles)?;
        self.launch_listless_bounds_and_pack(gpu, false)?;
        self.launch_shift(gpu, false)?;
        let s = &gpu.stream;
        let (a, b, c) = (s.clone_dtoh(&self.ax)?, s.clone_dtoh(&self.ay)?, s.clone_dtoh(&self.az)?);
        Ok((0..self.n_fluid as usize).map(|i| [a[i], b[i], c[i]]).collect())
    }

    /// Overwrite the fluid velocities (verification set-ups).
    pub fn set_velocities(&mut self, gpu: &Gpu, v: &[[f64; 3]]) -> Result<(), DynErr> {
        if v.len() != self.n_fluid as usize { return Err("set_velocities: length must equal n_fluid".into()); }
        let s = &gpu.stream;
        for (k, buf) in [&mut self.vx, &mut self.vy, &mut self.vz].into_iter().enumerate() {
            let col: Vec<f64> = v.iter().map(|u| u[k]).collect();
            s.memcpy_htod(&col, buf)?;
        }
        if let Some(ll) = self.listless.as_mut() { ll.balsara_valid = false; }
        Ok(())
    }

    /// The state between two steps (M1-063); with `steps_done` and `time_s` it decides every later step. Everything else is rebuilt
    /// in a step before it is read. A buffer that a step reads from the one before must be added here (and, by slot, to [`cell_order::Moved`]), and
    /// [`crate::saved_state::FORMAT`] raised. Production caller: `saved_state`.
    pub fn carried(&mut self) -> Result<Carried<'_>, DynErr> {
        if self.collector.is_some() { return Err("a run with a collector cannot be saved".into()); }
        if let Some(ll) = self.listless.as_mut() { ll.balsara_valid = false; }
        let p = &mut self.particles;
        Ok(Carried { fluid: [&mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.rho], removed: &mut self.removed,
            max_u2: &mut self.max_u2, non_finite: &mut self.non_finite, first_over: &mut self.first_over, last_umax: &mut self.last_umax, pool: self.pool.as_mut() })
    }

    /// Check the neighbour lists built since the last guard readback, so that no state behind a truncated list is saved (M1-063).
    /// Leaves the figures of the run record as they are. Production caller: `scene::run_with`.
    pub fn check_lists(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let used = self.search.pool_used;
        self.search.check_overflow(gpu)?;
        self.search.pool_used = used;
        Ok(())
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

    /// Device positions, densities and removal flags of the fluid (read-only; M1-012 probes,
    /// [`crate::dam_break`]).
    pub fn fluid_buffers(&self) -> (&DeviceParticles, &CudaSlice<f64>, &CudaSlice<u32>) { (&self.particles, &self.rho, &self.removed) }

    pub fn pressure(&self, rho: f64) -> f64 { eos_pressure(rho, self.rho0, self.d.c0_m_s) }
}
