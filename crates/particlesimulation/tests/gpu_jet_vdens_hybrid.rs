//! M1-118 `jet_032` near-wall hybrid & two-sided reset deadband tests:
//! - `wcsph.wall_density_ghost_within_spacings` wired into `exact_wall_map` (`kernels/wall_map.cu`)
//! - `wcsph.density_reset_two_sided_below_ksum` wired into `kernels/wcsph.cu` and `kernels/listless.cu`
//!
//! Host tests verify defaults, serde omission, validation rules, and host oracles.
//! GPU tests (`--features gpu`) verify:
//! 1. `wall_density_ghost_within_spacings` on `exact_wall_map` (both `f64` and `f32`):
//!    - `w.d < wall_vnear && into > 0` uses `2 * rho * into` (mirror ghost cushion),
//!    - `w.d < wall_vnear && into <= 0` uses `1 * rho * into` (prescribed wall velocity),
//!    - `w.d >= wall_vnear && into > 0` uses `1 * rho * into` (prescribed wall velocity),
//!    - exact match to `wall_map::wall_rates` host oracle.
//! 2. `density_reset_two_sided_below_ksum` in both `kernels/wcsph.cu` and `kernels/listless.cu`
//!    (`listless_float4` parity): interior particles with `below_ksum <= ksum < 1` stay at `rho0`
//!    (no negative pressure kick), while genuine voids (`ksum < below_ksum`) still reset two-sided.
use particlesimulation::wall_map::{exact_sample, wall_rates, Oil, WallMotion, WallShape};
use particlesimulation::wcsph::*;
use serde_json::{json, Value};

