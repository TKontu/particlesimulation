//! M1-080: the exact-wall map (`wcsph.exact_wall_map`) on the device against the host formulas of `particlesimulation::wall_map`: a fixed, a moving and a
//! turning body, two of them touching, both precisions, loads by body, every setting the map serves, and the production path from case files.
//! The host test needs no device; the others need one (`--features gpu`).
use particlesimulation::case::CaseFile;

#[test]
fn a_gear_has_no_map_and_is_refused() {
    let CaseFile::Scene(mut c) = CaseFile::parse(include_str!("../../../cases/two_body/two_gears.json")).unwrap() else { panic!("scene") };
    c.initial_state().unwrap();
    c.wcsph.exact_wall_map = true;
    let e = c.initial_state().err().expect("refused");
    assert!(e.contains("exact_wall_map") && e.contains("gear"), "{e}");
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::*;
    use particlesimulation::wcsph::*;
    use particlesimulation::Gpu;

    const DP: f64 = 0.002;
    const H: f64 = 1.5 * DP;
    const C0: f64 = 60.0;
    const RHO0: f64 = 885.0;
    const MASS: f64 = RHO0 * DP * DP * DP;
    /// Start of the step: the bodies have turned by 0.8 and 0.28 rad.
    const T: f64 = 0.02;

    /// A corner of a housing (group 0), a turning disk (1) and a block with a window that swings about a far, tilted axis (2); the block touches the disk.
    fn shapes() -> Vec<(u32, WallShape)> {
        vec![(0, WallShape::Outside { lo: [0.0; 3], hi: [0.1, 0.08, 0.06] }),
             (1, WallShape::Cylinder { centre: [0.04, 0.03, 0.03], radius: 0.015, half_length: 0.01 }),
             (2, WallShape::Box { lo: [0.052, 0.02, 0.02], hi: [0.07, 0.045, 0.04], hole: Some(([0.052, 0.026, 0.026], [0.06, 0.038, 0.034])) })]
    }
    fn bodies() -> Vec<RotatingBody> {
        vec![RotatingBody { origin_m: [0.04, 0.03, 0.03], axis: [0.0, 0.0, 1.0], omega_rad_s: 40.0, ramp_s: 0.0 },
             RotatingBody { origin_m: [0.06, 0.02, 0.03], axis: [0.2, -0.3, 0.9], omega_rad_s: -14.0, ramp_s: 0.0 }]
    }

    fn scatter(n: usize, d: usize) -> Vec<f64> { (1..=n).map(|i| ([0.8191725134, 0.6710436067, 0.5497004779][d] * i as f64).fract()).collect() }
    fn dist(a: &[f64; 3], b: &[f64; 3]) -> f64 { (0..3).map(|k| (a[k] - b[k]).powi(2)).sum::<f64>().sqrt() }
    fn len(v: &[f64; 3]) -> f64 { dist(v, &[0.0; 3]) }

    /// Rest-frame place of `x` for `body`, and its rotation.
    fn rest(body: Option<&RotatingBody>, x: [f64; 3]) -> ([f64; 3], [[f64; 3]; 3]) {
        let Some(b) = body else { return (x, [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]) };
        let (r, o) = (b.rotation_matrix(T), b.origin_m);
        (std::array::from_fn(|k| o[k] + (0..3).map(|j| r[j][k] * (x[j] - o[j])).sum::<f64>()), r)
    }

    struct Oil3 { x: Vec<[f64; 3]>, v: Vec<[f64; 3]>, rho: Vec<f64> }

    /// Liquid particles near the walls but out of reach of each other, so every rate is the walls'.
    fn lonely() -> Oil3 {
        let (shapes, bodies) = (shapes(), bodies());
        let n = 60_000;
        let u = [scatter(n, 0), scatter(n, 1), scatter(n, 2)];
        let mut x: Vec<[f64; 3]> = Vec::new();
        for i in 0..n {
            // Half of the tries around the disk and the block.
            let p = if i % 2 == 0 { [u[0][i] * 0.1, u[1][i] * 0.08, u[2][i] * 0.06] } else { [0.02 + u[0][i] * 0.055, 0.01 + u[1][i] * 0.045, 0.015 + u[2][i] * 0.03] };
            let d = shapes.iter().map(|(g, s)| s.signed_distance(rest((*g as usize).checked_sub(1).map(|k| &bodies[k]), p).0)).fold(f64::INFINITY, f64::min);
            if d < 0.1 * DP || d > 2.9 * DP || x.iter().any(|y| dist(&p, y) < 3.01 * DP) { continue; }
            x.push(p);
        }
        let spread = |i: usize, k: usize| ((i * 7919 + k * 104729) % 101) as f64 / 101.0 - 0.5;
        let v = (0..x.len()).map(|i| std::array::from_fn(|k| 3.0 * spread(i, k))).collect();
        let rho = (0..x.len()).map(|i| RHO0 * (1.0 + 4e-3 * spread(i, 5))).collect(); // pressure and suction
        Oil3 { x, v, rho }
    }

    fn derived(dt: f64) -> Derived {
        Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: MASS, wall_volume_m3: DP.powi(3), dt_s: dt, dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 10, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 }
    }

    fn no_walls() -> WallGeometry { WallGeometry { groups: vec![], normals: vec![], depths: vec![] } }

    fn solver(gpu: &Gpu, oil: &Oil3, prm: &WcsphParams) -> Solver {
        let maps = build_maps(&shapes(), DP, H).unwrap();
        let mut s = Solver::from_particles_with_maps(gpu, &oil.x, &oil.rho, &[], &no_walls(), Domain { min: [-0.02; 3], max: [0.12; 3] }, 0.0, &bodies(), RHO0, derived(1e-6), prm.clone(), maps).unwrap();
        s.gravity = [0.0; 3];
        s.set_velocities(gpu, &oil.v).unwrap();
        s.time_s = T;
        s
    }

    /// Samples of every body at a particle in the global frame: (group, sample, wall velocity there, angular velocity).
    fn samples(maps: &[WallMap], x: [f64; 3]) -> Vec<(u32, WallSample, [f64; 3], [f64; 3])> {
        let bodies = bodies();
        maps.iter().map(|m| {
            let b = (m.group as usize).checked_sub(1).map(|k| &bodies[k]);
            let (p, r) = rest(b, x);
            let w = m.read(p);
            let g = std::array::from_fn(|k| (0..3).map(|j| r[k][j] * w.g[j]).sum());
            (m.group, WallSample { g, ..w }, b.map_or([0.0; 3], |b| b.point_velocity(x, T)), b.map_or([0.0; 3], |b| b.angular_velocity(T)))
        }).collect()
    }

    fn own_sum() -> f64 { kernel_sum_over_rest(&[], &[], MASS, DP.powi(3), H, RHO0) }
    /// Kernel sum over rest of a lonely particle, walls included.
    fn kernel_sum(w: &[(u32, WallSample, [f64; 3], [f64; 3])]) -> f64 { own_sum() + w.iter().map(|w| w.1.s).sum::<f64>() * RHO0 / MASS / lattice_number_density(DP, H) }

    fn settings() -> Vec<(&'static str, WcsphParams)> {
        let on = WcsphParams { exact_wall_map: true, viscosity_pa_s: 0.1, damping_time_s: 0.0, hydrostatic_init: false, ..Default::default() };
        let lim = WcsphParams { riemann_dissipation_limiter: true, ..on.clone() };
        vec![("plain", on.clone()), ("limiter", lim.clone()), ("half rate", WcsphParams { wall_density_prescribed_velocity: true, ..lim.clone() }),
             ("wall not in suction", WcsphParams { wall_pressure_non_negative: true, ..lim.clone() }), ("pressure floor", WcsphParams { tensile_pressure_floor_pa: Some(-500.0), ..lim.clone() }),
             ("no suction if thin", WcsphParams { no_suction_below_kernel_sum: 0.3, ..lim.clone() })]
    }

    #[test]
    fn gpu_rates_and_loads_are_those_of_the_host() {
        let gpu = Gpu::new(0).unwrap();
        let oil = lonely();
        let maps = build_maps(&shapes(), DP, H).unwrap();
        let n = oil.x.len();
        let touch: Vec<Vec<u32>> = oil.x.iter().map(|x| samples(&maps, *x).iter().filter(|w| w.1.l > 0.0).map(|w| w.0).collect()).collect();
        let count = |want: &[u32]| touch.iter().filter(|t| want.iter().all(|g| t.contains(g))).count();
        println!("{n} particles; at the housing {}, disk {}, block {}, disk and block {}", count(&[0]), count(&[1]), count(&[2]), count(&[1, 2]));
        assert!(count(&[0]) > 50 && count(&[1]) > 10 && count(&[2]) > 10 && count(&[1, 2]) >= 2);
        for precision in [Precision::F64, Precision::F32] {
            for (name, prm) in settings() {
                let prm = WcsphParams { precision, ..prm };
                let tol = if precision == Precision::F64 { 1e-11 } else { 3e-5 };
                let mut s = solver(&gpu, &oil, &prm);
                s.record_loads = true;
                assert_eq!(s.n_wall(), 0);
                let acc = s.rates_preview(&gpu).unwrap();
                let rate = s.density_rates(&gpu).unwrap();
                let loads = s.wall_loads_by_body(&gpu).unwrap();
                let mut want = (vec![[0.0f64; 3]; n], vec![0.0f64; n], [[0.0f64; 6]; 3], 0usize);
                for i in 0..n {
                    let w = samples(&maps, oil.x[i]);
                    let thin = prm.no_suction_below_kernel_sum > 0.0 && kernel_sum(&w) < prm.no_suction_below_kernel_sum;
                    want.3 += thin as usize;
                    for (g, w, v, om) in w {
                        let (push, fr, r) = wall_rates(&prm, RHO0, C0, &Oil { u: oil.v[i], rho: oil.rho[i], thin }, &w, v, om);
                        let (f, m) = wall_load(oil.x[i], MASS, push, fr, &w);
                        want.1[i] += r;
                        for k in 0..3 { want.0[i][k] += push[k] + fr[k]; want.2[g as usize][k] += f[k]; want.2[g as usize][k + 3] += m[k]; }
                    }
                }
                let scale = (want.0.iter().map(len).fold(0.0, f64::max), want.1.iter().fold(0.0f64, |a, b| a.max(b.abs())));
                assert!(scale.0 > 100.0 && scale.1 > 1000.0, "the walls act");
                if name == "no suction if thin" { assert!(want.3 > 20 && want.3 < n - 20, "{} thin of {n}", want.3); }
                for i in 0..n {
                    assert!(dist(&acc[i], &want.0[i]) < tol * scale.0, "{precision:?} {name}: particle {i} at {:?}: acceleration {:?}, host {:?}", touch[i], acc[i], want.0[i]);
                    assert!((rate[i] - want.1[i]).abs() < tol * scale.1, "{precision:?} {name}: particle {i}: density rate {}, host {}", rate[i], want.1[i]);
                }
                let all = [loads.stationary, loads.bodies[0], loads.bodies[1]];
                for (g, l) in all.iter().enumerate() {
                    let (f, m) = (want.2[g][..3].try_into().unwrap(), want.2[g][3..].try_into().unwrap());
                    // The sums run over many particles of both signs: compare with the largest share of one of them.
                    assert!(dist(&l.force_n, &f) < 30.0 * tol * MASS * scale.0 && dist(&l.moment_origin_nm, &m) < 3.0 * tol * MASS * scale.0, "{precision:?} {name}: load on group {g}: {l:?}, host {f:?} {m:?}");
                }
                // The walls get the opposite of what the liquid gets.
                for k in 0..3 {
                    let sum = all.iter().map(|l| l.force_n[k]).sum::<f64>() + MASS * acc.iter().map(|a| a[k]).sum::<f64>();
                    assert!(sum.abs() < tol * MASS * scale.0 * n as f64, "{precision:?} {name}: {sum}");
                    assert!((loads.moving_total.force_n[k] - all[1].force_n[k] - all[2].force_n[k]).abs() < 1e-11 * MASS * scale.0 * n as f64);
                }
            }
        }
    }

    /// Two bodies side by side act like one, and each carries its own load.
    #[test]
    fn gpu_touching_bodies_act_as_one() {
        let gpu = Gpu::new(0).unwrap();
        let b = |x0, x1| WallShape::Box { lo: [x0, 0.0, 0.0], hi: [x1, 0.01, 0.03], hole: None };
        let still = RotatingBody { origin_m: [0.0; 3], axis: [0.0, 0.0, 1.0], omega_rad_s: 0.0, ramp_s: 0.0 };
        let x: Vec<[f64; 3]> = (0..20 * 4 * 12).map(|i| [(i % 20) as f64 * DP + 0.0001, 0.011 + (i / 20 % 4) as f64 * DP, 0.004 + (i / 80) as f64 * DP]).collect();
        let prm = WcsphParams { exact_wall_map: true, damping_time_s: 0.0, hydrostatic_init: false, ..Default::default() };
        let run = |shapes: Vec<(u32, WallShape)>, n: usize| {
            let maps = build_maps(&shapes, DP, H).unwrap();
            let mut s = Solver::from_particles_with_maps(&gpu, &x, &vec![RHO0 * 1.001; x.len()], &[], &no_walls(), Domain { min: [-0.02; 3], max: [0.06; 3] }, 0.0, &vec![still; n], RHO0, derived(1e-6), prm.clone(), maps).unwrap();
            s.gravity = [0.0; 3];
            s.record_loads = true;
            (s.rates_preview(&gpu).unwrap(), s.wall_loads_by_body(&gpu).unwrap())
        };
        let (two, one) = (run(vec![(1, b(0.0, 0.02)), (2, b(0.02, 0.04))], 2), run(vec![(1, b(0.0, 0.04))], 1));
        let scale = one.0.iter().map(len).fold(0.0, f64::max);
        for (a, b) in two.0.iter().zip(&one.0) { assert!(dist(a, b) < 1e-3 * scale, "{a:?} {b:?}"); }
        let whole = one.1.bodies[0].force_n[1];
        let halves = [two.1.bodies[0].force_n[1], two.1.bodies[1].force_n[1]];
        assert!(whole < -0.1, "pushed down: {whole}");
        assert!((halves[0] + halves[1] - whole).abs() < 1e-3 * whole.abs() && (halves[0] / whole - 0.5).abs() < 0.06, "{halves:?} of {whole}");
    }

    #[test]
    fn gpu_kernel_sum_reset_and_shift_see_the_walls() {
        let gpu = Gpu::new(0).unwrap();
        let oil = lonely();
        let maps = build_maps(&shapes(), DP, H).unwrap();
        for precision in [Precision::F64, Precision::F32] {
            let on = WcsphParams { precision, exact_wall_map: true, damping_time_s: 0.0, hydrostatic_init: false, ..Default::default() };
            let tol = if precision == Precision::F64 { 1e-12 } else { 1e-6 };
            let sums = solver(&gpu, &oil, &WcsphParams { no_suction_below_kernel_sum: 0.3, ..on.clone() }).kernel_sum_preview(&gpu).unwrap();
            let reset = solver(&gpu, &oil, &WcsphParams { density_reset_interval_steps: 1, ..on.clone() }).density_reset_preview(&gpu).unwrap();
            let shift = |off: bool| solver(&gpu, &oil, &WcsphParams { particle_shifting: 2.0, no_shift_at_walls: off, ..on.clone() }).shift_preview(&gpu).unwrap();
            let (free, held) = (shift(false), shift(true));
            for i in 0..oil.x.len() {
                let w = samples(&maps, oil.x[i]);
                assert!((sums[i] - kernel_sum(&w)).abs() < tol, "{i}: {} {}", sums[i], kernel_sum(&w));
                assert!((reset[i] - RHO0 * kernel_sum(&w).max(1.0)).abs() < tol * RHO0);
                // The rule of `shift_displacement` with only the wall as neighbour: Gamma = own + S, the way along -G, none along the surface normal.
                let g: [f64; 3] = std::array::from_fn(|k| w.iter().map(|w| w.1.g[k]).sum());
                let gam = MASS / oil.rho[i] * wendland_alpha(H) + w.iter().map(|w| w.1.s).sum::<f64>();
                let by = 2.0 * H * len(&oil.v[i]) * 1e-6;
                let want = if gam < SHIFT_SURFACE_HI { [0.0; 3] } else { g.map(|g| -by * g) };
                assert!(dist(&free[i], &want) < 1e-12 * DP, "{i}: {:?} {want:?}", free[i]);
                if w.iter().any(|w| w.1.s > 0.0) { assert_eq!(held[i], [0.0; 3]); }
            }
        }
    }

    /// A full block of liquid at a floor: without the map's share the liquid beside the wall counts as a free surface; with it the shift is as small there as inside.
    #[test]
    fn gpu_shift_at_a_floor_is_as_in_the_middle() {
        let gpu = Gpu::new(0).unwrap();
        let x: Vec<[f64; 3]> = (0..12i32.pow(3)).map(|i| [i % 12, i / 12 % 12, i / 144].map(|k| (k as f64 + 0.5) * DP)).collect();
        let map = build_maps(&[(0, WallShape::Outside { lo: [f64::NEG_INFINITY, 0.0, f64::NEG_INFINITY], hi: [f64::INFINITY; 3] })], DP, H).unwrap();
        let prm = WcsphParams { exact_wall_map: true, particle_shifting: 2.0, damping_time_s: 0.0, hydrostatic_init: false, ..Default::default() };
        let mut s = Solver::from_particles_with_maps(&gpu, &x, &vec![RHO0; x.len()], &[], &no_walls(), Domain { min: [-0.02; 3], max: [0.05; 3] }, 0.0, &[], RHO0, derived(1e-5), prm, map).unwrap();
        s.set_velocities(&gpu, &vec![[1.0, 0.0, 0.0]; x.len()]).unwrap();
        let v = s.shift_preview(&gpu).unwrap();
        let at = |j: i32| v[(6 + 12 * j + 144 * 6) as usize];
        let one_sided = 2.0 * H * 1e-5 * 0.4 / DP; // shift of a particle that sees nothing below
        assert!(at(0)[1] != 0.0, "the floor counts");
        for j in 0..9 { assert!(len(&at(j)) < 0.15 * one_sided, "row {j}: {:?} of {one_sided}", at(j)); }
    }

    /// M1-060's update order: the second pass takes the wall's density rate from the new velocity, and leaves the forces and loads alone.
    #[test]
    fn gpu_second_pass_reads_the_new_velocity() {
        let gpu = Gpu::new(0).unwrap();
        let oil = lonely();
        let maps = build_maps(&shapes(), DP, H).unwrap();
        for precision in [Precision::F64, Precision::F32] {
            let prm = WcsphParams { precision, exact_wall_map: true, damping_time_s: 0.0, hydrostatic_init: false, riemann_dissipation_limiter: true, density_rate_from_new_velocity: true, speed_guard_fraction: 0.3, ..Default::default() };
            let mut s = solver(&gpu, &oil, &prm);
            s.d.dt_s = 1e-5;
            s.step(&gpu).unwrap();
            let (rate, vel) = (s.density_rates(&gpu).unwrap(), s.snapshot(&gpu).unwrap().vel);
            let host = |i: usize, u: [f64; 3]| samples(&maps, oil.x[i]).iter().map(|(_, w, v, om)| wall_rates(&prm, RHO0, C0, &Oil { u, rho: oil.rho[i], thin: false }, w, *v, *om).2).sum::<f64>();
            let want: Vec<f64> = (0..rate.len()).map(|i| host(i, vel[i])).collect();
            let scale = want.iter().fold(0.0f64, |a, b| a.max(b.abs()));
            let tol = if precision == Precision::F64 { 1e-10 } else { 3e-5 };
            for i in 0..rate.len() { assert!((rate[i] - want[i]).abs() < tol * scale, "{precision:?} {i}: {} {}", rate[i], want[i]); }
            assert!((0..rate.len()).any(|i| (host(i, oil.v[i]) - want[i]).abs() > 100.0 * tol * scale), "the order matters here");
        }
    }

    /// Case file -> solver for every kind of case that serves the map; the record names it. Without the option nothing of it is there.
    #[test]
    fn gpu_every_case_kind_runs_with_the_map() {
        let gpu = Gpu::new(0).unwrap();
        let report = |s: &Solver, bodies: usize| {
            let r = s.wall_map_report().expect("map in the record");
            assert!(r["maps"].as_array().unwrap().len() == bodies && r["bytes"].as_u64().unwrap() > 0 && r["model"].as_str().unwrap().contains("M1-080"));
        };
        let steps = |s: &mut Solver| { for _ in 0..20 { s.step(&gpu).unwrap(); } assert_eq!(s.n_wall(), 0); };
        let parse = |text: &str, block: Option<&str>, on: bool| {
            let mut v: serde_json::Value = serde_json::from_str(text).unwrap();
            let w = match block { Some(b) => &mut v[b]["wcsph"], None => &mut v["wcsph"] };
            w["exact_wall_map"] = on.into();
            CaseFile::parse(&v.to_string()).unwrap()
        };
        for on in [true, false] {
            let CaseFile::Tank(c) = parse(include_str!("../../../cases/hydrostatic/tank_h40.json"), None, on) else { panic!("tank") };
            let plan = c.plan().unwrap();
            let mut s = Solver::new(&gpu, &c, &plan, c.wcsph.clone().unwrap()).unwrap();
            if on { steps(&mut s); report(&s, 1); } else { assert!(s.wall_map_report().is_none() && s.n_wall() > 0); }
        }
        let CaseFile::DamBreak(c) = parse(include_str!("../../../cases/dam_break/lobovsky_h300_limiter_delta_shift_pairnn.json"), Some("dam_break"), true) else { panic!("dam break") };
        let (mut s, st, _) = particlesimulation::dam_break::build_solver(&gpu, &c).unwrap();
        assert!(st.walls.is_empty());
        steps(&mut s);
        report(&s, 1);
        let text = r#"{"scene": {"housing": {"size_m": [0.08, 0.06, 0.04]}, "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.04, 0.03, 0.02], "radius_m": 0.015, "length_m": 0.02}}, "omega_rad_s": 60.0, "ramp_s": 0.0}],
            "fill_height_m": 0.03, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49, "max_particles": 100000, "sample_every_steps": 50,
            "wcsph": {"end_time_s": 0.002, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "max_neighbours": 256, "hydrostatic_init": false, "riemann_dissipation_limiter": true, "wall_dissipation_normal_only": true}}}"#;
        let CaseFile::Scene(c) = parse(text, Some("scene"), true) else { panic!("scene") };
        let free = gpu.ctx.mem_get_info().unwrap().0;
        let (rec, _) = particlesimulation::scene::run(&gpu, &c, free, None).unwrap();
        assert!(rec["wall_map"]["maps"].as_array().unwrap().len() == 2 && rec["wall_map"]["model"].to_string().contains("exact-wall map"), "{}", rec["wall_map"]);
        let CaseFile::Scene(c) = parse(include_str!("../../../cases/splash_collector/splash_collector.json"), Some("scene"), true) else { panic!("scene") };
        let (mut s, _, _) = particlesimulation::scene::build_solver(&gpu, &c).unwrap();
        steps(&mut s);
        report(&s, c.bodies.len() + 1);
        // A case kind without shapes refuses instead of running without walls.
        let CaseFile::TankDrain(c) = parse(include_str!("../../../cases/tank_drain/tank_drain_q55.json"), Some("tank_drain"), true) else { panic!("drain") };
        let e = particlesimulation::tank_drain::build_solver(&gpu, &c).err().expect("refused").to_string();
        assert!(e.contains("exact_wall_map"), "{e}");
    }
}
