//! M1-118 `tank_h40` still-water cure: opt-in `wcsph.wall_map_corner_convex_only` and
//! `wcsph.riemann_dissipation_min_beta`.
//!
//! Host tests verify defaults, serde omission, startup validation refusals, and the exact
//! closed-form 3D Wendland C2 half-space oracle `S_flat(d / reach)` on concave vs convex corners.
//! GPU tests (`--features gpu`) verify that `wall_map_corner_convex_only` blocks the concave
//! tank-corner kick while preserving convex outer-corner push (f64 and f32), and that
//! `riemann_dissipation_min_beta` matches between `kernels/wcsph.cu` and `kernels/listless.cu`.
use particlesimulation::wall_map::{exact_sample, wendland_c2_flat_wall_s, WallShape, CORNER_CONVEX_S_RATIO};
use particlesimulation::wcsph::*;
use serde_json::{json, Value};

#[test]
fn host_defaults_and_serde_omission() {
    let d = WcsphParams::default();
    assert!(!d.wall_map_corner_convex_only);
    assert_eq!(d.riemann_dissipation_min_beta, 0.0);
    assert_eq!(d.riemann_dissipation_low_mach_cut, 0.0);
    assert_eq!(d.riemann_dissipation_gravity_cut, 0.0);
    assert_eq!(d.riemann_dissipation_froude_scale, 0.0);
    let s = serde_json::to_string(&d).unwrap();
    assert!(!s.contains("wall_map_corner_convex_only"), "default omits wall_map_corner_convex_only");
    assert!(!s.contains("riemann_dissipation_min_beta"), "default omits riemann_dissipation_min_beta");
    assert!(!s.contains("riemann_dissipation_low_mach_cut"), "default omits riemann_dissipation_low_mach_cut");
    assert!(!s.contains("riemann_dissipation_gravity_cut"), "default omits riemann_dissipation_gravity_cut");
    assert!(!s.contains("riemann_dissipation_froude_scale"), "default omits riemann_dissipation_froude_scale");

    let j: WcsphParams = serde_json::from_str(
        r#"{"exact_wall_map": true, "wall_map_corner_exact_normal": true, "wall_map_corner_convex_only": true, "riemann_dissipation_limiter": true, "riemann_dissipation_min_beta": 1.0, "riemann_dissipation_low_mach_cut": 0.0002}"#,
    )
    .unwrap();
    assert!(j.wall_map_corner_convex_only);
    assert_eq!(j.riemann_dissipation_min_beta, 1.0);
    assert_eq!(j.riemann_dissipation_low_mach_cut, 2e-4);
    validate_run_controls(&j).unwrap();
    let v = serde_json::to_value(&j).unwrap();
    assert_eq!(v["wall_map_corner_convex_only"], true);
    assert_eq!(v["riemann_dissipation_min_beta"], 1.0);
    assert_eq!(v["riemann_dissipation_low_mach_cut"], 2e-4);

    // Non-zero round-trip for gravity_cut and froude_scale
    let g: WcsphParams = serde_json::from_str(
        r#"{"exact_wall_map": true, "wall_map_corner_exact_normal": true, "wall_map_corner_convex_only": true, "riemann_dissipation_limiter": true, "riemann_dissipation_min_beta": 0.5, "riemann_dissipation_gravity_cut": 0.018, "riemann_dissipation_froude_scale": 40.0}"#,
    )
    .unwrap();
    assert_eq!(g.riemann_dissipation_gravity_cut, 0.018);
    assert_eq!(g.riemann_dissipation_froude_scale, 40.0);
    validate_run_controls(&g).unwrap();
    let vg = serde_json::to_value(&g).unwrap();
    assert_eq!(vg["riemann_dissipation_gravity_cut"], 0.018);
    assert_eq!(vg["riemann_dissipation_froude_scale"], 40.0);
    assert!(vg.get("riemann_dissipation_low_mach_cut").is_none());
}

