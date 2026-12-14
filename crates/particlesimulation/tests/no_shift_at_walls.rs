//! M1-072: `no_shift_at_walls`. Oil with a fixed or a moving wall particle within 2h is not shifted; all other oil is shifted as before.
//! M1-092: the same with the exact-wall map, where no wall particles exist and the map's S > 0 says that a wall is near.
//! The host tests need no device; the others need one (`--features gpu`).
use particlesimulation::wcsph::*;

const DP: f64 = 0.004;
const H: f64 = 1.5 * DP;
const A: f64 = 2.0;
const DT: f64 = 1.36e-5;

#[test]
fn host_rule_is_all_or_nothing_at_two_h() {
    let oil = [([DP, 0.0, 0.0], DP.powi(3)); 3].map(|(d, v)| (d, 20.0 * v)); // lopsided and dense enough to count as inside
    let free = shift_displacement(&oil, DP.powi(3), 3.0, H, DP, A, DT).0;
    let shift = |walls: &[[f64; 3]]| shift_displacement_off_walls(&oil, walls, DP.powi(3), 3.0, H, DP, A, DT);
    assert!(free != [0.0; 3]);
    assert_eq!(shift(&[]), free);
    assert_eq!(shift(&[[0.0, 2.0001 * H, 0.0]]), free);
    assert_eq!(shift(&[[0.0, 2.0001 * H, 0.0], [0.0, -1.9999 * H, 0.0]]), [0.0; 3]);
}

