//! M1-099: Exact-wall map crossing cure (`shift_wall_tangent_symmetric` and `wall_map_inward_damping`).
//! - `shift_wall_tangent_symmetric` (`wall_mode == 3`): within 2h of a wall (`S > 0` and `|G| > 1e-12 / h`),
//!   unconditionally project out the entire wall-normal shift component (both inward and outward), keeping
//!   tangential shifting active and bulk (`S == 0`) bit-identical.
//! - `wall_map_inward_damping`: when `riemann_dissipation_limiter` is `true`, use full acoustic dissipation
//!   (`beta = 1`) for inward wall approach (`du > 0`) and `beta = 0` for outward/zero motion (`du <= 0`) at
//!   `exact_wall_map` only, leaving fluid-fluid pairs untouched.
use particlesimulation::case::CaseFile;
use particlesimulation::wall_map::{exact_sample, wall_rates, Oil, WallMotion, WallShape};
use particlesimulation::wcsph::*;
use serde_json::json;

#[test]
fn host_defaults_and_serialization() {
    let d = WcsphParams::default();
    assert!(!d.shift_wall_tangent_symmetric);
    assert!(!d.wall_map_inward_damping);
    let s = serde_json::to_string(&d).unwrap();
    assert!(!s.contains("shift_wall_tangent_symmetric"), "earlier records keep their text");
    assert!(!s.contains("wall_map_inward_damping"), "earlier records keep their text");

    let j: WcsphParams = serde_json::from_str(
        r#"{"exact_wall_map": true, "particle_shifting": 2.0, "shift_wall_tangent_symmetric": true, "wall_map_inward_damping": true}"#,
    )
    .unwrap();
    assert!(j.shift_wall_tangent_symmetric);
    assert!(j.wall_map_inward_damping);
    validate_run_controls(&j).unwrap();
    let v = serde_json::to_value(&j).unwrap();
    assert_eq!(v["shift_wall_tangent_symmetric"], true);
    assert_eq!(v["wall_map_inward_damping"], true);
    validate_run_controls(&WcsphParams { wall_map_guard: true, ..j }).unwrap();
}

#[test]
fn host_validation_refusals() {
    let ok_sym = WcsphParams {
        exact_wall_map: true,
        particle_shifting: 2.0,
        shift_wall_tangent_symmetric: true,
        ..Default::default()
    };
    validate_run_controls(&ok_sym).unwrap();
    // shift_wall_tangent_symmetric: refused without particle_shifting
    let e = validate_run_controls(&WcsphParams { particle_shifting: 0.0, ..ok_sym.clone() }).unwrap_err();
    assert!(e.contains("needs particle_shifting"), "{e}");
    // shift_wall_tangent_symmetric: refused without exact_wall_map
    let e = validate_run_controls(&WcsphParams { exact_wall_map: false, ..ok_sym.clone() }).unwrap_err();
    assert!(e.contains("needs exact_wall_map"), "{e}");
    // shift_wall_tangent_symmetric: mutually exclusive with no_shift_at_walls
    let e = validate_run_controls(&WcsphParams { no_shift_at_walls: true, ..ok_sym.clone() }).unwrap_err();
    assert!(e.contains("mutually exclusive"), "{e}");
    // shift_wall_tangent_symmetric: mutually exclusive with shift_tangent_at_walls
    let e = validate_run_controls(&WcsphParams { shift_tangent_at_walls: true, ..ok_sym.clone() }).unwrap_err();
    assert!(e.contains("mutually exclusive"), "{e}");

    // wall_map_inward_damping: ok with exact_wall_map (even without particle_shifting)
    let ok_damp = WcsphParams { exact_wall_map: true, wall_map_inward_damping: true, ..Default::default() };
    validate_run_controls(&ok_damp).unwrap();
    // wall_map_inward_damping: refused without exact_wall_map
    let e = validate_run_controls(&WcsphParams { exact_wall_map: false, ..ok_damp }).unwrap_err();
    assert!(e.contains("needs exact_wall_map"), "{e}");

    // Refused in a case file without shifting (still water tank)
    let mut tank: serde_json::Value = serde_json::from_str(
        &std::fs::read_to_string(format!("{}/../../cases/hydrostatic/tank_h40.json", env!("CARGO_MANIFEST_DIR"))).unwrap(),
    )
    .unwrap();
    tank["wcsph"]["exact_wall_map"] = json!(true);
    tank["wcsph"]["shift_wall_tangent_symmetric"] = json!(true);
    let CaseFile::Tank(t) = CaseFile::parse(&tank.to_string()).unwrap() else { panic!("tank") };
    let e = validate_run_controls(&t.wcsph.unwrap()).unwrap_err();
    assert!(e.contains("needs particle_shifting"), "{e}");
}

