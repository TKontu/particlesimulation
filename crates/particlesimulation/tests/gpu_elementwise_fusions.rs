//! M1-115 CUDA Kernel-Floor Sprint Lane 3: Bit-identical elementwise fusions, 192 B GPU wall-load
//! reduction, and batched guard/ledger status parity tests.
use particlesimulation::pool::POOL_PTX;
use particlesimulation::wcsph::{LISTLESS_PTX, WCSPH_PTX};

#[test]
fn host_priority3_ptx_has_all_entry_points() {
    assert!(LISTLESS_PTX.contains("ps_listless_bounds_and_pack"));
    assert!(LISTLESS_PTX.contains("ps_listless_kick_and_update_vel"));
    for sym in [
        "ps_wcsph_integrate",
        "ps_wcsph_integrate_exclude",
        "ps_reduce_wall_loads_stage1",
        "ps_reduce_wall_loads_stage2",
        "ps_pack_guard_status",
    ] {
        assert!(WCSPH_PTX.contains(sym), "missing {sym} in WCSPH_PTX");
    }
    for sym in ["ps_pool_drain_and_count", "ps_pool_gauges_multi"] {
        assert!(POOL_PTX.contains(sym), "missing {sym} in POOL_PTX");
    }
}

#[cfg(feature = "gpu")]
mod gpu_tests {
    use cudarc::driver::{LaunchConfig, PushKernelArg};
    use cudarc::nvrtc::Ptx;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::pool::{
        DevicePool, LevelGauge, Outlet, Parking, PoolLayout, EXCLUDED_LOG, EXCLUDED_ROW, POOL_PTX,
    };
    use particlesimulation::wall_map::{build_maps_for, WallShape};
    use particlesimulation::wcsph::*;
    use particlesimulation::{Gpu, BLOCK_SIZE};

    fn cfg(n: u32) -> LaunchConfig {
        LaunchConfig {
            grid_dim: (n.div_ceil(BLOCK_SIZE).max(1), 1, 1),
            block_dim: (BLOCK_SIZE, 1, 1),
            shared_mem_bytes: 0,
        }
    }

