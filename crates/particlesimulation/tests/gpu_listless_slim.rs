//! M1-115 CUDA Kernel-Floor Sprint Lane 2: GPU parity tests for opt-in `wcsph.listless_slim_f32`
//! (`kernels/listless_slim.cu`). Covers:
//!   1. Host validation: default `false`, omitted from JSON when `false`, refused without `listless_float4`,
//!      and all 12 slim kernel symbols present in `LISTLESS_SLIM_PTX`.
//!   2. Single-step (`<= 5e-6` relative on `ax, ay, az, drho`) & 20-step parity with `delta_sph = 0.0`
//!      and `0.1`, non-periodic and periodic-z, with and without `riemann_dissipation_gravity_gate`.
//!   3. `monaghan_central` (`VISC_CENTRAL = true`) and thin-film `no_suction_below_kernel_sum = 0.75`
//!      (`HAS_THIN = true`) parity.
//!   4. Arbitrary cell-length tiling (`> 32` particles in one cell) AND sparse/corner-cell Warp-AABB
//!      compaction (`keep_mask == 0` empty tiles + partial tiles) parity.
//!   5. Thin periodic-z (`film_roll`/`film_thin` geometry at `cfl = 0.41`) + `wall_map_fast_f32 = true`
//!      combined parity.
use particlesimulation::wcsph::*;

#[test]
fn listless_slim_f32_option_is_opt_in_and_needs_listless_float4() {
    let d = WcsphParams::default();
    assert!(!d.listless_slim_f32);
    assert!(
        !serde_json::to_string(&d).unwrap().contains("listless_slim_f32"),
        "default false must be omitted from serialized JSON"
    );
    let err = validate_run_controls(&WcsphParams {
        listless_slim_f32: true,
        exact_wall_map: true,
        wall_map_reach_test: true,
        shift_single_precision: true,
        particle_shifting: 2.0,
        precision: Precision::F32,
        ..d.clone()
    })
    .unwrap_err();
    assert!(err.contains("listless_slim_f32 needs listless_float4"), "{err}");

    let ok = WcsphParams {
        listless_slim_f32: true,
        listless_float4: true,
        exact_wall_map: true,
        wall_map_reach_test: true,
        shift_single_precision: true,
        particle_shifting: 2.0,
        precision: Precision::F32,
        ..d
    };
    validate_run_controls(&ok).unwrap();
    let text = serde_json::to_string(&ok).unwrap();
    assert!(text.contains("\"listless_slim_f32\":true"));
    assert_eq!(serde_json::from_str::<WcsphParams>(&text).unwrap(), ok);
}

#[test]
fn host_listless_slim_ptx_has_all_entry_points() {
    for sym in [
        "ps_listless_density_rate_slim_f32_delta0_np",
        "ps_listless_density_rate_slim_f32_delta0_pz",
        "ps_listless_density_rate_slim_f32_delta1_np",
        "ps_listless_density_rate_slim_f32_delta1_pz",
        "ps_listless_rates_nodrho_slim_f32_m_v0_t0_np",
        "ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz",
        "ps_listless_rates_nodrho_slim_f32_m_v1_t0_np",
        "ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz",
        "ps_listless_rates_nodrho_slim_f32_gen_np",
        "ps_listless_rates_nodrho_slim_f32_gen_pz",
        "ps_listless_shift_map_slim_f32_np",
        "ps_listless_shift_map_slim_f32_pz",
    ] {
        assert!(LISTLESS_SLIM_PTX.contains(sym), "missing {sym} in LISTLESS_SLIM_PTX");
    }
}

