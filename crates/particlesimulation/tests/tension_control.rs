//! M1-078: `tension_control`, the switch of the pressure form of delta-plus SPH. A liquid particle under suction that is not in the free-surface region feels
//! p_j - p_i from every pair, all others p_j + p_i. The host tests need no device; the others need one (`--features gpu`).
use particlesimulation::case::CaseFile;
use particlesimulation::wcsph::*;

const DP: f64 = 0.004;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const M: f64 = RHO0 * DP * DP * DP;
/// Liquid particles along an edge of the block.
const N: i32 = 9;

fn at(i: i32, j: i32, k: i32) -> [f64; 3] { [i, j, k].map(|q| (q as f64 + 0.5) * DP) }
fn sub(a: &[f64; 3], b: &[f64; 3]) -> [f64; 3] { std::array::from_fn(|k| a[k] - b[k]) }
fn far(a: &[f64; 3], b: &[f64; 3]) -> f64 { sub(a, b).iter().map(|v| v * v).sum::<f64>().sqrt() }

/// Surface particles, and the region: they and everything with one of them in reach.
fn region(fluid: &[[f64; 3]], rho: &[f64], walls: &[[f64; 3]]) -> (Vec<(f64, bool)>, Vec<bool>) {
    let s: Vec<_> = (0..fluid.len()).map(|i| {
        let oil = (0..fluid.len()).filter(|&j| j != i).map(|j| (sub(&fluid[j], &fluid[i]), M / rho[j]));
        surface_test(&oil.chain(walls.iter().map(|w| (sub(w, &fluid[i]), DP.powi(3)))).collect::<Vec<_>>(), H, DP)
    }).collect();
    let r = (0..fluid.len()).map(|i| (0..fluid.len()).any(|j| s[j].1 && far(&fluid[i], &fluid[j]) < 2.0 * H * (1.0 - 1e-9))).collect();
    (s, r)
}

/// `layers` of liquid on a wall of three layers, 11 x 11 wide; the column in the middle, from the bottom.
fn film(layers: i32, wall: bool) -> Vec<(f64, bool, bool)> {
    let sheet = |j: i32| (0..121).map(move |q| at(q / 11, j, q % 11));
    let (x, w): (Vec<_>, Vec<_>) = ((0..layers).flat_map(sheet).collect(), if wall { (-3..0).flat_map(sheet).collect() } else { vec![] });
    let (s, r) = region(&x, &vec![RHO0; x.len()], &w);
    (0..layers as usize).map(|j| (s[121 * j + 60].0, s[121 * j + 60].1, r[121 * j + 60])).collect()
}

#[test]
fn host_region_is_three_layers_deep() {
    let near = |a: f64, b: f64| (a - b).abs() < 2e-3;
    let f = film(6, true);
    assert!(near(f[5].0, 0.5) && near(f[4].0, 0.859) && near(f[2].0, 1.0), "{f:?}");
    assert_eq!(f.iter().map(|q| q.1).collect::<Vec<_>>(), [false, false, false, false, false, true], "surface: the top layer only");
    assert_eq!(f.iter().map(|q| q.2).collect::<Vec<_>>(), [false, false, false, true, true, true], "region: the surface and what has it in reach");
    // An oil layer of up to three spacings on a wall is all surface region, so the switch does nothing there; from the fourth on the bottom can switch.
    for (n, all) in [(1, true), (2, true), (3, true), (4, false)] { assert_eq!(film(n, true).iter().all(|q| q.2), all, "{n} layers"); }
    assert!(film(5, false).iter().all(|q| q.2), "a free film has two surfaces");
    assert!(surface_test(&[], H, DP).1, "a lone drop");
}