#[test]
fn host_validation_refusals() {
    let locked: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    let mut cured = locked.clone();
    cured["wall_map_corner_convex_only"] = json!(true);
    cured["riemann_dissipation_min_beta"] = json!(0.05);
    let prm: WcsphParams = serde_json::from_value(cured.clone()).unwrap();
    validate_run_controls(&prm).unwrap();

    // Also valid together with listless_float4
    let mut cured_ll = cured;
    cured_ll["wall_map_reach_test"] = json!(true);
    cured_ll["shift_single_precision"] = json!(true);
    cured_ll["listless_float4"] = json!(true);
    let prm_ll: WcsphParams = serde_json::from_value(cured_ll).unwrap();
    validate_run_controls(&prm_ll).unwrap();

    // wall_map_corner_convex_only requires exact_wall_map and wall_map_corner_exact_normal
    let e = validate_run_controls(&WcsphParams {
        wall_map_corner_convex_only: true,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("exact_wall_map"), "{e}");

    let e = validate_run_controls(&WcsphParams {
        exact_wall_map: true,
        wall_map_corner_exact_normal: false,
        wall_map_corner_convex_only: true,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("wall_map_corner_exact_normal"), "{e}");

    // riemann_dissipation_min_beta range and limiter requirement
    for bad in [-0.01, 1.01, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let e = validate_run_controls(&WcsphParams {
            riemann_dissipation_limiter: true,
            riemann_dissipation_min_beta: bad,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("riemann_dissipation_min_beta"), "bad={bad}: {e}");
    }
    let e = validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: false,
        riemann_dissipation_min_beta: 0.05,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("riemann_dissipation_limiter"), "{e}");

    // Boundary values 0.0 (even with limiter false) and 1.0 (with limiter true) are valid
    validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: false,
        riemann_dissipation_min_beta: 0.0,
        ..Default::default()
    })
    .unwrap();
    validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 1.0,
        ..Default::default()
    })
    .unwrap();

    // riemann_dissipation_low_mach_cut range and limiter + min_beta > 0 requirements
    for bad in [-1e-4, 1.01, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let e = validate_run_controls(&WcsphParams {
            riemann_dissipation_limiter: true,
            riemann_dissipation_min_beta: 1.0,
            riemann_dissipation_low_mach_cut: bad,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("riemann_dissipation_low_mach_cut"), "bad={bad}: {e}");
    }
    let e = validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: false,
        riemann_dissipation_min_beta: 0.0,
        riemann_dissipation_low_mach_cut: 2e-4,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("riemann_dissipation_low_mach_cut"), "{e}");
    let e = validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.0,
        riemann_dissipation_low_mach_cut: 2e-4,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("riemann_dissipation_low_mach_cut"), "{e}");
    validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 1.0,
        riemann_dissipation_low_mach_cut: 2e-4,
        ..Default::default()
    })
    .unwrap();
    validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 1.0,
        riemann_dissipation_low_mach_cut: 1.0,
        ..Default::default()
    })
    .unwrap();

    // riemann_dissipation_gravity_cut range, prerequisites, and mutual exclusion with low_mach_cut
    for bad in [-1e-4, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let e = validate_run_controls(&WcsphParams {
            riemann_dissipation_limiter: true,
            riemann_dissipation_min_beta: 0.5,
            riemann_dissipation_gravity_cut: bad,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("riemann_dissipation_gravity_cut"), "bad={bad}: {e}");
    }
    let e = validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: false,
        riemann_dissipation_min_beta: 0.0,
        riemann_dissipation_gravity_cut: 0.018,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("riemann_dissipation_gravity_cut"), "{e}");
    let e = validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.0,
        riemann_dissipation_gravity_cut: 0.018,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("riemann_dissipation_gravity_cut"), "{e}");
    let e = validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.5,
        riemann_dissipation_low_mach_cut: 2e-4,
        riemann_dissipation_gravity_cut: 0.018,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("mutually exclusive"), "{e}");

    // riemann_dissipation_froude_scale range and prerequisites
    for bad in [-1.0, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let e = validate_run_controls(&WcsphParams {
            riemann_dissipation_limiter: true,
            riemann_dissipation_min_beta: 0.5,
            riemann_dissipation_froude_scale: bad,
            ..Default::default()
        })
        .unwrap_err();
        assert!(e.contains("riemann_dissipation_froude_scale"), "bad={bad}: {e}");
    }
    let e = validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: false,
        riemann_dissipation_min_beta: 0.0,
        riemann_dissipation_froude_scale: 40.0,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("riemann_dissipation_froude_scale"), "{e}");
    let e = validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.0,
        riemann_dissipation_froude_scale: 40.0,
        ..Default::default()
    })
    .unwrap_err();
    assert!(e.contains("riemann_dissipation_froude_scale"), "{e}");

    validate_run_controls(&WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.5,
        riemann_dissipation_gravity_cut: 0.018,
        riemann_dissipation_froude_scale: 40.0,
        ..Default::default()
    })
    .unwrap();
}

