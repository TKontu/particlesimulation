//! Exact-wall-map pose builders and multi-body GPU kernel launches.
use cudarc::driver::{DevicePtr, LaunchConfig, PushKernelArg};

use crate::timing::Stage;
use crate::wall_map::WallMap;
use crate::{Gpu, BLOCK_SIZE};

use super::device_types::{
    cfg, DeviceReach, DynErr, MapData, RatesPass, WallMapBodyF32, WallMapBodySparseF32,
    WallMapGuardBody, WallMapGuardBodySparse, WallMapGuardPack, WallMapGuardPackSparse,
    WallMapPackF32, WallMapPackSparseF32, PS_GUARD_HIT_CAP, PS_MAX_WALL_BODIES,
};
use super::oracles::wendland_alpha;
use super::params::ViscosityForm;
use super::solver::Solver;

impl Solver {
    /// Pose of a wall map at the start of the step: rotation, origin and angular velocity of its body.
    pub(super) fn map_pose(&self, map: &WallMap) -> ([[f64; 3]; 3], [f64; 3], [f64; 3]) { self.map_pose_at(map, self.time_s) }

    pub(super) fn map_pose_at(&self, map: &WallMap, t: f64) -> ([[f64; 3]; 3], [f64; 3], [f64; 3]) {
        match map.group {
            0 => ([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [0.0; 3], [0.0; 3]),
            g => {
                let b = &self.bodies[g as usize - 1];
                (b.rotation_matrix_with_start_angle(t, map.start_angle_rad), b.origin_m, b.angular_velocity(t))
            }
        }
    }

    pub(super) fn map_ptr<'a>(data: &'a MapData, s: &'a std::sync::Arc<cudarc::driver::CudaStream>) -> (u64, cudarc::driver::SyncOnDrop<'a>) {
        match data {
            MapData::Single(v) => v.device_ptr(s),
            MapData::Half(v) => v.device_ptr(s),
        }
    }

    pub(super) fn build_body_f32(&self, map: &WallMap, map_ptr: u64, reach: &DeviceReach, reach_ptr: u64, central_ptr: u64, t: f64) -> WallMapBodyF32 {
        let (r, o, w) = self.map_pose_at(map, t);
        let al = map.group.checked_sub(1).map_or([0.0; 3], |k| self.bodies[k as usize].angular_acceleration(t));
        let go = self.search.origin;
        WallMapBodyF32 {
            map: map_ptr,
            reach_bits: reach_ptr,
            central: central_ptr,
            nx: map.dims[0], ny: map.dims[1], nz: map.dims[2],
            bnx: reach.dims[0], bny: reach.dims[1], bnz: reach.dims[2],
            bshift: reach.shift, group: map.group,
            rel_ox: (go[0] - o[0]) as f32, rel_oy: (go[1] - o[1]) as f32, rel_oz: (go[2] - o[2]) as f32,
            mox: (o[0] - map.origin[0]) as f32, moy: (o[1] - map.origin[1]) as f32, moz: (o[2] - map.origin[2]) as f32,
            inv_step: (1.0 / map.step) as f32, dp: map.spacing as f32, inv_dp: (1.0 / map.spacing) as f32,
            dp_over_step: (map.spacing / map.step) as f32,
            r00: r[0][0] as f32, r01: r[0][1] as f32, r02: r[0][2] as f32,
            r10: r[1][0] as f32, r11: r[1][1] as f32, r12: r[1][2] as f32,
            r20: r[2][0] as f32, r21: r[2][1] as f32, r22: r[2][2] as f32,
            wx: w[0] as f32, wy: w[1] as f32, wz: w[2] as f32,
            alx: al[0] as f32, aly: al[1] as f32, alz: al[2] as f32,
            pad0: 0.0,
        }
    }

    pub(super) fn build_guard_body_f64(&self, map: &WallMap, map_ptr: u64, t: f64) -> WallMapGuardBody {
        let (r, o, w) = self.map_pose_at(map, t);
        WallMapGuardBody {
            map: map_ptr,
            ox: o[0], oy: o[1], oz: o[2],
            mx: map.origin[0], my: map.origin[1], mz: map.origin[2],
            step: map.step, dp: map.spacing,
            r00: r[0][0], r01: r[0][1], r02: r[0][2],
            r10: r[1][0], r11: r[1][1], r12: r[1][2],
            r20: r[2][0], r21: r[2][1], r22: r[2][2],
            wx: w[0], wy: w[1], wz: w[2],
            nx: map.dims[0], ny: map.dims[1], nz: map.dims[2], group: map.group,
        }
    }

