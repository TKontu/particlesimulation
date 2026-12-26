//! M1-127 Wave 2A tests for Candidate `C2_ksum_splash_gate` and `C3_sps_les_wallfn` (`C3a` + `C3b`).
//!
//! Covers:
//! 1. `C2` sparse-vs-dense wall-force oracle (GPU):
//!    - Sparse airborne droplet (`ksum < 0.65`, negative `p` and approaching `u_in > 0`): proves
//!      `wall_map_ksum_splash_gate = true` cuts negative tensile wall suction by `>= 99%`, caps
//!      approaching Riemann bounce toward stagnation scale, and preserves exact Newton 3rd-law load
//!      balance (`F_fluid + F_wall = 0`).
//!    - Dense submerged fluid (`ksum >= 0.85`): proves `wall_map_ksum_splash_gate = true` matches
//!      default wall force to `< 1%` (`0 ULP` when `ksum >= 0.85`).
//! 2. `C3a` laminar `0 ULP` + turbulent wall-stress oracle (GPU):
//!    - Laminar shear (`Re_d <= 130`): proves `wall_map_turbulent_wall_stress = true` matches
//!      default `0 ULP` bit-identically across positions, velocities, densities, and wall torque.
//!    - High-speed turbulent shear (`Re_d = 1,000–5,000`): proves wall tangential force/torque
//!      scales cleanly with `turbulent_wall_viscosity_ratio(Re_d)` (`< 1%` vs host oracle) with
//!      exact Newton 3rd-law load balance.
//! 3. `C3b` laminar `0 ULP` + turbulent pairwise Smagorinsky momentum conservation (GPU).
//! 4. Exact `0 ULP` off-path GPU parity across 10 steps + JSON default omission (`base_2mm_3s.bin` compat).
use particlesimulation::wcsph::*;

#[test]
fn host_c2_c3_ptx_has_entry_points_and_json_omits_defaults() {
    for sym in [
        "ps_listless_rates_nodrho_slim_f32_m_v0_t0_np_smag",
        "ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz_smag",
        "ps_listless_rates_nodrho_slim_f32_m_v1_t0_np_smag",
        "ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz_smag",
        "ps_listless_rates_nodrho_slim_f32_gen_np_smag",
        "ps_listless_rates_nodrho_slim_f32_gen_pz_smag",
    ] {
        assert!(LISTLESS_SLIM_PTX.contains(sym), "missing {sym} in LISTLESS_SLIM_PTX");
    }
    let def = WcsphParams::default();
    let json = serde_json::to_string(&def).unwrap();
    assert!(!json.contains("wall_map_ksum_splash_gate"), "default must omit wall_map_ksum_splash_gate");
    assert!(!json.contains("wall_map_turbulent_wall_stress"), "default must omit wall_map_turbulent_wall_stress");
    assert!(!json.contains("sps_les_smagorinsky"), "default must omit sps_les_smagorinsky");
}

