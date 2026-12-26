//! Fluid, listless, density-reset, shifting, and dummy-wall kernel launches.
use cudarc::driver::{DevicePtr, PushKernelArg};

use crate::cell_order;
use crate::timing::Stage;
use crate::Gpu;

use super::device_types::{
    cfg, ll_warp_cfg, DynErr, RatesPass, WallMapPackF32, WallMapPackSparseF32, PS_MAX_WALL_BODIES,
};
use super::oracles::{
    eos_density, lattice_number_density, wendland, wendland_alpha, SHIFT_MAX_FRACTION,
    SHIFT_SURFACE_HI, SHIFT_SURFACE_LO, SURFACE_LAMBDA_HI, SURFACE_LAMBDA_LO, SURFACE_SCAN,
};
use super::params::{RiemannShearLimiter, ViscosityForm, WallPressure, WallVelocity};
use super::solver::Solver;
use super::validate::effective_riemann_low_speed_gate;

impl Solver {
    /// Move the particles into the order the grid sort of this step has just visited them in (M1-115, [`crate::cell_order`]). Between the sort and the cell
    /// ranges the accelerations and the density rate hold values of the step before, which nothing reads.
    pub(super) fn launch_cell_order(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let (Some(order), Some(pool)) = (self.cell_order.as_mut(), self.pool.as_mut()) else { return Ok(()) };
        let p = &mut self.particles;
        order.run(gpu, &mut self.search, p.count, self.n_fluid, &self.removed, cell_order::Moved {
            fluid: [&mut p.x, &mut p.y, &mut p.z, &mut self.vx, &mut self.vy, &mut self.vz, &mut self.rho], ids: &mut pool.ids,
            guard_uses: self.wall_maps.as_mut().and_then(|m| m.guard.as_mut()).map(|g| &mut g.touched), first_over: &mut self.first_over,
            spare: [&mut self.ax, &mut self.ay, &mut self.az, &mut self.drho],
            scratch_u32: self.listless.as_mut().map(|ll| &mut ll.nonempty_cells),
        })
    }