    #[allow(clippy::too_many_arguments)] // mirrors CUDA WallMapBodySparseF32 pack fields directly
    pub(super) fn build_body_sparse_f32(&self, map: &WallMap, map_ptr: u64, reach: &DeviceReach, reach_ptr: u64, central_ptr: u64, bt_ptr: u64, t: f64) -> WallMapBodySparseF32 {
        let b = self.build_body_f32(map, map_ptr, reach, reach_ptr, central_ptr, t);
        let meta = map.sparse_meta.expect("sparse_meta");
        WallMapBodySparseF32 {
            map: b.map, reach_bits: b.reach_bits, central: b.central, block_table: bt_ptr,
            nx: b.nx, ny: b.ny, nz: b.nz, tnx: meta.brick_dims[0], tny: meta.brick_dims[1],
            bnx: b.bnx, bny: b.bny, bnz: b.bnz, bshift: b.bshift, group: b.group,
            rel_ox: b.rel_ox, rel_oy: b.rel_oy, rel_oz: b.rel_oz,
            mox: b.mox, moy: b.moy, moz: b.moz,
            inv_step: b.inv_step, dp: b.dp, inv_dp: b.inv_dp, dp_over_step: b.dp_over_step,
            r00: b.r00, r01: b.r01, r02: b.r02,
            r10: b.r10, r11: b.r11, r12: b.r12,
            r20: b.r20, r21: b.r21, r22: b.r22,
            wx: b.wx, wy: b.wy, wz: b.wz,
            alx: b.alx, aly: b.aly, alz: b.alz,
            pad0: 0.0,
        }
    }

    pub(super) fn build_guard_body_sparse_f64(&self, map: &WallMap, map_ptr: u64, bt_ptr: u64, t: f64) -> WallMapGuardBodySparse {
        let g = self.build_guard_body_f64(map, map_ptr, t);
        let meta = map.sparse_meta.expect("sparse_meta");
        WallMapGuardBodySparse {
            map: g.map, block_table: bt_ptr,
            ox: g.ox, oy: g.oy, oz: g.oz,
            mx: g.mx, my: g.my, mz: g.mz,
            step: g.step, dp: g.dp,
            r00: g.r00, r01: g.r01, r02: g.r02,
            r10: g.r10, r11: g.r11, r12: g.r12,
            r20: g.r20, r21: g.r21, r22: g.r22,
            wx: g.wx, wy: g.wy, wz: g.wz,
            nx: g.nx, ny: g.ny, nz: g.nz, group: g.group,
            tnx: meta.brick_dims[0], tny: meta.brick_dims[1],
        }
    }