#[test]
fn host_off_by_default_shown_in_the_record_and_refused_without_shifting() {
    let d = WcsphParams::default();
    assert!(!d.no_shift_at_walls);
    let j: WcsphParams = serde_json::from_str(r#"{"no_shift_at_walls": true, "particle_shifting": 2.0}"#).unwrap();
    validate_run_controls(&j).unwrap();
    assert_eq!(serde_json::to_value(&j).unwrap()["no_shift_at_walls"], true);
    assert!(validate_run_controls(&WcsphParams { particle_shifting: 0.0, ..j }).unwrap_err().contains("needs particle_shifting"));
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps, WallShape};
    use particlesimulation::Gpu;

    const C0: f64 = 100.0;
    const RHO0: f64 = 885.0;
    const PERIOD: f64 = 12.0 * DP;
    const BOTH: [Precision; 2] = [Precision::F64, Precision::F32];

    fn at(i: i32, j: i32, k: i32) -> [f64; 3] { [i, j, k].map(|q| (q as f64 + 0.5) * DP) }

    /// Some 8 x 8 x 8 oil, moved by up to 15 % of the spacing, with the z rows 0 to 7 of a period of 12.
    fn oil() -> Vec<[f64; 3]> {
        (0..512).map(|q: i32| {
            let mut x = at(q / 64, q / 8 % 8, q % 8);
            for (k, c) in x.iter_mut().enumerate() { *c += 0.15 * DP * (((q as usize * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0); }
            x
        }).collect()
    }

    /// A fixed wall beside x = 0 (group 0), a moving piece of two particles over the oil (group 1), and fixed ones that touch the oil only across the
    /// periodic side (z rows 10 and 11, next to row 0).
    fn walls(periodic: bool) -> (Vec<[f64; 3]>, Vec<u32>) {
        let mut w: Vec<_> = (0..192).map(|q| at(-1 - q / 64, q / 8 % 8, q % 8)).collect();
        let mut g = vec![0; w.len()];
        w.extend([at(6, 9, 4), at(7, 9, 4)]);
        g.extend([1, 1]);
        if periodic { w.extend([at(5, 2, 11), at(5, 3, 11), at(5, 2, 10)]); g.extend([0; 3]); }
        (w, g)
    }

    fn body() -> RotatingBody { RotatingBody { origin_m: at(3, 9, 4), axis: [0.0, 1.0, 0.0], omega_rad_s: 500.0, ramp_s: 0.0 } }

    fn velocities(n: usize) -> Vec<[f64; 3]> { (0..n).map(|i| [2.0 + 0.01 * (i % 9) as f64, -1.0 + 0.02 * (i % 5) as f64, 0.5]).collect() }

    fn solver(gpu: &Gpu, periodic: bool, prm: WcsphParams) -> Solver {
        let (x, (w, groups)) = (oil(), walls(periodic));
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: RHO0 * DP.powi(3), wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let wg = WallGeometry { normals: vec![[0.0, 1.0, 0.0]; w.len()], depths: vec![0.0; w.len()], groups };
        let z = if periodic { (0.0, PERIOD) } else { (-0.02, 0.06) };
        let domain = Domain { min: [-0.02, -0.02, z.0], max: [0.06, 0.06, z.1] };
        let mut s = Solver::from_particles(gpu, &x, &vec![RHO0; x.len()], &w, &wg, domain, if periodic { PERIOD } else { 0.0 }, &[body()], RHO0, d, prm).unwrap();
        s.set_velocities(gpu, &velocities(x.len())).unwrap();
        s
    }

    fn prm(precision: Precision, coef: f64, off_walls: bool) -> WcsphParams {
        WcsphParams { precision, particle_shifting: coef, no_shift_at_walls: off_walls, riemann_dissipation_limiter: true, density_rate_from_new_velocity: true, damping_time_s: 0.0,
            speed_guard_fraction: 0.3, ..Default::default() }
    }

    fn apart(a: &[f64; 3], b: &[f64; 3], periodic: bool) -> [f64; 3] {
        let mut d: [f64; 3] = std::array::from_fn(|k| a[k] - b[k]);
        if periodic { d[2] -= PERIOD * (d[2] / PERIOD).round(); }
        d
    }

    fn near(x: &[f64; 3], w: &[[f64; 3]], periodic: bool) -> bool { w.iter().any(|w| apart(w, x, periodic).iter().map(|c| c * c).sum::<f64>().sqrt() < 2.0 * H) }

    /// The rule as a step applies it: a wall particle within 2h both at the start of the step (`from`, when the neighbour lists are made) and after the
    /// drift (`to`, where the shift is found), the walls where they are at the start. Oil that comes into reach during a step is held from the next one on.
    fn held(from: &[f64; 3], to: &[f64; 3], w: &[[f64; 3]], periodic: bool) -> bool { w.iter().any(|w| near(from, &[*w], periodic) && near(to, &[*w], periodic)) }

    #[test]
    fn gpu_shift_agrees_with_the_host() {
        let gpu = Gpu::new(0).unwrap();
        let x = oil();
        for periodic in [false, true] {
            let (w, g) = walls(periodic);
            let only = |pick: &dyn Fn(usize) -> bool| -> Vec<[f64; 3]> { w.iter().enumerate().filter(|(k, _)| pick(*k)).map(|(_, w)| *w).collect() };
            let (fixed, moving) = (only(&|k| g[k] == 0), only(&|k| g[k] == 1));
            let touched = |w: &[[f64; 3]], p: bool| x.iter().filter(|x| near(x, w, p)).count();
            assert!(touched(&fixed, periodic) > 100 && x.iter().any(|x| near(x, &moving, periodic) && !near(x, &fixed, periodic)), "each kind of wall matters");
            if periodic { assert!(touched(&w, true) > touched(&w, false) + 10, "the periodic side matters"); }
            for precision in BOTH { for pool in [None, Some(0)] {
                let shifts = |on: bool| solver(&gpu, periodic, WcsphParams { neighbour_pool_entries: pool, ..prm(precision, A, on) }).shift_preview(&gpu).unwrap();
                let (on, off) = (shifts(true), shifts(false));
                let mut kept = 0;
                for (i, v) in velocities(x.len()).iter().enumerate() {
                    let nb: Vec<_> = (0..x.len()).filter(|&j| j != i).map(|j| (apart(&x[j], &x[i], periodic), DP.powi(3))).collect();
                    let wall: Vec<_> = w.iter().map(|w| apart(w, &x[i], periodic)).collect();
                    let u = v.iter().map(|c| c * c).sum::<f64>().sqrt();
                    let want = shift_displacement_off_walls(&nb, &wall, DP.powi(3), u, H, DP, A, DT);
                    for k in 0..3 { assert!((on[i][k] - want[k]).abs() < 1e-18, "{precision:?}, {i}: {:?} for {want:?}", on[i]); }
                    if near(&x[i], &w, periodic) { assert_eq!(on[i], [0.0; 3], "{i}"); } else { assert_eq!(on[i], off[i], "{i}"); kept += (off[i] != [0.0; 3]) as usize; }
                }
                assert!(kept > 100, "{kept}");
            } }
        }
    }

    /// One step of the solver, bit by bit: oil near a wall goes where it goes without shifting, the rest where it goes with it.
    #[test]
    fn gpu_step_moves_oil_at_walls_as_without_shifting_and_the_rest_as_with_it() {
        let gpu = Gpu::new(0).unwrap();
        for precision in BOTH { for periodic in [false, true] {
            let step = |coef: f64, on: bool| { let mut s = solver(&gpu, periodic, prm(precision, coef, on)); s.step(&gpu).unwrap(); s.snapshot(&gpu).unwrap() };
            let (on, with, without) = (step(A, true), step(A, false), step(0.0, false));
            let w = walls(periodic).0;
            assert!(on.vel == with.vel && on.rho == with.rho, "velocity and density are not touched");
            let (x, mut differ) = (oil(), 0);
            for i in 0..on.pos.len() {
                let held = held(&x[i], &without.pos[i], &w, periodic);
                assert_eq!(on.pos[i], if held { without.pos[i] } else { with.pos[i] }, "{precision:?}, periodic {periodic}, {i}, near {held}");
                differ += (held && with.pos[i] != without.pos[i]) as usize;
            }
            assert!(differ > 100, "{differ}");
        } }
    }

    /// The moving piece carries its zone along: in every step the shift is zero where a wall particle is within 2h at that moment.
    #[test]
    fn gpu_zone_follows_a_moving_wall() {
        let gpu = Gpu::new(0).unwrap();
        let (w, g) = walls(false);
        let mut s = solver(&gpu, false, prm(Precision::F32, A, true));
        let (mut first, mut changed) = (None, false);
        for _ in 0..60 {
            let (t, before) = (s.time_s, s.snapshot(&gpu).unwrap());
            s.step(&gpu).unwrap();
            let after = s.snapshot(&gpu).unwrap();
            let now: Vec<_> = w.iter().zip(&g).map(|(w, g)| if *g == 1 { body().position(*w, t) } else { *w }).collect();
            let mut zone = vec![];
            for i in 0..after.pos.len() {
                let drift: [f64; 3] = std::array::from_fn(|k| before.pos[i][k] + DT * after.vel[i][k]);
                let moved = apart(&after.pos[i], &drift, false).iter().fold(0.0f64, |m, c| m.max(c.abs()));
                let held = held(&before.pos[i], &drift, &now, false);
                if held { assert!(moved < 2e-17, "{i} at {t}: {moved:e}"); }
                zone.push(held && !near(&drift, &w[..192], false));
            }
            let first = first.get_or_insert_with(|| zone.clone());
            changed |= zone.iter().zip(first.iter()).filter(|(a, b)| a != b).count() > 5;
        }
        assert!(changed, "the piece passed over other oil");
    }

    /// Walls of the map test: a floor whose face lies on nodes of its map, as the plate of the jet does, and a round bar that has swung about a far axis.
    fn map_shapes() -> Vec<(u32, WallShape)> {
        let inf = f64::INFINITY;
        vec![(0, WallShape::Outside { lo: [-inf, 0.0, -inf], hi: [inf; 3] }), (1, WallShape::Cylinder { centre: [8.3 * DP, 13.1 * DP, 5.2 * DP], radius: 2.3 * DP, half_length: 1.7 * DP })]
    }
    const SWING: RotatingBody = RotatingBody { origin_m: [0.0, 0.05, 0.02], axis: [0.0, 0.0, 1.0], omega_rad_s: 10.0, ramp_s: 0.0 };
    const MAP_T: f64 = 0.01;

    /// True distance to the floor and to the bar at MAP_T, negative inside.
    fn to_walls(x: &[f64; 3]) -> [f64; 2] {
        let (r, o, w) = (SWING.rotation_matrix(MAP_T), SWING.origin_m, map_shapes());
        let rest = std::array::from_fn(|k| o[k] + (0..3).map(|j| r[j][k] * (x[j] - o[j])).sum::<f64>());
        [w[0].1.signed_distance(*x), w[1].1.signed_distance(rest)]
    }

    /// A full block of oil on the floor around the bar; some of it sits up to 0.3 spacings behind a surface.
    fn map_oil() -> Vec<[f64; 3]> {
        (0..16 * 16 * 11).map(|q: i32| {
            let mut x = at(q / 176, q / 11 % 16, q % 11);
            for (k, c) in x.iter_mut().enumerate() { *c += 0.15 * DP * (((q as usize * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0); }
            if q % 13 == 0 && q / 11 % 16 == 0 { x[1] = -0.3 * DP; }
            x
        }).filter(|x| to_walls(x)[1] > -0.3 * DP).collect()
    }

    fn map_solver(gpu: &Gpu, precision: Precision, coef: f64, off_walls: bool) -> Solver {
        let x = map_oil();
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: RHO0 * DP.powi(3), wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let prm = WcsphParams { exact_wall_map: true, hydrostatic_init: false, ..prm(precision, coef, off_walls) };
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
        let mut s = Solver::from_particles_with_maps(gpu, &x, &vec![RHO0; x.len()], &[], &none, Domain { min: [-0.02; 3], max: [0.09; 3] }, 0.0, &[SWING], RHO0, d, prm, build_maps(&map_shapes(), DP, H).unwrap()).unwrap();
        assert_eq!(s.n_wall(), 0);
        s.set_velocities(gpu, &velocities(x.len())).unwrap();
        s.time_s = MAP_T;
        s
    }

    /// What the option has to do with oil at `x`: Some(true) no shift, Some(false) the shift it had, None: either. The map is read between nodes half a
    /// spacing apart, so at the bar, whose surface lies off the nodes, oil up to one cell beyond 2h may be held too. At the floor the edge is 2h itself.
    fn map_held(x: &[f64; 3]) -> Option<bool> {
        let [floor, bar] = to_walls(x);
        if floor.min(bar) < 2.0 * H { Some(true) } else if bar > 2.0 * H + 0.5 * 3f64.sqrt() * DP { Some(false) } else { None }
    }

    #[test]
    fn gpu_with_the_map_no_shift_within_two_h_and_the_rest_as_before() {
        let gpu = Gpu::new(0).unwrap();
        let x = map_oil();
        for precision in BOTH {
            let shifts = |on: bool| map_solver(&gpu, precision, A, on).shift_preview(&gpu).unwrap();
            let (on, off) = (shifts(true), shifts(false));
            let (mut held, mut kept, mut between, mut just_beyond_floor) = ([0; 2], 0, [0; 2], 0);
            for i in 0..x.len() {
                let (w, moved) = (to_walls(&x[i]), off[i] != [0.0; 3]);
                match map_held(&x[i]) {
                    Some(true) => { assert_eq!(on[i], [0.0; 3], "{i}: {w:?}"); for k in 0..2 { held[k] += (w[k] < 2.0 * H && w[1 - k] >= 2.0 * H && moved) as usize; } }
                    Some(false) => { assert_eq!(on[i], off[i], "{i}: {w:?}"); kept += moved as usize; just_beyond_floor += (moved && w[0] < 2.0 * H + 0.5 * DP) as usize; }
                    None => { assert!(on[i] == off[i] || on[i] == [0.0; 3], "{i}"); between[(on[i] == off[i]) as usize] += moved as usize; }
                }
            }
            println!("{precision:?}: held at the floor and at the bar {held:?}, shifted as before {kept}, of them less than half a spacing beyond 2h of the floor {just_beyond_floor}; within a cell beyond 2h of the bar held / shifted {between:?}");
            assert!(held[0] > 100 && held[1] > 50 && kept > 100 && just_beyond_floor > 20);
        }
    }

    /// The same in a whole step, bit by bit. The map is read after the drift, so there the place after the drift counts.
    #[test]
    fn gpu_with_the_map_a_step_moves_oil_at_walls_as_without_shifting() {
        let gpu = Gpu::new(0).unwrap();
        for precision in BOTH {
            let step = |coef: f64, on: bool| { let mut s = map_solver(&gpu, precision, coef, on); s.step(&gpu).unwrap(); s.snapshot(&gpu).unwrap() };
            let (on, with, without) = (step(A, true), step(A, false), step(0.0, false));
            assert!(on.vel == with.vel && on.rho == with.rho, "velocity and density are not touched");
            let mut differ = [0; 2];
            for i in 0..on.pos.len() {
                let Some(held) = map_held(&without.pos[i]) else { continue };
                assert_eq!(on.pos[i], if held { without.pos[i] } else { with.pos[i] }, "{precision:?}, {i}, held {held}");
                differ[held as usize] += (with.pos[i] != without.pos[i]) as usize;
            }
            assert!(differ[0] > 100 && differ[1] > 100, "{differ:?}");
        }
    }
}