    /// Mark cell bounds, compact non-empty cell keys, and pack step-start cell-relative `float4` working arrays
    /// (M1-115 Tier-1 Step 2; no-op when `listless_float4` is false). When `save_step_start` is true and the pool
    /// uses step-start positions under particle shifting, also writes `(x0_out, y0_out, z0_out)` from already-loaded
    /// registers (M1-115 Priority #3, Fusion 3A).
    pub(super) fn launch_listless_bounds_and_pack(&mut self, gpu: &Gpu, save_step_start: bool) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        let s = &gpu.stream;
        s.memset_zeros(&mut ll.n_nonempty)?;
        let [ox, oy, oz] = self.search.origin;
        let [nx, ny, _] = self.search.dims;
        let p = &self.particles;
        let null: u64 = 0;
        let want_start = save_step_start && self.prm.particle_shifting > 0.0;
        let mut wrote_start = false;
        let start_bufs = if want_start {
            match self.pool.as_mut() {
                Some(pool) => pool.step_start_buffers_mut(gpu)?,
                None => None,
            }
        } else {
            None
        };
        // SAFETY: argument order/types match ps_listless_bounds_and_pack; all fluid/sorted buffers hold >= n_fluid entries.
        unsafe {
            let mut b = s.launch_builder(&ll.f_bounds_pack);
            b.arg(&self.search.sorted_keys).arg(&self.search.sorted_vals).arg(&n)
                .arg(&mut self.search.cell_start).arg(&mut self.search.cell_end)
                .arg(&mut ll.nonempty_cells).arg(&mut ll.n_nonempty)
                .arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz)
                .arg(&self.rho).arg(&self.removed)
                .arg(&ox).arg(&oy).arg(&oz).arg(&self.search.cell).arg(&self.search.cell_z).arg(&self.period_z)
                .arg(&nx).arg(&ny).arg(&self.rho0).arg(&self.d.particle_mass_kg)
                .arg(&mut ll.pos_drho_s).arg(&mut ll.vel_vol_s);
            if let Some([x0, y0, z0]) = start_bufs {
                b.arg(x0).arg(y0).arg(z0);
                wrote_start = true;
            } else {
                b.arg(&null).arg(&null).arg(&null);
            }
            b.launch(cfg(n))?;
        }
        if wrote_start {
            if let Some(pool) = self.pool.as_mut() {
                pool.mark_step_start_saved();
            }
        }
        Ok(())
    }

    /// Refresh density offset and volume in `float4` working arrays after density reset (no-op when `listless_float4` is false).
    pub(super) fn launch_listless_update_rho(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        // SAFETY: argument order/types match ps_listless_update_rho.
        unsafe {
            let mut b = gpu.stream.launch_builder(&ll.f_update_rho);
            b.arg(&self.search.sorted_vals).arg(&n).arg(&self.rho).arg(&self.removed)
                .arg(&self.rho0).arg(&self.d.particle_mass_kg)
                .arg(&mut ll.pos_drho_s).arg(&mut ll.vel_vol_s);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Fused velocity kick + `vel_vol_s` refresh in sorted order (M1-115 Priority #3, Fusion 3B).
    pub(super) fn launch_listless_kick_and_update_vel(&mut self, gpu: &Gpu, dt: f64, damp: f64) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        // SAFETY: argument order/types match ps_listless_kick_and_update_vel; all buffers hold >= n_fluid entries.
        unsafe {
            let mut b = gpu.stream.launch_builder(&ll.f_kick_update_vel);
            b.arg(&self.search.sorted_vals).arg(&n)
                .arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                .arg(&self.ax).arg(&self.ay).arg(&self.az)
                .arg(&dt).arg(&damp).arg(&mut ll.vel_vol_s);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Refresh velocities in `vel_vol_s` after kick (no-op when `listless_float4` is false).
    #[allow(dead_code)]
    pub(super) fn launch_listless_update_vel(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        // SAFETY: argument order/types match ps_listless_update_vel.
        unsafe {
            let mut b = gpu.stream.launch_builder(&ll.f_update_vel);
            b.arg(&self.search.sorted_vals).arg(&n).arg(&self.vx).arg(&self.vy).arg(&self.vz)
                .arg(&mut ll.vel_vol_s);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Re-pack post-drift positions and rho/removed relative to step-start cell origins without re-sorting
    /// (Mandatory Guardrail 2; no-op when `listless_float4` is false).
    pub(super) fn launch_listless_repack_pos(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(ll) = self.listless.as_mut() else { return Ok(()) };
        let n = self.n_fluid;
        if n == 0 { return Ok(()); }
        let [ox, oy, oz] = self.search.origin;
        let [nx, ny, _] = self.search.dims;
        let p = &self.particles;
        // SAFETY: argument order/types match ps_listless_repack_pos.
        unsafe {
            let mut b = gpu.stream.launch_builder(&ll.f_repack_pos);
            b.arg(&self.search.sorted_keys).arg(&self.search.sorted_vals).arg(&n)
                .arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&self.removed)
                .arg(&ox).arg(&oy).arg(&oz).arg(&self.search.cell).arg(&self.search.cell_z).arg(&self.period_z)
                .arg(&nx).arg(&ny).arg(&self.rho0).arg(&self.d.particle_mass_kg)
                .arg(&mut ll.pos_drho_s).arg(&mut ll.vel_vol_s);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// Rates from the current state and neighbour lists; on load steps with several bodies also the per-body
    /// split. If its shared-contact list was too short the list grows and the launch repeats (the rates kernel
    /// reads no buffer it writes).
    pub(super) fn launch_rates(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        if !self.record_loads || self.body_split.is_none() {
            self.launch_rates_once(gpu, RatesPass::All)?;
            self.timers.mark(&gpu.stream, Stage::FluidRates)?;
            return self.launch_map_rates(gpu, RatesPass::All);
        }
        let s = &gpu.stream;
        loop {
            s.memset_zeros(&mut self.body_split.as_mut().expect("body split").count)?;
            self.launch_rates_once(gpu, RatesPass::ByBody)?;
            self.timers.mark(s, Stage::FluidRates)?;
            self.launch_map_rates(gpu, RatesPass::ByBody)?;
            let b = self.body_split.as_mut().expect("body split");
            b.used = s.clone_dtoh(&b.count)?[0] as usize;
            self.timers.mark(s, Stage::FluidRates)?;
            if b.used <= b.cap { return Ok(()); }
            let cap = b.used + b.used / 4;
            (b.key, b.load, b.cap) = (s.alloc_zeros(2 * cap)?, s.alloc_zeros(6 * cap)?, cap);
        }
    }

    /// Shepard ghost velocities of the wall particles from the current fluid velocities (no launch under the other rules).
    pub(super) fn launch_ghost_velocity(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let (n, nw) = (self.n_fluid, self.n_wall());
        if self.prm.wall_velocity != WallVelocity::Shepard || nw == 0 { return Ok(()); }
        let (h, alpha) = (self.d.h_m, wendland_alpha(self.d.h_m));
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let p = &self.particles;
        // SAFETY: argument order/types match ps_wall_ghost_velocity; lists cover all n_fluid + n_wall ids.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_ghost);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&n).arg(&nw)
                .arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb).arg(&h).arg(&alpha).arg(&self.period_z)
                .arg(&self.wvx).arg(&self.wvy).arg(&self.wvz).arg(&mut self.gvx).arg(&mut self.gvy).arg(&mut self.gvz);
            b.launch(cfg(nw))?;
        }
        Ok(())
    }


    /// Density reset of the active liquid from the current positions and neighbour lists, in place (`ps_density_reset`, M1-064;
    /// Marrone-gated two-sided form `ps_density_reset_two_sided`, M1-096).
    pub(super) fn launch_density_reset(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        if !self.prm.density_reset_two_sided {
            return self.launch_lattice_sum(gpu, true);
        }
        // 1. Kernel sum over rest S into ksum (fluid + wall particles or exact_wall_map).
        self.launch_lattice_sum(gpu, false)?;
        // 2. Marrone et al. (2010) free-surface flags into self.surface.
        let n = self.n_fluid;
        let (h, m, vw) = (self.d.h_m, self.d.particle_mass_kg, self.d.wall_volume_m3);
        let (alpha, scan) = (wendland_alpha(h), SURFACE_SCAN * vw.cbrt());
        if self.listless.is_some() {
            self.launch_map_surface_sums(gpu)?;
            let ll = self.listless.as_ref().expect("listless");
            let maps = self.wall_maps.as_ref().expect("wall maps");
            let [nx, ny, nz] = self.search.dims;
            let cell_f = self.search.cell as f32;
            let cell_z_f = self.search.cell_z as f32;
            let periodic_z: i32 = (self.period_z > 0.0).into();
            let hf = h as f32;
            let inv_h = (1.0 / h) as f32;
            let dw_over_r_coef = (-5.0 * alpha / (h * h)) as f32;
            let lam_lo = SURFACE_LAMBDA_LO as f32;
            let lam_hi = SURFACE_LAMBDA_HI as f32;
            let scan_f = scan as f32;
            let wcfg = ll_warp_cfg(n, self.search.dims);
            // SAFETY: argument order/types match ps_listless_surface_flags_map_f32.
            unsafe {
                let mut b = gpu.stream.launch_builder(&ll.f_surface_map);
                b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                    .arg(&self.search.cell_start).arg(&self.search.cell_end)
                    .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                    .arg(&n).arg(&nx).arg(&ny).arg(&nz)
                    .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                    .arg(&hf).arg(&inv_h).arg(&dw_over_r_coef)
                    .arg(&lam_lo).arg(&lam_hi).arg(&scan_f)
                    .arg(&maps.surface_sums).arg(&mut self.surface);
                b.launch(wcfg)?;
            }
            let rho_min = match self.prm.tensile_pressure_floor_pa {
                Some(floor) => eos_density(floor, self.rho0, self.d.c0_m_s),
                None => 0.0,
            };
            let relaxation = self.prm.density_reset_relaxation;
            // SAFETY: argument order/types match ps_listless_density_reset_two_sided.
            unsafe {
                let mut b = gpu.stream.launch_builder(&ll.f_reset_two_sided);
                b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                    .arg(&self.search.cell_start).arg(&self.search.cell_end)
                    .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                    .arg(&nx).arg(&ny).arg(&nz)
                    .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                    .arg(&hf).arg(&self.rho0).arg(&rho_min).arg(&relaxation)
                    .arg(&self.surface).arg(&self.ksum).arg(&mut self.rho);
                b.launch(wcfg)?;
            }
            return Ok(());
        }
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        if self.wall_maps.is_some() {
            self.launch_map_surface_sums(gpu)?;
            let maps = self.wall_maps.as_ref().expect("wall maps");
            let p = &self.particles;
            // SAFETY: argument order/types match ps_surface_flags_map; rho, removed, surface hold n_fluid entries, surface_sums 9 n_fluid.
            unsafe {
                let mut b = gpu.stream.launch_builder(&self.f_surface_map);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                    .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&self.period_z).arg(&SURFACE_LAMBDA_LO).arg(&SURFACE_LAMBDA_HI).arg(&scan).arg(&self.removed).arg(&mut self.surface)
                    .arg(&maps.surface_sums);
                b.launch(cfg(n))?;
            }
        } else {
            let p = &self.particles;
            // SAFETY: argument order/types match ps_surface_flags; rho, removed, surface hold n_fluid entries, positions and lists cover fluid + wall ids.
            unsafe {
                let mut b = gpu.stream.launch_builder(&self.f_surface);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                    .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&self.period_z).arg(&SURFACE_LAMBDA_LO).arg(&SURFACE_LAMBDA_HI).arg(&scan).arg(&self.removed).arg(&mut self.surface);
                b.launch(cfg(n))?;
            }
        }
        // 3. Two-sided reset outside the Marrone 2h band (clamped at tensile_pressure_floor_pa when set), one-sided inside.
        let rho_min = match self.prm.tensile_pressure_floor_pa {
            Some(floor) => eos_density(floor, self.rho0, self.d.c0_m_s),
            None => 0.0,
        };
        let p = &self.particles;
        let relaxation = self.prm.density_reset_relaxation;
        // SAFETY: argument order/types match ps_density_reset_two_sided; removed, surface, ksum and rho hold n_fluid entries.
        unsafe {
            let mut b = gpu.stream.launch_builder(&self.f_reset_two_sided);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                .arg(&h).arg(&self.period_z).arg(&self.rho0).arg(&rho_min).arg(&relaxation).arg(&self.removed).arg(&self.surface).arg(&self.ksum).arg(&mut self.rho);
            b.launch(cfg(n))?;
        }
        Ok(())
    }

    /// The kernel sum over its lattice value, as a density into `rho` (`reset`) or as it is into `ksum`.
    pub(super) fn launch_lattice_sum(&mut self, gpu: &Gpu, reset: bool) -> Result<(), DynErr> {
        self.launch_lattice_sum_with_lat(gpu, reset, self.prm.wall_map_ksum_lattice)
    }

    pub(super) fn launch_lattice_sum_with_lat(&mut self, gpu: &Gpu, reset: bool, use_lat: bool) -> Result<(), DynErr> {
        let n = self.n_fluid;
        let (h, m, rho0) = (self.d.h_m, self.d.particle_mass_kg, self.rho0);
        let (alpha, sigma0, wall_weight) = (wendland_alpha(h), lattice_number_density((m / rho0).cbrt(), h), self.d.wall_volume_m3 * rho0 / m);
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let p = &self.particles;
        let with_map = self.wall_maps.is_some();
        let (f, out) = if reset && !with_map { (&self.f_reset, &mut self.rho) } else { (&self.f_sum, &mut self.ksum) };
        let relaxation = self.prm.density_reset_relaxation;
        if let Some(ll) = &self.listless {
            let [nx, ny, nz] = self.search.dims;
            let cell_f = self.search.cell as f32;
            let cell_z_f = self.search.cell_z as f32;
            let periodic_z: i32 = (self.period_z > 0.0).into();
            let hf = h as f32;
            let inv_h = (1.0 / h) as f32;
            let alpha_over_sigma0 = alpha / sigma0;
            let wcfg = ll_warp_cfg(n, self.search.dims);
            // SAFETY: argument order/types match ps_listless_ksum_f32.
            unsafe {
                let mut b = gpu.stream.launch_builder(&ll.f_ksum);
                b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                    .arg(&self.search.cell_start).arg(&self.search.cell_end)
                    .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                    .arg(&nx).arg(&ny).arg(&nz)
                    .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                    .arg(&hf).arg(&inv_h).arg(&alpha_over_sigma0)
                    .arg(&mut self.ksum);
                b.launch(wcfg)?;
            }
        } else {
            // SAFETY: argument order/types match ps_density_reset and ps_kernel_sum, which are the same; rho, ksum (option on) and removed
            // hold n_fluid entries, positions and neighbour lists cover fluid + wall ids.
            unsafe {
                let mut b = gpu.stream.launch_builder(f);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                    .arg(&h).arg(&alpha).arg(&self.period_z).arg(&rho0).arg(&sigma0).arg(&wall_weight).arg(&self.removed).arg(&relaxation).arg(out);
                b.launch(cfg(n))?;
            }
        }
        if with_map { // M1-080: the walls' share from the map; the reset takes the larger of both densities only after that
            self.launch_map_sums(gpu, use_lat)?;
            let maps = self.wall_maps.as_ref().expect("wall maps");
            let (weight, reset, pinch_relief): (f64, i32, i32) = (rho0 / m / sigma0, reset.into(), self.prm.wall_map_pinch_relief.into());
            // SAFETY: argument order/types match ps_wall_map_kernel_sum; ksum and rho hold n_fluid entries, sums 4 (or 5) n_fluid.
            unsafe {
                let mut b = gpu.stream.launch_builder(&maps.f_kernel_sum);
                b.arg(&maps.sums).arg(&self.removed).arg(&n).arg(&weight).arg(&reset).arg(&rho0).arg(&relaxation).arg(&pinch_relief).arg(&mut self.ksum).arg(&mut self.rho);
                b.launch(cfg(n))?;
            }
        }
        if !reset || with_map { self.ksum_valid = true; }
        Ok(())
    }


    /// One launch of the rates kernel (accelerations into ax/ay/az, density rate into drho; [`RatesPass`]).
    pub(super) fn launch_rates_once(&mut self, gpu: &Gpu, pass: RatesPass) -> Result<(), DynErr> {
        let s = &gpu.stream;
        let n = self.n_fluid;
        if let Some(ll) = self.listless.as_mut() {
            if self.record_loads && pass != RatesPass::DensityRate {
                s.memset_zeros(&mut self.wall_load)?;
                if let Some(x) = self.body_split.as_mut().filter(|_| pass == RatesPass::ByBody) {
                    s.memset_zeros(&mut x.owner)?;
                }
            }
            let [nx, ny, nz] = self.search.dims;
            let cell_f = self.search.cell as f32;
            let cell_z_f = self.search.cell_z as f32;
            let periodic_z: i32 = (self.period_z > 0.0).into();
            let h = self.d.h_m;
            let alpha = wendland_alpha(h);
            let hf = h as f32;
            let inv_h = (1.0 / h) as f32;
            let dw_coef = (-5.0 * alpha / h) as f32;
            let rho0_f = self.rho0 as f32;
            let c0 = self.d.c0_m_s as f32;
            let inv_c0 = (1.0 / self.d.c0_m_s) as f32;
            let c02 = (self.d.c0_m_s * self.d.c0_m_s) as f32;
            let mu = self.prm.viscosity_pa_s as f32;
            let [gx_d, gy_d, gz_d] = self.gravity;
            let (gx, gy, gz) = (gx_d as f32, gy_d as f32, gz_d as f32);
            let limiter: i32 = self.prm.riemann_dissipation_limiter.into();
            let (beta_low_eff, inv_vcut2_d) = effective_riemann_low_speed_gate(&self.prm, self.gravity, h, self.d.c0_m_s);
            let beta_min = beta_low_eff as f32;
            let inv_vcut2 = inv_vcut2_d as f32;
            let visc_form: i32 = match self.prm.viscosity_form { ViscosityForm::Morris => 0, ViscosityForm::MonaghanCentral => 1 };
            let pfloor_on: i32 = self.prm.tensile_pressure_floor_pa.is_some().into();
            let pfloor = self.prm.tensile_pressure_floor_pa.unwrap_or(0.0) as f32;
            let delta_hc2 = (2.0 * self.prm.density_diffusion_delta * h * self.d.c0_m_s) as f32;
            let rho0_inv_c02 = (self.rho0 / (self.d.c0_m_s * self.d.c0_m_s)) as f32;
            let wcfg = ll_warp_cfg(n, self.search.dims);
            let use_balsara = self.prm.riemann_shear_limiter == RiemannShearLimiter::Balsara;
            let eps_balsara = (0.001 * self.d.c0_m_s / h) as f32;
            if pass == RatesPass::DensityRate {
                let slim = &ll.slim;
                let nxy = nx * ny;
                let r2_max = 4.0_f32 * hf * hf;
                let r2_cull = r2_max * 1.0001_f32;
                let r_min = 1e-12_f32 * hf;
                let r2_min = r_min * r_min;
                let half_inv_h = 0.5_f32 * inv_h;
                let cw_coef = (5.0 * alpha / (h * h)) as f32;
                if use_balsara {
                    let balsara = ll.balsara.as_mut().expect("balsara buffer");
                    let f = match (delta_hc2 > 0.0, periodic_z != 0) {
                        (false, false) => &slim.f_dr_d0_np_bal,
                        (false, true) => &slim.f_dr_d0_pz_bal,
                        (true, false) => &slim.f_dr_d1_np_bal,
                        (true, true) => &slim.f_dr_d1_pz_bal,
                    };
                    // SAFETY: argument order/types match ps_listless_density_rate_slim_f32_*_balsara.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz).arg(&nxy)
                            .arg(&cell_f).arg(&cell_z_f)
                            .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&half_inv_h)
                            .arg(&cw_coef).arg(&rho0_f).arg(&inv_c0).arg(&c02)
                            .arg(&gx).arg(&gy).arg(&gz)
                            .arg(&delta_hc2).arg(&rho0_inv_c02)
                            .arg(&mut self.drho)
                            .arg(&eps_balsara).arg(balsara);
                        b.launch(wcfg)?;
                    }
                    ll.balsara_valid = true;
                } else {
                    let f = match (delta_hc2 > 0.0, periodic_z != 0) {
                        (false, false) => &slim.f_dr_d0_np,
                        (false, true) => &slim.f_dr_d0_pz,
                        (true, false) => &slim.f_dr_d1_np,
                        (true, true) => &slim.f_dr_d1_pz,
                    };
                    // SAFETY: argument order/types match ps_listless_density_rate_slim_f32_*.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz).arg(&nxy)
                            .arg(&cell_f).arg(&cell_z_f)
                            .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&half_inv_h)
                            .arg(&cw_coef).arg(&rho0_f).arg(&inv_c0).arg(&c02)
                            .arg(&gx).arg(&gy).arg(&gz)
                            .arg(&delta_hc2).arg(&rho0_inv_c02)
                            .arg(&mut self.drho);
                        b.launch(wcfg)?;
                    }
                }
            } else if self.prm.density_rate_from_new_velocity {
                let slim = &ll.slim;
                let r2_max = 4.0_f32 * hf * hf;
                let r2_cull = r2_max * 1.0001_f32;
                let r_min = 1e-12_f32 * hf;
                let r2_min = r_min * r_min;
                let half_inv_h = 0.5_f32 * inv_h;
                let dw_over_r_coef = (-5.0 * alpha / (h * h)) as f32;
                let pfloor_eff = if pfloor_on != 0 { pfloor } else { -1e30_f32 };
                let pz = periodic_z != 0;
                if use_balsara {
                    if !ll.balsara_valid {
                        let nxy = nx * ny;
                        let cw_coef = (5.0 * alpha / (h * h)) as f32;
                        let balsara = ll.balsara.as_mut().expect("balsara buffer");
                        let balsara_s = ll.balsara_s.as_mut().expect("balsara_s buffer");
                        let f_init = if pz { &slim.f_bal_init_pz } else { &slim.f_bal_init_np };
                        // SAFETY: argument order/types match ps_listless_balsara_init_slim_f32_*.
                        unsafe {
                            let mut b = s.launch_builder(f_init);
                            b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                                .arg(&self.search.cell_start).arg(&self.search.cell_end)
                                .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                                .arg(&nx).arg(&ny).arg(&nz).arg(&nxy)
                                .arg(&cell_f).arg(&cell_z_f)
                                .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&half_inv_h)
                                .arg(&cw_coef).arg(&eps_balsara)
                                .arg(balsara).arg(balsara_s);
                            b.launch(wcfg)?;
                        }
                        ll.balsara_valid = true;
                    } else {
                        let balsara = ll.balsara.as_ref().expect("balsara buffer");
                        let balsara_s = ll.balsara_s.as_mut().expect("balsara_s buffer");
                        // SAFETY: argument order/types match ps_listless_gather_balsara_f32.
                        unsafe {
                            let mut b = s.launch_builder(&slim.f_bal_gather);
                            b.arg(balsara).arg(&self.search.sorted_vals).arg(&n).arg(balsara_s);
                            b.launch(cfg(n))?;
                        }
                    }
                    let balsara_s = ll.balsara_s.as_ref().expect("balsara_s buffer");
                    let f = if visc_form == 0 {
                        match (inv_vcut2 > 0.0, pz) {
                            (false, false) => &slim.f_rates_m_v0_t0_np_bal,
                            (false, true) => &slim.f_rates_m_v0_t0_pz_bal,
                            (true, false) => &slim.f_rates_m_v1_t0_np_bal,
                            (true, true) => &slim.f_rates_m_v1_t0_pz_bal,
                        }
                    } else if pz {
                        &slim.f_rates_gen_pz_bal
                    } else {
                        &slim.f_rates_gen_np_bal
                    };
                    // SAFETY: argument order/types match ps_listless_rates_nodrho_slim_f32_*_balsara.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz)
                            .arg(&cell_f).arg(&cell_z_f)
                            .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&half_inv_h)
                            .arg(&dw_over_r_coef).arg(&rho0_f).arg(&c0).arg(&inv_c0).arg(&c02)
                            .arg(&mu).arg(&gx_d).arg(&gy_d).arg(&gz_d)
                            .arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form).arg(&pfloor_eff)
                            .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az)
                            .arg(balsara_s);
                        b.launch(wcfg)?;
                    }
                } else if self.prm.sps_les_smagorinsky {
                    let dp = self.d.wall_volume_m3.cbrt();
                    let cs_dp2 = ((0.12 * dp) * (0.12 * dp)) as f32;
                    let f = if visc_form == 0 {
                        match (inv_vcut2 > 0.0, pz) {
                            (false, false) => &slim.f_rates_m_v0_t0_np_smag,
                            (false, true) => &slim.f_rates_m_v0_t0_pz_smag,
                            (true, false) => &slim.f_rates_m_v1_t0_np_smag,
                            (true, true) => &slim.f_rates_m_v1_t0_pz_smag,
                        }
                    } else if pz {
                        &slim.f_rates_gen_pz_smag
                    } else {
                        &slim.f_rates_gen_np_smag
                    };
                    // SAFETY: argument order/types match ps_listless_rates_nodrho_slim_f32_*_smag.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz)
                            .arg(&cell_f).arg(&cell_z_f)
                            .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&half_inv_h)
                            .arg(&dw_over_r_coef).arg(&rho0_f).arg(&c0).arg(&inv_c0).arg(&c02)
                            .arg(&mu).arg(&gx_d).arg(&gy_d).arg(&gz_d)
                            .arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form).arg(&pfloor_eff)
                            .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az)
                            .arg(&cs_dp2);
                        b.launch(wcfg)?;
                    }
                } else {
                    let f = if visc_form == 0 {
                        match (inv_vcut2 > 0.0, pz) {
                            (false, false) => &slim.f_rates_m_v0_t0_np,
                            (false, true) => &slim.f_rates_m_v0_t0_pz,
                            (true, false) => &slim.f_rates_m_v1_t0_np,
                            (true, true) => &slim.f_rates_m_v1_t0_pz,
                        }
                    } else if pz {
                        &slim.f_rates_gen_pz
                    } else {
                        &slim.f_rates_gen_np
                    };
                    // SAFETY: argument order/types match ps_listless_rates_nodrho_slim_f32_*.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                            .arg(&self.search.cell_start).arg(&self.search.cell_end)
                            .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                            .arg(&nx).arg(&ny).arg(&nz)
                            .arg(&cell_f).arg(&cell_z_f)
                            .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&half_inv_h)
                            .arg(&dw_over_r_coef).arg(&rho0_f).arg(&c0).arg(&inv_c0).arg(&c02)
                            .arg(&mu).arg(&gx_d).arg(&gy_d).arg(&gz_d)
                            .arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form).arg(&pfloor_eff)
                            .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                        b.launch(wcfg)?;
                    }
                }
            } else {
                // When density_rate_from_new_velocity == false, cleanly retain ps_listless_rates_f32 from listless.cu.
                // SAFETY: argument order/types match ps_listless_rates_f32.
                unsafe {
                    let mut b = s.launch_builder(&ll.f_rates);
                    b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                        .arg(&self.search.cell_start).arg(&self.search.cell_end)
                        .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                        .arg(&nx).arg(&ny).arg(&nz)
                        .arg(&cell_f).arg(&cell_z_f).arg(&periodic_z)
                        .arg(&hf).arg(&inv_h).arg(&dw_coef).arg(&rho0_f).arg(&c0).arg(&inv_c0).arg(&c02)
                        .arg(&mu).arg(&gx).arg(&gy).arg(&gz)
                        .arg(&gx_d).arg(&gy_d).arg(&gz_d)
                        .arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form).arg(&pfloor_on).arg(&pfloor)
                        .arg(&delta_hc2).arg(&rho0_inv_c02)
                        .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho);
                    b.launch(wcfg)?;
                }
            }
            return Ok(());
        }
        let (h, alpha, m, vw, rho0, c0, mu) = (self.d.h_m, wendland_alpha(self.d.h_m), self.d.particle_mass_kg,
            self.d.wall_volume_m3, self.rho0, self.d.c0_m_s, self.prm.viscosity_pa_s);
        let [gx, gy, gz] = self.gravity;
        let wall_accel: i32 = self.prm.wall_acceleration_pressure.into();
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let limiter: i32 = self.prm.riemann_dissipation_limiter.into();
        let (beta_min, inv_vcut2) = effective_riemann_low_speed_gate(&self.prm, self.gravity, h, c0);
        let visc_form: i32 = match self.prm.viscosity_form { ViscosityForm::Morris => 0, ViscosityForm::MonaghanCentral => 1 };
        let loads: i32 = self.record_loads.into();
        let wall_mode: i32 = match self.prm.wall_velocity { WallVelocity::Mirror => 0, WallVelocity::Shepard => 1, WallVelocity::Extrapolated => 2 };
        let d_floor = 0.5 * self.d.wall_volume_m3.cbrt();
        let wall_pmode: i32 = (self.prm.wall_pressure == WallPressure::Adami).into();
        let wall_pclamp: i32 = self.prm.wall_pressure_non_negative.into();
        let pfloor_on: i32 = self.prm.tensile_pressure_floor_pa.is_some().into();
        let pfloor: f64 = self.prm.tensile_pressure_floor_pa.unwrap_or(0.0);
        let wall_dnormal: i32 = self.prm.wall_dissipation_normal_only.into();
        let p = &self.particles;
        // SAFETY: argument order/types match kernels/wcsph.cu; fluid buffers hold >= n_fluid entries,
        // positions and neighbour lists hold >= count (fluid + wall) entries.
        unsafe {
            let mut b = s.launch_builder(match pass { RatesPass::All => &self.f_rates, RatesPass::ByBody => &self.f_rates_bodies, RatesPass::DensityRate => &self.f_density_rate });
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho)
                .arg(&n).arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb)
                .arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&rho0).arg(&c0).arg(&mu).arg(&gx).arg(&gy).arg(&gz).arg(&limiter).arg(&beta_min).arg(&inv_vcut2).arg(&visc_form)
                .arg(&self.wvx).arg(&self.wvy).arg(&self.wvz).arg(&self.wall_group)
                .arg(&self.gvx).arg(&self.gvy).arg(&self.gvz).arg(&wall_mode)
                .arg(&self.wnx).arg(&self.wny).arg(&self.wnz).arg(&self.wdepth).arg(&d_floor)
                .arg(&self.period_z).arg(&loads)
                .arg(&wall_accel).arg(&self.wax).arg(&self.way).arg(&self.waz).arg(&self.prm.density_diffusion_delta)
                .arg(&wall_pmode).arg(&wall_pclamp).arg(&self.pw).arg(&pfloor_on).arg(&pfloor).arg(&wall_dnormal)
                .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho).arg(&mut self.wall_load);
            let cap;
            if let Some(x) = self.body_split.as_mut().filter(|_| pass == RatesPass::ByBody) {
                cap = u32::try_from(x.cap)?;
                b.arg(&mut x.owner).arg(&cap).arg(&mut x.count).arg(&mut x.key).arg(&mut x.load);
            }
            b.launch(cfg(n))?;
        }
        Ok(())
    }


    /// Particle shift of every fluid particle from the current positions, velocities and the last neighbour
    /// lists, into the ax/ay/az buffers (consumed by the integrator already; overwritten by the next rates).
    /// Returns `true` when `apply_shift` was already fused into `ps_wall_map_project_shift_and_apply_multi_f32`.
    pub(super) fn launch_shift(&mut self, gpu: &Gpu, apply_shift: bool) -> Result<bool, DynErr> {
        self.launch_map_sums(gpu, false)?;
        let s = &gpu.stream;
        if self.wall_maps.is_some() { self.timers.mark(s, Stage::MapSums)?; }
        let n = self.n_fluid;
        let (h, m, vw) = (self.d.h_m, self.d.particle_mass_kg, self.d.wall_volume_m3);
        let alpha = wendland_alpha(h);
        let dp = vw.cbrt();
        let w_dp = wendland(dp, h);
        let max_shift = SHIFT_MAX_FRACTION * dp;
        let dt_shift = (self.prm.shift_interval_steps as f64) * self.d.dt_s;
        if let Some(ll) = &self.listless {
            let wm = self.wall_maps.as_ref().expect("listless_float4 requires exact_wall_map");
            let [nx, ny, nz] = self.search.dims;
            let cell_f = self.search.cell as f32;
            let cell_z_f = self.search.cell_z as f32;
            let periodic_z: i32 = (self.period_z > 0.0).into();
            let hf = h as f32;
            let inv_h = (1.0 / h) as f32;
            let alpha_f = alpha as f32;
            let dw_over_r_coef = (-5.0 * alpha / (h * h)) as f32;
            let inv_w_dp = (1.0 / w_dp) as f32;
            let wcfg = ll_warp_cfg(n, self.search.dims);
            let slim = &ll.slim;
            let r2_max = 4.0_f32 * hf * hf;
            let r2_cull = r2_max * 1.0001_f32;
            let r_min = 1e-12_f32 * hf;
            let r2_min = r_min * r_min;
            let coef_h_dt = self.prm.particle_shifting * h * dt_shift;
            let f = if periodic_z != 0 { &slim.f_shift_pz } else { &slim.f_shift_np };
            // SAFETY: argument order/types match ps_listless_shift_map_slim_f32_*.
            unsafe {
                let mut b = s.launch_builder(f);
                b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_vals)
                    .arg(&self.search.cell_start).arg(&self.search.cell_end)
                    .arg(&ll.nonempty_cells).arg(&ll.n_nonempty)
                    .arg(&n).arg(&nx).arg(&ny).arg(&nz)
                    .arg(&cell_f).arg(&cell_z_f)
                    .arg(&wm.sums)
                    .arg(&r2_max).arg(&r2_cull).arg(&r2_min).arg(&inv_h)
                    .arg(&alpha_f).arg(&dw_over_r_coef).arg(&inv_w_dp)
                    .arg(&coef_h_dt).arg(&SHIFT_SURFACE_LO).arg(&SHIFT_SURFACE_HI).arg(&max_shift)
                    .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                b.launch(wcfg)?;
            }
        } else {
            let max_nb = self.search.max_neighbours;
            let pooled: i32 = self.search.pool_entries().is_some().into();
            let p = &self.particles;
            // SAFETY: argument order/types match ps_particle_shift; fluid buffers hold n_fluid entries, positions and
            // neighbour lists cover fluid + wall ids.
            unsafe {
                let mut b = s.launch_builder(&self.f_shift);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho).arg(&n)
                    .arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb).arg(&h).arg(&alpha).arg(&m).arg(&vw).arg(&self.period_z)
                    .arg(&self.prm.particle_shifting).arg(&dt_shift).arg(&w_dp).arg(&SHIFT_SURFACE_LO).arg(&SHIFT_SURFACE_HI).arg(&max_shift)
                    .arg(&self.removed).arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                if let Some(m) = &self.wall_maps { b.arg(&m.sums); } // ps_particle_shift_map
                b.launch(cfg(n))?;
            }
        }
        self.timers.mark(s, Stage::Shift)?;
        let mut applied = false;
        if self.prm.shift_wall_tangent_exact_normal {
            if let Some(wm) = self.wall_maps.take() {
                let reach_dp = match self.prm.shift_wall_tangent_within_spacings {
                    Some(cut) => cut.min(2.0 * h / dp),
                    None => 2.0 * h / dp,
                };
                if let Some(fast) = &wm.fast {
                    let ll = self.listless.as_ref().expect("wall_map_fast_f32 requires listless_float4");
                    let s = &gpu.stream;
                    let [grid_nx, grid_ny, _] = self.search.dims;
                    let (cell_f, cell_z_f) = (self.search.cell as f32, self.search.cell_z as f32);
                    let reach_dp_f = reach_dp as f32;
                    let n_maps = wm.maps.len();
                    for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                        let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                        let do_apply: i32 = (apply_shift && end == n_maps).into();
                        let mut pack = WallMapPackF32 { count: (end - start) as u32, ..Default::default() };
                        let mut pack_sparse = WallMapPackSparseF32 { count: (end - start) as u32, ..Default::default() };
                        let mut guards = Vec::with_capacity(3 * (end - start));
                        for (slot, k) in (start..end).enumerate() {
                            let (mp, g1) = Self::map_ptr(&wm.data[k], s);
                            let (rp, g2) = wm.reach[k].bits.device_ptr(s);
                            guards.push(g1);
                            guards.push(g2);
                            if self.prm.wall_map_sparse {
                                let (btp, g3) = wm.block_tables[k].device_ptr(s);
                                guards.push(g3);
                                pack_sparse.bodies[slot] = self.build_body_sparse_f32(&wm.maps[k], mp, &wm.reach[k], rp, 0u64, btp, self.time_s);
                            } else {
                                pack.bodies[slot] = self.build_body_f32(&wm.maps[k], mp, &wm.reach[k], rp, 0u64, self.time_s);
                            }
                        }
                        let p = &mut self.particles;
                        // SAFETY: argument order/types match ps_wall_map_project_shift_and_apply_multi_f32.
                        unsafe {
                            let mut b = s.launch_builder(&fast.f_project_shift_apply);
                            b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                                .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f);
                            if self.prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                            b.arg(&reach_dp_f)
                                .arg(&do_apply).arg(&self.period_z)
                                .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az)
                                .arg(&mut p.x).arg(&mut p.y).arg(&mut p.z);
                            b.launch(cfg(n))?;
                        }
                        drop(guards);
                    }
                    applied = apply_shift;
                } else {
                    for (k, (map, data)) in wm.maps.iter().zip(&wm.data).enumerate() {
                        let (r, o, _) = self.map_pose(map);
                        let p = &self.particles;
                        // SAFETY: argument order/types match ps_wall_map_project_shift; fluid buffers and ax/ay/az hold n_fluid entries.
                        unsafe {
                            let mut b = gpu.stream.launch_builder(&wm.f_project_shift);
                            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n).arg(data);
                            if let Some(bt) = wm.block_tables.get(k) {
                                let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                                b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                            }
                            b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                            for v in r.iter().flatten() { b.arg(v); }
                            b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&reach_dp).arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az);
                            if let Some(t) = wm.reach.get(k) { t.add(&mut b); }
                            b.launch(cfg(n))?;
                        }
                    }
                }
                self.wall_maps = Some(wm);
                self.timers.mark(s, Stage::ShiftProjection)?;
            }
        }
        Ok(applied)
    }

    /// Adami et al. 2012 per-wall pressure (`ps_wall_pressure`, M1-016) from the current state and neighbour lists.
    pub(super) fn launch_wall_pressure(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let s = &gpu.stream;
        let (n, nw) = (self.n_fluid, self.n_wall());
        let (h, c0, rho0) = (self.d.h_m, self.d.c0_m_s, self.rho0);
        let alpha = wendland_alpha(h);
        let [gx, gy, gz] = self.gravity;
        let wall_accel: i32 = self.prm.wall_acceleration_pressure.into();
        let clamp: i32 = self.prm.wall_pressure_non_negative.into();
        let max_nb = self.search.max_neighbours;
        let pooled: i32 = self.search.pool_entries().is_some().into();
        let p = &self.particles;
        // SAFETY: argument order/types match ps_wall_pressure; wall buffers hold n_wall entries, positions and
        // neighbour lists cover fluid + wall ids, rho/removed hold n_fluid.
        unsafe {
            let mut b = s.launch_builder(&self.f_wall_p);
            b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.rho).arg(&n).arg(&nw)
                .arg(&self.search.counts).arg(&self.search.list).arg(&self.search.offsets).arg(&pooled).arg(&max_nb).arg(&h).arg(&alpha).arg(&self.period_z)
                .arg(&rho0).arg(&c0).arg(&gx).arg(&gy).arg(&gz).arg(&wall_accel).arg(&self.wax).arg(&self.way).arg(&self.waz)
                .arg(&clamp).arg(&self.removed).arg(&mut self.pw);
            b.launch(cfg(nw))?;
        }
        Ok(())
    }

}