#[test]
fn host_oracle_wall_map_inward_damping() {
    let dp = 0.002;
    let h = 1.5 * dp;
    let floor = WallShape::Outside { lo: [f64::NEG_INFINITY, 0.0, f64::NEG_INFINITY], hi: [f64::INFINITY; 3] };
    let w = exact_sample(&floor, [0.0, 0.5 * dp, 0.0], h);
    let base = WcsphParams { exact_wall_map: true, riemann_dissipation_limiter: true, viscosity_pa_s: 0.0, ..Default::default() };
    let damp = WcsphParams { wall_map_inward_damping: true, ..base.clone() };
    let nolim = WcsphParams { riemann_dissipation_limiter: false, ..base.clone() };
    let motion = WallMotion::default();

    // Inward approach (vy < 0 into y = 0 floor => du > 0): matches limiter = false (beta = 1), larger push than limited baseline.
    let oil_in = Oil { u: [0.5, -0.2, 0.0], rho: 885.0, thin: false };
    let (a_base, _, _) = wall_rates(&base, 885.0, 100.0, 2.0 * h, &oil_in, &w, &motion);
    let (a_damp, _, _) = wall_rates(&damp, 885.0, 100.0, 2.0 * h, &oil_in, &w, &motion);
    let (a_nolim, _, _) = wall_rates(&nolim, 885.0, 100.0, 2.0 * h, &oil_in, &w, &motion);
    assert_eq!(a_damp, a_nolim, "inward approach uses full beta = 1");
    assert!(a_damp[1] > 10.0 * a_base[1], "inward damping is much stronger than limited beta for slow approach");

    // Outward motion (vy > 0 => du < 0) and zero normal velocity (vy = 0 => du = 0): bit-identical to baseline (beta = 0).
    for vy in [0.0, 0.2] {
        let oil = Oil { u: [0.5, vy, 0.0], rho: 885.0, thin: false };
        let (ab, fb, rb) = wall_rates(&base, 885.0, 100.0, 2.0 * h, &oil, &w, &motion);
        let (ad, fd, rd) = wall_rates(&damp, 885.0, 100.0, 2.0 * h, &oil, &w, &motion);
        assert_eq!((ad, fd, rd), (ab, fb, rb), "du <= 0 (vy={vy}) must match baseline bit-for-bit");
    }
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps, WallMap, WallShape};
    use particlesimulation::Gpu;

    const DP: f64 = 0.004;
    const H: f64 = 1.5 * DP;
    const A: f64 = 2.0;
    const DT: f64 = 1.36e-5;
    const C0: f64 = 100.0;
    const RHO0: f64 = 885.0;
    const BOTH: [Precision; 2] = [Precision::F64, Precision::F32];

    fn at(i: i32, j: i32, k: i32) -> [f64; 3] { [i, j, k].map(|q| (q as f64 + 0.5) * DP) }

    fn map_shapes() -> Vec<(u32, WallShape)> {
        let inf = f64::INFINITY;
        vec![
            (0, WallShape::Outside { lo: [-inf, 0.0, -inf], hi: [inf; 3] }),
            (1, WallShape::Cylinder { centre: [8.3 * DP, 13.1 * DP, 5.2 * DP], radius: 2.3 * DP, half_length: 1.7 * DP }),
        ]
    }
    const SWING: RotatingBody = RotatingBody { origin_m: [0.0, 0.05, 0.02], axis: [0.0, 0.0, 1.0], omega_rad_s: 10.0, ramp_s: 0.0 };
    const MAP_T: f64 = 0.01;

    fn to_walls(x: &[f64; 3]) -> [f64; 2] {
        let (r, o, w) = (SWING.rotation_matrix(MAP_T), SWING.origin_m, map_shapes());
        let rest = std::array::from_fn(|k| o[k] + (0..3).map(|j| r[j][k] * (x[j] - o[j])).sum::<f64>());
        [w[0].1.signed_distance(*x), w[1].1.signed_distance(rest)]
    }

    fn wall_sum_at(maps: &[WallMap], x: &[f64; 3], t: f64) -> (f64, [f64; 3]) {
        let w0 = maps[0].read(*x);
        let (r, o) = (SWING.rotation_matrix(t), SWING.origin_m);
        let rest = std::array::from_fn(|k| o[k] + (0..3).map(|j| r[j][k] * (x[j] - o[j])).sum::<f64>());
        let w1 = maps[1].read(rest);
        let g1: [f64; 3] = std::array::from_fn(|k| (0..3).map(|j| r[k][j] * w1.g[j]).sum());
        (w0.s + w1.s, std::array::from_fn(|k| w0.g[k] + g1[k]))
    }

    fn map_oil() -> Vec<[f64; 3]> {
        (0..16 * 16 * 11)
            .map(|q: i32| {
                let mut x = at(q / 176, q / 11 % 16, q % 11);
                for (k, c) in x.iter_mut().enumerate() {
                    *c += 0.15 * DP * (((q as usize * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0);
                }
                x
            })
            .filter(|x| to_walls(x)[1] > 0.2 * DP)
            .collect()
    }

    fn velocities(n: usize) -> Vec<[f64; 3]> {
        (0..n).map(|i| [2.0 + 0.01 * (i % 9) as f64, -1.0 + 0.02 * (i % 5) as f64, 0.5]).collect()
    }

    fn derived() -> Derived {
        Derived {
            h_m: H,
            support_m: 2.0 * H,
            c0_m_s: C0,
            particle_mass_kg: RHO0 * DP.powi(3),
            wall_volume_m3: DP.powi(3),
            dt_s: DT,
            dt_acoustic_s: DT,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0,
            steps: 1_000_000,
            depth_m: 0.03,
            pressure_scale_pa: 1.0,
            residual_velocity_threshold_m_s: 0.0,
        }
    }

    fn dot(a: [f64; 3], b: [f64; 3]) -> f64 { a[0] * b[0] + a[1] * b[1] + a[2] * b[2] }
    fn norm(a: [f64; 3]) -> f64 { dot(a, a).sqrt() }

    #[test]
    fn gpu_shift_wall_tangent_symmetric_zeros_both_inward_and_outward_normal() {
        let gpu = Gpu::new(0).unwrap();
        let x = map_oil();
        let maps = build_maps(&map_shapes(), DP, H).unwrap();
        let cap = SHIFT_MAX_FRACTION * DP;
        let make = |precision: Precision, sym: bool| {
            let prm = WcsphParams {
                precision,
                exact_wall_map: true,
                hydrostatic_init: false,
                particle_shifting: A,
                shift_wall_tangent_symmetric: sym,
                riemann_dissipation_limiter: true,
                density_rate_from_new_velocity: true,
                damping_time_s: 0.0,
                speed_guard_fraction: 0.3,
                ..Default::default()
            };
            let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
            let mut s = Solver::from_particles_with_maps(
                &gpu,
                &x,
                &vec![RHO0; x.len()],
                &[],
                &none,
                Domain { min: [-0.02; 3], max: [0.09; 3] },
                0.0,
                &[SWING],
                RHO0,
                derived(),
                prm,
                maps.clone(),
            )
            .unwrap();
            s.set_velocities(&gpu, &velocities(x.len())).unwrap();
            s.time_s = MAP_T;
            s
        };

        for precision in BOTH {
            let off_a = make(precision, false).shift_preview(&gpu).unwrap();
            let off_b = make(precision, false).shift_preview(&gpu).unwrap();
            assert_eq!(off_a, off_b, "{precision:?}: false is bit-identical to baseline");
            let on = make(precision, true).shift_preview(&gpu).unwrap();

            let (mut inward, mut outward, mut tang_kept, mut bulk) = (0, 0, 0, 0);
            for i in 0..x.len() {
                let (s, g) = wall_sum_at(&maps, &x[i], MAP_T);
                if s == 0.0 {
                    assert_eq!(on[i], off_a[i], "{precision:?} bulk particle {i} must be bit-identical");
                    if off_a[i] != [0.0; 3] { bulk += 1; }
                    continue;
                }
                let gn = norm(g);
                if gn <= 1e-12 / H { continue; }
                let n = g.map(|v| -v / gn);
                let dn_off = dot(off_a[i], n);
                let dn_on = dot(on[i], n);
                assert!(dn_on.abs() < 1e-14 * DP, "{precision:?} particle {i} normal shift must be zeroed (got {dn_on:e})");
                if norm(off_a[i]) < 0.999 * cap {
                    let want: [f64; 3] = std::array::from_fn(|k| off_a[i][k] - dn_off * n[k]);
                    let err = norm(std::array::from_fn(|k| on[i][k] - want[k]));
                    assert!(err < 1e-12 * DP, "{precision:?} particle {i}: got {:?}, want {want:?} (err {err:e})", on[i]);
                    if norm(want) > 1e-6 * DP { tang_kept += 1; }
                }
                if dn_off < -1e-12 * DP { inward += 1; }
                else if dn_off > 1e-12 * DP { outward += 1; }
            }
            println!("{precision:?}: inward={inward}, outward={outward}, tang_kept={tang_kept}, bulk={bulk}");
            assert!(inward > 50 && outward > 50 && tang_kept > 50 && bulk > 100);
        }
    }

    #[test]
    fn gpu_wall_map_inward_damping_inward_outward_zero_and_fluid_fluid() {
        let gpu = Gpu::new(0).unwrap();
        let inf = f64::INFINITY;
        let floor = vec![(0, WallShape::Outside { lo: [-inf, 0.0, -inf], hi: [inf; 3] })];
        let maps = build_maps(&floor, DP, H).unwrap();

        // Build two groups of particles:
        // - 0..3: near the y = 0 floor (y = 0.5*DP) with inward (vy < 0), zero (vy = 0), and outward (vy > 0) velocities, spaced far apart so no fluid-fluid pairs.
        // - 3..5: far from the floor (y = 10*DP > 2h) and 1*DP apart from each other, with converging velocities, to verify fluid-fluid rates are untouched.
        let x = vec![
            [0.01, 0.5 * DP, 0.01],
            [0.05, 0.5 * DP, 0.01],
            [0.09, 0.5 * DP, 0.01],
            [0.05, 10.0 * DP, 0.01],
            [0.05 + DP, 10.0 * DP, 0.01],
        ];
        let v = vec![
            [1.0, -0.3, 0.2],  // inward (du > 0)
            [1.0, 0.0, 0.2],   // zero normal velocity (du = 0)
            [1.0, 0.3, 0.2],   // outward (du < 0)
            [0.5, 0.0, 0.0],   // bulk pair A
            [-0.5, 0.0, 0.0],  // bulk pair B
        ];
        let rho = vec![RHO0; x.len()];

        let run = |precision: Precision, limiter: bool, inward_damping: bool| {
            let prm = WcsphParams {
                precision,
                exact_wall_map: true,
                hydrostatic_init: false,
                riemann_dissipation_limiter: limiter,
                wall_map_inward_damping: inward_damping,
                viscosity_pa_s: 0.01,
                damping_time_s: 0.0,
                speed_guard_fraction: 0.3,
                ..Default::default()
            };
            let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
            let mut s = Solver::from_particles_with_maps(
                &gpu,
                &x,
                &rho,
                &[],
                &none,
                Domain { min: [-0.02, -0.02, -0.02], max: [0.14, 0.10, 0.06] },
                0.0,
                &[],
                RHO0,
                derived(),
                prm,
                maps.clone(),
            )
            .unwrap();
            s.set_velocities(&gpu, &v).unwrap();
            let acc = s.rates_preview(&gpu).unwrap();
            let drho = s.density_rates(&gpu).unwrap();
            (acc, drho)
        };

        for precision in BOTH {
            let (acc_base, drho_base) = run(precision, true, false);
            let (acc_damp, drho_damp) = run(precision, true, true);
            let (acc_nolim, _) = run(precision, false, false);

            // Particle 0 (inward, du > 0): matches limiter = false (beta = 1) bit-for-bit, and has much larger +y push than limited baseline.
            assert_eq!(acc_damp[0], acc_nolim[0], "{precision:?} inward particle must match full beta = 1");
            assert!(acc_damp[0][1] > 10.0 * acc_base[0][1], "{precision:?} inward push must exceed limited baseline");
            assert_eq!(drho_damp[0], drho_base[0], "{precision:?} density rate unaffected by wall_map_inward_damping");

            // Particle 1 (du = 0) and Particle 2 (du < 0): bit-identical to wall_map_inward_damping = false.
            assert_eq!(acc_damp[1], acc_base[1], "{precision:?} du=0 particle must be bit-identical");
            assert_eq!(acc_damp[2], acc_base[2], "{precision:?} outward particle must be bit-identical");

            // Particles 3 & 4 (fluid-fluid pair out of wall reach): bit-identical to wall_map_inward_damping = false, and differ from limiter = false.
            assert_eq!(acc_damp[3], acc_base[3], "{precision:?} fluid-fluid pair A must be bit-identical");
            assert_eq!(acc_damp[4], acc_base[4], "{precision:?} fluid-fluid pair B must be bit-identical");
            assert_ne!(acc_damp[3], acc_nolim[3], "{precision:?} fluid-fluid pair must still use riemann_dissipation_limiter");
        }
    }
}