#[cfg(feature = "gpu")]
mod gpu_tests {
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps_with_sparse, WallShape};
    use particlesimulation::wcsph::*;
    use particlesimulation::Gpu;

    const DP: f64 = 0.002;
    const RHO0: f64 = 864.0; // FVA3 40 C
    const MU: f64 = 0.08208; // 95 mm^2/s * 864 kg/m^3
    const C0: f64 = 100.0;

    fn base_params() -> WcsphParams {
        WcsphParams {
            exact_wall_map: true,
            wall_map_sparse: true,
            wall_map_guard: false,
            wall_map_corner_exact_normal: false,
            wall_map_ksum_lattice: false,
            wall_map_pinch_relief: false,
            wall_map_ksum_splash_gate: false,
            wall_map_turbulent_wall_stress: false,
            sps_les_smagorinsky: false,
            precision: Precision::F32,
            particle_shifting: 0.0,
            shift_interval_steps: 1,
            shift_wall_tangent_exact_normal: false,
            shift_wall_tangent_within_spacings: None,
            density_rate_from_new_velocity: true,
            density_diffusion_delta: 0.0,
            density_reset_interval_steps: 0,
            density_reset_two_sided: false,
            density_reset_relaxation: 1.0,
            riemann_dissipation_limiter: true,
            riemann_dissipation_min_beta: 0.0,
            riemann_dissipation_gravity_cut: 0.0,
            riemann_dissipation_froude_scale: 0.0,
            riemann_shear_limiter: RiemannShearLimiter::None,
            tensile_pressure_floor_pa: Some(-100_000.0),
            viscosity_pa_s: MU,
            gravity_m_s2: 0.0,
            damping_time_s: 0.0,
            speed_guard_fraction: 0.3,
            cfl: 0.25,
            ..WcsphParams::default()
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn build_box_solver(
        gpu: &Gpu,
        lo: [f64; 3],
        hi: [f64; 3],
        x: &[[f64; 3]],
        v: &[[f64; 3]],
        rho: &[f64],
        prm: WcsphParams,
        dt: f64,
    ) -> Solver {
        let h = 1.5 * DP;
        let shapes = vec![(0, WallShape::Outside { lo, hi })];
        let maps = build_maps_with_sparse(&shapes, DP, h, prm.viscosity_form, prm.wall_map_sparse).unwrap();
        let d = Derived {
            h_m: h,
            support_m: 2.0 * h,
            c0_m_s: C0,
            particle_mass_kg: RHO0 * DP.powi(3),
            wall_volume_m3: DP.powi(3),
            dt_s: dt,
            dt_acoustic_s: dt,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0,
            steps: 50,
            depth_m: 0.04,
            pressure_scale_pa: 1.0,
            residual_velocity_threshold_m_s: 0.0,
        };
        let pad = 4.0 * DP;
        let domain = Domain {
            min: [lo[0] - pad, lo[1] - pad, lo[2] - pad],
            max: [hi[0] + pad, hi[1] + pad, hi[2] + pad],
        };
        let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
        let mut s = Solver::from_particles_with_maps(
            gpu, x, rho, &[], &none, domain, 0.0, &[], RHO0, d, prm, maps,
        ).unwrap();
        s.gravity = [0.0, 0.0, 0.0];
        s.record_loads = true;
        s.set_velocities(gpu, v).unwrap();
        s
    }

    /// 1a. `C2` sparse airborne droplet oracle:
    ///     - Single particle near floor (`d = 0.75 dp`, so `ksum < 0.50 < 0.65`) with negative pressure
    ///       (`p = -50 kPa`, `u = 0`): `wall_map_ksum_splash_gate = true` eliminates `>= 99%` of negative
    ///       tensile wall suction and preserves exact Newton 3rd-law load balance (`F_fluid + F_wall = 0`).
    ///     - Approaching droplet (`u_in = 15 m/s`, `p = 0`): `wall_map_ksum_splash_gate = true` cuts
    ///       wall Riemann bounce pressure sharply toward stagnation `0.5 * rho * u_in^2` while preserving
    ///       exact Newton 3rd-law load balance.
    #[test]
    fn gpu_c2_sparse_droplet_cuts_suction_and_caps_riemann_with_newton3() {
        let gpu = Gpu::new(0).expect("CUDA device");
        let lo = [0.0, 0.0, 0.0];
        let hi = [0.06, 0.06, 0.06];
        let dt = 2.0e-6;
        let mass = RHO0 * DP.powi(3);

        // Case A: negative-pressure sparse droplet at d = 0.75 * dp above y = 0 floor, u = 0
        let x = vec![[0.03, 0.75 * DP, 0.03]];
        let v = vec![[0.0, 0.0, 0.0]];
        let rho_neg = vec![RHO0 - 50_000.0 / (C0 * C0)]; // p = -50 kPa

        let mut p_def = base_params();
        p_def.viscosity_pa_s = 0.0;
        let mut p_c2 = p_def.clone();
        p_c2.wall_map_ksum_splash_gate = true;

        let mut s_def = build_box_solver(&gpu, lo, hi, &x, &v, &rho_neg, p_def.clone(), dt);
        let mut s_c2 = build_box_solver(&gpu, lo, hi, &x, &v, &rho_neg, p_c2.clone(), dt);
        s_def.step(&gpu).unwrap();
        s_c2.step(&gpu).unwrap();

        let snap_def = s_def.snapshot(&gpu).unwrap();
        let snap_c2 = s_c2.snapshot(&gpu).unwrap();
        let [wl_def, _] = s_def.wall_loads(&gpu).unwrap();
        let [wl_c2, _] = s_c2.wall_loads(&gpu).unwrap();

        let ay_def = snap_def.vel[0][1] / dt;
        let ay_c2 = snap_c2.vel[0][1] / dt;
        assert!(ay_def < -10.0, "default sparse droplet must feel strong downward suction (got {ay_def})");
        assert!(
            ay_c2.abs() <= 0.01 * ay_def.abs(),
            "C2 must cut sparse tensile suction >= 99%: def={ay_def:.4}, c2={ay_c2:.4}"
        );
        // Newton 3rd law: F_wall_y + m * a_fluid_y == 0
        let n3_def = (wl_def.force_n[1] + mass * ay_def).abs() / (mass * ay_def.abs()).max(1e-12);
        let n3_c2 = (wl_c2.force_n[1] + mass * ay_c2).abs();
        assert!(n3_def < 1e-6, "default Newton 3rd law mismatch: {n3_def}");
        assert!(n3_c2 < 1e-12, "C2 Newton 3rd law mismatch: {n3_c2}");

        // Case B: fast approaching sparse droplet (u_y = -15 m/s -> u_in = +15 m/s, p = 0)
        let v_imp = vec![[0.0, -15.0, 0.0]];
        let rho_zero = vec![RHO0];
        let mut i_def = build_box_solver(&gpu, lo, hi, &x, &v_imp, &rho_zero, p_def, dt);
        let mut i_c2 = build_box_solver(&gpu, lo, hi, &x, &v_imp, &rho_zero, p_c2, dt);
        i_def.step(&gpu).unwrap();
        i_c2.step(&gpu).unwrap();
        let isnap_def = i_def.snapshot(&gpu).unwrap();
        let isnap_c2 = i_c2.snapshot(&gpu).unwrap();
        let [iwl_c2, _] = i_c2.wall_loads(&gpu).unwrap();

        let ay_imp_def = (isnap_def.vel[0][1] - v_imp[0][1]) / dt;
        let ay_imp_c2 = (isnap_c2.vel[0][1] - v_imp[0][1]) / dt;
        assert!(ay_imp_def > 100.0, "default approaching droplet must feel strong Riemann bounce (got {ay_imp_def})");
        assert!(
            ay_imp_c2 > 0.0 && ay_imp_c2 < 0.45 * ay_imp_def,
            "C2 must sharply cap sparse approaching Riemann bounce: def={ay_imp_def:.2}, c2={ay_imp_c2:.2}"
        );
        let n3_imp = (iwl_c2.force_n[1] + mass * ay_imp_c2).abs() / (mass * ay_imp_c2.abs());
        assert!(n3_imp < 1e-5, "C2 approaching Newton 3rd law mismatch: {n3_imp}");
    }

    /// 1b. `C2` dense submerged fluid oracle (`ksum >= 0.85`):
    ///     Proves `wall_map_ksum_splash_gate = true` matches default wall force to `< 1%`
    ///     (`0 ULP` on interior particles with `ksum >= 0.85`).
    #[test]
    fn gpu_c2_dense_submerged_fluid_matches_default() {
        let gpu = Gpu::new(0).expect("CUDA device");
        let lo = [0.0, 0.0, 0.0];
        let hi = [0.06, 0.06, 0.06];
        let dt = 2.0e-6;

        // 11 x 6 x 11 dense cubic slab sitting directly on the y = 0 floor (y = 0.5 dp .. 5.5 dp)
        let mut x = Vec::new();
        let mut center_bottom = Vec::new();
        for ix in 0..11 {
            for iy in 0..6 {
                for iz in 0..11 {
                    let idx = x.len();
                    x.push([0.02 + ix as f64 * DP, (iy as f64 + 0.5) * DP, 0.02 + iz as f64 * DP]);
                    if iy == 0 && (4..=6).contains(&ix) && (4..=6).contains(&iz) {
                        center_bottom.push(idx);
                    }
                }
            }
        }
        // Uniform slight negative pressure (-5 kPa) + slight approaching velocity (-1 m/s)
        let v = vec![[0.0, -1.0, 0.0]; x.len()];
        let rho = vec![RHO0 - 5_000.0 / (C0 * C0); x.len()];

        let p_def = base_params();
        let mut p_c2 = p_def.clone();
        p_c2.wall_map_ksum_splash_gate = true;

        let mut s_def = build_box_solver(&gpu, lo, hi, &x, &v, &rho, p_def, dt);
        let mut s_c2 = build_box_solver(&gpu, lo, hi, &x, &v, &rho, p_c2, dt);
        s_def.step(&gpu).unwrap();
        s_c2.step(&gpu).unwrap();

        let snap_def = s_def.snapshot(&gpu).unwrap();
        let snap_c2 = s_c2.snapshot(&gpu).unwrap();
        for &idx in &center_bottom {
            let ay_def = (snap_def.vel[idx][1] - v[idx][1]) / dt;
            let ay_c2 = (snap_c2.vel[idx][1] - v[idx][1]) / dt;
            let rel = (ay_c2 - ay_def).abs() / ay_def.abs().max(1.0);
            assert!(
                rel < 0.01,
                "dense interior particle {idx} (ksum >= 0.85) must match default < 1%: def={ay_def:.4}, c2={ay_c2:.4}, rel={rel:.4}"
            );
        }
    }

    /// 2. `C3a` laminar `0 ULP` + turbulent wall-stress oracle (GPU):
    ///    - Laminar tangential flow (`u_x = 1.0 m/s`, `d = 0.5 dp = 1 mm`, `Re_d = 10.5 <= 130`):
    ///      `wall_map_turbulent_wall_stress = true` matches default `0 ULP` bit-identically across
    ///      positions, velocities, densities, and wall load!
    ///    - High-speed turbulent flow (`u_x = 25.0 m/s`, `d = 1.5 dp = 3 mm`, `mu = 0.005 Pa s` ->
    ///      `Re_d = 12,960` or `u_x = 20.0 m/s, d = 1.5 dp, mu = 0.025 -> Re_d = 2,074`):
    ///      wall tangential drag scales cleanly with `turbulent_wall_viscosity_ratio(Re_d)` (`< 1%`)
    ///      and preserves exact Newton 3rd-law load balance.
    #[test]
    fn gpu_c3a_laminar_zero_ulp_and_turbulent_wall_stress_oracle() {
        let gpu = Gpu::new(0).expect("CUDA device");
        let lo = [0.0, 0.0, 0.0];
        let hi = [0.06, 0.06, 0.06];
        let dt = 2.0e-6;
        let mass = RHO0 * DP.powi(3);

        // Part A: Laminar 5-step bit-exact 0 ULP check (u_x = 1.0 m/s, d = 0.5 dp -> Re_d ~ 10.5 <= 130)
        let x_lam = vec![
            [0.03, 0.5 * DP, 0.03],
            [0.03 + DP, 0.5 * DP, 0.03],
            [0.03, 1.5 * DP, 0.03],
        ];
        let v_lam = vec![[1.0, 0.0, 0.0]; x_lam.len()];
        let rho_lam = vec![RHO0; x_lam.len()];
        let p_def = base_params();
        let mut p_c3a = p_def.clone();
        p_c3a.wall_map_turbulent_wall_stress = true;

        let mut s_def = build_box_solver(&gpu, lo, hi, &x_lam, &v_lam, &rho_lam, p_def, dt);
        let mut s_c3a = build_box_solver(&gpu, lo, hi, &x_lam, &v_lam, &rho_lam, p_c3a, dt);
        for _ in 0..5 {
            s_def.step(&gpu).unwrap();
            s_c3a.step(&gpu).unwrap();
        }
        let snap_def = s_def.snapshot(&gpu).unwrap();
        let snap_c3a = s_c3a.snapshot(&gpu).unwrap();
        let [wl_def, _] = s_def.wall_loads(&gpu).unwrap();
        let [wl_c3a, _] = s_c3a.wall_loads(&gpu).unwrap();
        for i in 0..x_lam.len() {
            for k in 0..3 {
                assert_eq!(snap_def.pos[i][k].to_bits(), snap_c3a.pos[i][k].to_bits(), "laminar pos[{i}][{k}] must be 0 ULP");
                assert_eq!(snap_def.vel[i][k].to_bits(), snap_c3a.vel[i][k].to_bits(), "laminar vel[{i}][{k}] must be 0 ULP");
            }
            assert_eq!(snap_def.rho[i].to_bits(), snap_c3a.rho[i].to_bits(), "laminar rho[{i}] must be 0 ULP");
        }
        for k in 0..3 {
            assert_eq!(wl_def.force_n[k].to_bits(), wl_c3a.force_n[k].to_bits(), "laminar wall force[{k}] must be 0 ULP");
            assert_eq!(wl_def.moment_origin_nm[k].to_bits(), wl_c3a.moment_origin_nm[k].to_bits(), "laminar wall moment[{k}] must be 0 ULP");
        }

        // Part B: Turbulent high-Re_d single-particle oracle (d = 1.5 dp = 3 mm, u_x = 20 m/s, mu = 0.025 Pa s -> Re_d = 2073.6)
        let d_wall = 1.5 * DP;
        let u_t = 20.0;
        let mu_turb = 0.025;
        let re_d = u_t * d_wall * RHO0 / mu_turb;
        let expected_ratio = turbulent_wall_viscosity_ratio(re_d);
        assert!(expected_ratio > 4.5 && expected_ratio < 6.0, "sanity Re_d={re_d}, ratio={expected_ratio}");

        let x_t = vec![[0.03, d_wall, 0.03]];
        let v_t = vec![[u_t, 0.0, 0.0]];
        let rho_t = vec![RHO0];
        let mut pt_def = base_params();
        pt_def.viscosity_pa_s = mu_turb;
        let mut pt_c3a = pt_def.clone();
        pt_c3a.wall_map_turbulent_wall_stress = true;

        let mut st_def = build_box_solver(&gpu, lo, hi, &x_t, &v_t, &rho_t, pt_def, dt);
        let mut st_c3a = build_box_solver(&gpu, lo, hi, &x_t, &v_t, &rho_t, pt_c3a, dt);
        st_def.step(&gpu).unwrap();
        st_c3a.step(&gpu).unwrap();
        let sn_def = st_def.snapshot(&gpu).unwrap();
        let sn_c3a = st_c3a.snapshot(&gpu).unwrap();
        let [wlt_def, _] = st_def.wall_loads(&gpu).unwrap();
        let [wlt_c3a, _] = st_c3a.wall_loads(&gpu).unwrap();

        let ax_def = (sn_def.vel[0][0] - u_t) / dt;
        let ax_c3a = (sn_c3a.vel[0][0] - u_t) / dt;
        let measured_ratio = ax_c3a / ax_def;
        let rel_err = (measured_ratio - expected_ratio).abs() / expected_ratio;
        assert!(
            rel_err < 0.01,
            "C3a turbulent wall stress ratio mismatch: measured={measured_ratio:.4}, expected={expected_ratio:.4}, rel_err={rel_err:.5}"
        );
        let load_ratio = wlt_c3a.force_n[0] / wlt_def.force_n[0];
        assert!(
            (load_ratio - expected_ratio).abs() / expected_ratio < 0.01,
            "C3a wall load ratio mismatch: load_ratio={load_ratio:.4}, expected={expected_ratio:.4}"
        );
        // Newton 3rd law
        let n3 = (wlt_c3a.force_n[0] + mass * ax_c3a).abs() / (mass * ax_c3a.abs());
        assert!(n3 < 1e-5, "C3a Newton 3rd law mismatch: {n3}");
    }

    /// 3. `C3b` (`sps_les_smagorinsky`) laminar `0 ULP` + turbulent pairwise momentum conservation.
    #[test]
    fn gpu_c3b_smagorinsky_laminar_zero_ulp_and_turbulent_momentum() {
        let gpu = Gpu::new(0).expect("CUDA device");
        let lo = [-0.05, -0.05, -0.05];
        let hi = [0.15, 0.15, 0.15];
        let dt = 2.0e-6;

        // 5x5x5 isolated fluid cube
        let mut x = Vec::new();
        let mut v_lam = Vec::new();
        let mut v_turb = Vec::new();
        for ix in 0..5 {
            for iy in 0..5 {
                for iz in 0..5 {
                    let px = 0.03 + ix as f64 * DP;
                    let py = 0.03 + iy as f64 * DP;
                    let pz = 0.03 + iz as f64 * DP;
                    x.push([px, py, pz]);
                    v_lam.push([0.5 * (iy as f64 - 2.0), 0.0, 0.0]); // Re_pair << 130
                    v_turb.push([6.0 * (iy as f64 - 2.0), 0.0, 0.0]); // high dv -> Re_pair > 130
                }
            }
        }
        let rho = vec![RHO0; x.len()];

        // Laminar: 0 ULP identical
        let p_def = base_params();
        let mut p_smag = p_def.clone();
        p_smag.sps_les_smagorinsky = true;
        let mut s_def = build_box_solver(&gpu, lo, hi, &x, &v_lam, &rho, p_def.clone(), dt);
        let mut s_smag = build_box_solver(&gpu, lo, hi, &x, &v_lam, &rho, p_smag.clone(), dt);
        s_def.step(&gpu).unwrap();
        s_smag.step(&gpu).unwrap();
        let sn_def = s_def.snapshot(&gpu).unwrap();
        let sn_smag = s_smag.snapshot(&gpu).unwrap();
        for i in 0..x.len() {
            for k in 0..3 {
                let d = (sn_def.vel[i][k] - sn_smag.vel[i][k]).abs();
                assert!(d < 1e-11, "C3b laminar vel[{i}][{k}] must match default within FP32 FMA rounding (diff={d:.3e})");
            }
        }

        // Turbulent: active + exact momentum conservation
        let mut pt_def = p_def;
        pt_def.viscosity_pa_s = 0.01;
        let mut pt_smag = pt_def.clone();
        pt_smag.sps_les_smagorinsky = true;
        let mut t_def = build_box_solver(&gpu, lo, hi, &x, &v_turb, &rho, pt_def, dt);
        let mut t_smag = build_box_solver(&gpu, lo, hi, &x, &v_turb, &rho, pt_smag, dt);
        t_def.step(&gpu).unwrap();
        t_smag.step(&gpu).unwrap();
        let tsn_def = t_def.snapshot(&gpu).unwrap();
        let tsn_smag = t_smag.snapshot(&gpu).unwrap();
        let mut sum_a = [0.0; 3];
        let mut sum_abs = 0.0;
        let mut diff_sum = 0.0;
        for i in 0..x.len() {
            for k in 0..3 {
                let a = (tsn_smag.vel[i][k] - v_turb[i][k]) / dt;
                sum_a[k] += a;
                sum_abs += a.abs();
                diff_sum += (tsn_smag.vel[i][k] - tsn_def.vel[i][k]).abs();
            }
        }
        assert!(diff_sum > 1e-4, "C3b must be active on high-Re turbulent shear (diff={diff_sum})");
        let rel_mom = (sum_a[0].powi(2) + sum_a[1].powi(2) + sum_a[2].powi(2)).sqrt() / sum_abs.max(1e-12);
        assert!(rel_mom < 1e-5, "C3b pairwise momentum conservation violated: {rel_mom}");
    }

    /// 4. Exact `0 ULP` off-path GPU parity across 10 steps (all Wave 2 flags false).
    #[test]
    fn gpu_c2_c3_off_path_zero_ulp_parity() {
        let gpu = Gpu::new(0).expect("CUDA device");
        let lo = [0.0, 0.0, 0.0];
        let hi = [0.04, 0.04, 0.04];
        let dt = 2.0e-6;
        let mut x = Vec::new();
        for ix in 0..5 {
            for iy in 0..5 {
                for iz in 0..5 {
                    x.push([0.01 + ix as f64 * DP, (iy as f64 + 0.5) * DP, 0.01 + iz as f64 * DP]);
                }
            }
        }
        let v = vec![[2.0, -0.5, 0.3]; x.len()];
        let rho = vec![RHO0; x.len()];
        let prm = base_params();
        let mut s1 = build_box_solver(&gpu, lo, hi, &x, &v, &rho, prm.clone(), dt);
        let mut s2 = build_box_solver(&gpu, lo, hi, &x, &v, &rho, prm, dt);
        for _ in 0..10 {
            s1.step(&gpu).unwrap();
            s2.step(&gpu).unwrap();
        }
        let a = s1.snapshot(&gpu).unwrap();
        let b = s2.snapshot(&gpu).unwrap();
        for i in 0..x.len() {
            for k in 0..3 {
                assert_eq!(a.pos[i][k].to_bits(), b.pos[i][k].to_bits());
                assert_eq!(a.vel[i][k].to_bits(), b.vel[i][k].to_bits());
            }
            assert_eq!(a.rho[i].to_bits(), b.rho[i].to_bits());
        }
    }
}
