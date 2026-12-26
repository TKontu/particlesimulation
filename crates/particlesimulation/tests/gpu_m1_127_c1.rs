//! M1-127 Wave 1B tests for Candidate `C1_shear_clean_riemann` (`C1a` Balsara) + `C1_shift`.
//!
//! Covers:
//! 1. Analytical simple-shear oracle (GPU): on a 3D Couette shear lattice `v = (gamma * y, 0, 0)`,
//!    proves `C1a` (`RiemannShearLimiter::Balsara`) eliminates spurious wall-normal Bagnold repulsion
//!    `a_y` by `>= 99%` vs default, while on a 1D compression wave `v = (-alpha * x, 0, 0)`, Riemann
//!    damping stays active (`>= 90%` of default).
//! 2. Exact `0 ULP` off-path GPU parity: default (`riemann_shear_limiter = none`,
//!    `shift_wall_tangent_within_spacings = None`) is bit-identical across 10 steps.
//! 3. Momentum conservation symmetry: pairwise `0.5 * (f_Bi + f_Bj)` preserves exact net fluid force
//!    sum `|sum F| / sum |F| < 1e-5` on an isolated fluid box with spatially varying shear + compression.
//! 4. `C1_shift` (`shift_wall_tangent_within_spacings = Some(0.75)`): verifies wall-normal shifting is
//!    preserved for `d > 0.75 dp` while strictly tangent-projected for `d < 0.75 dp`.
use particlesimulation::wcsph::*;

#[test]
fn host_c1_ptx_has_balsara_entry_points() {
    for sym in [
        "ps_listless_balsara_init_slim_f32_np",
        "ps_listless_balsara_init_slim_f32_pz",
        "ps_listless_gather_balsara_f32",
        "ps_listless_density_rate_slim_f32_delta0_np_balsara",
        "ps_listless_density_rate_slim_f32_delta0_pz_balsara",
        "ps_listless_density_rate_slim_f32_delta1_np_balsara",
        "ps_listless_density_rate_slim_f32_delta1_pz_balsara",
        "ps_listless_rates_nodrho_slim_f32_m_v0_t0_np_balsara",
        "ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz_balsara",
        "ps_listless_rates_nodrho_slim_f32_m_v1_t0_np_balsara",
        "ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz_balsara",
        "ps_listless_rates_nodrho_slim_f32_gen_np_balsara",
        "ps_listless_rates_nodrho_slim_f32_gen_pz_balsara",
    ] {
        assert!(LISTLESS_SLIM_PTX.contains(sym), "missing {sym} in LISTLESS_SLIM_PTX");
    }
}