#[test]
fn host_switched_pair_sees_the_difference() {
    let (a, b) = (-2000.0, -2600.0);
    assert!((pair_pressure(a, b, RHO0, RHO0, true) - 0.5 * (b - a)).abs() < 1e-9 && (pair_pressure(a, b, RHO0, RHO0, false) - 0.5 * (a + b)).abs() < 1e-9);
    assert!(pair_pressure(a, a, RHO0, RHO0 + 1.0, true).abs() < 1e-9, "no force in even suction");
}

#[test]
fn host_off_by_default_absent_from_old_records_and_refused_with_the_profile() {
    let d = WcsphParams::default();
    assert!(!d.tension_control && serde_json::to_value(&d).unwrap().get("tension_control").is_none());
    let on: WcsphParams = serde_json::from_str(r#"{"tension_control": true}"#).unwrap();
    assert!(validate_run_controls(&on).is_ok() && serde_json::to_value(&on).unwrap()["tension_control"] == true);
    let e = validate_run_controls(&SchemeProfile::DualsphysicsLike.on(&on)).unwrap_err();
    assert!(e.contains("tension_control"), "{e}");
    let mut c: serde_json::Value = serde_json::from_str(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap();
    c["scene"]["wcsph"]["tension_control"] = true.into();
    let CaseFile::Scene(s) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("scene") };
    assert!(s.wcsph.tension_control, "reaches the solver from the case file");
    c["scene"]["wcsph"] = serde_json::json!({"scheme_profile": "dualsphysics_like", "tension_control": true});
    assert!(CaseFile::parse(&c.to_string()).unwrap_err().to_string().contains("tension_control"));
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::scene;
    use particlesimulation::Gpu;

    const C0: f64 = 100.0;
    const DT: f64 = 0.25 * H / (1.1 * C0);
    const BOTH: [(Precision, f64); 2] = [(Precision::F64, 1e-11), (Precision::F32, 3e-6)];

    /// Floor and side walls, three layers, open at the top.
    fn basin() -> Vec<[f64; 3]> {
        let r = -3..N + 3;
        r.clone().flat_map(|i| (-3..N + 2).flat_map({ let r = r.clone(); move |j| r.clone().map(move |k| (i, j, k)) })).filter(|&(i, j, k)| j < 0 || !(0..N).contains(&i) || !(0..N).contains(&k)).map(|(i, j, k)| at(i, j, k)).collect()
    }

    /// A block of N x N x N, each particle moved by up to 10 % of the spacing, and two lone drops over it.
    fn oil() -> Vec<[f64; 3]> {
        let mut x: Vec<_> = (0..N * N * N).map(|q| at(q / (N * N), q / N % N, q % N)).collect();
        for (i, p) in x.iter_mut().enumerate() { for (k, c) in p.iter_mut().enumerate() { *c += 0.1 * DP * (((i * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0); } }
        x.extend([at(0, 13, 0), at(6, 13, 6)]);
        x
    }
    fn mixed(n: usize) -> Vec<f64> { (0..n).map(|i| eos_density(2000.0 - 1000.0 * ((i * 31) % 12) as f64, RHO0, C0)).collect() }

    fn solver(gpu: &Gpu, fluid: &[[f64; 3]], rho: &[f64], walls: &[[f64; 3]], bodies: &[RotatingBody], prm: WcsphParams) -> Solver {
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: M, wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let groups = walls.iter().map(|w| if w[1] < 0.0 { 1.min(bodies.len() as u32) } else if w[0] < 0.0 { 2.min(bodies.len() as u32) } else { 0 }).collect(); // floor and one side turn
        let wg = WallGeometry { groups, normals: vec![[0.0, 1.0, 0.0]; walls.len()], depths: vec![0.5 * DP; walls.len()] };
        Solver::from_particles(gpu, fluid, rho, walls, &wg, Domain { min: [-0.02; 3], max: [0.07; 3] }, 0.0, bodies, RHO0, d, prm).unwrap()
    }
    fn turning() -> Vec<RotatingBody> {
        [([0.018, 0.0, 0.018], [0.0, 1.0, 0.0], 300.0), ([0.0, 0.018, 0.018], [1.0, 0.0, 0.0], 100.0)].map(|(o, a, w)| RotatingBody { origin_m: o, axis: a, omega_rad_s: w, ramp_s: 0.0 }).to_vec()
    }
    /// Every other term of the M1-073 settings on.
    fn full(precision: Precision, on: bool) -> WcsphParams {
        WcsphParams { precision, tension_control: on, viscosity_pa_s: 0.1, riemann_dissipation_limiter: true, wall_velocity: WallVelocity::Extrapolated, wall_dissipation_normal_only: true,
            density_diffusion_delta: 0.1, particle_shifting: 2.0, tensile_pressure_floor_pa: Some(-1e5), density_rate_from_new_velocity: true, damping_time_s: 0.0, speed_guard_fraction: 0.3, ..Default::default() }
    }

    /// Accelerations, loads and sums at the start.
    fn rates(gpu: &Gpu, s: &mut Solver) -> (Vec<[f64; 3]>, BodyLoads, Option<TensionTotals>) {
        s.record_loads = true;
        (s.rates_preview(gpu).unwrap(), s.wall_loads_by_body(gpu).unwrap(), s.tension_totals(gpu).unwrap())
    }

    #[test]
    fn gpu_flags_agree_with_the_host() {
        let gpu = Gpu::new(0).unwrap();
        let fluid = oil();
        let rho = mixed(fluid.len());
        for walls in [vec![], basin()] {
            let (s, r) = region(&fluid, &rho, &walls);
            assert!(s.iter().all(|q| (q.0 - SURFACE_LAMBDA_LO).abs() > 1e-5 && (q.0 - SURFACE_LAMBDA_HI).abs() > 1e-5), "nothing so near a threshold that rounding decides");
            let want: Vec<bool> = r.iter().zip(&rho).map(|(r, rho)| !r && *rho < RHO0).collect();
            let count = want.iter().filter(|w| **w).count();
            assert!(count > if walls.is_empty() { 5 } else { 200 } && count < fluid.len() / 2 + 100, "{count}");
            for (precision, _) in BOTH { for pool in [None, Some(0)] {
                let mut q = solver(&gpu, &fluid, &rho, &walls, &[], WcsphParams { neighbour_pool_entries: pool, ..full(precision, true) });
                let (surface, switched) = q.tension_preview(&gpu).unwrap();
                assert_eq!(surface, s.iter().map(|q| q.1).collect::<Vec<_>>(), "surface, {precision:?}, {} walls", walls.len());
                assert_eq!(switched, want, "switched, {precision:?}, {} walls", walls.len());
            } }
        }
    }

    /// Against the same solver without the option, with fixed and with moving walls and every other term on: a switched particle loses exactly its own pressure from
    /// every oil and wall pair, every other particle keeps its acceleration bit for bit. The loads change by the reaction.
    #[test]
    fn gpu_only_switched_particles_change_and_by_their_own_pressure() {
        let gpu = Gpu::new(0).unwrap();
        let (fluid, walls) = (oil(), basin());
        let rho = mixed(fluid.len());
        let (_, r) = region(&fluid, &rho, &walls);
        for bodies in [vec![], turning()] { for (precision, tol) in BOTH {
            let (off, l0, none) = rates(&gpu, &mut solver(&gpu, &fluid, &rho, &walls, &bodies, full(precision, false)));
            let (on, l1, t) = rates(&gpu, &mut solver(&gpu, &fluid, &rho, &walls, &bodies, full(precision, true)));
            assert!(none.is_none());
            let t = t.unwrap();
            let big = off.iter().flatten().fold(0.0f64, |m, v| m.max(v.abs()));
            let (mut net, mut moment, mut wall, mut near_wall) = ([0.0; 3], [0.0; 3], [[0.0; 3]; 2], 0);
            for i in 0..fluid.len() {
                let p = eos_pressure(rho[i], RHO0, C0);
                if r[i] || p >= 0.0 { assert_eq!(on[i], off[i], "{i} keeps the old form"); continue; }
                let part = |x: &[f64; 3], v: f64| { let (d, q) = (sub(x, &fluid[i]), far(x, &fluid[i])); d.map(|c| if q < 2.0 * H { -2.0 * p * v * wendland_dw(q, H) / rho[i] * c / q } else { 0.0 }) };
                let mut a = [0.0; 3];
                for j in (0..fluid.len()).filter(|&j| j != i) { let f = part(&fluid[j], M / rho[j]); for k in 0..3 { a[k] += f[k]; } }
                for k in 0..3 { net[k] += M * a[k]; moment[k] += M * (fluid[i][(k + 1) % 3] * a[(k + 2) % 3] - fluid[i][(k + 2) % 3] * a[(k + 1) % 3]); }
                let mut touched = false;
                for w in &walls {
                    let f = part(w, DP.powi(3));
                    touched |= f != [0.0; 3];
                    let g = (!bodies.is_empty() && (w[1] < 0.0 || w[0] < 0.0)) as usize;
                    for k in 0..3 { a[k] += f[k]; wall[g][k] -= M * f[k]; }
                }
                near_wall += touched as usize;
                assert!(far(&sub(&on[i], &off[i]), &a) < tol * big, "{precision:?}, {i}: {:?} for {a:?}", sub(&on[i], &off[i]));
            }
            assert!(near_wall > 50, "{near_wall} of them beside a wall");
            let size = t.oil_pairs_size_n;
            assert!(far(&t.oil_pairs_net.force_n, &net) < tol * size && far(&t.oil_pairs_net.moment_origin_nm, &moment) < tol * size * 0.06, "{t:?} for {net:?}, {moment:?}");
            assert_eq!(t.switched as usize, (0..fluid.len()).filter(|&i| !r[i] && rho[i] < RHO0).count());
            let change = [(l1.stationary, l0.stationary), (l1.moving_total, l0.moving_total)];
            let force = M * big * 100.0;
            for g in 0..2 {
                assert!(far(&t.walls[g].force_n, &wall[g]) < tol * force, "{g}: {:?} for {:?}", t.walls[g], wall[g]);
                assert!(far(&sub(&change[g].0.force_n, &change[g].1.force_n), &t.walls[g].force_n) < 10.0 * tol * force, "{g}: the load is the reaction");
                assert!(far(&sub(&change[g].0.moment_origin_nm, &change[g].1.moment_origin_nm), &t.walls[g].moment_origin_nm) < 10.0 * tol * force * 0.06, "{g}: moment");
            }
            for (k, b) in l1.bodies.iter().enumerate() { assert!(b.force_n.iter().all(|v| v.is_finite()), "body {k}"); }
            let sum: [f64; 3] = std::array::from_fn(|k| l1.bodies.iter().map(|b| b.force_n[k]).sum());
            assert!(far(&sum, &l1.moving_total.force_n) < 1e-9 * force);
        } }
    }

    /// In even suction a switched particle feels nothing from oil or wall, whatever the disorder; the same particle at a surface is pulled as before. Momentum of liquid and
    /// walls together fails by exactly the sum that is reported.
    #[test]
    fn gpu_even_suction_gives_no_force_inside_and_the_momentum_error_is_the_one_reported() {
        let gpu = Gpu::new(0).unwrap();
        let (fluid, walls) = (oil(), basin());
        let id = |i: i32, j: i32, k: i32| ((i * N + j) * N + k) as usize;
        let even = vec![eos_density(-2000.0, RHO0, C0); fluid.len()];
        for (precision, tol) in BOTH {
            let prm = |on| WcsphParams { precision, tension_control: on, viscosity_pa_s: 0.0, riemann_dissipation_limiter: true, damping_time_s: 0.0, ..Default::default() };
            let run = |x: &[[f64; 3]], rho: &[f64], on: bool| { let mut s = solver(&gpu, x, rho, &walls, &[], prm(on)); s.gravity = [0.0; 3]; rates(&gpu, &mut s) };
            let (on, off) = (run(&fluid, &even, true), run(&fluid, &even, false));
            let size = |a: &[f64; 3]| far(a, &[0.0; 3]);
            let big = off.0.iter().map(size).fold(0.0, f64::max);
            for q in [id(4, 3, 4), id(4, 0, 4), id(0, 2, 4)] { // inside, on the floor, at the side wall
                assert!(size(&off.0[q]) > 1e-3 * big && size(&on.0[q]) < tol * big, "{precision:?}, {q}: {:?}, without {:?}", on.0[q], off.0[q]);
            }
            assert_eq!(on.0[id(4, 8, 4)], off.0[id(4, 8, 4)], "at the surface");
            // The particle that was inside, with the liquid above it gone.
            let low: Vec<usize> = (0..(N * N * N) as usize).filter(|q| q / N as usize % N as usize <= 3).collect();
            let (x, me) = (low.iter().map(|&q| fluid[q]).collect::<Vec<_>>(), low.iter().position(|&q| q == id(4, 3, 4)).unwrap());
            let (a, b) = (run(&x, &even[..x.len()], true), run(&x, &even[..x.len()], false));
            assert!(a.0[me] == b.0[me] && size(&a.0[me]) > 1e-3 * big, "now at the surface: {:?}", a.0[me]);
            // Pressure above that of the air everywhere: nothing changes.
            let up: Vec<f64> = (0..fluid.len()).map(|i| eos_density(10.0 + 500.0 * (i % 7) as f64, RHO0, C0)).collect();
            assert_eq!(run(&fluid, &up, true).0, run(&fluid, &up, false).0);
            // Momentum.
            let (a, load, t) = run(&fluid, &mixed(fluid.len()), true);
            let t = t.unwrap();
            let all: f64 = a.iter().map(|a| M * size(a)).sum();
            let left: [f64; 3] = std::array::from_fn(|k| a.iter().map(|a| M * a[k]).sum::<f64>() + load.stationary.force_n[k]);
            assert!(size(&left) > 1e-4 * all && far(&left, &t.oil_pairs_net.force_n) < all * if precision == Precision::F64 { 1e-12 } else { 1e-6 }, "{left:?} for {t:?}");
        }
    }

    /// Case file to run record: the option changes a run with suction inside the bath, and the record shows the sums of every sample.
    #[test]
    fn gpu_scene_runs_with_it_and_reports_the_error() {
        let gpu = Gpu::new(0).unwrap();
        let run = |on: bool| {
            let text = r#"{"scene": {"housing": {"size_m": [0.08, 0.06, 0.04]}, "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.04, 0.03, 0.02], "radius_m": 0.015, "length_m": 0.02}}, "omega_rad_s": 60.0, "ramp_s": 0.0}],
                "fill_height_m": 0.03, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49, "max_particles": 100000, "sample_every_steps": 20,
                "wcsph": {"end_time_s": 0.01, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "max_neighbours": 256, "precision": "f32", "riemann_dissipation_limiter": true, "wall_dissipation_normal_only": true, "wall_velocity": "extrapolated", "density_rate_from_new_velocity": true, "tension_control": ON}}}"#;
            let CaseFile::Scene(c) = CaseFile::parse(&text.replace("ON", if on { "true" } else { "false" })).unwrap() else { panic!("scene") };
            scene::run(&gpu, &c, 0, None).unwrap().0
        };
        let (on, off) = (run(true), run(false));
        assert!(off.get("tension_control").is_none());
        let rows = on["tension_control"]["series"].as_array().unwrap();
        assert_eq!(rows.len(), on["history"].as_array().unwrap().len());
        assert!(rows.iter().any(|r| r[1].as_f64().unwrap() > 0.0), "some switched");
        assert_ne!(on["history"], off["history"]);
    }
}