#[cfg(feature = "gpu")]
mod gpu_tests {
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps_for, WallShape};
    use particlesimulation::wcsph::*;
    use particlesimulation::Gpu;

    const DP: f64 = 0.002;
    const RHO0: f64 = 885.0;
    const C0: f64 = 30.0;
    const GRAVITY: [f64; 3] = [0.0, -9.81, 0.0];

    fn base_params(slim: bool) -> WcsphParams {
        WcsphParams {
            exact_wall_map: true,
            wall_map_reach_test: true,
            wall_map_half: true,
            wall_map_guard: true,
            wall_map_corner_exact_normal: true,
            wall_map_corner_convex_only: true,
            wall_map_ksum_lattice: true,
            shift_single_precision: true,
            listless_float4: true,
            wall_map_fast_f32: false,
            listless_slim_f32: slim,
            precision: Precision::F32,
            particle_shifting: 2.0,
            shift_wall_tangent_exact_normal: true,
            density_rate_from_new_velocity: true,
            density_diffusion_delta: 0.1,
            density_reset_interval_steps: 50,
            riemann_dissipation_limiter: true,
            speed_guard_fraction: 0.2,
            cfl: 0.35,
            viscosity_pa_s: 0.03,
            ..WcsphParams::default()
        }
    }

    fn box_scene(periodic_z: bool) -> (Vec<(u32, WallShape)>, Vec<[f64; 3]>, Vec<[f64; 3]>, Vec<f64>, f64) {
        let pz = if periodic_z { 0.024 } else { 0.0 };
        let shapes = if periodic_z {
            vec![(0, WallShape::OutsideCylinder { centre: [0.020, 0.018, 0.0], radius: 0.024 })]
        } else {
            vec![(0, WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.04, 0.036, 0.024] })]
        };
        let mut x = Vec::new();
        let mut v = Vec::new();
        let mut rho = Vec::new();
        let iz_end = if periodic_z { 12 } else { 11 };
        let iz_start = if periodic_z { 0 } else { 1 };
        for ix in 1..19 {
            for iy in 1..15 {
                for iz in iz_start..iz_end {
                    let p = [
                        (ix as f64 + 0.5) * DP + 7.1e-5 * ((iy % 3) as f64 - 1.0),
                        (iy as f64 + 0.5) * DP - 5.3e-5 * ((ix % 3) as f64 - 1.0),
                        (iz as f64 + 0.5) * DP,
                    ];
                    if periodic_z && ((p[0] - 0.020).powi(2) + (p[1] - 0.018).powi(2)).sqrt() > 0.024 - 0.6 * DP {
                        continue;
                    }
                    x.push(p);
                    v.push([
                        0.35 * (p[1] - 0.015),
                        -0.25 * (p[0] - 0.020),
                        0.15 * (p[2] - 0.012),
                    ]);
                    rho.push(RHO0 * (1.0 + 2.0e-3 * (0.018 - p[1]) / 0.018 + 4.0e-4 * ((ix + iy) % 5) as f64));
                }
            }
        }
        (shapes, x, v, rho, pz)
    }

    fn build_solver(
        gpu: &Gpu,
        shapes: &[(u32, WallShape)],
        bodies: &[RotatingBody],
        x: &[[f64; 3]],
        v: &[[f64; 3]],
        rho: &[f64],
        prm: WcsphParams,
        period_z: f64,
        dp: f64,
        c0: f64,
        domain: Domain,
    ) -> Solver {
        let h = 1.5 * dp;
        let maps = build_maps_for(shapes, dp, h, prm.viscosity_form).unwrap();
        let dt = prm.cfl * h / c0;
        let d = Derived {
            h_m: h,
            support_m: 2.0 * h,
            c0_m_s: c0,
            particle_mass_kg: RHO0 * dp.powi(3),
            wall_volume_m3: dp.powi(3),
            dt_s: dt,
            dt_acoustic_s: dt,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0,
            steps: 100,
            depth_m: 0.04,
            pressure_scale_pa: 1.0,
            residual_velocity_threshold_m_s: 0.0,
        };
        let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
        let mut s = Solver::from_particles_with_maps(
            gpu, x, rho, &[], &none, domain, period_z, bodies, RHO0, d, prm, maps,
        )
        .unwrap();
        s.gravity = GRAVITY;
        s.set_velocities(gpu, v).unwrap();
        s
    }

    fn rel_err_vec3(a: &[[f64; 3]], b: &[[f64; 3]]) -> f64 {
        let mut max_diff = 0.0_f64;
        let mut max_ref = 0.0_f64;
        for (u, v) in a.iter().zip(b.iter()) {
            for k in 0..3 {
                max_diff = max_diff.max((u[k] - v[k]).abs());
                max_ref = max_ref.max(u[k].abs());
            }
        }
        if max_ref == 0.0 { max_diff } else { max_diff / max_ref }
    }

    fn rel_err_f64(a: &[f64], b: &[f64]) -> f64 {
        let mut max_diff = 0.0_f64;
        let mut max_ref = 0.0_f64;
        for (u, v) in a.iter().zip(b.iter()) {
            max_diff = max_diff.max((u - v).abs());
            max_ref = max_ref.max(u.abs());
        }
        if max_ref == 0.0 { max_diff } else { max_diff / max_ref }
    }

    /// 1. Single-step & 20-step parity for delta_sph = 0.0 and 0.1, non-periodic and periodic-z,
    ///    with and without riemann_dissipation_gravity_gate (inv_vcut2 > 0).
    #[test]
    fn gpu_single_step_and_20_step_parity_delta_periodic_vcut() {
        let gpu = Gpu::new(0).unwrap();
        for &(delta, periodic_z, vcut) in &[
            (0.0, false, false),
            (0.1, false, true),
            (0.1, true, true),
            (0.0, true, false),
        ] {
            let (shapes, x, v, rho, pz) = box_scene(periodic_z);
            let dom = Domain {
                min: [-0.01, -0.01, if periodic_z { 0.0 } else { -0.01 }],
                max: [0.06, 0.06, if periodic_z { pz } else { 0.04 }],
            };
            let mk = |slim: bool| {
                let mut p = base_params(slim);
                p.density_diffusion_delta = delta;
                if vcut {
                    p.riemann_dissipation_min_beta = 0.5;
                    p.riemann_dissipation_gravity_cut = 0.018;
                    p.riemann_dissipation_froude_scale = 40.0;
                }
                build_solver(&gpu, &shapes, &[], &x, &v, &rho, p, pz, DP, C0, dom)
            };

            let mut s_ref = mk(false);
            let mut s_slim = mk(true);

            // Single-step rates_preview (ax, ay, az) and shift_preview (sx, sy, sz)
            let a_ref = s_ref.rates_preview(&gpu).unwrap();
            let a_slim = s_slim.rates_preview(&gpu).unwrap();
            let err_a = rel_err_vec3(&a_ref, &a_slim);
            assert!(
                err_a <= 5e-6,
                "single-step ax/ay/az rel err {err_a:.3e} > 5e-6 (delta={delta}, pz={periodic_z}, vcut={vcut})"
            );
            let sh_ref = s_ref.shift_preview(&gpu).unwrap();
            let sh_slim = s_slim.shift_preview(&gpu).unwrap();
            let err_sh = rel_err_vec3(&sh_ref, &sh_slim);
            assert!(
                err_sh <= 5e-6,
                "single-step sx/sy/sz rel err {err_sh:.3e} > 5e-6 (delta={delta}, pz={periodic_z}, vcut={vcut})"
            );

            // Single full step (exercises Pass-1 rates, Pass-2 density_rate, and shift!)
            s_ref.step(&gpu).unwrap();
            s_slim.step(&gpu).unwrap();
            let dr_ref = s_ref.density_rates(&gpu).unwrap();
            let dr_slim = s_slim.density_rates(&gpu).unwrap();
            let err_dr = rel_err_f64(&dr_ref, &dr_slim);
            assert!(
                err_dr <= 5e-6,
                "single-step drho rel err {err_dr:.3e} > 5e-6 (delta={delta}, pz={periodic_z}, vcut={vcut})"
            );

            // Post-step positions (including shift) match tightly
            let snap1_ref = s_ref.snapshot(&gpu).unwrap();
            let snap1_slim = s_slim.snapshot(&gpu).unwrap();
            let dx1 = snap1_ref.pos.iter().zip(&snap1_slim.pos)
                .map(|(a, b)| ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2) + (a[2] - b[2]).powi(2)).sqrt())
                .fold(0.0_f64, f64::max);
            assert!(
                dx1 / DP <= 5e-6,
                "single-step pos/shift diff {dx1:.3e} m ({:.3e} dp) > 5e-6 dp",
                dx1 / DP
            );

            // 19 more steps (total 20 steps)
            for _ in 0..19 {
                s_ref.step(&gpu).unwrap();
                s_slim.step(&gpu).unwrap();
            }
            let snap20_ref = s_ref.snapshot(&gpu).unwrap();
            let snap20_slim = s_slim.snapshot(&gpu).unwrap();
            let err_x20 = rel_err_vec3(&snap20_ref.pos, &snap20_slim.pos);
            let err_v20 = rel_err_vec3(&snap20_ref.vel, &snap20_slim.vel);
            let err_r20 = rel_err_f64(&snap20_ref.rho, &snap20_slim.rho);
            assert!(err_x20 <= 1e-4, "20-step pos rel err {err_x20:.3e} (delta={delta}, pz={periodic_z}, vcut={vcut})");
            assert!(err_v20 <= 5e-4, "20-step vel rel err {err_v20:.3e} (delta={delta}, pz={periodic_z}, vcut={vcut})");
            assert!(err_r20 <= 1e-5, "20-step rho rel err {err_r20:.3e} (delta={delta}, pz={periodic_z}, vcut={vcut})");
        }
    }

    /// 2. Monaghan-central viscosity (VISC_CENTRAL = true) and thin-film no_suction_below_kernel_sum = 0.75 (HAS_THIN = true).
    #[test]
    fn gpu_monaghan_central_and_thin_film_ksum_parity() {
        let gpu = Gpu::new(0).unwrap();
        for &(central, thin, periodic_z) in &[
            (true, false, false),
            (true, false, true),
            (false, true, false),
            (true, true, true),
        ] {
            let (shapes, x, v, rho, pz) = box_scene(periodic_z);
            let dom = Domain {
                min: [-0.01, -0.01, if periodic_z { 0.0 } else { -0.01 }],
                max: [0.06, 0.06, if periodic_z { pz } else { 0.04 }],
            };
            let mk = |slim: bool| {
                let mut p = base_params(slim);
                if central {
                    p.viscosity_form = ViscosityForm::MonaghanCentral;
                    p.viscous_cfl = 0.05;
                } else {
                    p.viscosity_form = ViscosityForm::Morris;
                }
                if thin {
                    p.no_suction_below_kernel_sum = 0.75;
                    p.wall_pressure_non_negative = false;
                    p.tensile_pressure_floor_pa = None;
                }
                build_solver(&gpu, &shapes, &[], &x, &v, &rho, p, pz, DP, C0, dom)
            };
            let mut s_ref = mk(false);
            let mut s_slim = mk(true);

            let a_ref = s_ref.rates_preview(&gpu).unwrap();
            let a_slim = s_slim.rates_preview(&gpu).unwrap();
            let err_a = rel_err_vec3(&a_ref, &a_slim);
            assert!(
                err_a <= 5e-6,
                "central={central} thin={thin} pz={periodic_z}: single-step a rel err {err_a:.3e} > 5e-6"
            );

            for _ in 0..10 {
                s_ref.step(&gpu).unwrap();
                s_slim.step(&gpu).unwrap();
            }
            let snap_ref = s_ref.snapshot(&gpu).unwrap();
            let snap_slim = s_slim.snapshot(&gpu).unwrap();
            let err_r = rel_err_f64(&snap_ref.rho, &snap_slim.rho);
            let err_v = rel_err_vec3(&snap_ref.vel, &snap_slim.vel);
            assert!(err_r <= 1e-5, "central={central} thin={thin} pz={periodic_z}: 10-step rho rel err {err_r:.3e}");
            assert!(err_v <= 5e-4, "central={central} thin={thin} pz={periodic_z}: 10-step vel rel err {err_v:.3e}");
        }
    }

    /// 3. Arbitrary cell-length tiling (> 32 particles in one cell) AND sparse/corner-cell Warp-AABB
    ///    compaction (keep_mask == 0 empty tiles + partial tiles).
    #[test]
    fn gpu_arbitrary_cell_tiling_over_32_and_sparse_aabb_compaction_parity() {
        let gpu = Gpu::new(0).unwrap();
        let shapes = vec![(0, WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.08, 0.08, 0.08] })];
        let mut x = Vec::new();
        let mut v = Vec::new();
        let mut rho = Vec::new();

        // Cluster A: 48 particles packed inside one cell (~[0.010, 0.0155]^3) so cell_len > 32!
        // Spacing 0.85*dp = 0.0017 m fits 4x4x3 = 48 particles in 5.1 mm < 6.2 mm dyadic cell while staying physically calm.
        for ix in 0..4 {
            for iy in 0..4 {
                for iz in 0..3 {
                    let p = [0.010 + ix as f64 * 0.0017, 0.010 + iy as f64 * 0.0017, 0.010 + iz as f64 * 0.0017];
                    x.push(p);
                    v.push([0.1 * ix as f64, -0.08 * iy as f64, 0.05 * iz as f64]);
                    rho.push(RHO0 * (1.0 + 5.0e-4 * (ix + iy + iz) as f64));
                }
            }
        }
        // Cluster B: corner-adjacent particles > 2h away from Cluster A's warp AABB (forces keep_mask == 0 empty tiles!)
        // Plus partial-overlap particles right near 2h boundary (forces partial compaction!)
        for ix in 0..4 {
            for iy in 0..3 {
                for iz in 0..3 {
                    let p = [0.0172 + ix as f64 * 0.0019, 0.0172 + iy as f64 * 0.0019, 0.0172 + iz as f64 * 0.0019];
                    x.push(p);
                    v.push([-0.08 * ix as f64, 0.1 * iy as f64, -0.05 * iz as f64]);
                    rho.push(RHO0 * (1.0 - 4.0e-4 * ix as f64));
                }
            }
        }
        // Isolated distant cluster in another corner
        for k in 0..5 {
            x.push([0.050 + k as f64 * 0.0018, 0.050, 0.050]);
            v.push([0.1, 0.0, -0.1]);
            rho.push(RHO0);
        }

        let dom = Domain { min: [-0.01, -0.01, -0.01], max: [0.09, 0.09, 0.09] };
        let mk = |slim: bool| build_solver(&gpu, &shapes, &[], &x, &v, &rho, base_params(slim), 0.0, DP, C0, dom);
        let mut s_ref = mk(false);
        let mut s_slim = mk(true);

        let a_ref = s_ref.rates_preview(&gpu).unwrap();
        let a_slim = s_slim.rates_preview(&gpu).unwrap();
        let err_a = rel_err_vec3(&a_ref, &a_slim);
        assert!(err_a <= 5e-6, "tiling/AABB single-step a rel err {err_a:.3e} > 5e-6");

        s_ref.step(&gpu).unwrap();
        s_slim.step(&gpu).unwrap();
        let err_dr = rel_err_f64(&s_ref.density_rates(&gpu).unwrap(), &s_slim.density_rates(&gpu).unwrap());
        assert!(err_dr <= 5e-6, "tiling/AABB single-step drho rel err {err_dr:.3e} > 5e-6");

        for _ in 0..9 {
            s_ref.step(&gpu).unwrap();
            s_slim.step(&gpu).unwrap();
        }
        let snap_ref = s_ref.snapshot(&gpu).unwrap();
        let snap_slim = s_slim.snapshot(&gpu).unwrap();
        let err_x = rel_err_vec3(&snap_ref.pos, &snap_slim.pos);
        let err_r = rel_err_f64(&snap_ref.rho, &snap_slim.rho);
        assert!(err_x <= 1e-4, "tiling/AABB 10-step pos rel err {err_x:.3e}");
        assert!(err_r <= 1e-5, "tiling/AABB 10-step rho rel err {err_r:.3e}");
    }

    /// 4. Thin periodic-z film geometry at cfl = 0.41 + wall_map_fast_f32 = true combined parity.
    #[test]
    fn gpu_thin_periodic_z_film_and_wall_map_fast_combined_parity() {
        let gpu = Gpu::new(0).unwrap();
        let dp = 0.0005;
        let c0 = 20.0;
        let pz = 0.0050; // 10 layers (> 3 * 2h = 9 dp, < 3 * cell_threshold at cfl=0.41): thin periodic-z!
        let r_in = 0.010;
        let r_out = 0.014;
        let shapes = vec![
            (1, WallShape::Cylinder { centre: [0.0, 0.0, 0.0], radius: r_in, half_length: f64::INFINITY }),
            (0, WallShape::OutsideCylinder { centre: [0.0, 0.0, 0.0], radius: r_out }),
        ];
        let bodies = vec![RotatingBody {
            origin_m: [0.0, 0.0, 0.0],
            axis: [0.0, 0.0, 1.0],
            omega_rad_s: 120.0,
            ramp_s: 0.01,
        }];
        let mut x = Vec::new();
        let mut v = Vec::new();
        let mut rho = Vec::new();
        let n_rad = ((r_out - r_in) / dp) as i32;
        for ir in 1..n_rad {
            let r = r_in + (ir as f64 + 0.5) * dp;
            let n_th = ((2.0 * std::f64::consts::PI * r) / dp).round() as usize;
            for it in 0..n_th {
                let th = 2.0 * std::f64::consts::PI * (it as f64) / (n_th as f64);
                for iz in 0..10 {
                    let p = [r * th.cos(), r * th.sin(), (iz as f64 + 0.5) * dp];
                    x.push(p);
                    let vt = 120.0 * r * ((r_out - r) / (r_out - r_in));
                    v.push([-vt * th.sin(), vt * th.cos(), 0.0]);
                    rho.push(RHO0);
                }
            }
        }
        let dom = Domain { min: [-0.018, -0.018, 0.0], max: [0.018, 0.018, pz] };
        let mk = |slim: bool| {
            let mut p = base_params(slim);
            p.cfl = 0.41;
            p.shift_interval_steps = 3;
            p.wall_map_fast_f32 = true;
            p.riemann_dissipation_min_beta = 0.5;
            p.riemann_dissipation_gravity_cut = 0.018;
            p.riemann_dissipation_froude_scale = 40.0;
            build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, p, pz, dp, c0, dom)
        };
        let mut s_ref = mk(false);
        let mut s_slim = mk(true);

        for _ in 0..20 {
            s_ref.step(&gpu).unwrap();
            s_slim.step(&gpu).unwrap();
        }
        let snap_ref = s_ref.snapshot(&gpu).unwrap();
        let snap_slim = s_slim.snapshot(&gpu).unwrap();
        let err_x = rel_err_vec3(&snap_ref.pos, &snap_slim.pos);
        let err_v = rel_err_vec3(&snap_ref.vel, &snap_slim.vel);
        let err_r = rel_err_f64(&snap_ref.rho, &snap_slim.rho);
        assert!(err_x <= 2e-4, "thin-z + wall_map_fast 20-step pos rel err {err_x:.3e}");
        assert!(err_v <= 5e-4, "thin-z + wall_map_fast 20-step vel rel err {err_v:.3e}");
        assert!(err_r <= 2e-5, "thin-z + wall_map_fast 20-step rho rel err {err_r:.3e}");
    }
}