#[test]
fn host_defaults_serde_and_validation() {
    let d = WcsphParams::default();
    assert_eq!(d.wall_density_ghost_within_spacings, 0.0);
    assert_eq!(d.density_reset_two_sided_below_ksum, 0.0);
    let s = serde_json::to_string(&d).unwrap();
    assert!(
        !s.contains("density_reset_two_sided_below_ksum"),
        "default omits density_reset_two_sided_below_ksum"
    );

    let locked: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    let mut hybrid = locked.clone();
    hybrid["wall_density_prescribed_velocity"] = json!(true);
    hybrid["wall_density_ghost_within_spacings"] = json!(0.5);
    hybrid["density_reset_two_sided_below_ksum"] = json!(0.97);
    let prm: WcsphParams = serde_json::from_value(hybrid.clone()).unwrap();
    assert_eq!(prm.wall_density_ghost_within_spacings, 0.5);
    assert_eq!(prm.density_reset_two_sided_below_ksum, 0.97);
    validate_run_controls(&prm).unwrap();
    let v = serde_json::to_value(&prm).unwrap();
    assert_eq!(v["density_reset_two_sided_below_ksum"], 0.97);

    // Valid together with listless_float4
    let mut hybrid_ll = hybrid;
    hybrid_ll["wall_map_reach_test"] = json!(true);
    hybrid_ll["shift_single_precision"] = json!(true);
    hybrid_ll["listless_float4"] = json!(true);
    let prm_ll: WcsphParams = serde_json::from_value(hybrid_ll).unwrap();
    validate_run_controls(&prm_ll).unwrap();

    // wall_density_ghost_within_spacings refused when wall_density_prescribed_velocity = false
    let e = validate_run_controls(&WcsphParams {
        exact_wall_map: true,
        wall_density_prescribed_velocity: false,
        wall_density_ghost_within_spacings: 0.5,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("wall_density_prescribed_velocity"), "{e}");

    // density_reset_two_sided_below_ksum refused without density_reset_two_sided
    let e = validate_run_controls(&WcsphParams {
        density_reset_interval_steps: 100,
        density_reset_two_sided: false,
        density_reset_two_sided_below_ksum: 0.97,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("density_reset_two_sided"), "{e}");

    // Range refusals for density_reset_two_sided_below_ksum
    for bad in [-0.01, 1.0, 1.05, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let e = validate_run_controls(&WcsphParams {
            density_reset_interval_steps: 100,
            density_reset_two_sided: true,
            density_reset_two_sided_below_ksum: bad,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("density_reset_two_sided_below_ksum"), "bad={bad}: {e}");
    }
}

#[test]
fn host_oracles_wall_vnear_and_reset_below_ksum() {
    let dp = 0.005;
    let h = 1.5 * dp;
    let reach = 2.0 * h;
    let rho0 = 997.0;
    let c0 = 50.0;
    let wall = WallShape::Outside { lo: [0.0, -1.0, -1.0], hi: [1.0, 1.0, 1.0] };
    let motion = WallMotion::default();

    let prm_ghost = WcsphParams { exact_wall_map: true, wall_density_prescribed_velocity: false, ..Default::default() };
    let prm_vdens = WcsphParams { exact_wall_map: true, wall_density_prescribed_velocity: true, ..Default::default() };
    let prm_near = WcsphParams {
        exact_wall_map: true,
        wall_density_prescribed_velocity: true,
        wall_density_ghost_within_spacings: 0.5,
        ..Default::default()
    };

    // 1. Inside cushion (d = 0.3 dp < 0.5 dp), closing (u_x = -1.0 toward x=0 wall -> into > 0): matches ghost (2x)
    let w_close = exact_sample(&wall, [0.3 * dp, 0.0, 0.0], h);
    let oil_in = Oil { u: [-1.0, 0.0, 0.0], rho: rho0, thin: false };
    let r_ghost = wall_rates(&prm_ghost, rho0, c0, reach, &oil_in, &w_close, &motion).2;
    let r_vdens = wall_rates(&prm_vdens, rho0, c0, reach, &oil_in, &w_close, &motion).2;
    let r_near = wall_rates(&prm_near, rho0, c0, reach, &oil_in, &w_close, &motion).2;
    assert!(r_ghost > 0.0 && (r_ghost - 2.0 * r_vdens).abs() < 1e-12);
    assert!((r_near - r_ghost).abs() < 1e-12, "d < vnear & into > 0 must use 2x ghost rate");

    // 2. Inside cushion (d = 0.3 dp < 0.5 dp), receding (u_x = +1.0 away from wall -> into < 0): matches vdens (1x)
    let oil_out = Oil { u: [1.0, 0.0, 0.0], rho: rho0, thin: false };
    let r_vdens_out = wall_rates(&prm_vdens, rho0, c0, reach, &oil_out, &w_close, &motion).2;
    let r_near_out = wall_rates(&prm_near, rho0, c0, reach, &oil_out, &w_close, &motion).2;
    assert!((r_near_out - r_vdens_out).abs() < 1e-12, "d < vnear & into < 0 must use 1x prescribed rate");

    // 3. Outside cushion (d = 0.8 dp >= 0.5 dp), closing (into > 0): matches vdens (1x)
    let w_far = exact_sample(&wall, [0.8 * dp, 0.0, 0.0], h);
    let r_vdens_far = wall_rates(&prm_vdens, rho0, c0, reach, &oil_in, &w_far, &motion).2;
    let r_near_far = wall_rates(&prm_near, rho0, c0, reach, &oil_in, &w_far, &motion).2;
    assert!((r_near_far - r_vdens_far).abs() < 1e-12, "d >= vnear & into > 0 must use 1x prescribed rate");

    // 4. reset_density_two_sided_below oracle
    let floor = Some(-100_000.0);
    // Healthy sheared wing (ksum = 0.985 >= 0.97) -> clamped to rho0 (no negative kick)
    assert_eq!(reset_density_two_sided_below(0.985, false, 0.97, rho0, c0, floor), rho0);
    // Genuine folded void (ksum = 0.92 < 0.97) -> two-sided rho0 * 0.92 (clamped at floor)
    assert!((reset_density_two_sided_below(0.92, false, 0.97, rho0, c0, floor) - eos_density(-100_000.0, rho0, c0)).abs() < 1e-9);
    assert!((reset_density_two_sided_below(0.965, false, 0.97, rho0, c0, floor) - rho0 * 0.965).abs() < 1e-9);
    // In surface band -> always one-sided even when ksum < 0.97
    assert_eq!(reset_density_two_sided_below(0.90, true, 0.97, rho0, c0, floor), rho0);
    // Compressed interior (ksum = 1.02) -> rho0 * 1.02
    assert!((reset_density_two_sided_below(1.02, false, 0.97, rho0, c0, floor) - rho0 * 1.02).abs() < 1e-9);
    // Default below_ksum = 0.0 matches reset_density_two_sided identically
    assert_eq!(
        reset_density_two_sided_below(0.985, false, 0.0, rho0, c0, floor),
        reset_density_two_sided(0.985, false, rho0, c0, floor)
    );
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::gpu::Gpu;
    use particlesimulation::search::Domain;
    use particlesimulation::wall_map::{build_maps, WallShape};

    const DP: f64 = 0.005;
    const H: f64 = 1.5 * DP;
    const RHO0: f64 = 997.0;
    const C0: f64 = 50.0;

    fn derived() -> Derived {
        Derived {
            h_m: H,
            support_m: 2.0 * H,
            c0_m_s: C0,
            particle_mass_kg: RHO0 * DP.powi(3),
            wall_volume_m3: DP.powi(3),
            dt_s: 1e-5,
            dt_acoustic_s: 1e-5,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0,
            steps: 100,
            depth_m: 0.1,
            pressure_scale_pa: 1.0,
            residual_velocity_threshold_m_s: 0.0,
        }
    }

    #[test]
    fn gpu_wall_map_density_ghost_within_spacings_f64_and_f32() {
        let gpu = Gpu::new(0).expect("GPU required");
        let tank = WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.08, 0.08, 0.08] };
        let dom = Domain { min: [-0.01; 3], max: [0.09; 3] };
        let maps = build_maps(&[(0, tank)], DP, H).unwrap();

        // Three isolated particles far apart from each other (> 2h = 0.015 m) near x = 0 wall:
        //   0: d = 0.30 dp (< 0.5 dp), vx = -1.0 (closing)   -> must use 2x ghost rate
        //   1: d = 0.30 dp (< 0.5 dp), vx = +1.0 (receding)  -> must use 1x prescribed rate
        //   2: d = 0.80 dp (>= 0.5 dp), vx = -1.0 (closing)  -> must use 1x prescribed rate
        let pos = [
            [0.30 * DP, 0.020, 0.040],
            [0.30 * DP, 0.040, 0.040],
            [0.80 * DP, 0.060, 0.040],
        ];
        let vel = [[-1.0, 0.0, 0.0], [1.0, 0.0, 0.0], [-1.0, 0.0, 0.0]];
        let rho = [RHO0; 3];
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };

        let eval = |prec: Precision, vdens: bool, vnear: f64| -> Vec<f64> {
            let prm = WcsphParams {
                exact_wall_map: true,
                precision: prec,
                viscosity_pa_s: 0.0,
                gravity_m_s2: 0.0,
                wall_density_prescribed_velocity: vdens,
                wall_density_ghost_within_spacings: vnear,
                ..Default::default()
            };
            validate_run_controls(&prm).unwrap();
            let mut solver = Solver::from_particles_with_maps(
                &gpu,
                &pos,
                &rho,
                &[],
                &none,
                dom,
                0.0,
                &[],
                RHO0,
                derived(),
                prm,
                maps.clone(),
            )
            .unwrap();
            solver.set_velocities(&gpu, &vel).unwrap();
            let _ = solver.rates_preview(&gpu).unwrap();
            solver.density_rates(&gpu).unwrap()
        };

        for prec in [Precision::F64, Precision::F32] {
            let dr_ghost = eval(prec, false, 0.0);
            let dr_vdens = eval(prec, true, 0.0);
            let dr_hybrid = eval(prec, true, 0.5);
            let tol = if prec == Precision::F64 { 1e-10 } else { 1e-4 };

            assert!(dr_ghost[0] > 10.0, "{prec:?}: expected positive compression rate, got {}", dr_ghost[0]);
            // Particle 0 (d < 0.5 dp, closing): matches 2x ghost rate
            assert!(
                (dr_hybrid[0] - dr_ghost[0]).abs() <= tol * dr_ghost[0].abs(),
                "{prec:?} p0 (near, closing): hybrid={} vs ghost={} (vdens={})",
                dr_hybrid[0], dr_ghost[0], dr_vdens[0]
            );
            // Particle 1 (d < 0.5 dp, receding): matches 1x prescribed rate
            assert!(
                (dr_hybrid[1] - dr_vdens[1]).abs() <= tol * dr_vdens[1].abs(),
                "{prec:?} p1 (near, receding): hybrid={} vs vdens={} (ghost={})",
                dr_hybrid[1], dr_vdens[1], dr_ghost[1]
            );
            // Particle 2 (d >= 0.5 dp, closing): matches 1x prescribed rate
            assert!(
                (dr_hybrid[2] - dr_vdens[2]).abs() <= tol * dr_vdens[2].abs(),
                "{prec:?} p2 (far, closing): hybrid={} vs vdens={} (ghost={})",
                dr_hybrid[2], dr_vdens[2], dr_ghost[2]
            );
        }
    }

    #[test]
    fn gpu_density_reset_two_sided_below_ksum_matches_wcsph_and_listless() {
        let gpu = Gpu::new(0).expect("GPU required");
        // Build a 9x9x9 cubic block of fluid particles inside a large tank (walls > 2h away).
        // Slightly stretch the interior spacing by +0.5% so interior ksum ~ 0.985 (in [0.97, 1.0)),
        // and remove one neighbour next to the center particle so that center particle has ksum < 0.95 (a genuine void).
        let n_side = 9usize;
        let stretch = 1.005;
        let mut pos = Vec::new();
        let center_ijk = (4usize, 4usize, 4usize);
        let removed_ijk = (5usize, 4usize, 4usize);
        let mut center_idx = 0usize;
        let mut healthy_idx = 0usize;
        let healthy_ijk = (3usize, 4usize, 4usize);
        for ix in 0..n_side {
            for iy in 0..n_side {
                for iz in 0..n_side {
                    if (ix, iy, iz) == removed_ijk {
                        continue;
                    }
                    let idx = pos.len();
                    if (ix, iy, iz) == center_ijk {
                        center_idx = idx;
                    }
                    if (ix, iy, iz) == healthy_ijk {
                        healthy_idx = idx;
                    }
                    pos.push([
                        0.04 + ix as f64 * DP * stretch,
                        0.04 + iy as f64 * DP * stretch,
                        0.04 + iz as f64 * DP * stretch,
                    ]);
                }
            }
        }
        let rho = vec![RHO0; pos.len()];
        let tank = WallShape::Outside { lo: [0.0; 3], hi: [0.12; 3] };
        let dom = Domain { min: [-0.01; 3], max: [0.13; 3] };
        let maps = build_maps(&[(0, tank)], DP, H).unwrap();
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };

        let run_reset = |below_ksum: f64, listless: bool| -> (Vec<f64>, Vec<f64>) {
            let prm = WcsphParams {
                exact_wall_map: true,
                wall_map_reach_test: true,
                particle_shifting: 2.0,
                precision: Precision::F32,
                shift_single_precision: true,
                listless_float4: listless,
                density_reset_interval_steps: 100,
                density_reset_two_sided: true,
                density_reset_relaxation: 0.02,
                density_reset_two_sided_below_ksum: below_ksum,
                tensile_pressure_floor_pa: Some(-100_000.0),
                ..Default::default()
            };
            validate_run_controls(&prm).unwrap();
            let mut solver = Solver::from_particles_with_maps(
                &gpu,
                &pos,
                &rho,
                &[],
                &none,
                dom,
                0.0,
                &[],
                RHO0,
                derived(),
                prm,
                maps.clone(),
            )
            .unwrap();
            let ks = solver.kernel_sum_preview(&gpu).unwrap();
            let rho_after = solver.density_reset_preview(&gpu).unwrap();
            (ks, rho_after)
        };

        let (ks_w, rho_off_w) = run_reset(0.0, false);
        let (_, rho_off_l) = run_reset(0.0, true);
        let (_, rho_on_w) = run_reset(0.97, false);
        let (_, rho_on_l) = run_reset(0.97, true);

        // Verify test geometry produces the intended ksum regimes
        assert!(
            ks_w[healthy_idx] > 0.975 && ks_w[healthy_idx] < 0.995,
            "expected healthy stretched interior ksum in (0.975, 0.995), got {}",
            ks_w[healthy_idx]
        );
        assert!(
            ks_w[center_idx] < 0.95,
            "expected void-adjacent interior ksum < 0.95, got {}",
            ks_w[center_idx]
        );

        // Without deadband (0.0): healthy stretched interior particle gets kicked negative!
        assert!(
            rho_off_w[healthy_idx] < RHO0 - 0.1,
            "expected negative kick at below_ksum=0.0, got rho={}",
            rho_off_w[healthy_idx]
        );
        // With deadband (0.97): healthy stretched interior particle stays at exact RHO0 (zero kick)!
        assert!(
            (rho_on_w[healthy_idx] - RHO0).abs() < 1e-12,
            "expected zero negative kick at below_ksum=0.97, got rho={}",
            rho_on_w[healthy_idx]
        );
        // With deadband (0.97): genuine void particle (ksum < 0.95) STILL gets full two-sided negative reset!
        assert!(
            (rho_on_w[center_idx] - rho_off_w[center_idx]).abs() < 1e-12,
            "void particle must get identical two-sided reset: on={} vs off={}",
            rho_on_w[center_idx],
            rho_off_w[center_idx]
        );

        // Exact wcsph.cu vs listless.cu parity across all particles for both below_ksum=0.0 and 0.97
        for (label, w, l) in [("0.0", &rho_off_w, &rho_off_l), ("0.97", &rho_on_w, &rho_on_l)] {
            let max_diff = w.iter().zip(l).map(|(a, b)| (a - b).abs()).fold(0.0_f64, f64::max);
            assert!(
                max_diff < 1e-4,
                "below_ksum={label}: wcsph vs listless max_diff={max_diff}"
            );
        }
    }
}
