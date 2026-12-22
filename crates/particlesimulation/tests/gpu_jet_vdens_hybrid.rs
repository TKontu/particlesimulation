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
    assert_eq!(d.wall_density_ghost_ramp_spacings, 0.0);
    assert_eq!(d.wall_density_ghost_impact_mach, 0.0);
    assert_eq!(d.density_reset_two_sided_below_ksum, 0.0);
    let s = serde_json::to_string(&d).unwrap();
    assert!(
        !s.contains("density_reset_two_sided_below_ksum"),
        "default omits density_reset_two_sided_below_ksum"
    );
    assert!(
        !s.contains("wall_density_ghost_ramp_spacings"),
        "default omits wall_density_ghost_ramp_spacings"
    );
    assert!(
        !s.contains("wall_density_ghost_impact_mach"),
        "default omits wall_density_ghost_impact_mach"
    );

    let locked: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    let mut hybrid = locked.clone();
    hybrid["wall_density_prescribed_velocity"] = json!(true);
    hybrid["wall_density_ghost_within_spacings"] = json!(0.75);
    hybrid["wall_density_ghost_ramp_spacings"] = json!(0.30);
    hybrid["wall_density_ghost_impact_mach"] = json!(0.0025);
    hybrid["density_reset_two_sided_below_ksum"] = json!(0.95);
    let prm: WcsphParams = serde_json::from_value(hybrid.clone()).unwrap();
    assert_eq!(prm.wall_density_ghost_within_spacings, 0.75);
    assert_eq!(prm.wall_density_ghost_ramp_spacings, 0.30);
    assert_eq!(prm.wall_density_ghost_impact_mach, 0.0025);
    assert_eq!(prm.density_reset_two_sided_below_ksum, 0.95);
    validate_run_controls(&prm).unwrap();
    let v = serde_json::to_value(&prm).unwrap();
    assert_eq!(v["wall_density_ghost_ramp_spacings"], 0.30);
    assert_eq!(v["wall_density_ghost_impact_mach"], 0.0025);
    assert_eq!(v["density_reset_two_sided_below_ksum"], 0.95);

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

    // wall_density_ghost_ramp_spacings range & prerequisite refusals
    for bad in [-0.01, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let e = validate_run_controls(&WcsphParams {
            exact_wall_map: true,
            wall_density_prescribed_velocity: true,
            wall_density_ghost_ramp_spacings: bad,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("wall_density_ghost_ramp_spacings"), "bad={bad}: {e}");
    }
    for (ewm, vdens) in [(false, true), (true, false), (false, false)] {
        let e = validate_run_controls(&WcsphParams {
            exact_wall_map: ewm,
            wall_density_prescribed_velocity: vdens,
            wall_density_ghost_ramp_spacings: 0.30,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("wall_density_ghost_ramp_spacings"), "ewm={ewm} vdens={vdens}: {e}");
    }

    // wall_density_ghost_impact_mach range & prerequisite refusals
    for bad in [-0.001, 1.001, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let e = validate_run_controls(&WcsphParams {
            exact_wall_map: true,
            wall_density_prescribed_velocity: true,
            wall_density_ghost_within_spacings: 0.75,
            wall_density_ghost_impact_mach: bad,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("wall_density_ghost_impact_mach"), "bad={bad}: {e}");
    }
    for (ewm, vnear) in [(false, 0.75), (true, 0.0)] {
        let e = validate_run_controls(&WcsphParams {
            exact_wall_map: ewm,
            wall_density_prescribed_velocity: true,
            wall_density_ghost_within_spacings: vnear,
            wall_density_ghost_impact_mach: 0.0025,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("wall_density_ghost_impact_mach"), "ewm={ewm} vnear={vnear}: {e}");
    }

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

    // 3b. C2c symmetric inner ramp (0.30 dp) + Mach-gated impact cushion (0.75 dp, Mach 0.0025 -> u_thr = 0.125 m/s)
    let prm_c2c = WcsphParams {
        exact_wall_map: true,
        wall_density_prescribed_velocity: true,
        wall_density_ghost_ramp_spacings: 0.30,
        wall_density_ghost_within_spacings: 0.75,
        wall_density_ghost_impact_mach: 0.0025,
        ..Default::default()
    };
    validate_run_controls(&prm_c2c).unwrap();

    // (a) Symmetric inner ramp at d = 0.15 dp (< 0.30 dp): ramp = 0.5 -> vfac = 1.5 for BOTH closing and receding!
    let w_ramp = exact_sample(&wall, [0.15 * dp, 0.0, 0.0], h);
    let oil_slow_in = Oil { u: [-0.05, 0.0, 0.0], rho: rho0, thin: false };
    let oil_slow_out = Oil { u: [0.05, 0.0, 0.0], rho: rho0, thin: false };
    let r_vdens_ramp_in = wall_rates(&prm_vdens, rho0, c0, reach, &oil_slow_in, &w_ramp, &motion).2;
    let r_vdens_ramp_out = wall_rates(&prm_vdens, rho0, c0, reach, &oil_slow_out, &w_ramp, &motion).2;
    let r_c2c_ramp_in = wall_rates(&prm_c2c, rho0, c0, reach, &oil_slow_in, &w_ramp, &motion).2;
    let r_c2c_ramp_out = wall_rates(&prm_c2c, rho0, c0, reach, &oil_slow_out, &w_ramp, &motion).2;
    assert!((r_c2c_ramp_in - 1.5 * r_vdens_ramp_in).abs() < 1e-12, "inner ramp closing must give vfac=1.5");
    assert!((r_c2c_ramp_out - 1.5 * r_vdens_ramp_out).abs() < 1e-12, "inner ramp receding must give vfac=1.5");
    assert!((r_c2c_ramp_in + r_c2c_ramp_out).abs() < 1e-12, "inner ramp must be strictly antisymmetric (zero ratchet)");

    // (b) Sub-threshold u_in = 0.10 <= 0.125 m/s in [0.30, 0.75] dp (d = 0.50 dp) -> vfac = 1.0
    let w_mid = exact_sample(&wall, [0.50 * dp, 0.0, 0.0], h);
    let oil_sub = Oil { u: [-0.10, 0.0, 0.0], rho: rho0, thin: false };
    let r_vdens_sub = wall_rates(&prm_vdens, rho0, c0, reach, &oil_sub, &w_mid, &motion).2;
    let r_c2c_sub = wall_rates(&prm_c2c, rho0, c0, reach, &oil_sub, &w_mid, &motion).2;
    assert!((r_c2c_sub - r_vdens_sub).abs() < 1e-12, "sub-threshold u_in in [ramp, vnear] must give vfac=1.0");

    // (c) Super-threshold u_in = 0.20 > 0.125 m/s in [0.30, 0.75] dp (d = 0.50 dp) -> vfac = 2.0
    let oil_sup = Oil { u: [-0.20, 0.0, 0.0], rho: rho0, thin: false };
    let r_ghost_sup = wall_rates(&prm_ghost, rho0, c0, reach, &oil_sup, &w_mid, &motion).2;
    let r_c2c_sup = wall_rates(&prm_c2c, rho0, c0, reach, &oil_sup, &w_mid, &motion).2;
    assert!((r_c2c_sup - r_ghost_sup).abs() < 1e-12, "super-threshold u_in in [ramp, vnear] must give vfac=2.0");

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
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps, WallShape};
    use particlesimulation::Gpu;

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
    fn gpu_wall_map_c2c_ramp_and_impact_mach_f64_and_f32() {
        let gpu = Gpu::new(0).expect("GPU required");
        let tank = WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.10, 0.10, 0.10] };
        let dom = Domain { min: [-0.01; 3], max: [0.11; 3] };
        let maps = build_maps(&[(0, tank)], DP, H).unwrap();
        let motion = WallMotion::default();

        // Four isolated particles (> 2h = 0.015 m apart) near x = 0 wall, with C2c:
        // ramp = 0.30 dp, vnear = 0.75 dp, vmach = 0.0025 (u_thr = 0.0025 * 50 = 0.125 m/s):
        //   0: d = 0.15 dp (< 0.30 dp), vx = -0.05 (closing, sub-thr)  -> ramp=0.5, vfac=1.5
        //   1: d = 0.15 dp (< 0.30 dp), vx = +0.05 (receding)          -> ramp=0.5, vfac=1.5 (identical!)
        //   2: d = 0.50 dp in [0.30, 0.75], vx = -0.10 (u_in <= 0.125) -> vfac=1.0
        //   3: d = 0.50 dp in [0.30, 0.75], vx = -0.20 (u_in >  0.125) -> vfac=2.0
        let pos = [
            [0.15 * DP, 0.020, 0.050],
            [0.15 * DP, 0.040, 0.050],
            [0.50 * DP, 0.060, 0.050],
            [0.50 * DP, 0.080, 0.050],
        ];
        let vel = [
            [-0.05, 0.0, 0.0],
            [0.05, 0.0, 0.0],
            [-0.10, 0.0, 0.0],
            [-0.20, 0.0, 0.0],
        ];
        let rho = [RHO0; 4];
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };

        let prm_c2c_oracle = WcsphParams {
            exact_wall_map: true,
            viscosity_pa_s: 0.0,
            gravity_m_s2: 0.0,
            wall_density_prescribed_velocity: true,
            wall_density_ghost_ramp_spacings: 0.30,
            wall_density_ghost_within_spacings: 0.75,
            wall_density_ghost_impact_mach: 0.0025,
            ..Default::default()
        };
        let prm_vdens_oracle = WcsphParams {
            wall_density_ghost_ramp_spacings: 0.0,
            wall_density_ghost_within_spacings: 0.0,
            wall_density_ghost_impact_mach: 0.0,
            ..prm_c2c_oracle.clone()
        };
        let reach = 2.0 * H;
        let expected_c2c: Vec<f64> = pos
            .iter()
            .zip(&vel)
            .map(|(&p, &u)| {
                let w = maps[0].read(p);
                wall_rates(&prm_c2c_oracle, RHO0, C0, reach, &Oil { u, rho: RHO0, thin: false }, &w, &motion).2
            })
            .collect();
        let expected_vdens: Vec<f64> = pos
            .iter()
            .zip(&vel)
            .map(|(&p, &u)| {
                let w = maps[0].read(p);
                wall_rates(&prm_vdens_oracle, RHO0, C0, reach, &Oil { u, rho: RHO0, thin: false }, &w, &motion).2
            })
            .collect();

        for prec in [Precision::F64, Precision::F32] {
            let prm = WcsphParams { precision: prec, ..prm_c2c_oracle.clone() };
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
            let dr = solver.density_rates(&gpu).unwrap();
            let tol = if prec == Precision::F64 { 1e-10 } else { 1e-4 };

            for k in 0..4 {
                assert!(
                    (dr[k] - expected_c2c[k]).abs() <= tol * expected_c2c[k].abs().max(1.0),
                    "{prec:?} p{k}: gpu={} vs cpu_oracle={}",
                    dr[k], expected_c2c[k]
                );
            }
            // Symmetric inner ramp: closing and receding give identical magnitude (vfac = 1.5)
            assert!(
                (dr[0] + dr[1]).abs() <= tol * dr[0].abs(),
                "{prec:?} symmetric inner ramp failed: p0={} p1={}",
                dr[0], dr[1]
            );
            assert!(
                (dr[0] / expected_vdens[0] - 1.5).abs() <= tol,
                "{prec:?} p0 vfac expected 1.5, got {}",
                dr[0] / expected_vdens[0]
            );
            // Sub-threshold in [ramp, vnear]: vfac = 1.0
            assert!(
                (dr[2] / expected_vdens[2] - 1.0).abs() <= tol,
                "{prec:?} p2 vfac expected 1.0, got {}",
                dr[2] / expected_vdens[2]
            );
            // Super-threshold in [ramp, vnear]: vfac = 2.0
            assert!(
                (dr[3] / expected_vdens[3] - 2.0).abs() <= tol,
                "{prec:?} p3 vfac expected 2.0, got {}",
                dr[3] / expected_vdens[3]
            );
        }
    }

    #[test]
    fn gpu_c2c_below_ksum_listless_float4_parity() {
        let gpu = Gpu::new(0).expect("GPU required");
        // Compact 5x5x5 block adjacent to x=0 wall (d = 0.25..4.25 dp) moving slightly toward wall
        let mut pos = Vec::new();
        let mut vel = Vec::new();
        for ix in 0..5 {
            for iy in 0..5 {
                for iz in 0..5 {
                    pos.push([(0.25 + ix as f64) * DP, 0.03 + iy as f64 * DP, 0.03 + iz as f64 * DP]);
                    vel.push([-0.15, 0.02, 0.0]);
                }
            }
        }
        let rho = vec![RHO0; pos.len()];
        let tank = WallShape::Outside { lo: [0.0; 3], hi: [0.08; 3] };
        let dom = Domain { min: [-0.01; 3], max: [0.09; 3] };
        let maps = build_maps(&[(0, tank)], DP, H).unwrap();
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };

        let run = |listless: bool| -> (Vec<[f64; 3]>, Vec<f64>) {
            let prm = WcsphParams {
                exact_wall_map: true,
                wall_map_guard: true,
                wall_map_reach_test: true,
                particle_shifting: 2.0,
                precision: Precision::F32,
                shift_single_precision: true,
                listless_float4: listless,
                density_rate_from_new_velocity: true,
                density_reset_interval_steps: 2,
                density_reset_two_sided: true,
                density_reset_relaxation: 0.02,
                density_reset_two_sided_below_ksum: 0.95,
                tensile_pressure_floor_pa: Some(-100_000.0),
                wall_density_prescribed_velocity: true,
                wall_density_ghost_ramp_spacings: 0.30,
                wall_density_ghost_within_spacings: 0.75,
                wall_density_ghost_impact_mach: 0.0025,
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
            for _ in 0..4 {
                solver.step(&gpu).unwrap();
            }
            let snap = solver.snapshot(&gpu).unwrap();
            (snap.pos, snap.rho)
        };

        let (p_std, r_std) = run(false);
        let (p_ll, r_ll) = run(true);
        let max_dp = p_std
            .iter()
            .zip(&p_ll)
            .map(|(a, b)| ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2) + (a[2] - b[2]).powi(2)).sqrt())
            .fold(0.0_f64, f64::max);
        let max_drho = r_std.iter().zip(&r_ll).map(|(a, b)| (a - b).abs()).fold(0.0_f64, f64::max);
        assert!(max_dp < 1e-6 * DP, "listless_float4 C2c pos parity: max_dp={max_dp}");
        assert!(max_drho < 1e-3, "listless_float4 C2c rho parity: max_drho={max_drho}");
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
            let rho_after = solver.density_reset_preview(&gpu).unwrap();
            let ks = solver.kernel_sum_preview(&gpu).unwrap();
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