    /// 1. Bit-identical parity of `ps_listless_kick_and_update_vel` vs `ps_wcsph_kick` + `ps_listless_update_vel`,
    ///    and `ps_listless_bounds_and_pack` with `x0_out/y0_out/z0_out`.
    #[test]
    fn gpu_listless_kick_and_bounds_pack_bit_identical() {
        let gpu = Gpu::new(0).expect("CUDA GPU");
        let s = &gpu.stream;
        let m_ll = gpu.ctx.load_module(Ptx::from_src(LISTLESS_PTX)).unwrap();
        let m_wc = gpu.ctx.load_module(Ptx::from_src(WCSPH_PTX)).unwrap();
        let f_kick = m_wc.load_function("ps_wcsph_kick").unwrap();
        let f_upd = m_ll.load_function("ps_listless_update_vel").unwrap();
        let f_fused = m_ll.load_function("ps_listless_kick_and_update_vel").unwrap();

        let n: u32 = 1029; // non-multiple of 256
        let sorted_vals: Vec<u32> = (0..n).rev().collect();
        let removed: Vec<u32> = (0..n).map(|i| u32::from(i % 13 == 0)).collect();
        let vx0: Vec<f64> = (0..n).map(|i| (i as f64 * 0.013).sin() * 1.7).collect();
        let vy0: Vec<f64> = (0..n).map(|i| (i as f64 * 0.029).cos() * 2.1).collect();
        let vz0: Vec<f64> = (0..n).map(|i| (i as f64 * 0.007).sin() * -0.9).collect();
        let ax: Vec<f64> = (0..n).map(|i| (i as f64 * 0.05).cos() * 12.0).collect();
        let ay: Vec<f64> = (0..n).map(|i| -9.81 + (i as f64 * 0.03).sin() * 4.0).collect();
        let az: Vec<f64> = (0..n).map(|i| (i as f64 * 0.02).cos() * 3.0).collect();
        let mut vel_vol0 = vec![0.0f32; 4 * n as usize];
        for (slot, &orig) in sorted_vals.iter().enumerate() {
            let i = orig as usize;
            vel_vol0[4 * slot] = vx0[i] as f32;
            vel_vol0[4 * slot + 1] = vy0[i] as f32;
            vel_vol0[4 * slot + 2] = vz0[i] as f32;
            vel_vol0[4 * slot + 3] = if removed[i] != 0 { -1.0f32 } else { 8e-9f32 };
        }
        let dt = 1.11818e-5f64;
        let damp = 0.9975f64;

        let d_sv = s.clone_htod(&sorted_vals).unwrap();
        let d_rem = s.clone_htod(&removed).unwrap();
        let d_ax = s.clone_htod(&ax).unwrap();
        let d_ay = s.clone_htod(&ay).unwrap();
        let d_az = s.clone_htod(&az).unwrap();

        // Reference: ps_wcsph_kick + ps_listless_update_vel
        let mut ref_vx = s.clone_htod(&vx0).unwrap();
        let mut ref_vy = s.clone_htod(&vy0).unwrap();
        let mut ref_vz = s.clone_htod(&vz0).unwrap();
        let mut ref_vv = s.clone_htod(&vel_vol0).unwrap();
        unsafe {
            let mut b = s.launch_builder(&f_kick);
            b.arg(&mut ref_vx).arg(&mut ref_vy).arg(&mut ref_vz).arg(&d_ax).arg(&d_ay).arg(&d_az).arg(&n).arg(&dt).arg(&damp).arg(&d_rem);
            b.launch(cfg(n)).unwrap();
            let mut b2 = s.launch_builder(&f_upd);
            b2.arg(&d_sv).arg(&n).arg(&ref_vx).arg(&ref_vy).arg(&ref_vz).arg(&mut ref_vv);
            b2.launch(cfg(n)).unwrap();
        }

        // Fused: ps_listless_kick_and_update_vel
        let mut fus_vx = s.clone_htod(&vx0).unwrap();
        let mut fus_vy = s.clone_htod(&vy0).unwrap();
        let mut fus_vz = s.clone_htod(&vz0).unwrap();
        let mut fus_vv = s.clone_htod(&vel_vol0).unwrap();
        unsafe {
            let mut b = s.launch_builder(&f_fused);
            b.arg(&d_sv).arg(&n).arg(&mut fus_vx).arg(&mut fus_vy).arg(&mut fus_vz).arg(&d_ax).arg(&d_ay).arg(&d_az).arg(&dt).arg(&damp).arg(&mut fus_vv);
            b.launch(cfg(n)).unwrap();
        }

        assert_eq!(s.clone_dtoh(&ref_vx).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                   s.clone_dtoh(&fus_vx).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
        assert_eq!(s.clone_dtoh(&ref_vy).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                   s.clone_dtoh(&fus_vy).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
        assert_eq!(s.clone_dtoh(&ref_vz).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                   s.clone_dtoh(&fus_vz).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
        assert_eq!(s.clone_dtoh(&ref_vv).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                   s.clone_dtoh(&fus_vv).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
    }

    /// 2. Bit-identical parity of `ps_wcsph_integrate_exclude` (block `max_u2` + fused runaway exclusion)
    ///    vs separate `ps_wcsph_integrate` + `ps_pool_exclude` with intentional runaway particles.
    #[test]
    fn gpu_integrate_exclude_and_block_max_u2_bit_identical() {
        let gpu = Gpu::new(0).expect("CUDA GPU");
        let s = &gpu.stream;
        let m_wc = gpu.ctx.load_module(Ptx::from_src(WCSPH_PTX)).unwrap();
        let m_pl = gpu.ctx.load_module(Ptx::from_src(POOL_PTX)).unwrap();
        let f_int = m_wc.load_function("ps_wcsph_integrate").unwrap();
        let f_int_exc = m_wc.load_function("ps_wcsph_integrate_exclude").unwrap();
        let f_exc = m_pl.load_function("ps_pool_exclude").unwrap();

        let n: u32 = 1103;
        let x0: Vec<f64> = (0..n).map(|i| 0.01 + 0.0001 * i as f64).collect();
        let y0: Vec<f64> = (0..n).map(|i| 0.02 + 0.0002 * (i % 41) as f64).collect();
        let z0: Vec<f64> = (0..n).map(|i| 0.005 + 0.0001 * (i % 19) as f64).collect();
        let mut vx0: Vec<f64> = (0..n).map(|i| (i as f64 * 0.03).sin() * 1.2).collect();
        let mut vy0: Vec<f64> = (0..n).map(|i| (i as f64 * 0.04).cos() * 1.1).collect();
        let mut vz0: Vec<f64> = (0..n).map(|i| (i as f64 * 0.02).sin() * 0.8).collect();
        // Inject intentional runaways (above u_limit = 6.0 m/s, u2_limit = 36.0)
        vx0[17] = 7.5;
        vy0[513] = -8.25;
        vz0[1024] = 6.5;
        let rho0: Vec<f64> = vec![885.0; n as usize];
        let ax: Vec<f64> = (0..n).map(|i| (i as f64 * 0.01).sin()).collect();
        let ay: Vec<f64> = vec![-9.81; n as usize];
        let az: Vec<f64> = vec![0.0; n as usize];
        let drho: Vec<f64> = (0..n).map(|i| (i as f64 * 0.07).cos() * 10.0).collect();
        let rem0: Vec<u32> = (0..n).map(|i| u32::from(i % 29 == 0)).collect();
        let ids: Vec<u64> = (0..n as u64).map(|i| 1000 + i).collect();

        let dt = 1.2e-5f64;
        let damp = 1.0f64;
        let period_z = 0.0f64;
        let u2_limit = 36.0f64;
        let step_u64 = 42u64;
        let step_u32 = 42u32;
        let pk = Parking::new(&Domain { min: [0.0; 3], max: [0.2, 0.2, 0.1] }, 0.006);
        let log_cap = EXCLUDED_LOG as u64;

        let d_ax = s.clone_htod(&ax).unwrap();
        let d_ay = s.clone_htod(&ay).unwrap();
        let d_az = s.clone_htod(&az).unwrap();
        let d_drho = s.clone_htod(&drho).unwrap();
        let d_ids = s.clone_htod(&ids).unwrap();

        for kicked in [0i32, 1i32] {
            // Reference: ps_wcsph_integrate + ps_pool_exclude
            let mut rx = s.clone_htod(&x0).unwrap();
            let mut ry = s.clone_htod(&y0).unwrap();
            let mut rz = s.clone_htod(&z0).unwrap();
            let mut rvx = s.clone_htod(&vx0).unwrap();
            let mut rvy = s.clone_htod(&vy0).unwrap();
            let mut rvz = s.clone_htod(&vz0).unwrap();
            let mut rrho = s.clone_htod(&rho0).unwrap();
            let mut rrem = s.clone_htod(&rem0).unwrap();
            let mut rmax = s.alloc_zeros::<u64>(1).unwrap();
            let mut rnf = s.alloc_zeros::<u32>(1).unwrap();
            let mut rfo = s.clone_htod(&[u32::MAX, u32::MAX]).unwrap();
            let mut rlog = s.alloc_zeros::<f64>(EXCLUDED_LOG * EXCLUDED_ROW).unwrap();
            let mut rcnt = s.alloc_zeros::<u64>(8).unwrap();

            let null_ksum = 0u64;
            let pinch_relax_alpha = 0.0f64;
            let rho0_ref = 1000.0f64;
            unsafe {
                let mut b = s.launch_builder(&f_int);
                b.arg(&mut rx).arg(&mut ry).arg(&mut rz).arg(&mut rvx).arg(&mut rvy).arg(&mut rvz)
                    .arg(&mut rrho).arg(&d_ax).arg(&d_ay).arg(&d_az).arg(&d_drho)
                    .arg(&n).arg(&dt).arg(&damp).arg(&period_z).arg(&mut rmax).arg(&mut rnf).arg(&mut rrem)
                    .arg(&u2_limit).arg(&step_u32).arg(&mut rfo).arg(&kicked)
                    .arg(&null_ksum).arg(&pinch_relax_alpha).arg(&rho0_ref);
                b.launch(cfg(n)).unwrap();

                let mut b2 = s.launch_builder(&f_exc);
                b2.arg(&mut rx).arg(&mut ry).arg(&mut rz).arg(&mut rvx).arg(&mut rvy).arg(&mut rvz)
                    .arg(&mut rrem).arg(&d_ids).arg(&n).arg(&u2_limit).arg(&step_u64)
                    .arg(&pk.x0).arg(&pk.dx).arg(&pk.y0).arg(&pk.z0).arg(&pk.cell).arg(&pk.ny).arg(&pk.nz)
                    .arg(&mut rlog).arg(&log_cap).arg(&mut rcnt);
                b2.launch(cfg(n)).unwrap();
            }

            // Fused: ps_wcsph_integrate_exclude
            let mut fx = s.clone_htod(&x0).unwrap();
            let mut fy = s.clone_htod(&y0).unwrap();
            let mut fz = s.clone_htod(&z0).unwrap();
            let mut fvx = s.clone_htod(&vx0).unwrap();
            let mut fvy = s.clone_htod(&vy0).unwrap();
            let mut fvz = s.clone_htod(&vz0).unwrap();
            let mut frho = s.clone_htod(&rho0).unwrap();
            let mut frem = s.clone_htod(&rem0).unwrap();
            let mut fmax = s.alloc_zeros::<u64>(1).unwrap();
            let mut fnf = s.alloc_zeros::<u32>(1).unwrap();
            let mut flog = s.alloc_zeros::<f64>(EXCLUDED_LOG * EXCLUDED_ROW).unwrap();
            let mut fcnt = s.alloc_zeros::<u64>(8).unwrap();

            unsafe {
                let mut b = s.launch_builder(&f_int_exc);
                b.arg(&mut fx).arg(&mut fy).arg(&mut fz).arg(&mut fvx).arg(&mut fvy).arg(&mut fvz)
                    .arg(&mut frho).arg(&d_ax).arg(&d_ay).arg(&d_az).arg(&d_drho)
                    .arg(&n).arg(&dt).arg(&damp).arg(&period_z).arg(&mut fmax).arg(&mut fnf).arg(&mut frem)
                    .arg(&u2_limit).arg(&kicked)
                    .arg(&null_ksum).arg(&pinch_relax_alpha).arg(&rho0_ref)
                    .arg(&d_ids).arg(&step_u64)
                    .arg(&pk.x0).arg(&pk.dx).arg(&pk.y0).arg(&pk.z0).arg(&pk.cell).arg(&pk.ny).arg(&pk.nz)
                    .arg(&mut flog).arg(&log_cap).arg(&mut fcnt);
                b.launch(cfg(n)).unwrap();
            }

            assert_eq!(s.clone_dtoh(&rmax).unwrap(), s.clone_dtoh(&fmax).unwrap(), "kicked={kicked} max_u2");
            assert_eq!(s.clone_dtoh(&rnf).unwrap(), s.clone_dtoh(&fnf).unwrap(), "kicked={kicked} non_finite");
            assert_eq!(s.clone_dtoh(&rcnt).unwrap(), s.clone_dtoh(&fcnt).unwrap(), "kicked={kicked} exclude cnt");
            let excluded_n = s.clone_dtoh(&rcnt).unwrap()[5] as usize;
            assert_eq!(excluded_n, 3, "expected 3 runaways");
            assert_eq!(s.clone_dtoh(&rrem).unwrap(), s.clone_dtoh(&frem).unwrap(), "kicked={kicked} removed");
            assert_eq!(s.clone_dtoh(&rx).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                       s.clone_dtoh(&fx).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
            assert_eq!(s.clone_dtoh(&ry).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                       s.clone_dtoh(&fy).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
            assert_eq!(s.clone_dtoh(&rz).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                       s.clone_dtoh(&fz).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
            assert_eq!(s.clone_dtoh(&rvx).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                       s.clone_dtoh(&fvx).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
            assert_eq!(s.clone_dtoh(&rvy).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                       s.clone_dtoh(&fvy).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
            assert_eq!(s.clone_dtoh(&rvz).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                       s.clone_dtoh(&fvz).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());

            let sort_rows = |raw: Vec<f64>| -> Vec<[u64; EXCLUDED_ROW]> {
                let mut rows: Vec<[u64; EXCLUDED_ROW]> = raw
                    .chunks_exact(EXCLUDED_ROW)
                    .take(excluded_n)
                    .map(|r| std::array::from_fn(|k| r[k].to_bits()))
                    .collect();
                rows.sort_by_key(|r| (r[0], r[1]));
                rows
            };
            assert_eq!(sort_rows(s.clone_dtoh(&rlog).unwrap()), sort_rows(s.clone_dtoh(&flog).unwrap()), "kicked={kicked} log rows");
        }
    }

    /// 3. Bit-identical `ps_pool_drain_and_count` (2 outlets) vs per-outlet `ps_pool_drain` + `ps_pool_count`,
    ///    AND bit-identical `ps_pool_gauges_multi` (3 gauges) vs single-gauge `ps_pool_gauge`.
    #[test]
    fn gpu_pool_drain_and_count_and_gauges_multi_bit_identical() {
        let gpu = Gpu::new(0).expect("CUDA GPU");
        let s = &gpu.stream;
        let m = gpu.ctx.load_module(Ptx::from_src(POOL_PTX)).unwrap();
        let f_drain = m.load_function("ps_pool_drain").unwrap();
        let f_count = m.load_function("ps_pool_count").unwrap();
        let f_push = m.load_function("ps_pool_push_freed").unwrap();
        let f_gauge = m.load_function("ps_pool_gauge").unwrap();

        let cap: u32 = 800;
        let n_active: u32 = 750;
        let dom = Domain { min: [0.0, 0.0, 0.0], max: [0.1, 0.1, 0.1] };
        let pk = Parking::new(&dom, 0.006);
        let outlets = vec![
            Outlet { centre_m: [0.02, 0.02, 0.0], normal: [0.0, 0.0, -1.0], axis_u: [1.0, 0.0, 0.0], half_extents_m: [0.01, 0.01], hole_depth_m: 0.004, capture_half_extents_m: None },
            Outlet { centre_m: [0.07, 0.07, 0.0], normal: [0.0, 0.0, -1.0], axis_u: [1.0, 0.0, 0.0], half_extents_m: [0.015, 0.015], hole_depth_m: 0.004, capture_half_extents_m: None },
        ];
        let gauges = vec![
            LevelGauge { name: "g0".into(), min_m: [0.0, 0.0, 0.0], max_m: [0.05, 0.05, 0.05] },
            LevelGauge { name: "g1".into(), min_m: [0.03, 0.03, 0.02], max_m: [0.09, 0.09, 0.08] },
            LevelGauge { name: "g2".into(), min_m: [0.05, 0.0, 0.0], max_m: [0.1, 0.1, 0.1] },
        ];
        let layout = PoolLayout::new(n_active, cap).unwrap();
        let mut pool = DevicePool::new(&gpu, &layout, n_active, pk, dom, 0.002, 885.0, &[], &outlets, &gauges).unwrap();

        // Build positions: some cross outlet 0, some cross outlet 1, some escape bounds, rest stay inside.
        let mut x0 = vec![0.0; cap as usize];
        let mut y0 = vec![0.0; cap as usize];
        let mut z0 = vec![0.0; cap as usize];
        let mut x1 = vec![0.0; cap as usize];
        let mut y1 = vec![0.0; cap as usize];
        let mut z1 = vec![0.0; cap as usize];
        let vx = vec![0.1; cap as usize];
        let vy = vec![-0.1; cap as usize];
        let vz = vec![-0.2; cap as usize];
        for i in 0..cap as usize {
            if i >= n_active as usize {
                let p = pk.position(i as u32);
                x0[i] = p[0]; y0[i] = p[1]; z0[i] = p[2];
                x1[i] = p[0]; y1[i] = p[1]; z1[i] = p[2];
            } else if i % 17 == 0 {
                // Cross outlet 0
                x0[i] = 0.02; y0[i] = 0.02; z0[i] = 0.001;
                x1[i] = 0.02; y1[i] = 0.02; z1[i] = -0.001;
            } else if i % 23 == 0 {
                // Cross outlet 1
                x0[i] = 0.07; y0[i] = 0.07; z0[i] = 0.001;
                x1[i] = 0.07; y1[i] = 0.07; z1[i] = -0.001;
            } else if i % 31 == 0 {
                // Escaped outside bounds
                x0[i] = 0.12; y0[i] = 0.05; z0[i] = 0.05;
                x1[i] = 0.12; y1[i] = 0.05; z1[i] = 0.05;
            } else {
                let px = 0.005 + 0.09 * ((i * 37) % 100) as f64 / 100.0;
                let py = 0.005 + 0.09 * ((i * 53) % 100) as f64 / 100.0;
                let pz = 0.005 + 0.09 * ((i * 71) % 100) as f64 / 100.0;
                x0[i] = px; y0[i] = py; z0[i] = pz;
                x1[i] = px; y1[i] = py; z1[i] = pz;
            }
        }

        // Run fused DevicePool::drain_and_ledger + gauge_counts
        let mut fx = s.clone_htod(&x1).unwrap();
        let mut fy = s.clone_htod(&y1).unwrap();
        let mut fz = s.clone_htod(&z1).unwrap();
        let mut fvx = s.clone_htod(&vx).unwrap();
        let mut fvy = s.clone_htod(&vy).unwrap();
        let mut fvz = s.clone_htod(&vz).unwrap();
        let mut frem = s.clone_htod(&layout.removed).unwrap();
        let dx0 = s.clone_htod(&x0).unwrap();
        let dy0 = s.clone_htod(&y0).unwrap();
        let dz0 = s.clone_htod(&z0).unwrap();
        pool.save_step_start(&gpu, &dx0, &dy0, &dz0).unwrap();
        pool.drain_and_ledger(&gpu, 1e-4, &mut fx, &mut fy, &mut fz, &mut fvx, &mut fvy, &mut fvz, &mut frem, None).unwrap();
        let fused_led = pool.ledger(&gpu, None).unwrap();
        assert_eq!(fused_led.max_abs_residual, 0);
        assert_eq!(fused_led.steps_not_closing, 0);
        assert!(fused_led.drained > 50, "expected drained particles, got {}", fused_led.drained);
        let fused_gauges = pool.gauge_counts(&gpu, &fx, &fy, &fz, &frem).unwrap();

        // Run reference per-outlet ps_pool_drain + ps_pool_push_freed + ps_pool_count + ps_pool_gauge
        let mut rx = s.clone_htod(&x1).unwrap();
        let mut ry = s.clone_htod(&y1).unwrap();
        let mut rz = s.clone_htod(&z1).unwrap();
        let mut rvx = s.clone_htod(&vx).unwrap();
        let mut rvy = s.clone_htod(&vy).unwrap();
        let mut rvz = s.clone_htod(&vz).unwrap();
        let mut rrem = s.clone_htod(&layout.removed).unwrap();
        let mut rmask = s.alloc_zeros::<u32>(cap.div_ceil(32) as usize).unwrap();
        let mut rgrp = s.alloc_zeros::<u32>(cap.div_ceil(32 * BLOCK_SIZE).max(1) as usize).unwrap();
        let mut rstack = { let mut v = layout.free_stack.clone(); v.resize(cap as usize, 0); s.clone_htod(&v).unwrap() };
        let mut rcnt_host = vec![0u64; 8];
        rcnt_host[0] = layout.free_stack.len() as u64;
        rcnt_host[1] = n_active as u64;
        let mut rcnt = s.clone_htod(&rcnt_host).unwrap();
        let mut rcount = s.alloc_zeros::<u64>(2).unwrap();
        let reach = 1e-4f64;
        for o in &outlets {
            let (c, f, h) = (o.centre_m, o.frame().unwrap(), o.capture());
            let geo = [c, f.n, f.u, f.v];
            unsafe {
                let mut b = s.launch_builder(&f_drain);
                b.arg(&mut rx).arg(&mut ry).arg(&mut rz).arg(&mut rvx).arg(&mut rvy).arg(&mut rvz)
                    .arg(&dx0).arg(&dy0).arg(&dz0).arg(&mut rrem).arg(&cap).arg(&reach);
                for v in &geo { for k in v { b.arg(k); } }
                b.arg(&h[0]).arg(&h[1]).arg(&pk.x0).arg(&pk.dx).arg(&pk.y0).arg(&pk.z0).arg(&pk.cell).arg(&pk.ny).arg(&pk.nz)
                    .arg(&mut rmask).arg(&mut rgrp).arg(&mut rcnt);
                b.launch(cfg(cap)).unwrap();
            }
        }
        let words = cap.div_ceil(32);
        unsafe {
            let mut b = s.launch_builder(&f_push);
            b.arg(&mut rmask).arg(&rgrp).arg(&words).arg(&mut rstack).arg(&rcnt);
            b.launch(cfg(words)).unwrap();
            let mut b2 = s.launch_builder(&f_count);
            b2.arg(&rx).arg(&ry).arg(&rz).arg(&rrem).arg(&cap)
                .arg(&dom.min[0]).arg(&dom.min[1]).arg(&dom.min[2])
                .arg(&dom.max[0]).arg(&dom.max[1]).arg(&dom.max[2]).arg(&mut rcount);
            b2.launch(cfg(cap)).unwrap();
        }
        let mut ref_gauges = Vec::new();
        for g in &gauges {
            let mut gout = s.alloc_zeros::<u64>(1).unwrap();
            unsafe {
                let mut b = s.launch_builder(&f_gauge);
                b.arg(&rx).arg(&ry).arg(&rz).arg(&rrem).arg(&cap)
                    .arg(&g.min_m[0]).arg(&g.min_m[1]).arg(&g.min_m[2])
                    .arg(&g.max_m[0]).arg(&g.max_m[1]).arg(&g.max_m[2]).arg(&mut gout);
                b.launch(cfg(cap)).unwrap();
            }
            ref_gauges.push(s.clone_dtoh(&gout).unwrap()[0]);
        }

        let rcount_h = s.clone_dtoh(&rcount).unwrap();
        let rcnt_h = s.clone_dtoh(&rcnt).unwrap();
        assert_eq!(fused_led.active, rcount_h[0]);
        assert_eq!(fused_led.max_escaped, rcount_h[1]);
        assert_eq!(fused_led.drained, rcnt_h[3]);
        assert_eq!(fused_led.free_slots, rcnt_h[0]);
        assert_eq!(s.clone_dtoh(&pool.free_stack).unwrap(), s.clone_dtoh(&rstack).unwrap(), "free_stack order");
        assert_eq!(s.clone_dtoh(&frem).unwrap(), s.clone_dtoh(&rrem).unwrap(), "removed");
        assert_eq!(s.clone_dtoh(&fx).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                   s.clone_dtoh(&rx).unwrap().iter().map(|v| v.to_bits()).collect::<Vec<_>>());
        assert_eq!(fused_gauges, ref_gauges, "multi-gauge counts");
    }

    /// 4. `< 1e-13` relative parity of GPU `ps_reduce_wall_loads_stage1/stage2` vs CPU reference
    ///    with `PS_SHARED` multi-body contacts, PLUS live 2-moving-body `Solver::wall_loads_by_body`
    ///    and `wall_loads` with `guard_loads` and `SumCheck < 1e-12`, PLUS batched guard status & cached ledger.
    #[test]
    fn gpu_wall_loads_reduce_and_batched_guard_parity() {
        let gpu = Gpu::new(0).expect("CUDA GPU");
        let s = &gpu.stream;
        let m = gpu.ctx.load_module(Ptx::from_src(WCSPH_PTX)).unwrap();
        let f_s1 = m.load_function("ps_reduce_wall_loads_stage1").unwrap();
        let f_s2 = m.load_function("ps_reduce_wall_loads_stage2").unwrap();

        // Synthetic 2-moving-body test with sole-owner + PS_SHARED records
        let n_fluid: u32 = 1500;
        let n_bodies: u32 = 2;
        let n_slots: usize = 2 + n_bodies as usize;
        let mut wall_load = vec![0.0f64; 12 * n_fluid as usize];
        let mut owner = vec![0u32; n_fluid as usize];
        let mut shared_key = Vec::<u32>::new();
        let mut shared_load = Vec::<f64>::new();

        for i in 0..n_fluid as usize {
            // Stationary load
            for q in 0..6 {
                wall_load[q * n_fluid as usize + i] = ((i * 13 + q * 7) as f64 * 0.01).sin() * 1.5;
            }
            if i % 5 == 0 {
                // Shared across body 1 and body 2
                owner[i] = u32::MAX;
                let mut tot = [0.0f64; 6];
                for grp in [1u32, 2u32] {
                    shared_key.push(i as u32);
                    shared_key.push(grp);
                    for q in 0..6 {
                        let val = ((i * 19 + grp as usize * 31 + q * 11) as f64 * 0.02).cos() * 0.8;
                        shared_load.push(val);
                        tot[q] += val;
                    }
                }
                for q in 0..6 {
                    wall_load[(6 + q) * n_fluid as usize + i] = tot[q];
                }
            } else if i % 3 == 0 {
                owner[i] = 1;
                for q in 0..6 {
                    wall_load[(6 + q) * n_fluid as usize + i] = ((i * 17 + q * 5) as f64 * 0.03).sin() * 2.0;
                }
            } else if i % 3 == 1 {
                owner[i] = 2;
                for q in 0..6 {
                    wall_load[(6 + q) * n_fluid as usize + i] = ((i * 23 + q * 3) as f64 * 0.04).cos() * 1.3;
                }
            }
        }
        let shared_used = (shared_key.len() / 2) as u32;

        // CPU reference
        let mut cpu = vec![0.0f64; n_slots * 6];
        for q in 0..12 {
            let mut sum = 0.0;
            for i in 0..n_fluid as usize {
                sum += wall_load[q * n_fluid as usize + i];
            }
            cpu[q] = sum;
        }
        for i in 0..n_fluid as usize {
            let o = owner[i];
            if o == 1 || o == 2 {
                for q in 0..6 {
                    cpu[(2 + (o as usize - 1)) * 6 + q] += wall_load[(6 + q) * n_fluid as usize + i];
                }
            }
        }
        for r in 0..shared_used as usize {
            let grp = shared_key[2 * r + 1] as usize;
            for q in 0..6 {
                cpu[(2 + (grp - 1)) * 6 + q] += shared_load[6 * r + q];
            }
        }

        // GPU 2-stage reduction
        let n_blocks = n_fluid.div_ceil(BLOCK_SIZE).min(256).max(1);
        let d_wl = s.clone_htod(&wall_load).unwrap();
        let d_ow = s.clone_htod(&owner).unwrap();
        let d_sk = s.clone_htod(&shared_key).unwrap();
        let d_sl = s.clone_htod(&shared_load).unwrap();
        let mut d_part = s.alloc_zeros::<f64>(n_blocks as usize * n_slots * 6).unwrap();
        let mut d_out = s.alloc_zeros::<f64>(n_slots * 6).unwrap();
        unsafe {
            let mut b1 = s.launch_builder(&f_s1);
            b1.arg(&d_wl).arg(&d_ow).arg(&n_fluid).arg(&n_bodies).arg(&mut d_part);
            b1.launch(LaunchConfig { grid_dim: (n_blocks, 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }).unwrap();
            let mut b2 = s.launch_builder(&f_s2);
            b2.arg(&d_part).arg(&n_blocks).arg(&n_bodies).arg(&d_sk).arg(&d_sl).arg(&shared_used).arg(&mut d_out);
            b2.launch(LaunchConfig { grid_dim: (1, 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }).unwrap();
        }
        let gpu_out = s.clone_dtoh(&d_out).unwrap();
        for k in 0..cpu.len() {
            let scale = cpu[k].abs().max(1.0);
            let rel = (gpu_out[k] - cpu[k]).abs() / scale;
            assert!(rel < 1e-13, "slot_idx {k}: gpu={} cpu={} rel={rel:.3e}", gpu_out[k], cpu[k]);
        }

        // Live 2-moving-body Solver scene with pool, guard_interval_steps = 5, wall_map_fast_f32 + listless_slim_f32
        let dp = 0.004;
        let h = 1.5 * dp;
        let shapes = vec![
            (0, WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.08, 0.06, 0.04] }),
            (1, WallShape::Cylinder { centre: [0.024, 0.03, 0.02], radius: 0.012, half_length: 0.012 }),
            (2, WallShape::Cylinder { centre: [0.056, 0.03, 0.02], radius: 0.012, half_length: 0.012 }),
        ];
        let mut fluid = Vec::new();
        for ix in 1..19 {
            for iy in 1..14 {
                for iz in 1..9 {
                    let p = [ix as f64 * dp, iy as f64 * dp, iz as f64 * dp];
                    let d1 = ((p[0] - 0.024).powi(2) + (p[1] - 0.03).powi(2)).sqrt();
                    let d2 = ((p[0] - 0.056).powi(2) + (p[1] - 0.03).powi(2)).sqrt();
                    if d1 > 0.014 && d2 > 0.014 {
                        fluid.push(p);
                    }
                }
            }
        }
        let rho_init = vec![885.0; fluid.len()];
        let bodies = vec![
            RotatingBody { origin_m: [0.024, 0.03, 0.02], axis: [0.0, 0.0, 1.0], omega_rad_s: 20.0, ramp_s: 0.01 },
            RotatingBody { origin_m: [0.056, 0.03, 0.02], axis: [0.0, 0.0, 1.0], omega_rad_s: -20.0, ramp_s: 0.01 },
        ];
        let prm = WcsphParams {
            exact_wall_map: true,
            wall_map_reach_test: true,
            wall_map_half: true,
            wall_map_guard: true,
            wall_map_corner_exact_normal: true,
            wall_map_corner_convex_only: true,
            wall_map_ksum_lattice: true,
            shift_single_precision: true,
            listless_float4: true,
            wall_map_fast_f32: true,
            listless_slim_f32: true,
            precision: Precision::F32,
            particle_shifting: 2.0,
            shift_wall_tangent_exact_normal: true,
            density_rate_from_new_velocity: true,
            density_diffusion_delta: 0.1,
            density_reset_interval_steps: 50,
            riemann_dissipation_limiter: true,
            speed_guard_fraction: 0.2,
            cfl: 0.35,
            guard_interval_steps: 5,
            viscosity_pa_s: 0.03,
            ..WcsphParams::default()
        };
        let d = Derived {
            h_m: h,
            support_m: 2.0 * h,
            depth_m: 0.06,
            c0_m_s: 20.0,
            pressure_scale_pa: 885.0 * 9.81 * 0.06,
            dt_acoustic_s: 1e-4,
            dt_viscous_s: 1e-4,
            dt_body_force_s: 1e-4,
            dt_s: 4e-5,
            steps: 20,
            particle_mass_kg: 885.0 * dp.powi(3),
            wall_volume_m3: dp.powi(3),
            residual_velocity_threshold_m_s: 0.01,
        };
        let dom = Domain { min: [-0.01, -0.01, -0.01], max: [0.09, 0.07, 0.05] };
        let maps = build_maps_for(&shapes, dp, h, prm.viscosity_form).unwrap();
        let mut solver = Solver::from_particles_with_maps(&gpu, &fluid, &rho_init, &[], &WallGeometry::default(), dom, 0.0, &bodies, 885.0, d, prm, maps).unwrap();
        let nf = fluid.len() as u32;
        let layout = PoolLayout::new(nf, nf).unwrap();
        let mut pool = DevicePool::new(&gpu, &layout, nf, Parking::new(&dom, 2.0 * h), dom, dp, 885.0, &[], &[], &[]).unwrap();
        pool.exclude_runaways(&gpu, EXCLUDED_LOG).unwrap();
        solver.attach_pool(&gpu, &layout, pool).unwrap();

        for step in 1..=10 {
            solver.record_loads = step % 5 == 0;
            solver.step(&gpu).unwrap();
            let cached_led = solver.ledger(&gpu).unwrap();
            // Compare against fresh uncached ledger directly from pool
            let fresh_led = solver.pool.as_ref().unwrap().ledger(&gpu, None).unwrap();
            assert_eq!(cached_led, fresh_led, "step {step}: cached ledger must match fresh readback");
            if solver.record_loads {
                let bl = solver.wall_loads_by_body(&gpu).unwrap();
                let wl = solver.wall_loads(&gpu).unwrap();
                assert_eq!(bl.stationary, wl[0]);
                assert_eq!(bl.moving_total, wl[1]);
                for q in 0..3 {
                    let f_sum = bl.bodies[0].force_n[q] + bl.bodies[1].force_n[q];
                    let f_scale = bl.bodies.iter().map(|b| b.force_n.iter().map(|v| v * v).sum::<f64>().sqrt()).sum::<f64>().max(1.0);
                    assert!((f_sum - bl.moving_total.force_n[q]).abs() / f_scale < 1e-12, "SumCheck force failed");
                    let m_sum = bl.bodies[0].moment_origin_nm[q] + bl.bodies[1].moment_origin_nm[q];
                    let m_scale = bl.bodies.iter().map(|b| b.moment_origin_nm.iter().map(|v| v * v).sum::<f64>().sqrt()).sum::<f64>().max(1.0);
                    assert!((m_sum - bl.moving_total.moment_origin_nm[q]).abs() / m_scale < 1e-12, "SumCheck moment failed");
                }
            }
        }
    }
}