    /// What the walls without wall particles add to the rates just computed (`ps_wall_map_rates`, M1-080): one launch per body; none without the option.
    pub(super) fn launch_map_rates(&mut self, gpu: &Gpu, pass: RatesPass) -> Result<(), DynErr> {
        let Some(m) = &self.wall_maps else { return Ok(()) };
        if let Some(fast) = &m.fast {
            let ll = self.listless.as_ref().expect("wall_map_fast_f32 requires listless_float4");
            let s = &gpu.stream;
            let (n, prm) = (self.n_fluid, &self.prm);
            let [grid_nx, grid_ny, _] = self.search.dims;
            let [grid_ox, grid_oy, grid_oz] = self.search.origin;
            let (cell_d, cell_z_d) = (self.search.cell, self.search.cell_z);
            let (cell_f, cell_z_f) = (cell_d as f32, cell_z_d as f32);
            let [gx_d, gy_d, gz_d] = self.gravity;
            let (gx_f, gy_f, gz_f) = (gx_d as f32, gy_d as f32, gz_d as f32);
            let reach_f = self.d.support_m as f32;
            let rho0_f = self.rho0 as f32;
            let c0_f = self.d.c0_m_s as f32;
            let inv_c0_f = (1.0 / self.d.c0_m_s) as f32;
            let c02_f = (self.d.c0_m_s * self.d.c0_m_s) as f32;
            let mu_f = prm.viscosity_pa_s as f32;
            let flag = |b: bool| -> i32 { b.into() };
            let (limiter, corner_exact_normal, corner_convex_only, wall_pclamp, pfloor_on) = (
                flag(prm.riemann_dissipation_limiter),
                flag(prm.wall_map_corner_exact_normal), flag(prm.wall_map_corner_exact_normal),
                flag(prm.wall_pressure_non_negative), flag(prm.tensile_pressure_floor_pa.is_some()),
            );
            let pfloor_f = prm.tensile_pressure_floor_pa.unwrap_or(0.0) as f32;
            let pinch_relief = flag(prm.wall_map_pinch_relief);
            let ksum_splash_gate = flag(prm.wall_map_ksum_splash_gate);
            let turbulent_wall_stress = flag(prm.wall_map_turbulent_wall_stress);
            let by_body = flag(pass == RatesPass::ByBody);
            let n_maps = m.maps.len();
            for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                let mut pack = WallMapPackF32 { count: (end - start) as u32, ..Default::default() };
                let mut pack_sparse = WallMapPackSparseF32 { count: (end - start) as u32, ..Default::default() };
                let mut guards = Vec::with_capacity(4 * (end - start));
                for (slot, k) in (start..end).enumerate() {
                    let (mp, g1) = Self::map_ptr(&m.data[k], s);
                    let (rp, g2) = m.reach[k].bits.device_ptr(s);
                    let cp = if let Some(c) = m.central.get(k) {
                        let (p, g3) = c.device_ptr(s);
                        guards.push(g3);
                        p
                    } else { 0u64 };
                    guards.push(g1);
                    guards.push(g2);
                    if prm.wall_map_sparse {
                        let (btp, g4) = m.block_tables[k].device_ptr(s);
                        guards.push(g4);
                        pack_sparse.bodies[slot] = self.build_body_sparse_f32(&m.maps[k], mp, &m.reach[k], rp, cp, btp, self.time_s);
                    } else {
                        pack.bodies[slot] = self.build_body_f32(&m.maps[k], mp, &m.reach[k], rp, cp, self.time_s);
                    }
                }
                if pass == RatesPass::DensityRate {
                    let need_clamp = prm.wall_pressure_non_negative || prm.wall_map_pinch_relief;
                    let f = if need_clamp { &fast.f_drho_clamp } else { &fast.f_drho_noclamp };
                    // SAFETY: argument order/types match ps_wall_map_drho_multi_f32_{noclamp,clamp}; guards keep device ptrs valid across launch.
                    unsafe {
                        let mut b = s.launch_builder(f);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                            .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f);
                        if prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                        b.arg(&gx_f).arg(&gy_f).arg(&gz_f)
                            .arg(&reach_f).arg(&rho0_f).arg(&c0_f).arg(&inv_c0_f).arg(&c02_f)
                            .arg(&wall_pclamp).arg(&pfloor_on).arg(&pfloor_f)
                            .arg(&pinch_relief)
                            .arg(&mut self.drho);
                        b.launch(cfg(n))?;
                    }
                } else {
                    let write_drho = !prm.density_rate_from_new_velocity;
                    let central = prm.viscosity_form == ViscosityForm::MonaghanCentral;
                    let idx = (write_drho as usize) | ((self.record_loads as usize) << 1) | ((central as usize) << 2);
                    // SAFETY: argument order/types match ps_wall_map_rates_multi_f32_*; guards keep device ptrs valid across launch.
                    unsafe {
                        let mut b = s.launch_builder(&fast.f_rates[idx]);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                            .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f)
                            .arg(&grid_ox).arg(&grid_oy).arg(&grid_oz).arg(&cell_d).arg(&cell_z_d).arg(&self.period_z);
                        if prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                        b.arg(&gx_f).arg(&gy_f).arg(&gz_f)
                            .arg(&reach_f).arg(&self.d.particle_mass_kg).arg(&rho0_f).arg(&c0_f).arg(&inv_c0_f).arg(&c02_f).arg(&mu_f)
                            .arg(&limiter).arg(&corner_exact_normal).arg(&corner_convex_only)
                            .arg(&wall_pclamp).arg(&pfloor_on).arg(&pfloor_f)
                            .arg(&pinch_relief).arg(&by_body)
                            .arg(&self.ksum).arg(&ksum_splash_gate).arg(&turbulent_wall_stress)
                            .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho).arg(&mut self.wall_load);
                        let (cap, null) = (self.body_split.as_ref().map_or(0, |x| x.cap as u32), 0u64);
                        match self.body_split.as_mut() {
                            Some(x) => { b.arg(&mut x.owner).arg(&cap).arg(&mut x.count).arg(&mut x.key).arg(&mut x.load); }
                            None => { b.arg(&null).arg(&cap).arg(&null).arg(&null).arg(&null); }
                        }
                        b.launch(cfg(n))?;
                    }
                }
                drop(guards);
            }
            self.timers.mark(s, Stage::MapRates)?;
            return Ok(());
        }
        let Some(mut m) = self.wall_maps.take() else { return Ok(()) };
        let (n, p, prm) = (self.n_fluid, &self.particles, &self.prm);
        let flag = |b: bool| -> i32 { b.into() };
        let (limiter, corner_exact_normal, corner_convex_only, clamp, pfloor_on, pinch_relief) = (flag(prm.riemann_dissipation_limiter), flag(prm.wall_map_corner_exact_normal), flag(prm.wall_map_corner_exact_normal), flag(prm.wall_pressure_non_negative), flag(prm.tensile_pressure_floor_pa.is_some()), flag(prm.wall_map_pinch_relief));
        let pfloor = prm.tensile_pressure_floor_pa.unwrap_or(0.0);
        let (density_only, loads, by_body) = (flag(pass == RatesPass::DensityRate), flag(self.record_loads), flag(pass == RatesPass::ByBody));
        if prm.wall_map_pinch_relief {
            let scratch = m.pinch_scratch.as_mut().expect("pinch_scratch");
            let f_accum = m.f_pinch_accum.as_ref().expect("f_pinch_accum");
            gpu.stream.memset_zeros(scratch)?;
            for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
                let (r, o, w) = self.map_pose(map);
                // SAFETY: argument order/types match ps_wall_map_pinch_accum; scratch holds 8 * n_fluid entries.
                unsafe {
                    let mut b = gpu.stream.launch_builder(f_accum);
                    b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n).arg(data);
                    if let Some(bt) = m.block_tables.get(k) {
                        let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                        b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                    }
                    b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                    for v in r.iter().flatten() { b.arg(v); }
                    b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&w[0]).arg(&w[1]).arg(&w[2]).arg(&mut *scratch);
                    b.launch(cfg(n))?;
                }
            }
        }
        let null_ptr = 0u64;
        for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
            let (r, o, w) = self.map_pose(map);
            // M1-087: the weight of the liquid beside the wall, p_w = p_i + rho (g - a_w).(y - x).
            let ([gx, gy, gz], al) = (self.gravity, map.group.checked_sub(1).map_or([0.0; 3], |k| self.bodies[k as usize].angular_acceleration(self.time_s)));
            // SAFETY: argument order/types match ps_wall_map_rates; fluid buffers hold >= n_fluid entries, wall_load 12 rows of them, the map FIELDS numbers
            // per node; the split buffers are read and written only with by_body = 1. The kernels of the central
            // viscosity form take one more table, of CENTRAL_FIELDS numbers per node; `central` holds one per map exactly when f_rates is one of them.
            unsafe {
                let mut b = gpu.stream.launch_builder(&m.f_rates);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho).arg(&self.removed).arg(&n).arg(data);
                if let Some(bt) = m.block_tables.get(k) {
                    let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                    b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                }
                b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                for v in r.iter().flatten() { b.arg(v); }
                b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&w[0]).arg(&w[1]).arg(&w[2]).arg(&map.group)
                    .arg(&gx).arg(&gy).arg(&gz).arg(&al[0]).arg(&al[1]).arg(&al[2]).arg(&self.d.support_m).arg(&self.d.particle_mass_kg).arg(&self.rho0).arg(&self.d.c0_m_s).arg(&prm.viscosity_pa_s).arg(&limiter).arg(&corner_exact_normal).arg(&corner_convex_only).arg(&clamp).arg(&pfloor_on).arg(&pfloor)
                    .arg(&pinch_relief);
                match m.pinch_scratch.as_ref() {
                    Some(sc) => { b.arg(sc); }
                    None => { b.arg(&null_ptr); }
                }
                b.arg(&density_only).arg(&loads).arg(&by_body)
                    .arg(&mut self.ax).arg(&mut self.ay).arg(&mut self.az).arg(&mut self.drho).arg(&mut self.wall_load);
                let (cap, null) = (self.body_split.as_ref().map_or(0, |x| x.cap as u32), 0u64);
                match self.body_split.as_mut() {
                    Some(x) => { b.arg(&mut x.owner).arg(&cap).arg(&mut x.count).arg(&mut x.key).arg(&mut x.load); }
                    None => { b.arg(&null).arg(&cap).arg(&null).arg(&null).arg(&null); }
                }
                if let Some(c) = m.central.get(k) { b.arg(c); }
                if let Some(t) = m.reach.get(k) { t.add(&mut b); }
                b.launch(cfg(n))?;
            }
        }
        let writes_drho = pass == RatesPass::DensityRate || !prm.density_rate_from_new_velocity;
        if prm.wall_map_pinch_relief && writes_drho {
            let scratch = m.pinch_scratch.as_ref().expect("pinch_scratch");
            let f_fin = m.f_pinch_drho_finalize.as_ref().expect("f_pinch_drho_finalize");
            // SAFETY: argument order/types match ps_wall_map_pinch_drho_finalize.
            unsafe {
                let mut b = gpu.stream.launch_builder(f_fin);
                b.arg(&self.vx).arg(&self.vy).arg(&self.vz).arg(&self.rho)
                    .arg(&self.removed).arg(&n)
                    .arg(&self.rho0).arg(&self.d.c0_m_s).arg(scratch).arg(&mut self.drho);
                b.launch(cfg(n))?;
            }
        }
        self.wall_maps = Some(m);
        self.timers.mark(&gpu.stream, Stage::MapRates)?;
        Ok(())
    }

    /// The guard at the maps (`ps_wall_map_guard`, M1-087) on the liquid at the end of the step, one launch per body in its pose there; none without the
    /// option. It runs after the shift and before the collector and the drains, so no plane counts liquid that was in a wall.
    pub(super) fn launch_map_guard(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(mut m) = self.wall_maps.take() else { return Ok(()) };
        if let Some(g) = m.guard.as_mut() {
            gpu.stream.memset_zeros(&mut g.now)?;
            let (n, dt) = (self.n_fluid, self.d.dt_s);
            let t_end = (self.steps_done + 1) as f64 * dt;
            if let Some(fast) = m.fast.as_mut() {
                let s = &gpu.stream;
                let [grid_ox, grid_oy, grid_oz] = self.search.origin;
                let hit_count = fast.guard_hit_count.as_mut().expect("guard_hit_count");
                let hit_indices = fast.guard_hit_indices.as_mut().expect("guard_hit_indices");
                let n_maps = m.maps.len();
                let push_cfg = LaunchConfig { grid_dim: (16, 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 };
                for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                    let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                    s.memset_zeros(hit_count)?;
                    let mut pack = WallMapPackF32 { count: (end - start) as u32, ..Default::default() };
                    let mut gpack = WallMapGuardPack { count: (end - start) as u32, ..Default::default() };
                    let mut pack_sparse = WallMapPackSparseF32 { count: (end - start) as u32, ..Default::default() };
                    let mut gpack_sparse = WallMapGuardPackSparse { count: (end - start) as u32, ..Default::default() };
                    let mut guards = Vec::with_capacity(3 * (end - start));
                    for (slot, k) in (start..end).enumerate() {
                        let (mp, g1) = Self::map_ptr(&m.data[k], s);
                        let (rp, g2) = m.reach[k].bits.device_ptr(s);
                        guards.push(g1);
                        guards.push(g2);
                        if self.prm.wall_map_sparse {
                            let (btp, g3) = m.block_tables[k].device_ptr(s);
                            guards.push(g3);
                            pack_sparse.bodies[slot] = self.build_body_sparse_f32(&m.maps[k], mp, &m.reach[k], rp, 0u64, btp, t_end);
                            gpack_sparse.bodies[slot] = self.build_guard_body_sparse_f64(&m.maps[k], mp, btp, t_end);
                        } else {
                            pack.bodies[slot] = self.build_body_f32(&m.maps[k], mp, &m.reach[k], rp, 0u64, t_end);
                            gpack.bodies[slot] = self.build_guard_body_f64(&m.maps[k], mp, t_end);
                        }
                    }
                    let p = &mut self.particles;
                    let pinch_relief: i32 = self.prm.wall_map_pinch_relief.into();
                    // SAFETY: argument order/types match ps_wall_map_guard_multi_f32 and ps_wall_map_guard_pushback_f64.
                    unsafe {
                        let mut b = s.launch_builder(&fast.f_guard_multi);
                        b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n)
                            .arg(&grid_ox).arg(&grid_oy).arg(&grid_oz);
                        if self.prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                        b.arg(&PS_GUARD_HIT_CAP).arg(&mut *hit_count).arg(&mut *hit_indices);
                        b.launch(cfg(n))?;
                        let mut pb = s.launch_builder(&fast.f_guard_pushback);
                        pb.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                            .arg(&self.removed).arg(&n);
                        if self.prm.wall_map_sparse { pb.arg(&gpack_sparse); } else { pb.arg(&gpack); }
                        pb.arg(&self.d.particle_mass_kg).arg(&dt).arg(&pinch_relief)
                            .arg(&PS_GUARD_HIT_CAP).arg(&*hit_count).arg(&*hit_indices)
                            .arg(&mut g.totals).arg(&mut g.now).arg(&mut g.touched);
                        pb.launch(push_cfg)?;
                    }
                    drop(guards);
                }
            } else if let Some(f_wedge) = m.f_guard_wedge.as_ref() {
                let s = &gpu.stream;
                let n_maps = m.maps.len();
                for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                    let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                    let mut gpack = WallMapGuardPack { count: (end - start) as u32, ..Default::default() };
                    let mut gpack_sparse = WallMapGuardPackSparse { count: (end - start) as u32, ..Default::default() };
                    let mut guards = Vec::with_capacity(2 * (end - start));
                    for (slot, k) in (start..end).enumerate() {
                        let (mp, g1) = Self::map_ptr(&m.data[k], s);
                        guards.push(g1);
                        if self.prm.wall_map_sparse {
                            let (btp, g2) = m.block_tables[k].device_ptr(s);
                            guards.push(g2);
                            gpack_sparse.bodies[slot] = self.build_guard_body_sparse_f64(&m.maps[k], mp, btp, t_end);
                        } else {
                            gpack.bodies[slot] = self.build_guard_body_f64(&m.maps[k], mp, t_end);
                        }
                    }
                    let p = &mut self.particles;
                    // SAFETY: argument order/types match ps_wall_map_guard_wedge_f64; guards keep map device ptrs valid.
                    unsafe {
                        let mut pb = s.launch_builder(f_wedge);
                        pb.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz)
                            .arg(&self.removed).arg(&n);
                        if self.prm.wall_map_sparse { pb.arg(&gpack_sparse); } else { pb.arg(&gpack); }
                        pb.arg(&self.d.particle_mass_kg).arg(&dt)
                            .arg(&mut g.totals).arg(&mut g.now).arg(&mut g.touched);
                        pb.launch(cfg(n))?;
                    }
                    drop(guards);
                }
            } else {
                for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
                    let (r, o, w) = self.map_pose_at(map, t_end);
                    let p = &mut self.particles;
                    // SAFETY: argument order/types match ps_wall_map_guard; fluid buffers and `touched` hold >= n_fluid entries, the sums 9 and 6 per wall group.
                    unsafe {
                        let mut b = gpu.stream.launch_builder(&g.f);
                        b.arg(&mut p.x).arg(&mut p.y).arg(&mut p.z).arg(&mut self.vx).arg(&mut self.vy).arg(&mut self.vz).arg(&self.removed).arg(&n).arg(data);
                        if let Some(bt) = m.block_tables.get(k) {
                            let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                            b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                        }
                        b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                        for v in r.iter().flatten() { b.arg(v); }
                        b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&w[0]).arg(&w[1]).arg(&w[2]).arg(&map.group).arg(&self.d.particle_mass_kg).arg(&dt)
                            .arg(&mut g.totals).arg(&mut g.now).arg(&mut g.touched);
                        if let Some(t) = m.reach.get(k) { t.add(&mut b); }
                        b.launch(cfg(n))?;
                    }
                }
            }
            self.timers.mark(&gpu.stream, Stage::MapGuard)?;
        }
        self.wall_maps = Some(m);
        Ok(())
    }


    /// S (or direct GPU wall-fixed S_lat when `use_lat`, M1-103/M1-107) and G of all walls at the current positions, bodies as at the start of the step (`ps_wall_map_sums`, M1-080).
    pub(super) fn launch_map_sums(&mut self, gpu: &Gpu, use_lat: bool) -> Result<(), DynErr> {
        let Some(mut m) = self.wall_maps.take() else { return Ok(()) };
        let (n, p) = (self.n_fluid, &self.particles);
        let (h, alpha) = (self.d.h_m, wendland_alpha(self.d.h_m));
        if let Some(fast) = &m.fast {
            let ll = self.listless.as_ref().expect("wall_map_fast_f32 requires listless_float4");
            let s = &gpu.stream;
            let [grid_nx, grid_ny, _] = self.search.dims;
            let (cell_f, cell_z_f) = (self.search.cell as f32, self.search.cell_z as f32);
            let n_maps = m.maps.len();
            let pinch_relief: i32 = self.prm.wall_map_pinch_relief.into();
            if !use_lat {
                // Multi-body overwrite on first chunk eliminates the 11 MB memset_zeros(&mut m.sums).
                for start in (0..n_maps).step_by(PS_MAX_WALL_BODIES) {
                    let end = (start + PS_MAX_WALL_BODIES).min(n_maps);
                    let overwrite: i32 = (start == 0).into();
                    let mut pack = WallMapPackF32 { count: (end - start) as u32, ..Default::default() };
                    let mut pack_sparse = WallMapPackSparseF32 { count: (end - start) as u32, ..Default::default() };
                    let mut guards = Vec::with_capacity(3 * (end - start));
                    for (slot, k) in (start..end).enumerate() {
                        let (mp, g1) = Self::map_ptr(&m.data[k], s);
                        let (rp, g2) = m.reach[k].bits.device_ptr(s);
                        guards.push(g1);
                        guards.push(g2);
                        if self.prm.wall_map_sparse {
                            let (btp, g3) = m.block_tables[k].device_ptr(s);
                            guards.push(g3);
                            pack_sparse.bodies[slot] = self.build_body_sparse_f32(&m.maps[k], mp, &m.reach[k], rp, 0u64, btp, self.time_s);
                        } else {
                            pack.bodies[slot] = self.build_body_f32(&m.maps[k], mp, &m.reach[k], rp, 0u64, self.time_s);
                        }
                    }
                    // SAFETY: argument order/types match ps_wall_map_sums_multi_f32.
                    unsafe {
                        let mut b = s.launch_builder(&fast.f_sums_multi);
                        b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                            .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f);
                        if self.prm.wall_map_sparse { b.arg(&pack_sparse); } else { b.arg(&pack); }
                        b.arg(&overwrite).arg(&pinch_relief).arg(&mut m.sums);
                        b.launch(cfg(n))?;
                    }
                    drop(guards);
                }
            } else {
                let (h_f, inv_h_f, alpha_f) = (h as f32, (1.0 / h) as f32, alpha as f32);
                for k in 0..n_maps {
                    let overwrite: i32 = (k == 0).into();
                    let (mp, g1) = Self::map_ptr(&m.data[k], s);
                    let (rp, g2) = m.reach[k].bits.device_ptr(s);
                    let map = &m.maps[k];
                    let (anc_rel_x, anc_rel_y, anc_rel_z) = (
                        (map.anchor[0] - map.origin[0]) as f32,
                        (map.anchor[1] - map.origin[1]) as f32,
                        (map.anchor[2] - map.origin[2]) as f32,
                    );
                    let (shape_kind, cyl_cx, cyl_cy, cyl_cz, cyl_r, cyl_hl) = map.shape.cylindrical_params();
                    let (cyl_rel_x, cyl_rel_y, cyl_rel_z) = (
                        (cyl_cx - map.origin[0]) as f32,
                        (cyl_cy - map.origin[1]) as f32,
                        (cyl_cz - map.origin[2]) as f32,
                    );
                    let (cyl_r_f, cyl_hl_f) = (cyl_r as f32, cyl_hl as f32);
                    if self.prm.wall_map_sparse {
                        let (btp, g3) = m.block_tables[k].device_ptr(s);
                        let body = self.build_body_sparse_f32(map, mp, &m.reach[k], rp, 0u64, btp, self.time_s);
                        // SAFETY: argument order/types match ps_wall_map_sums_lat_f32 (sparse).
                        unsafe {
                            let mut b = s.launch_builder(&fast.f_sums_lat);
                            b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                                .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f)
                                .arg(&body)
                                .arg(&anc_rel_x).arg(&anc_rel_y).arg(&anc_rel_z)
                                .arg(&h_f).arg(&inv_h_f).arg(&alpha_f)
                                .arg(&shape_kind).arg(&cyl_rel_x).arg(&cyl_rel_y).arg(&cyl_rel_z).arg(&cyl_r_f).arg(&cyl_hl_f)
                                .arg(&overwrite).arg(&pinch_relief).arg(&mut m.sums);
                            b.launch(cfg(n))?;
                        }
                        drop((g1, g2, g3));
                    } else {
                        let body = self.build_body_f32(map, mp, &m.reach[k], rp, 0u64, self.time_s);
                        // SAFETY: argument order/types match ps_wall_map_sums_lat_f32.
                        unsafe {
                            let mut b = s.launch_builder(&fast.f_sums_lat);
                            b.arg(&ll.pos_drho_s).arg(&ll.vel_vol_s).arg(&self.search.sorted_keys).arg(&self.search.sorted_vals)
                                .arg(&n).arg(&grid_nx).arg(&grid_ny).arg(&cell_f).arg(&cell_z_f)
                                .arg(&body)
                                .arg(&anc_rel_x).arg(&anc_rel_y).arg(&anc_rel_z)
                                .arg(&h_f).arg(&inv_h_f).arg(&alpha_f)
                                .arg(&shape_kind).arg(&cyl_rel_x).arg(&cyl_rel_y).arg(&cyl_rel_z).arg(&cyl_r_f).arg(&cyl_hl_f)
                                .arg(&overwrite).arg(&pinch_relief).arg(&mut m.sums);
                            b.launch(cfg(n))?;
                        }
                        drop((g1, g2));
                    }
                }
            }
            self.wall_maps = Some(m);
            return Ok(());
        }
        gpu.stream.memset_zeros(&mut m.sums)?;
        let use_lat: i32 = use_lat.into();
        let pinch_relief: i32 = self.prm.wall_map_pinch_relief.into();
        for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
            let (r, o, _) = self.map_pose(map);
            let (shape_kind, cyl_cx, cyl_cy, cyl_cz, cyl_r, cyl_hl) = map.shape.cylindrical_params();
            // SAFETY: argument order/types match ps_wall_map_sums; the callers run only with an option that sizes `sums` to 4 (or 5) n_fluid.
            unsafe {
                let mut b = gpu.stream.launch_builder(&m.f_sums);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n).arg(data);
                if let Some(bt) = m.block_tables.get(k) {
                    let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                    b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                }
                b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                for v in r.iter().flatten() { b.arg(v); }
                b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&use_lat)
                    .arg(&map.anchor[0]).arg(&map.anchor[1]).arg(&map.anchor[2]).arg(&h).arg(&alpha)
                    .arg(&shape_kind).arg(&cyl_cx).arg(&cyl_cy).arg(&cyl_cz).arg(&cyl_r).arg(&cyl_hl)
                    .arg(&pinch_relief).arg(&mut m.sums);
                if let Some(t) = m.reach.get(k) { t.add(&mut b); }
                b.launch(cfg(n))?;
            }
        }
        self.wall_maps = Some(m);
        Ok(())
    }


    /// G (3) and global-frame R T R^T (6) of all wall maps at the current positions (`ps_wall_map_surface_sums`, M1-096).
    pub(super) fn launch_map_surface_sums(&mut self, gpu: &Gpu) -> Result<(), DynErr> {
        let Some(mut m) = self.wall_maps.take() else { return Ok(()) };
        gpu.stream.memset_zeros(&mut m.surface_sums)?;
        let (n, p) = (self.n_fluid, &self.particles);
        for (k, (map, data)) in m.maps.iter().zip(&m.data).enumerate() {
            let (r, o, _) = self.map_pose(map);
            // SAFETY: argument order/types match ps_wall_map_surface_sums; caller runs only when density_reset_two_sided sizes surface_sums to 9 n_fluid.
            unsafe {
                let mut b = gpu.stream.launch_builder(&m.f_surface_sums);
                b.arg(&p.x).arg(&p.y).arg(&p.z).arg(&self.removed).arg(&n).arg(data);
                if let Some(bt) = m.block_tables.get(k) {
                    let meta = map.sparse_meta.as_ref().expect("sparse_meta");
                    b.arg(bt).arg(&meta.brick_dims[0]).arg(&meta.brick_dims[1]);
                }
                b.arg(&map.dims[0]).arg(&map.dims[1]).arg(&map.dims[2]).arg(&map.origin[0]).arg(&map.origin[1]).arg(&map.origin[2]).arg(&map.step).arg(&map.spacing);
                for v in r.iter().flatten() { b.arg(v); }
                b.arg(&o[0]).arg(&o[1]).arg(&o[2]).arg(&mut m.surface_sums);
                if let Some(t) = m.reach.get(k) { t.add(&mut b); }
                b.launch(cfg(n))?;
            }
        }
        self.wall_maps = Some(m);
        Ok(())
    }

}
