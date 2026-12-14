//! M1-094: `shift_tangent_at_walls` (normal-projected shifting at exact-wall maps).
//! Within 2h of a wall (`S > 0` and `|G| > 1e-12 / h`), remove only the inward wall-normal component of the shift
//! along `n = -G / |G|` (from wall into fluid); keep outward-normal and tangential shifts unchanged, and leave oil
//! beyond 2h unchanged bit-for-bit.
use particlesimulation::case::CaseFile;
use particlesimulation::wcsph::*;
use serde_json::json;

#[test]
fn host_off_by_default_and_record_serialization() {
    let d = WcsphParams::default();
    assert!(!d.shift_tangent_at_walls);
    assert!(!serde_json::to_string(&d).unwrap().contains("shift_tangent_at_walls"), "earlier records keep their text");
    let j: WcsphParams = serde_json::from_str(r#"{"exact_wall_map": true, "particle_shifting": 2.0, "shift_tangent_at_walls": true}"#).unwrap();
    assert!(j.shift_tangent_at_walls);
    validate_run_controls(&j).unwrap();
    assert_eq!(serde_json::to_value(&j).unwrap()["shift_tangent_at_walls"], true);
    validate_run_controls(&WcsphParams { wall_map_guard: true, ..j }).unwrap();
}

#[test]
fn host_validation_refusals() {
    let ok = WcsphParams { exact_wall_map: true, particle_shifting: 2.0, shift_tangent_at_walls: true, ..Default::default() };
    validate_run_controls(&ok).unwrap();
    // Refused without particle_shifting
    let e = validate_run_controls(&WcsphParams { particle_shifting: 0.0, ..ok.clone() }).unwrap_err();
    assert!(e.contains("needs particle_shifting"), "{e}");
    // Refused without exact_wall_map
    let e = validate_run_controls(&WcsphParams { exact_wall_map: false, ..ok.clone() }).unwrap_err();
    assert!(e.contains("needs exact_wall_map"), "{e}");
    // Refused together with no_shift_at_walls
    let e = validate_run_controls(&WcsphParams { no_shift_at_walls: true, ..ok.clone() }).unwrap_err();
    assert!(e.contains("mutually exclusive"), "{e}");
    // Refused in a case without shifting (still water tank)
    let mut tank: serde_json::Value = serde_json::from_str(
        &std::fs::read_to_string(format!("{}/../../cases/hydrostatic/tank_h40.json", env!("CARGO_MANIFEST_DIR"))).unwrap(),
    ).unwrap();
    tank["wcsph"]["exact_wall_map"] = json!(true);
    tank["wcsph"]["shift_tangent_at_walls"] = json!(true);
    let parsed = CaseFile::parse(&tank.to_string()).unwrap();
    let CaseFile::Tank(t) = parsed else { panic!("tank") };
    let e = validate_run_controls(&t.wcsph.unwrap()).unwrap_err();
    assert!(e.contains("needs particle_shifting"), "{e}");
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

    /// Combined (S, G) from both maps at global position `x` at time `t`, matching `ps_wall_map_sums`.
    fn wall_sum_at(maps: &[WallMap], x: &[f64; 3], t: f64) -> (f64, [f64; 3]) {
        let w0 = maps[0].read(*x);
        let (r, o) = (SWING.rotation_matrix(t), SWING.origin_m);
        let rest = std::array::from_fn(|k| o[k] + (0..3).map(|j| r[j][k] * (x[j] - o[j])).sum::<f64>());
        let w1 = maps[1].read(rest);
        let g1: [f64; 3] = std::array::from_fn(|k| (0..3).map(|j| r[k][j] * w1.g[j]).sum());
        (w0.s + w1.s, std::array::from_fn(|k| w0.g[k] + g1[k]))
    }

    fn map_oil() -> Vec<[f64; 3]> {
        (0..16 * 16 * 11).map(|q: i32| {
            let mut x = at(q / 176, q / 11 % 16, q % 11);
            for (k, c) in x.iter_mut().enumerate() { *c += 0.15 * DP * (((q as usize * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0); }
            x
        }).filter(|x| to_walls(x)[1] > 0.2 * DP).collect()
    }

    fn velocities(n: usize) -> Vec<[f64; 3]> {
        (0..n).map(|i| [2.0 + 0.01 * (i % 9) as f64, -1.0 + 0.02 * (i % 5) as f64, 0.5]).collect()
    }

    fn map_solver(gpu: &Gpu, precision: Precision, coef: f64, tangent: bool) -> Solver {
        let x = map_oil();
        let d = Derived {
            h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: RHO0 * DP.powi(3), wall_volume_m3: DP.powi(3),
            dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 1_000_000,
            depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0,
        };
        let prm = WcsphParams {
            precision, exact_wall_map: true, hydrostatic_init: false, particle_shifting: coef, shift_tangent_at_walls: tangent,
            riemann_dissipation_limiter: true, density_rate_from_new_velocity: true, damping_time_s: 0.0, speed_guard_fraction: 0.3,
            ..Default::default()
        };
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
        let mut s = Solver::from_particles_with_maps(
            gpu, &x, &vec![RHO0; x.len()], &[], &none, Domain { min: [-0.02; 3], max: [0.09; 3] },
            0.0, &[SWING], RHO0, d, prm, build_maps(&map_shapes(), DP, H).unwrap(),
        ).unwrap();
        s.set_velocities(gpu, &velocities(x.len())).unwrap();
        s.time_s = MAP_T;
        s
    }

    fn dot(a: [f64; 3], b: [f64; 3]) -> f64 { a[0] * b[0] + a[1] * b[1] + a[2] * b[2] }
    fn norm(a: [f64; 3]) -> f64 { dot(a, a).sqrt() }

    #[test]
    fn gpu_tangent_projection_at_flat_wall_moving_bar_and_bulk() {
        let gpu = Gpu::new(0).unwrap();
        let x = map_oil();
        let maps = build_maps(&map_shapes(), DP, H).unwrap();
        let cap = SHIFT_MAX_FRACTION * DP;
        for precision in BOTH {
            let off_a = map_solver(&gpu, precision, A, false).shift_preview(&gpu).unwrap();
            let off_b = map_solver(&gpu, precision, A, false).shift_preview(&gpu).unwrap();
            assert_eq!(off_a, off_b, "{precision:?}: off path is deterministic and bit-for-bit identical");
            let on = map_solver(&gpu, precision, A, true).shift_preview(&gpu).unwrap();

            let (mut inward_floor, mut inward_bar, mut outward_floor, mut outward_bar, mut bulk) = (0, 0, 0, 0, 0);
            for i in 0..x.len() {
                let (s, g) = wall_sum_at(&maps, &x[i], MAP_T);
                let w = to_walls(&x[i]);
                if s == 0.0 {
                    assert_eq!(on[i], off_a[i], "{precision:?} bulk particle {i} must be unchanged bit-for-bit");
                    if off_a[i] != [0.0; 3] { bulk += 1; }
                    continue;
                }
                let gn = norm(g);
                if gn <= 1e-12 / H { continue; }
                let n = g.map(|v| -v / gn); // outward normal: from wall into fluid
                let dn_off = dot(off_a[i], n);
                let dn_on = dot(on[i], n);
                if dn_off >= 0.0 {
                    assert_eq!(on[i], off_a[i], "{precision:?} outward/parallel particle {i} must be unchanged bit-for-bit");
                    if dn_off > 0.0 {
                        if w[0] < 2.0 * H && w[1] >= 2.0 * H { outward_floor += 1; }
                        else if w[1] < 2.0 * H && w[0] >= 2.0 * H { outward_bar += 1; }
                    }
                } else {
                    assert!(dn_on.abs() < 1e-14 * DP, "{precision:?} inward particle {i} still has normal shift {dn_on:e}");
                    if norm(off_a[i]) < 0.999 * cap {
                        let want: [f64; 3] = std::array::from_fn(|k| off_a[i][k] - dn_off * n[k]);
                        let err = norm(std::array::from_fn(|k| on[i][k] - want[k]));
                        assert!(err < 1e-12 * DP, "{precision:?} particle {i}: got {:?}, want {want:?} (err {err:e})", on[i]);
                    }
                    if w[0] < 2.0 * H && w[1] >= 2.0 * H { inward_floor += 1; }
                    else if w[1] < 2.0 * H && w[0] >= 2.0 * H { inward_bar += 1; }
                }
            }
            println!("{precision:?}: inward(floor={inward_floor}, bar={inward_bar}), outward(floor={outward_floor}, bar={outward_bar}), bulk={bulk}");
            assert!(inward_floor > 50 && inward_bar > 20, "must exercise inward projection at floor and moving bar");
            assert!(outward_floor > 50 && outward_bar > 20, "must exercise outward retention at floor and moving bar");
            assert!(bulk > 100, "must exercise bulk unchanged");
        }
    }

    #[test]
    fn gpu_tangent_projection_in_a_full_step() {
        let gpu = Gpu::new(0).unwrap();
        let maps = build_maps(&map_shapes(), DP, H).unwrap();
        for precision in BOTH {
            let run = |coef: f64, tangent: bool| {
                let mut s = map_solver(&gpu, precision, coef, tangent);
                s.step(&gpu).unwrap();
                s.snapshot(&gpu).unwrap()
            };
            let (on, off, noshift) = (run(A, true), run(A, false), run(0.0, false));
            assert!(on.vel == off.vel && on.rho == off.rho, "{precision:?}: shifting must not alter velocity or density");
            let (mut projected, mut kept_outward, mut bulk) = (0, 0, 0);
            for i in 0..on.pos.len() {
                // launch_shift samples the map at the post-drift position (`noshift.pos[i]`) at `MAP_T` (before `self.time_s += dt`).
                let (s, g) = wall_sum_at(&maps, &noshift.pos[i], MAP_T);
                if s == 0.0 {
                    assert_eq!(on.pos[i], off.pos[i], "{precision:?} bulk particle {i} must match bit-for-bit");
                    if off.pos[i] != noshift.pos[i] { bulk += 1; }
                    continue;
                }
                let gn = norm(g);
                if gn <= 1e-12 / H { continue; }
                let n = g.map(|v| -v / gn);
                let dr_off: [f64; 3] = std::array::from_fn(|k| off.pos[i][k] - noshift.pos[i][k]);
                let dr_on: [f64; 3] = std::array::from_fn(|k| on.pos[i][k] - noshift.pos[i][k]);
                let dn_off = dot(dr_off, n);
                let dn_on = dot(dr_on, n);
                if dn_off >= 1e-15 * DP {
                    assert_eq!(on.pos[i], off.pos[i], "{precision:?} outward particle {i} must match bit-for-bit");
                    kept_outward += 1;
                } else if dn_off < -1e-15 * DP {
                    assert!(dn_on >= -1e-13 * DP, "{precision:?} particle {i} shifted into wall: {dn_on:e}");
                    projected += 1;
                }
            }
            println!("{precision:?} step: projected={projected}, kept_outward={kept_outward}, bulk={bulk}");
            assert!(projected > 50 && kept_outward > 50 && bulk > 100);
        }
    }
}
