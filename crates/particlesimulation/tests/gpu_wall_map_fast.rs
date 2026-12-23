//! M1-115 CUDA Kernel-Floor Sprint Lane 1: GPU parity tests for opt-in `wcsph.wall_map_fast_f32`
//! (`kernels/wall_map_fast.cu`). Covers:
//!   1. Host validation: default `false`, omitted from JSON when `false`, refused without `listless_float4`.
//!   2. Single-step & 50-step rotating-body + sharp corner + `record_loads`/`by_body` + periodic-z parity
//!      (`wall_map_fast_f32 = true` vs `false`, both `wall_map_half = false` and `true`).
//!   3. Flat-cell `FLAT_UP_TO` (`d = 3.0f`) exact `0.0` shift projection (Safeguard B).
//!   4. Guard penetration test: bit-identical `(x, y, z, vx, vy, vz)` pushback and `guard_totals`.
//!   5. `use_lat == 1` (`density_reset` `S_lat`) parity on Box (`shape_kind == 0`) and Cylinder (`shape_kind == 1`).
//!   6. `wall_map_fast_f32 = true` with `monaghan_central` + `wall_map_half = true` parity.
use particlesimulation::wcsph::*;

#[test]
fn wall_map_fast_f32_option_is_opt_in_and_needs_listless_float4() {
    let d = WcsphParams::default();
    assert!(!d.wall_map_fast_f32);
    assert!(
        !serde_json::to_string(&d).unwrap().contains("wall_map_fast_f32"),
        "default false must be omitted from serialized JSON"
    );
    let err = validate_run_controls(&WcsphParams {
        wall_map_fast_f32: true,
        exact_wall_map: true,
        wall_map_reach_test: true,
        shift_single_precision: true,
        particle_shifting: 2.0,
        precision: Precision::F32,
        ..d.clone()
    })
    .unwrap_err();
    assert!(err.contains("wall_map_fast_f32 needs listless_float4"), "{err}");

    let ok = WcsphParams {
        wall_map_fast_f32: true,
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
    assert!(text.contains("\"wall_map_fast_f32\":true"));
    assert_eq!(serde_json::from_str::<WcsphParams>(&text).unwrap(), ok);
}

#[cfg(feature = "gpu")]
mod gpu_tests {
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps, build_maps_for, WallShape};
    use particlesimulation::wcsph::*;
    use particlesimulation::Gpu;

    const DP: f64 = 0.002;
    const H: f64 = 1.5 * DP;
    const RHO0: f64 = 885.0;
    const MASS: f64 = RHO0 * DP * DP * DP;
    const C0: f64 = 30.0;
    const GRAVITY: [f64; 3] = [0.0, -9.81, 0.0];

    fn base_params(half: bool, fast: bool) -> WcsphParams {
        WcsphParams {
            exact_wall_map: true,
            wall_map_reach_test: true,
            wall_map_half: half,
            wall_map_guard: true,
            wall_map_corner_exact_normal: true,
            wall_map_corner_convex_only: true,
            wall_map_ksum_lattice: true,
            shift_single_precision: true,
            listless_float4: true,
            wall_map_fast_f32: fast,
            precision: Precision::F32,
            particle_shifting: 2.0,
            shift_wall_tangent_exact_normal: true,
            density_rate_from_new_velocity: true,
            density_diffusion_delta: 0.1,
            density_reset_interval_steps: 25,
            riemann_dissipation_limiter: true,
            speed_guard_fraction: 0.2,
            cfl: 0.35,
            viscosity_pa_s: 0.03,
            ..WcsphParams::default()
        }
    }

    fn box_and_rotor_scene() -> (Vec<(u32, WallShape)>, Vec<RotatingBody>, Vec<[f64; 3]>, Vec<[f64; 3]>, Vec<f64>) {
        let shapes = vec![
            (0, WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.06, 0.05, 0.04] }),
            (1, WallShape::Cylinder { centre: [0.03, 0.025, 0.02], radius: 0.010, half_length: 0.008 }),
            (2, WallShape::Box { lo: [0.044, 0.014, 0.012], hi: [0.054, 0.036, 0.028], hole: None }),
        ];
        let bodies = vec![
            RotatingBody { origin_m: [0.03, 0.025, 0.02], axis: [0.0, 0.0, 1.0], omega_rad_s: 80.0, ramp_s: 0.02 },
            RotatingBody { origin_m: [0.049, 0.025, 0.02], axis: [0.1, -0.2, 0.9], omega_rad_s: -40.0, ramp_s: 0.02 },
        ];
        let mut x = Vec::new();
        let mut v = Vec::new();
        let mut rho = Vec::new();
        for ix in 1..29 {
            for iy in 1..24 {
                for iz in 1..19 {
                    // Slight irrational offset so particles do not sit on exact integer map grid planes (where ∂d/∂z is piecewise-constant).
                    let p = [(ix as f64 + 0.5) * DP + 1.3e-4, (iy as f64 + 0.5) * DP - 1.1e-4, (iz as f64 + 0.5) * DP + 1.7e-4];
                    let clear = shapes.iter().all(|(_, s)| s.signed_distance(p) > 0.45 * DP);
                    if !clear { continue; }
                    x.push(p);
                    v.push([0.4 * (p[1] - 0.025), -0.3 * (p[0] - 0.03), 0.1 * (p[2] - 0.02)]);
                    rho.push(RHO0 * (1.0 + 1.5e-3 * (0.025 - p[1]) / 0.025));
                }
            }
        }
        (shapes, bodies, x, v, rho)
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
        record_loads: bool,
    ) -> Solver {
        let maps = build_maps_for(shapes, DP, H, prm.viscosity_form).unwrap();
        let dt = prm.cfl * H / C0;
        let d = Derived {
            h_m: H,
            support_m: 2.0 * H,
            c0_m_s: C0,
            particle_mass_kg: MASS,
            wall_volume_m3: DP.powi(3),
            dt_s: dt,
            dt_acoustic_s: dt,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0,
            steps: 100,
            depth_m: 0.05,
            pressure_scale_pa: 1.0,
            residual_velocity_threshold_m_s: 0.0,
        };
        let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
        let domain = Domain {
            min: [-0.01, -0.01, if period_z > 0.0 { 0.0 } else { -0.01 }],
            max: [0.09, 0.09, if period_z > 0.0 { period_z } else { 0.09 }],
        };
        let mut s = Solver::from_particles_with_maps(
            gpu, x, rho, &[], &none, domain, period_z, bodies, RHO0, d, prm, maps,
        )
        .unwrap();
        s.gravity = GRAVITY;
        s.record_loads = record_loads;
        s.set_velocities(gpu, v).unwrap();
        s.time_s = 0.01;
        s
    }

    fn max_rel_vec3(a: &[[f64; 3]], b: &[[f64; 3]]) -> f64 {
        let scale = a.iter().map(|u| (u[0] * u[0] + u[1] * u[1] + u[2] * u[2]).sqrt()).fold(0.0f64, f64::max).max(1e-12);
        let diff = a.iter().zip(b).map(|(u, v)| {
            ((u[0] - v[0]).powi(2) + (u[1] - v[1]).powi(2) + (u[2] - v[2]).powi(2)).sqrt()
        }).fold(0.0f64, f64::max);
        diff / scale
    }

    fn max_rel_f64(a: &[f64], b: &[f64]) -> f64 {
        let scale = a.iter().map(|v| v.abs()).fold(0.0f64, f64::max).max(1e-12);
        let diff = a.iter().zip(b).map(|(u, v)| (u - v).abs()).fold(0.0f64, f64::max);
        diff / scale
    }

    fn load_rel_err(a: &BodyLoads, b: &BodyLoads) -> f64 {
        let mut max_d = 0.0f64;
        let mut max_s = 1e-12f64;
        let mut check = |x: &WallLoad, y: &WallLoad| {
            for k in 0..3 {
                max_s = max_s.max(x.force_n[k].abs()).max(x.moment_origin_nm[k].abs());
                max_d = max_d.max((x.force_n[k] - y.force_n[k]).abs()).max((x.moment_origin_nm[k] - y.moment_origin_nm[k]).abs());
            }
        };
        check(&a.stationary, &b.stationary);
        check(&a.moving_total, &b.moving_total);
        for (ba, bb) in a.bodies.iter().zip(&b.bodies) { check(ba, bb); }
        max_d / max_s
    }

    /// 1. Single-step & 50-step rotating-body + sharp corner + record_loads/by_body parity (both half=false and half=true).
    #[test]
    fn single_and_50_step_rotating_corner_loads_parity() {
        let gpu = Gpu::new(0).unwrap();
        let (shapes, bodies, x, v, rho) = box_and_rotor_scene();
        for half in [false, true] {
            let mut s_ref = build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, base_params(half, false), 0.0, true);
            let mut s_fast = build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, base_params(half, true), 0.0, true);

            // Single-step rates + loads parity
            let a_ref = s_ref.rates_preview(&gpu).unwrap();
            let a_fast = s_fast.rates_preview(&gpu).unwrap();
            let rel_a = max_rel_vec3(&a_ref, &a_fast);
            assert!(rel_a < 5e-4, "half={half}: single-step |Δa|/|a| = {rel_a:.3e} >= 5e-4");

            let loads_ref = s_ref.wall_loads_by_body(&gpu).unwrap();
            let loads_fast = s_fast.wall_loads_by_body(&gpu).unwrap();
            let rel_l = load_rel_err(&loads_ref, &loads_fast);
            assert!(rel_l < 5e-4, "half={half}: single-step |Δload|/|load| = {rel_l:.3e} >= 5e-4");

            // 1 step to check Pass-2 drho parity
            s_ref.step(&gpu).unwrap();
            s_fast.step(&gpu).unwrap();
            let dr_ref = s_ref.density_rates(&gpu).unwrap();
            let dr_fast = s_fast.density_rates(&gpu).unwrap();
            let rel_dr = max_rel_f64(&dr_ref, &dr_fast);
            assert!(rel_dr < 5e-4, "half={half}: step-1 |Δdrho|/|drho| = {rel_dr:.3e} >= 5e-4");

            // Remaining 49 steps (includes density_reset at step 25 and 50 shifts)
            for _ in 1..50 {
                s_ref.step(&gpu).unwrap();
                s_fast.step(&gpu).unwrap();
            }
            let st_ref = s_ref.snapshot(&gpu).unwrap();
            let st_fast = s_fast.snapshot(&gpu).unwrap();
            let rel_p = max_rel_vec3(&st_ref.pos, &st_fast.pos);
            let rel_v = max_rel_vec3(&st_ref.vel, &st_fast.vel);
            let rel_r = max_rel_f64(&st_ref.rho, &st_fast.rho);
            assert!(rel_p < 5e-4, "half={half}: 50-step pos rel err = {rel_p:.3e}");
            assert!(rel_v < 2e-3, "half={half}: 50-step vel rel err = {rel_v:.3e}");
            assert!(rel_r < 5e-4, "half={half}: 50-step rho rel err = {rel_r:.3e}");
        }
    }

    /// 1b. Periodic-z rotating cylinder parity.
    #[test]
    fn periodic_z_rotating_cylinder_parity() {
        let gpu = Gpu::new(0).unwrap();
        let period_z = 0.020;
        let shapes = vec![
            (0, WallShape::OutsideCylinder { centre: [0.025, 0.025, 0.0], radius: 0.022 }),
            (1, WallShape::Cylinder { centre: [0.025, 0.025, 0.0], radius: 0.010, half_length: f64::INFINITY }),
        ];
        let bodies = vec![
            RotatingBody { origin_m: [0.025, 0.025, 0.0], axis: [0.0, 0.0, 1.0], omega_rad_s: 120.0, ramp_s: 0.0 },
        ];
        let mut x = Vec::new();
        let mut v = Vec::new();
        let mut rho = Vec::new();
        for ix in 0..25 {
            for iy in 0..25 {
                for iz in 0..10 {
                    // Slight irrational offset so particles do not sit on exact integer map grid planes (where ∂d/∂z is piecewise-constant).
                    let p = [(ix as f64 + 0.5) * DP + 1.3e-4, (iy as f64 + 0.5) * DP - 1.1e-4, (iz as f64 + 0.5) * DP + 1.7e-4];
                    let r = (p[0] - 0.025).hypot(p[1] - 0.025);
                    if r > 0.011 && r < 0.021 {
                        x.push(p);
                        v.push([0.0; 3]);
                        rho.push(RHO0);
                    }
                }
            }
        }
        let mut s_ref = build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, base_params(true, false), period_z, true);
        let mut s_fast = build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, base_params(true, true), period_z, true);
        for _ in 0..20 {
            s_ref.step(&gpu).unwrap();
            s_fast.step(&gpu).unwrap();
        }
        let lr = s_ref.wall_loads_by_body(&gpu).unwrap();
        let lf = s_fast.wall_loads_by_body(&gpu).unwrap();
        let rel_l = load_rel_err(&lr, &lf);
        assert!(rel_l < 5e-4, "periodic-z 20-step |Δload|/|load| = {rel_l:.3e} >= 5e-4");
    }

    /// 2. Flat-cell FLAT_UP_TO (d = 3.0f) exact 0.0 shift projection (Safeguard B).
    #[test]
    fn flat_cell_exact_zero_shift_projection() {
        let gpu = Gpu::new(0).unwrap();
        // Large box so interior particles sit in constant d = 3.0f (FLAT_UP_TO) cells well away from all walls.
        let shapes = vec![(0, WallShape::Outside { lo: [0.0; 3], hi: [0.08, 0.08, 0.08] })];
        // Build an asymmetric interior fluid cluster so raw shift is nonzero, while d == 3.0f everywhere on the cluster.
        let mut x = Vec::new();
        let mut v = Vec::new();
        let mut rho = Vec::new();
        for ix in 16..24 {
            for iy in 16..24 {
                for iz in 16..24 {
                    let jitter = if (ix + iy + iz) % 2 == 0 { 0.15 * DP } else { -0.1 * DP };
                    x.push([ix as f64 * DP + jitter, iy as f64 * DP, iz as f64 * DP]);
                    v.push([1.0, 0.5, -0.25]);
                    rho.push(RHO0);
                }
            }
        }
        let mut prm_proj = base_params(false, true);
        prm_proj.shift_wall_tangent_exact_normal = true;
        let mut prm_noproj = base_params(false, true);
        prm_noproj.shift_wall_tangent_exact_normal = false;
        let mut s_proj = build_solver(&gpu, &shapes, &[], &x, &v, &rho, prm_proj, 0.0, false);
        let mut s_noproj = build_solver(&gpu, &shapes, &[], &x, &v, &rho, prm_noproj, 0.0, false);
        let sh_proj = s_proj.shift_preview(&gpu).unwrap();
        let sh_noproj = s_noproj.shift_preview(&gpu).unwrap();
        // On constant d = 3.0f cells, Safeguard B separable lerp guarantees 0-ULP zero projection (bit-identical shift!).
        let max_diff = sh_proj.iter().zip(&sh_noproj).map(|(a, b)| {
            (a[0] - b[0]).abs().max((a[1] - b[1]).abs()).max((a[2] - b[2]).abs())
        }).fold(0.0f64, f64::max);
        assert_eq!(max_diff, 0.0, "flat-cell d=3.0f must have exact 0.0 shift projection, got {max_diff:.3e}");
    }

    /// 3. Guard penetration test: bit-identical (x, y, z, vx, vy, vz) pushback and guard_totals on penetrating particles.
    #[test]
    fn guard_pushback_is_bit_identical() {
        let gpu = Gpu::new(0).unwrap();
        let shapes = vec![
            (0, WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.04, 0.04] }),
            (1, WallShape::Cylinder { centre: [0.02, 0.02, 0.02], radius: 0.008, half_length: 0.008 }),
        ];
        let bodies = vec![
            RotatingBody { origin_m: [0.02, 0.02, 0.02], axis: [0.0, 0.0, 1.0], omega_rad_s: 50.0, ramp_s: 0.0 },
        ];
        // Place particles penetrating both the housing (y < 0, x > 0.04) and the cylinder (r < 0.008), plus safe interior particles.
        let x = vec![
            [0.015, -0.0004, 0.020],
            [0.0405, 0.020, 0.020],
            [0.020 + 0.0074, 0.020, 0.020],
            [0.020, 0.020 + 0.0073, 0.019],
            [0.008, 0.032, 0.020],
            [0.032, 0.008, 0.020],
        ];
        let v = vec![
            [0.1, -2.0, 0.15],
            [2.0, 0.12, -0.2],
            [-1.5, 0.3, 0.11],
            [0.2, -1.8, 0.1],
            [0.1, 0.1, 0.1],
            [0.1, 0.1, 0.1],
        ];
        let rho = vec![RHO0; x.len()];
        // Disable shifting & rates effect by using tiny dt and zero gravity so only guard pushback moves penetrating particles cleanly.
        let make_prm = |fast: bool| WcsphParams {
            exact_wall_map: true,
            wall_map_reach_test: true,
            wall_map_guard: true,
            shift_single_precision: true,
            listless_float4: true,
            wall_map_fast_f32: fast,
            precision: Precision::F32,
            particle_shifting: 2.0,
            shift_interval_steps: 100,
            cfl: 1e-12,
            viscosity_pa_s: 0.0,
            ..WcsphParams::default()
        };
        let maps_r = build_maps(&shapes, DP, H).unwrap();
        let maps_f = build_maps(&shapes, DP, H).unwrap();
        let dt = 1e-12 * H / C0;
        let d = Derived {
            h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: MASS, wall_volume_m3: DP.powi(3),
            dt_s: dt, dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0,
            steps: 10, depth_m: 0.04, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0,
        };
        let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
        let dom = Domain { min: [-0.01; 3], max: [0.05; 3] };
        let mut s_ref = Solver::from_particles_with_maps(&gpu, &x, &rho, &[], &none, dom, 0.0, &bodies, RHO0, d.clone(), make_prm(false), maps_r).unwrap();
        let mut s_fast = Solver::from_particles_with_maps(&gpu, &x, &rho, &[], &none, dom, 0.0, &bodies, RHO0, d, make_prm(true), maps_f).unwrap();
        s_ref.gravity = [0.0; 3];
        s_fast.gravity = [0.0; 3];
        s_ref.set_velocities(&gpu, &v).unwrap();
        s_fast.set_velocities(&gpu, &v).unwrap();
        s_ref.step(&gpu).unwrap();
        s_fast.step(&gpu).unwrap();

        let st_r = s_ref.snapshot(&gpu).unwrap();
        let st_f = s_fast.snapshot(&gpu).unwrap();
        let gt_r = s_ref.guard_totals(&gpu).unwrap().unwrap();
        let gt_f = s_fast.guard_totals(&gpu).unwrap().unwrap();
        let total_uses: u64 = gt_r.iter().map(|g| g.uses).sum();
        assert!(total_uses >= 4, "expected >= 4 guard uses, got {total_uses}");
        for i in 0..x.len() {
            for k in 0..3 {
                assert_eq!(st_r.pos[i][k].to_bits(), st_f.pos[i][k].to_bits(), "pos[{i}][{k}] not bit-identical");
                assert_eq!(st_r.vel[i][k].to_bits(), st_f.vel[i][k].to_bits(), "vel[{i}][{k}] not bit-identical");
            }
        }
        assert_eq!(gt_r.len(), gt_f.len());
        for (a, b) in gt_r.iter().zip(&gt_f) {
            assert_eq!(a.uses, b.uses);
            for k in 0..3 {
                assert!((a.impulse_n_s[k] - b.impulse_n_s[k]).abs() <= 1e-14, "impulse mismatch: {a:?} vs {b:?}");
                assert!((a.moment_origin_nm_s[k] - b.moment_origin_nm_s[k]).abs() <= 1e-14, "moment mismatch");
            }
            assert!((a.energy_j - b.energy_j).abs() <= 1e-14, "energy mismatch");
            assert!((a.moved_m - b.moved_m).abs() <= 1e-14, "moved_m mismatch");
        }
    }

    /// 4. `use_lat == 1` (`density_reset` `S_lat`) parity on Box (`shape_kind == 0`) and Cylinder (`shape_kind == 1`).
    #[test]
    fn use_lat_box_and_cylinder_parity() {
        let gpu = Gpu::new(0).unwrap();
        let (shapes, bodies, x, v, rho) = box_and_rotor_scene();
        let mut s_ref = build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, base_params(true, false), 0.0, false);
        let mut s_fast = build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, base_params(true, true), 0.0, false);
        let r_ref = s_ref.density_reset_preview(&gpu).unwrap();
        let r_fast = s_fast.density_reset_preview(&gpu).unwrap();
        let rel = max_rel_f64(&r_ref, &r_fast);
        assert!(rel < 5e-4, "use_lat == 1 Box+Cylinder density_reset rel err = {rel:.3e} >= 5e-4");
    }

    /// 5. `wall_map_fast_f32 = true` with `monaghan_central` + `wall_map_half = true` parity.
    #[test]
    fn monaghan_central_half_parity() {
        let gpu = Gpu::new(0).unwrap();
        let (shapes, bodies, x, v, rho) = box_and_rotor_scene();
        let make = |fast: bool| WcsphParams {
            viscosity_form: ViscosityForm::MonaghanCentral,
            viscous_cfl: 0.04,
            ..base_params(true, fast)
        };
        let mut s_ref = build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, make(false), 0.0, true);
        let mut s_fast = build_solver(&gpu, &shapes, &bodies, &x, &v, &rho, make(true), 0.0, true);
        let a_ref = s_ref.rates_preview(&gpu).unwrap();
        let a_fast = s_fast.rates_preview(&gpu).unwrap();
        let rel_a = max_rel_vec3(&a_ref, &a_fast);
        assert!(rel_a < 5e-4, "monaghan_central+half |Δa|/|a| = {rel_a:.3e} >= 5e-4");
        let lr = s_ref.wall_loads_by_body(&gpu).unwrap();
        let lf = s_fast.wall_loads_by_body(&gpu).unwrap();
        let rel_l = load_rel_err(&lr, &lf);
        assert!(rel_l < 5e-4, "monaghan_central+half |Δload|/|load| = {rel_l:.3e} >= 5e-4");
    }
}