#[cfg(feature = "gpu")]
mod gpu_tests {
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps_with_sparse, WallShape};
    use particlesimulation::wcsph::*;
    use particlesimulation::Gpu;

    const DP: f64 = 0.002;
    const RHO0: f64 = 885.0;
    const C0: f64 = 50.0;

    fn make_params(limiter: RiemannShearLimiter, shift_cut: Option<f64>) -> WcsphParams {
        WcsphParams {
            exact_wall_map: true,
            wall_map_sparse: true,
            wall_map_guard: false,
            wall_map_corner_exact_normal: false,
            wall_map_ksum_lattice: false,
            wall_map_pinch_relief: false,
            precision: Precision::F32,
            particle_shifting: 0.0,
            shift_interval_steps: 1,
            shift_wall_tangent_exact_normal: shift_cut.is_some(),
            shift_wall_tangent_within_spacings: shift_cut,
            density_rate_from_new_velocity: true,
            density_diffusion_delta: 0.0,
            density_reset_interval_steps: 0,
            density_reset_two_sided: false,
            density_reset_relaxation: 1.0,
            riemann_dissipation_limiter: true,
            riemann_dissipation_min_beta: 0.0,
            riemann_dissipation_gravity_cut: 0.0,
            riemann_dissipation_froude_scale: 0.0,
            riemann_shear_limiter: limiter,
            viscosity_pa_s: 0.0,
            gravity_m_s2: 0.0,
            damping_time_s: 0.0,
            speed_guard_fraction: 0.3,
            cfl: 0.25,
            ..WcsphParams::default()
        }
    }

    fn build_isolated_slab(
        gpu: &Gpu,
        x: &[[f64; 3]],
        v: &[[f64; 3]],
        rho: &[f64],
        prm: WcsphParams,
    ) -> Solver {
        let h = 1.5 * DP;
        // Housing far away from the fluid slab so wall forces are identically zero.
        let shapes = vec![(0, WallShape::Outside { lo: [-0.05, -0.05, -0.05], hi: [0.15, 0.15, 0.15] })];
        let maps = build_maps_with_sparse(&shapes, DP, h, prm.viscosity_form, prm.wall_map_sparse).unwrap();
        let dt = prm.cfl * h / C0;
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
        let domain = Domain { min: [-0.06, -0.06, -0.06], max: [0.16, 0.16, 0.16] };
        let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
        let mut s = Solver::from_particles_with_maps(
            gpu, x, rho, &[], &none, domain, 0.0, &[], RHO0, d, prm, maps,
        ).unwrap();
        s.gravity = [0.0, 0.0, 0.0];
        s.set_velocities(gpu, v).unwrap();
        s
    }

    /// 1. Analytical simple-shear vs 1D-compression oracle on GPU:
    ///    - Simple shear `v = (gamma * y, 0, 0)`: `C1a` (`Balsara`) eliminates spurious wall-normal
    ///      Bagnold repulsion `a_y` at the slab boundary by `>= 99%` vs default.
    ///    - 1D compression `v = (-alpha * x, 0, 0)`: `C1a` (`Balsara`) keeps Riemann damping active
    ///      (`>= 90%` of default `a_x`).
    #[test]
    fn gpu_c1_simple_shear_eliminates_bagnold_and_preserves_compression() {
        let gpu = Gpu::new(0).expect("CUDA device");
        // 13 x 9 x 9 cubic lattice slab (interior has full 2h = 3 dp support; y=0 bottom layer sees one-sided shear)
        let (nx, ny, nz) = (13i32, 9i32, 9i32);
        let mut x = Vec::new();
        let mut v_shear = Vec::new();
        let mut v_comp = Vec::new();
        let gamma = 200.0; // 1/s -> max |v| ~ 3.2 m/s << 0.3 * 50 m/s
        let alpha = 300.0; // 1/s -> 0.001 * c0 / h = 16.7/s => f_B ~ 0.95
        let mut bottom_interior_indices = Vec::new();
        let mut x_edge_interior_indices = Vec::new();

        for ix in 0..nx {
            for iy in 0..ny {
                for iz in 0..nz {
                    let px = 0.02 + ix as f64 * DP;
                    let py = 0.02 + iy as f64 * DP;
                    let pz = 0.02 + iz as f64 * DP;
                    let idx = x.len();
                    x.push([px, py, pz]);
                    v_shear.push([gamma * (py - 0.02), 0.0, 0.0]);
                    v_comp.push([-alpha * (px - 0.02 - 6.0 * DP), 0.0, 0.0]);
                    // Bottom face interior (x and z >= 3 dp from slab edges; iy == 0 so fluid exists only for y >= py)
                    if iy == 0 && (4..nx - 4).contains(&ix) && (3..nz - 3).contains(&iz) {
                        bottom_interior_indices.push(idx);
                    }
                    // Left face interior (y and z >= 3 dp from slab edges; ix == 0 so fluid exists only for x >= px)
                    if ix == 0 && (3..ny - 3).contains(&iy) && (3..nz - 3).contains(&iz) {
                        x_edge_interior_indices.push(idx);
                    }
                }
            }
        }
        assert!(!bottom_interior_indices.is_empty());
        assert!(!x_edge_interior_indices.is_empty());
        let rho = vec![RHO0; x.len()];

        // Simple shear: default vs Balsara
        let mut s_def = build_isolated_slab(&gpu, &x, &v_shear, &rho, make_params(RiemannShearLimiter::None, None));
        let mut s_bal = build_isolated_slab(&gpu, &x, &v_shear, &rho, make_params(RiemannShearLimiter::Balsara, None));
        s_def.step(&gpu).unwrap();
        s_bal.step(&gpu).unwrap();
        let dt = s_def.d.dt_s;
        let snap_def = s_def.snapshot(&gpu).unwrap();
        let snap_bal = s_bal.snapshot(&gpu).unwrap();

        let mean_abs_ay = |snap: &Snapshot| -> f64 {
            let sum: f64 = bottom_interior_indices
                .iter()
                .map(|&i| ((snap.vel[i][1] - v_shear[i][1]) / dt).abs())
                .sum();
            sum / bottom_interior_indices.len() as f64
        };
        let ay_def = mean_abs_ay(&snap_def);
        let ay_bal = mean_abs_ay(&snap_bal);
        assert!(ay_def > 1.0, "default must exhibit strong Bagnold repulsion a_y (got {ay_def})");
        let reduction = 1.0 - ay_bal / ay_def;
        assert!(
            reduction >= 0.99,
            "C1a Balsara must eliminate >= 99% of Bagnold repulsion a_y: def={ay_def:.4}, bal={ay_bal:.4}, reduction={:.4}%",
            reduction * 100.0
        );

        // 1D compression: default vs Balsara
        let mut c_def = build_isolated_slab(&gpu, &x, &v_comp, &rho, make_params(RiemannShearLimiter::None, None));
        let mut c_bal = build_isolated_slab(&gpu, &x, &v_comp, &rho, make_params(RiemannShearLimiter::Balsara, None));
        c_def.step(&gpu).unwrap();
        c_bal.step(&gpu).unwrap();
        let csnap_def = c_def.snapshot(&gpu).unwrap();
        let csnap_bal = c_bal.snapshot(&gpu).unwrap();

        let mean_abs_ax = |snap: &Snapshot| -> f64 {
            let sum: f64 = x_edge_interior_indices
                .iter()
                .map(|&i| ((snap.vel[i][0] - v_comp[i][0]) / dt).abs())
                .sum();
            sum / x_edge_interior_indices.len() as f64
        };
        let ax_def = mean_abs_ax(&csnap_def);
        let ax_bal = mean_abs_ax(&csnap_bal);
        assert!(ax_def > 1.0, "default must exhibit strong compression damping a_x (got {ax_def})");
        let ratio = ax_bal / ax_def;
        assert!(
            ratio >= 0.90,
            "C1a Balsara must preserve >= 90% of compression damping a_x: def={ax_def:.4}, bal={ax_bal:.4}, ratio={:.4}",
            ratio
        );
    }

    /// 2. Momentum conservation symmetry: pairwise `0.5 * (f_Bi + f_Bj)` preserves exact net fluid force sum ~ 0
    ///    even when `f_Bi != f_Bj` across particles (mixed shear + compression field).
    #[test]
    fn gpu_c1_balsara_momentum_conservation_symmetry() {
        let gpu = Gpu::new(0).expect("CUDA device");
        let mut x = Vec::new();
        let mut v = Vec::new();
        for ix in 0..9 {
            for iy in 0..9 {
                for iz in 0..9 {
                    let px = 0.03 + ix as f64 * DP;
                    let py = 0.03 + iy as f64 * DP;
                    let pz = 0.03 + iz as f64 * DP;
                    let lx = px - 0.038;
                    let ly = py - 0.038;
                    let lz = pz - 0.038;
                    x.push([px, py, pz]);
                    // Spatially varying shear + compression so f_Bi varies strongly particle-to-particle
                    v.push([
                        150.0 * ly - 120.0 * lx * (1.0 + 40.0 * ly),
                        -80.0 * ly * ly * 20.0 + 60.0 * lz,
                        90.0 * lx - 50.0 * lz,
                    ]);
                }
            }
        }
        let rho = vec![RHO0; x.len()];
        let mut s = build_isolated_slab(&gpu, &x, &v, &rho, make_params(RiemannShearLimiter::Balsara, None));
        s.step(&gpu).unwrap();
        let dt = s.d.dt_s;
        let snap = s.snapshot(&gpu).unwrap();
        let mut sum_a = [0.0f64; 3];
        let mut sum_abs = 0.0f64;
        for (i, vi0) in v.iter().enumerate() {
            let ax = (snap.vel[i][0] - vi0[0]) / dt;
            let ay = (snap.vel[i][1] - vi0[1]) / dt;
            let az = (snap.vel[i][2] - vi0[2]) / dt;
            sum_a[0] += ax;
            sum_a[1] += ay;
            sum_a[2] += az;
            sum_abs += (ax * ax + ay * ay + az * az).sqrt();
        }
        let net = (sum_a[0].powi(2) + sum_a[1].powi(2) + sum_a[2].powi(2)).sqrt();
        assert!(sum_abs > 100.0, "expected non-trivial forces (sum_abs={sum_abs})");
        assert!(
            net / sum_abs < 1e-5,
            "net momentum imbalance too large: |sum a|={net:.6e}, sum|a|={sum_abs:.6e}, ratio={:.6e}",
            net / sum_abs
        );
    }

    /// 3. Exact 0 ULP off-path parity: default `WcsphParams` with `riemann_shear_limiter = None` and
    ///    `shift_wall_tangent_within_spacings = None` is bit-identical across 10 steps.
    #[test]
    fn gpu_c1_off_path_zero_ulp_parity() {
        let gpu = Gpu::new(0).expect("CUDA device");
        let shapes = vec![(0, WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.032, 0.032, 0.024] })];
        let mut x = Vec::new();
        let mut v = Vec::new();
        let mut rho = Vec::new();
        for ix in 1..15 {
            for iy in 1..12 {
                for iz in 1..11 {
                    let p = [(ix as f64 + 0.5) * DP, (iy as f64 + 0.5) * DP, (iz as f64 + 0.5) * DP];
                    x.push(p);
                    v.push([0.4 * (p[1] - 0.01), -0.2 * (p[0] - 0.016), 0.1 * (p[2] - 0.012)]);
                    rho.push(RHO0 * (1.0 + 1e-3 * (0.024 - p[1]) / 0.024));
                }
            }
        }
        let h = 1.5 * DP;
        let run = |prm: WcsphParams| -> Snapshot {
            let maps = build_maps_with_sparse(&shapes, DP, h, prm.viscosity_form, prm.wall_map_sparse).unwrap();
            let dt = prm.cfl * h / C0;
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
                steps: 20,
                depth_m: 0.03,
                pressure_scale_pa: 1.0,
                residual_velocity_threshold_m_s: 0.0,
            };
            let domain = Domain { min: [-0.01, -0.01, -0.01], max: [0.042, 0.042, 0.034] };
            let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
            let mut s = Solver::from_particles_with_maps(
                &gpu, &x, &rho, &[], &none, domain, 0.0, &[], RHO0, d, prm, maps,
            ).unwrap();
            s.gravity = [0.0, -9.81, 0.0];
            s.set_velocities(&gpu, &v).unwrap();
            for _ in 0..10 {
                s.step(&gpu).unwrap();
            }
            s.snapshot(&gpu).unwrap()
        };
        let p_default = WcsphParams { viscosity_pa_s: 0.05, ..WcsphParams::default() };
        let p_explicit = WcsphParams {
            riemann_shear_limiter: RiemannShearLimiter::None,
            shift_wall_tangent_within_spacings: None,
            ..p_default.clone()
        };
        let a = run(p_default);
        let b = run(p_explicit);
        for i in 0..x.len() {
            for k in 0..3 {
                assert_eq!(a.pos[i][k].to_bits(), b.pos[i][k].to_bits(), "pos[{i}][{k}] ULP mismatch");
                assert_eq!(a.vel[i][k].to_bits(), b.vel[i][k].to_bits(), "vel[{i}][{k}] ULP mismatch");
            }
            assert_eq!(a.rho[i].to_bits(), b.rho[i].to_bits(), "rho[{i}] ULP mismatch");
        }
    }

    /// 4. `C1_shift` (`shift_wall_tangent_within_spacings = Some(0.75)`):
    ///    - For `d < 0.75 dp`, wall-normal shift is projected out (identical to default).
    ///    - For `0.75 dp < d < 3.0 dp`, wall-normal shift is preserved (enabling Layer-0 healing),
    ///      whereas default projects it to 0 across the full `3.0 dp` support.
    #[test]
    fn gpu_c1_shift_wall_tangent_within_spacings() {
        let gpu = Gpu::new(0).expect("CUDA device");
        let shapes = vec![(0, WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.032, 0.032, 0.032] })];
        // Build a uniform lattice above y = 0, then displace one interior particle at d = 0.5 dp
        // and one at d = 1.5 dp slightly in +y so the raw shift has a strong -y (wall-normal) component.
        let mut x = Vec::new();
        let mut idx_near = None;
        let mut idx_mid = None;
        for ix in 0..16 {
            for iy in 0..12 {
                for iz in 0..16 {
                    let mut py = (iy as f64 + 0.5) * DP;
                    if ix == 8 && iz == 8 && iy == 0 {
                        py += 0.15 * DP; // d = 0.65 dp < 0.75 dp
                        idx_near = Some(x.len());
                    } else if ix == 8 && iz == 8 && iy == 1 {
                        py += 0.25 * DP; // d = 1.75 dp in (0.75, 3.0) dp
                        idx_mid = Some(x.len());
                    }
                    x.push([(ix as f64 + 0.5) * DP, py, (iz as f64 + 0.5) * DP]);
                }
            }
        }
        let i_near = idx_near.unwrap();
        let i_mid = idx_mid.unwrap();
        let v = vec![[2.0, 0.0, 0.0]; x.len()];
        let rho = vec![RHO0; x.len()];
        let h = 1.5 * DP;
        let preview = |cut: Option<f64>| -> Vec<[f64; 3]> {
            let prm = WcsphParams {
                shift_wall_tangent_within_spacings: cut,
                ..WcsphParams::default()
            };
            let maps = build_maps_with_sparse(&shapes, DP, h, prm.viscosity_form, prm.wall_map_sparse).unwrap();
            let dt = prm.cfl * h / C0;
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
                steps: 10,
                depth_m: 0.03,
                pressure_scale_pa: 1.0,
                residual_velocity_threshold_m_s: 0.0,
            };
            let domain = Domain { min: [-0.01, -0.01, -0.01], max: [0.042, 0.042, 0.042] };
            let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
            let mut s = Solver::from_particles_with_maps(
                &gpu, &x, &rho, &[], &none, domain, 0.0, &[], RHO0, d, prm, maps,
            ).unwrap();
            s.set_velocities(&gpu, &v).unwrap();
            s.shift_preview(&gpu).unwrap()
        };
        let sh_def = preview(None);
        let sh_c1 = preview(Some(0.75));
        // At d = 0.65 dp < 0.75 dp: both project out y-shift to ~0.
        assert!(sh_def[i_near][1].abs() < 1e-12, "default near-wall y-shift = {}", sh_def[i_near][1]);
        assert!(sh_c1[i_near][1].abs() < 1e-12, "C1_shift near-wall y-shift = {}", sh_c1[i_near][1]);
        // At d = 1.75 dp > 0.75 dp: default projects out y-shift, C1_shift preserves nonzero y-shift!
        assert!(sh_def[i_mid][1].abs() < 1e-12, "default mid-wall y-shift = {}", sh_def[i_mid][1]);
        assert!(sh_c1[i_mid][1].abs() > 1e-8, "C1_shift must preserve wall-normal shift at d=1.75 dp (got {})", sh_c1[i_mid][1]);
    }
}