#[test]
fn host_effective_riemann_low_speed_gate_values() {
    // 1. Default off -> (0.0, 0.0)
    let def = WcsphParams::default();
    assert_eq!(effective_riemann_low_speed_gate(&def, [0.0, 0.0, -9.81], 0.00375, 14.007), (0.0, 0.0));

    // 2. low_mach_cut bit-identical when gravity_cut = 0 and froude_scale = 0
    let lm = WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.5,
        riemann_dissipation_low_mach_cut: 2e-4,
        ..Default::default()
    };
    let (b_lm, iv_lm) = effective_riemann_low_speed_gate(&lm, [0.0, 0.0, -9.81], 0.00375, 14.007);
    let vc_lm: f64 = 14.007 * 2e-4;
    assert_eq!(b_lm.to_bits(), 0.5f64.to_bits());
    assert_eq!(iv_lm.to_bits(), (1.0f64 / (vc_lm * vc_lm)).to_bits());

    // 3. Candidate #1: beta_min=0.50, gravity_cut=0.018, froude_scale=40.0
    let cand1 = WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.50,
        riemann_dissipation_gravity_cut: 0.018,
        riemann_dissipation_froude_scale: 40.0,
        ..Default::default()
    };
    // tank_h40: c0=14.007, h=3.75mm, g=9.81 -> v_g=0.1918 m/s, beta_eff=0.500 (capped by beta_min), v_cut=3.452 mm/s
    let (b_tank, iv_tank) = effective_riemann_low_speed_gate(&cand1, [0.0, 0.0, -9.81], 0.00375, 14.007);
    let vg_tank = (9.81 * 0.00375f64).sqrt();
    let vc_tank = 0.018 * vg_tank;
    assert_eq!(b_tank, 0.50);
    assert!((iv_tank - 1.0 / (vc_tank * vc_tank)).abs() < 1e-10 * iv_tank);
    assert!((vc_tank * 1000.0 - 3.4524).abs() < 1e-3);

    // splash_4mm: c0=100.0, h=6.0mm, g=9.81 -> v_g=0.2426 m/s, beta_eff=0.09704, v_cut=4.367 mm/s
    let (b_sp, iv_sp) = effective_riemann_low_speed_gate(&cand1, [0.0, 0.0, -9.81], 0.006, 100.0);
    let vg_sp = (9.81 * 0.006f64).sqrt();
    let vc_sp = 0.018 * vg_sp;
    assert!((b_sp - 40.0 * vg_sp / 100.0).abs() < 1e-15);
    assert!((b_sp - 0.09704432).abs() < 1e-6);
    assert!((iv_sp - 1.0 / (vc_sp * vc_sp)).abs() < 1e-10 * iv_sp);
    assert!((vc_sp * 1000.0 - 4.3670).abs() < 1e-3);

    // mixed_2mm: c0=100.0, h=3.0mm, g=9.81 -> v_g=0.1716 m/s, beta_eff=0.06862, v_cut=3.088 mm/s
    let (b_mx, iv_mx) = effective_riemann_low_speed_gate(&cand1, [0.0, 0.0, -9.81], 0.003, 100.0);
    let vg_mx = (9.81 * 0.003f64).sqrt();
    let vc_mx = 0.018 * vg_mx;
    assert!((b_mx - 40.0 * vg_mx / 100.0).abs() < 1e-15);
    assert!((b_mx - 0.0686207).abs() < 1e-6);
    assert!((iv_mx - 1.0 / (vc_mx * vc_mx)).abs() < 1e-10 * iv_mx);
    assert!((vc_mx * 1000.0 - 3.0879).abs() < 1e-3);

    // Zero-gravity cases (ring_2mm, couette_050, jet_032): exact (0.0, 0.0)
    assert_eq!(effective_riemann_low_speed_gate(&cand1, [0.0, 0.0, 0.0], 0.003, 100.0), (0.0, 0.0));
    // Also exact (0.0, 0.0) when only gravity_cut > 0 (froude_scale = 0) at g = 0
    let gcut_only = WcsphParams {
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.50,
        riemann_dissipation_gravity_cut: 0.018,
        ..Default::default()
    };
    assert_eq!(effective_riemann_low_speed_gate(&gcut_only, [0.0, 0.0, 0.0], 0.003, 100.0), (0.0, 0.0));
}

#[test]
fn host_analytic_s_flat_separates_concave_and_convex_corners() {
    let dp = 0.0025;
    let h = 1.5 * dp;
    let reach = 2.0 * h;

    // Clamping at boundaries
    assert!((wendland_c2_flat_wall_s(0.0, reach) - 0.5).abs() < 1e-15);
    assert!((wendland_c2_flat_wall_s(-0.1 * dp, reach) - 0.5).abs() < 1e-15);
    assert_eq!(wendland_c2_flat_wall_s(reach, reach), 0.0);
    assert_eq!(wendland_c2_flat_wall_s(2.0 * reach, reach), 0.0);

    // Flat wall half-space matches exact_sample
    let flat = WallShape::Outside { lo: [0.0, -1.0, -1.0], hi: [1.0, 1.0, 1.0] };
    for frac in [0.1, 0.25, 0.5, 0.75, 0.9] {
        let d = frac * reach;
        let w = exact_sample(&flat, [d, 0.0, 0.0], h);
        let sf = wendland_c2_flat_wall_s(d, reach);
        assert!(
            (w.s - sf).abs() < 1e-3,
            "flat wall d/reach={frac}: exact_sample S={} vs analytic S_flat={sf}",
            w.s
        );
    }

    // Concave inner tank corners (tank_h40): S / S_flat in 1.29..2.26 -> BLOCKED by S < 0.95 * S_flat
    let tank = WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.05, 0.05, 0.10] };
    for (label, p, lo_ratio, hi_ratio) in [
        ("concave 2-wall (0.50, 0.51)", [0.50 * dp, 0.51 * dp, 0.05], 1.65, 1.80),
        ("concave 3-wall (0.50, 0.51, 0.52)", [0.50 * dp, 0.51 * dp, 0.52 * dp], 2.15, 2.35),
        ("concave 2-wall (0.50, 1.00)", [0.50 * dp, 1.00 * dp, 0.05], 1.24, 1.35),
    ] {
        let w = exact_sample(&tank, p, h);
        let sf = wendland_c2_flat_wall_s(w.d, reach);
        let ratio = w.s / sf;
        assert!(
            ratio >= lo_ratio && ratio <= hi_ratio,
            "{label}: expected S/S_flat in [{lo_ratio}, {hi_ratio}], got {ratio:.4}"
        );
        assert!(
            !(w.s < CORNER_CONVEX_S_RATIO * sf),
            "{label}: concave corner must be blocked by convex-only gate (ratio={ratio:.4})"
        );
    }

    // Convex outer box corners (M1-106 collector_tank): S / S_flat in 0.17..0.56 -> KEPT by S < 0.95 * S_flat
    let bx = WallShape::Box { lo: [-0.05, -0.05, -0.05], hi: [0.0, 0.0, 0.0], hole: None };
    for (label, p, lo_ratio, hi_ratio) in [
        ("convex 2-wall (0.50, 0.10)", [0.50 * dp, 0.10 * dp, -0.025], 0.40, 0.50),
        ("convex 2-wall (0.50, -0.10)", [0.50 * dp, -0.10 * dp, -0.025], 0.50, 0.60),
        ("convex 3-wall (0.289, 0.289, 0.289)", [0.289 * dp, 0.289 * dp, 0.289 * dp], 0.14, 0.22),
    ] {
        let w = exact_sample(&bx, p, h);
        let sf = wendland_c2_flat_wall_s(w.d, reach);
        let ratio = w.s / sf;
        assert!(
            ratio >= lo_ratio && ratio <= hi_ratio,
            "{label}: expected S/S_flat in [{lo_ratio}, {hi_ratio}], got {ratio:.4}"
        );
        assert!(
            w.s < CORNER_CONVEX_S_RATIO * sf,
            "{label}: convex corner must pass convex-only gate (ratio={ratio:.4})"
        );
    }
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps, WallShape};
    use particlesimulation::Gpu;

    const DP: f64 = 0.0025;
    const H: f64 = 1.5 * DP;
    const RHO0: f64 = 1000.0;
    const C0: f64 = 20.0;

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
            steps: 1000,
            depth_m: 0.05,
            pressure_scale_pa: 1.0,
            residual_velocity_threshold_m_s: 0.0,
        }
    }

    fn run_one_particle_accel(
        gpu: &Gpu,
        maps: Vec<particlesimulation::wall_map::WallMap>,
        pos: [f64; 3],
        domain: Domain,
        precision: Precision,
        corner_exact_normal: bool,
        corner_convex_only: bool,
    ) -> [f64; 3] {
        let prm = WcsphParams {
            exact_wall_map: true,
            precision,
            viscosity_pa_s: 0.0,
            gravity_m_s2: 0.0,
            riemann_dissipation_limiter: true,
            wall_map_corner_exact_normal: corner_exact_normal,
            wall_map_corner_convex_only: corner_convex_only,
            ..Default::default()
        };
        validate_run_controls(&prm).unwrap();
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
        let mut solver = Solver::from_particles_with_maps(
            gpu,
            &[pos],
            &[RHO0 + 981.0 / (C0 * C0)], // p = 981 Pa
            &[],
            &none,
            domain,
            0.0,
            &[],
            RHO0,
            derived(),
            prm,
            maps,
        )
        .unwrap();
        solver.rates_preview(gpu).unwrap()[0]
    }

    #[test]
    fn gpu_convex_only_blocks_concave_kick_and_preserves_convex_push() {
        let gpu = Gpu::new(0).expect("GPU required");
        let tank = WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.025, 0.025, 0.025] };
        let tank_dom = Domain { min: [-0.01; 3], max: [0.035; 3] };
        let tank_maps = build_maps(&[(0, tank)], DP, H).unwrap();

        let bx = WallShape::Box { lo: [-0.025, -0.025, -0.025], hi: [0.0, 0.0, 0.0], hole: None };
        let bx_dom = Domain { min: [-0.035; 3], max: [0.015; 3] };
        let bx_maps = build_maps(&[(0, bx)], DP, H).unwrap();

        for prec in [Precision::F64, Precision::F32] {
            // 1. Concave 3-wall tank corner: convex_only MUST match corner_exact_normal = false
            let p_concave = [0.50 * DP, 0.51 * DP, 0.52 * DP];
            let a_off = run_one_particle_accel(&gpu, tank_maps.clone(), p_concave, tank_dom, prec, false, false);
            let a_bug = run_one_particle_accel(&gpu, tank_maps.clone(), p_concave, tank_dom, prec, true, false);
            let a_fix = run_one_particle_accel(&gpu, tank_maps.clone(), p_concave, tank_dom, prec, true, true);

            // Confirm the concave bug fires without the gate (huge x kick, y/z zeroed)
            assert!(
                a_bug[0] > 1.8 * a_off[0] && a_bug[1].abs() < 1e-3 && a_bug[2].abs() < 1e-3,
                "{prec:?} concave bug did not fire as expected: off={a_off:?}, bug={a_bug:?}"
            );
            // Confirm convex_only blocks it completely (bit-identical to corner_exact_normal = false)
            assert_eq!(a_fix, a_off, "{prec:?} concave corner with convex_only must match corner_exact_normal=false");

            // 2. Convex outer box edge (M1-106 collector_tank): convex_only MUST match corner_exact_normal = true
            let p_convex = [0.50 * DP, -0.10 * DP, -0.0125];
            let c_off = run_one_particle_accel(&gpu, bx_maps.clone(), p_convex, bx_dom, prec, false, false);
            let c_on = run_one_particle_accel(&gpu, bx_maps.clone(), p_convex, bx_dom, prec, true, false);
            let c_fix = run_one_particle_accel(&gpu, bx_maps.clone(), p_convex, bx_dom, prec, true, true);

            assert!(
                (c_on[0] - c_off[0]).abs() > 10.0,
                "{prec:?} convex corner push did not fire as expected: off={c_off:?}, on={c_on:?}"
            );
            assert_eq!(c_fix, c_on, "{prec:?} convex corner with convex_only must match corner_exact_normal=true");
        }
    }

    #[test]
    fn gpu_riemann_dissipation_min_beta_matches_wcsph_and_listless() {
        let gpu = Gpu::new(0).expect("GPU required");
        // Two fluid particles approaching slowly along x (du = 0.01 m/s, c0 = 20 m/s -> Zhang beta = 0.0015 << 0.05)
        let pos = [[0.020, 0.025, 0.025], [0.020 + DP, 0.025, 0.025]];
        let vel = [[0.005, 0.0, 0.0], [-0.005, 0.0, 0.0]];
        let rho = [RHO0, RHO0];
        let tank = WallShape::Outside { lo: [0.0; 3], hi: [0.05; 3] }; // walls > 8 dp away (no wall force)
        let dom = Domain { min: [-0.01; 3], max: [0.06; 3] };

        let eval = |limiter: bool, beta_min: f64, listless: bool| -> Vec<[f64; 3]> {
            let prm = WcsphParams {
                exact_wall_map: true,
                wall_map_reach_test: true,
                particle_shifting: 2.0,
                precision: Precision::F32,
                shift_single_precision: true,
                listless_float4: listless,
                viscosity_pa_s: 0.0,
                gravity_m_s2: 0.0,
                riemann_dissipation_limiter: limiter,
                riemann_dissipation_min_beta: beta_min,
                ..Default::default()
            };
            validate_run_controls(&prm).unwrap();
            let maps = build_maps(&[(0, tank.clone())], DP, H).unwrap();
            let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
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
                maps,
            )
            .unwrap();
            solver.set_velocities(&gpu, &vel).unwrap();
            solver.rates_preview(&gpu).unwrap()
        };

        let a_zero_w = eval(true, 0.0, false);
        let a_zero_l = eval(true, 0.0, true);
        let a_005_w = eval(true, 0.05, false);
        let a_005_l = eval(true, 0.05, true);
        let a_100_w = eval(true, 1.0, false);
        let a_100_l = eval(true, 1.0, true);
        let a_full_w = eval(false, 0.0, false);

        // 1. beta_min = 0.05 boosts low-speed damping by ~0.05 / 0.0015 = 33.3x
        let ratio = a_005_w[0][0] / a_zero_w[0][0];
        assert!(
            (ratio - 0.05 / 0.0015).abs() < 0.2,
            "expected ~33.33x damping boost at beta_min=0.05, got {ratio:.3} (zero={}, b005={})",
            a_zero_w[0][0],
            a_005_w[0][0]
        );
        // 2. beta_min = 1.0 with limiter=true equals limiter=false (full acoustic dissipation)
        assert!(
            (a_100_w[0][0] - a_full_w[0][0]).abs() < 1e-5 * a_full_w[0][0].abs(),
            "beta_min=1.0 should match limiter=false: {} vs {}",
            a_100_w[0][0],
            a_full_w[0][0]
        );
        // 3. listless.cu matches wcsph.cu across all beta_min values
        for (label, w, l) in [("0.0", &a_zero_w, &a_zero_l), ("0.05", &a_005_w, &a_005_l), ("1.0", &a_100_w, &a_100_l)] {
            for i in 0..2 {
                let diff = (w[i][0] - l[i][0]).abs();
                let tol = 1e-5 * w[i][0].abs().max(1e-6);
                assert!(
                    diff <= tol,
                    "beta_min={label} particle {i}: wcsph={} vs listless={} (diff={diff})",
                    w[i][0],
                    l[i][0]
                );
            }
        }
    }

    #[test]
    fn gpu_low_mach_quartic_gate_values_galilean_and_listless_parity() {
        let gpu = Gpu::new(0).expect("GPU required");
        let pos = [[0.020, 0.025, 0.025], [0.020 + DP, 0.025, 0.025]];
        let rho = [RHO0, RHO0];
        let tank = WallShape::Outside { lo: [0.0; 3], hi: [0.05; 3] };
        let dom = Domain { min: [-0.01; 3], max: [0.06; 3] };
        let ma_cut = 2e-4;
        let v_cut = C0 * ma_cut; // 0.004 m/s

        let eval = |prec: Precision, vel: [[f64; 3]; 2], beta_min: f64, low_mach_cut: f64, listless: bool| -> Vec<[f64; 3]> {
            let prm = WcsphParams {
                exact_wall_map: true,
                wall_map_reach_test: listless,
                particle_shifting: if listless { 2.0 } else { 0.0 },
                precision: prec,
                shift_single_precision: listless,
                listless_float4: listless,
                viscosity_pa_s: 0.0,
                gravity_m_s2: 0.0,
                riemann_dissipation_limiter: true,
                riemann_dissipation_min_beta: beta_min,
                riemann_dissipation_low_mach_cut: low_mach_cut,
                ..Default::default()
            };
            validate_run_controls(&prm).unwrap();
            let maps = build_maps(&[(0, tank.clone())], DP, H).unwrap();
            let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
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
                maps,
            )
            .unwrap();
            solver.set_velocities(&gpu, &vel).unwrap();
            solver.rates_preview(&gpu).unwrap()
        };

        for prec in [Precision::F64, Precision::F32] {
            // 1. Exact |v_rel| = 0: zero acceleration, finite
            let a_rest = eval(prec, [[0.0; 3], [0.0; 3]], 1.0, ma_cut, false);
            assert!(a_rest[0].iter().all(|v| v.is_finite() && *v == 0.0), "{prec:?} rest: {a_rest:?}");

            // 2. Tiny |v_rel| = 0.01 * v_cut -> q^4 = 1e-8 -> beta_low ~= beta_min = 1.0
            let v_tiny = 0.01 * v_cut;
            let vel_tiny = [[0.5 * v_tiny, 0.0, 0.0], [-0.5 * v_tiny, 0.0, 0.0]];
            let a_tiny_gated = eval(prec, vel_tiny, 1.0, ma_cut, false);
            let a_tiny_const = eval(prec, vel_tiny, 1.0, 0.0, false);
            let r_tiny = a_tiny_gated[0][0] / a_tiny_const[0][0];
            assert!(
                (r_tiny - 1.0).abs() < 1e-5,
                "{prec:?} |v_rel|<<v_cut should give beta_low ~= beta_min: ratio={r_tiny}"
            );

            // 3. Exact |v_rel| = v_cut -> q2 = 1 -> beta_low = 0.5 * beta_min (while beta_limiter = 3*2e-4 = 6e-4 << 0.5)
            let vel_cut = [[0.5 * v_cut, 0.0, 0.0], [-0.5 * v_cut, 0.0, 0.0]];
            let a_cut_gated = eval(prec, vel_cut, 1.0, ma_cut, false);
            let a_cut_const = eval(prec, vel_cut, 1.0, 0.0, false);
            let r_cut = a_cut_gated[0][0] / a_cut_const[0][0];
            assert!(
                (r_cut - 0.5).abs() < 1e-5,
                "{prec:?} |v_rel|=c0*ma_cut should give beta_low = 0.5*beta_min: ratio={r_cut}"
            );

            // 4. Galilean invariance: adding a large uniform frame velocity [10, -5, 3] m/s leaves beta_low and accel unchanged
            let shift = [10.0, -5.0, 3.0];
            let vel_cut_gal = [
                [vel_cut[0][0] + shift[0], shift[1], shift[2]],
                [vel_cut[1][0] + shift[0], shift[1], shift[2]],
            ];
            let a_cut_gal = eval(prec, vel_cut_gal, 1.0, ma_cut, false);
            let gal_tol = if prec == Precision::F32 { 1e-3 } else { 1e-10 };
            assert!(
                (a_cut_gal[0][0] - a_cut_gated[0][0]).abs() <= gal_tol * a_cut_gated[0][0].abs(),
                "{prec:?} Galilean invariance broken: gated={} vs shifted={}",
                a_cut_gated[0][0],
                a_cut_gal[0][0]
            );

            // 5. High |v_rel| = 2e4 * v_cut (q2 = 4e8 > 1e8 overflow guard) receding pair (du < 0 -> beta_limiter = 0):
            //    beta_low must be 0.0 with zero NaN/Inf.
            let v_hi = 2e4 * v_cut; // 80 m/s
            let vel_hi_rec = [[-0.5 * v_hi, 0.0, 0.0], [0.5 * v_hi, 0.0, 0.0]];
            let a_hi = eval(prec, vel_hi_rec, 1.0, ma_cut, false);
            assert!(
                a_hi[0].iter().all(|v| v.is_finite() && *v == 0.0),
                "{prec:?} high |v_rel| receding pair should have beta_low=0 and zero NaN/Inf: {a_hi:?}"
            );
        }

        // 6. Exact wcsph.cu vs listless.cu (listless_float4) parity at |v_rel| = v_cut and high |v_rel|
        for (label, vel) in [
            ("v_cut", [[0.5 * v_cut, 0.0, 0.0], [-0.5 * v_cut, 0.0, 0.0]]),
            ("v_2x_cut", [[v_cut, 0.0, 0.0], [-v_cut, 0.0, 0.0]]),
            ("v_hi_rec", [[-1e4 * v_cut, 0.0, 0.0], [1e4 * v_cut, 0.0, 0.0]]),
        ] {
            let w = eval(Precision::F32, vel, 1.0, ma_cut, false);
            let l = eval(Precision::F32, vel, 1.0, ma_cut, true);
            for i in 0..2 {
                let diff = (w[i][0] - l[i][0]).abs();
                let tol = 1e-5 * w[i][0].abs().max(1e-6);
                assert!(
                    diff <= tol,
                    "low_mach_cut parity ({label}) particle {i}: wcsph={} vs listless={} (diff={diff})",
                    w[i][0],
                    l[i][0]
                );
            }
        }
    }

    #[test]
    fn gpu_gravity_cut_froude_scale_parity_and_zero_g_identity() {
        let gpu = Gpu::new(0).expect("GPU required");
        let pos = [[0.020, 0.025, 0.025], [0.020 + DP, 0.025, 0.025]];
        let rho = [RHO0, RHO0];
        let tank = WallShape::Outside { lo: [0.0; 3], hi: [0.05; 3] };
        let dom = Domain { min: [-0.01; 3], max: [0.06; 3] };

        let eval = |g_m_s2: f64, vel: [[f64; 3]; 2], beta_min: f64, gcut: f64, fscale: f64, listless: bool| -> Vec<[f64; 3]> {
            let prm = WcsphParams {
                exact_wall_map: true,
                wall_map_reach_test: listless,
                particle_shifting: if listless { 2.0 } else { 0.0 },
                precision: Precision::F32,
                shift_single_precision: listless,
                listless_float4: listless,
                viscosity_pa_s: 0.0,
                gravity_m_s2: g_m_s2,
                riemann_dissipation_limiter: true,
                riemann_dissipation_min_beta: beta_min,
                riemann_dissipation_gravity_cut: gcut,
                riemann_dissipation_froude_scale: fscale,
                ..Default::default()
            };
            validate_run_controls(&prm).unwrap();
            let maps = build_maps(&[(0, tank.clone())], DP, H).unwrap();
            let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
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
                maps,
            )
            .unwrap();
            solver.set_velocities(&gpu, &vel).unwrap();
            solver.rates_preview(&gpu).unwrap()
        };

        // 1. With g = 9.81 m/s^2, v_g = sqrt(9.81 * 0.00375) = 0.1918 m/s, v_cut = 0.018 * v_g = 3.452 mm/s
        //    Check wcsph.cu vs listless.cu parity across v_cut, 2*v_cut, high-speed receding, and q2*q2 -> +inf overflow.
        let v_cut = 0.018 * (9.81 * H).sqrt();
        for (label, vel) in [
            ("v_cut", [[0.5 * v_cut, 0.0, 0.0], [-0.5 * v_cut, 0.0, 0.0]]),
            ("v_2x_cut", [[v_cut, 0.0, 0.0], [-v_cut, 0.0, 0.0]]),
            ("v_hi_rec", [[-50.0 * v_cut, 0.0, 0.0], [50.0 * v_cut, 0.0, 0.0]]),
            ("v_overflow_fdividef", [[-2e4 * v_cut, 0.0, 0.0], [2e4 * v_cut, 0.0, 0.0]]),
        ] {
            let w = eval(9.81, vel, 0.50, 0.018, 40.0, false);
            let l = eval(9.81, vel, 0.50, 0.018, 40.0, true);
            for i in 0..2 {
                for k in 0..3 {
                    assert!(l[i][k].is_finite(), "gravity_gate ({label}) listless must be finite");
                    let diff = (w[i][k] - l[i][k]).abs();
                    let tol = 1e-5 * w[i][k].abs().max(1e-6);
                    assert!(
                        diff <= tol,
                        "gravity_gate parity ({label}) p={i} k={k}: wcsph={} vs listless={} (diff={diff})",
                        w[i][k],
                        l[i][k]
                    );
                }
            }
        }

        // 2. With g = 0.0: exact bit-identical equality to beta_min = 0.0 on both wcsph.cu and listless.cu
        let vel_slow = [[0.001, 0.0, 0.0], [-0.001, 0.0, 0.0]];
        for listless in [false, true] {
            let a_base = eval(0.0, vel_slow, 0.0, 0.0, 0.0, listless);
            let a_gate = eval(0.0, vel_slow, 0.50, 0.018, 40.0, listless);
            for i in 0..2 {
                for k in 0..3 {
                    assert_eq!(
                        a_gate[i][k].to_bits(),
                        a_base[i][k].to_bits(),
                        "g=0 listless={listless} p={i} k={k}: must be bit-identical to beta_min=0"
                    );
                }
            }
        }
    }
}
