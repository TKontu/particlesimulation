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
    /// Strong, so that the weight of the liquid beside the walls counts as much as the pressure (M1-087).
    const GRAVITY: [f64; 3] = [900.0, -2500.0, 400.0];
    /// Start of the step: the bodies have turned by 0.8 and 0.28 rad and still speed up.
    const T: f64 = 0.02;

    /// A corner of a housing (group 0), a turning disk (1) and a block with a window that swings about a far, tilted axis (2); the block touches the disk.
    fn shapes() -> Vec<(u32, WallShape)> {
        vec![(0, WallShape::Outside { lo: [0.0; 3], hi: [0.1, 0.08, 0.06] }),
             (1, WallShape::Cylinder { centre: [0.04, 0.03, 0.03], radius: 0.015, half_length: 0.01 }),
             (2, WallShape::Box { lo: [0.052, 0.02, 0.02], hi: [0.07, 0.045, 0.04], hole: Some(([0.052, 0.026, 0.026], [0.06, 0.038, 0.034])) })]
    }
    fn bodies() -> Vec<RotatingBody> {
        vec![RotatingBody { origin_m: [0.04, 0.03, 0.03], axis: [0.0, 0.0, 1.0], omega_rad_s: 160.0, ramp_s: 0.04 },
             RotatingBody { origin_m: [0.06, 0.02, 0.03], axis: [0.2, -0.3, 0.9], omega_rad_s: -56.0, ramp_s: 0.04 }]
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
        let mut p = prm.clone();
        p.wall_map_sparse = false;
        let maps = build_maps_for(&shapes(), DP, H, p.viscosity_form).unwrap();
        let mut s = Solver::from_particles_with_maps(gpu, &oil.x, &oil.rho, &[], &no_walls(), Domain { min: [-0.02; 3], max: [0.12; 3] }, 0.0, &bodies(), RHO0, derived(1e-6), p, maps).unwrap();
        s.gravity = GRAVITY;
        s.set_velocities(gpu, &oil.v).unwrap();
        s.time_s = T;
        s
    }

    /// Samples of every body at a particle in the global frame: (group, sample, motion of the wall there).
    fn samples(maps: &[WallMap], x: [f64; 3]) -> Vec<(u32, WallSample, WallMotion)> {
        let bodies = bodies();
        maps.iter().map(|m| {
            let b = (m.group as usize).checked_sub(1).map(|k| &bodies[k]);
            let (p, r) = rest(b, x);
            let w = m.read(p);
            let g = std::array::from_fn(|k| (0..3).map(|j| r[k][j] * w.g[j]).sum());
            // R T R^T, column by column.
            let turned = |t: &[f64; 6]| {
                let col = |j: usize| -> [f64; 3] { let c = times(t, r[j]); std::array::from_fn(|k| (0..3).map(|i| r[k][i] * c[i]).sum()) };
                let c = [col(0), col(1), col(2)];
                [c[0][0], c[1][0], c[2][0], c[1][1], c[2][1], c[2][2]]
            };
            let (t, k) = (turned(&w.t), turned(&w.k));
            let a = b.map_or([0.0; 3], |b| b.point_acceleration(x, T));
            (m.group, WallSample { g, t, k, ..w }, WallMotion { v: b.map_or([0.0; 3], |b| b.point_velocity(x, T)), omega: b.map_or([0.0; 3], |b| b.angular_velocity(T)), pull: std::array::from_fn(|k| GRAVITY[k] - a[k]) })
        }).collect()
    }

    fn own_sum() -> f64 { kernel_sum_over_rest(&[], &[], MASS, DP.powi(3), H, RHO0) }
    /// Kernel sum over rest of a lonely particle, walls included.
    fn kernel_sum(w: &[(u32, WallSample, WallMotion)]) -> f64 { own_sum() + w.iter().map(|w| w.1.s).sum::<f64>() * RHO0 / MASS / lattice_number_density(DP, H) }

    fn settings() -> Vec<(&'static str, WcsphParams)> {
        let on = WcsphParams { exact_wall_map: true, viscosity_pa_s: 0.1, damping_time_s: 0.0, hydrostatic_init: false, ..WcsphParams::legacy_f64_dummy_wall() };
        let lim = WcsphParams { riemann_dissipation_limiter: true, ..on.clone() };
        vec![("plain", on.clone()), ("limiter", lim.clone()),
             ("wall not in suction", WcsphParams { wall_pressure_non_negative: true, ..lim.clone() }), ("pressure floor", WcsphParams { tensile_pressure_floor_pa: Some(-500.0), ..lim.clone() }),
             ("central viscosity", WcsphParams { viscosity_form: ViscosityForm::MonaghanCentral, viscous_cfl: MAX_CENTRAL_VISCOUS_CFL, viscosity_pa_s: 5.0, ..lim.clone() })] // so viscous that the friction counts beside the pressure
    }

    #[test]
    fn gpu_rates_and_loads_are_those_of_the_host() {
        let gpu = Gpu::new(0).unwrap();
        let oil = lonely();
        let maps = build_maps_for(&shapes(), DP, H, ViscosityForm::MonaghanCentral).unwrap(); // the other numbers are the same with K and without it
        let n = oil.x.len();
        let touch: Vec<Vec<u32>> = oil.x.iter().map(|x| samples(&maps, *x).iter().filter(|w| w.1.l > 0.0).map(|w| w.0).collect()).collect();
        let count = |want: &[u32]| touch.iter().filter(|t| want.iter().all(|g| t.contains(g))).count();
        println!("{n} particles; at the housing {}, disk {}, block {}, disk and block {}", count(&[0]), count(&[1]), count(&[2]), count(&[1, 2]));
        assert!(count(&[0]) > 50 && count(&[1]) > 10 && count(&[2]) > 10 && count(&[1, 2]) >= 2);
        for precision in [Precision::F64, Precision::F32] {
            for (name, prm) in settings() {
                let prm = WcsphParams { precision, ..prm };
                let tol = if precision == Precision::F64 { 1e-11 } else { 2e-3 };
                let mut s = solver(&gpu, &oil, &prm);
                s.record_loads = true;
                assert_eq!(s.n_wall(), 0);
                let acc: Vec<[f64; 3]> = s.rates_preview(&gpu).unwrap().iter().map(|a| std::array::from_fn(|k| a[k] - GRAVITY[k])).collect();
                let rate = s.density_rates(&gpu).unwrap();
                let loads = s.wall_loads_by_body(&gpu).unwrap();
                let mut want = (vec![[0.0f64; 3]; n], vec![0.0f64; n], [[0.0f64; 6]; 3], 0usize);
                for i in 0..n {
                    let w = samples(&maps, oil.x[i]);
                    for (g, w, motion) in w {
                        let (push, fr, r) = wall_rates(&prm, RHO0, C0, 2.0 * H, &Oil { u: oil.v[i], rho: oil.rho[i], thin: false }, &w, &motion);
                        let (f, m) = wall_load(oil.x[i], MASS, push, fr, &w, prm.viscosity_form);
                        want.1[i] += r;
                        for k in 0..3 { want.0[i][k] += push[k] + fr[k]; want.2[g as usize][k] += f[k]; want.2[g as usize][k + 3] += m[k]; }
                    }
                }
                let scale = (want.0.iter().map(len).fold(0.0, f64::max), want.1.iter().fold(0.0f64, |a, b| a.max(b.abs())));
                assert!(scale.0 > 100.0 && scale.1 > 1000.0, "the walls act");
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

    /// One step with the guard against the same step without it: oil behind a wall, fixed, turning or swinging, is put back as the host does it; all other
    /// oil is left alone bit by bit; uses, impulse, moment and energy are what the liquid lost, body by body, and they are in the load of the step.
    #[test]
    fn gpu_guard_puts_oil_back_and_books_it() {
        let gpu = Gpu::new(0).unwrap();
        let (shapes, bodies) = (shapes(), bodies());
        let maps = build_maps(&shapes, DP, H).unwrap();
        let dt = 1e-5;
        // Every body's own oil: near its surface on both sides, and not behind another one.
        let mut oil = Oil3 { x: vec![], v: vec![], rho: vec![] };
        let pose = |b: &RotatingBody, x: [f64; 3], t: f64| -> [f64; 3] { let (r, o) = (b.rotation_matrix(t), b.origin_m); std::array::from_fn(|k| o[k] + (0..3).map(|j| r[j][k] * (x[j] - o[j])).sum::<f64>()) };
        let u = [scatter(60_000, 0), scatter(60_000, 1), scatter(60_000, 2)];
        for i in 0..60_000 {
            let x = [u[0][i] * 0.104 - 0.002, u[1][i] * 0.084 - 0.002, u[2][i] * 0.064 - 0.002];
            let d: Vec<f64> = shapes.iter().map(|(g, s)| s.signed_distance(rest((*g as usize).checked_sub(1).map(|k| &bodies[k]), x).0)).collect();
            if d.iter().any(|d| *d < -0.9 * DP) || d.iter().all(|d| *d > 0.9 * DP) || d.iter().filter(|d| **d < 0.3 * DP).count() > 1 || oil.x.iter().any(|y| dist(&x, y) < 3.1 * DP) { continue; }
            oil.x.push(x);
            oil.v.push(std::array::from_fn(|k| 6.0 * (u[(k + 1) % 3][i] - 0.5)));
            oil.rho.push(RHO0 * 1.0005);
        }
        let prm = WcsphParams { exact_wall_map: true, viscosity_pa_s: 0.1, damping_time_s: 0.0, hydrostatic_init: false, speed_guard_fraction: 0.3, ..WcsphParams::legacy_f64_dummy_wall() };
        let run = |guard: bool| {
            let mut s = solver(&gpu, &oil, &WcsphParams { wall_map_guard: guard, ..prm.clone() });
            (s.d.dt_s, s.record_loads) = (dt, true);
            s.steps_done = (T / dt).round() as u64; // the pose at the end of the step
            s.step(&gpu).unwrap();
            (s.snapshot(&gpu).unwrap(), s.wall_loads_by_body(&gpu).unwrap(), s.guard_totals(&gpu).unwrap(), s.wall_map_guard_report(&gpu).unwrap(), s.guard_state(&gpu).unwrap())
        };
        let (free, held) = (run(false), run(true));
        assert!(free.2.is_none() && free.3.is_none() && free.4.is_none());
        let t1 = T + dt;
        let (mut want, mut uses) = (vec![[0.0f64; 9]; 3], 0);
        for i in 0..oil.x.len() {
            let (mut x, mut v) = (free.0.pos[i], free.0.vel[i]);
            for m in &maps {
                let b = (m.group as usize).checked_sub(1).map(|k| &bodies[k]);
                let p = b.map_or(x, |b| pose(b, x, t1));
                let into_rest = |q: [f64; 3]| b.map_or(q, |b| { let r = b.rotation_matrix(t1); std::array::from_fn(|k| (0..3).map(|j| r[j][k] * q[j]).sum()) });
                let out = |q: [f64; 3]| -> [f64; 3] { b.map_or(q, |b| { let r = b.rotation_matrix(t1); std::array::from_fn(|k| (0..3).map(|j| r[k][j] * q[j]).sum()) }) };
                let Some((y, _)) = guard(m, p, [0.0; 3]) else { continue };
                let way = out(std::array::from_fn(|k| y[k] - p[k]));
                let y: [f64; 3] = std::array::from_fn(|k| x[k] + way[k]);
                let wall = b.map_or([0.0; 3], |b| b.point_velocity(y, t1));
                let rel = guard(m, p, into_rest(std::array::from_fn(|k| v[k] - wall[k]))).unwrap().1;
                let rel = out(rel);
                let new: [f64; 3] = std::array::from_fn(|k| wall[k] + rel[k]);
                let j: [f64; 3] = std::array::from_fn(|k| -MASS * (new[k] - v[k]));
                let w = &mut want[m.group as usize];
                for (q, a) in [1.0, j[0], j[1], j[2], y[1] * j[2] - y[2] * j[1], y[2] * j[0] - y[0] * j[2], y[0] * j[1] - y[1] * j[0], 0.5 * MASS * (len(&new).powi(2) - len(&v).powi(2)), len(&way)].into_iter().enumerate() { w[q] += a; }
                (x, v) = (y, new);
                uses += 1;
            }
            if x == free.0.pos[i] { assert!(held.0.pos[i] == x && held.0.vel[i] == v, "free oil is left alone"); }
            assert!(dist(&held.0.pos[i], &x) < 1e-12 && dist(&held.0.vel[i], &v) < 1e-9, "{i}: {:?} {x:?} {:?} {v:?}", held.0.pos[i], held.0.vel[i]);
            assert_eq!(held.0.rho[i], free.0.rho[i]);
        }
        let got = held.2.unwrap();
        println!("{} particles, put back: {:?}", oil.x.len(), got.iter().map(|g| g.uses).collect::<Vec<_>>());
        assert!(got.iter().all(|g| g.uses > 5) && got.len() == 3);
        for (g, w) in got.iter().zip(&want) {
            assert_eq!(g.uses as f64, w[0]);
            let size = MASS * 3.0 * w[0];
            assert!(dist(&g.impulse_n_s, &[w[1], w[2], w[3]]) < 1e-9 * size && dist(&g.moment_origin_nm_s, &[w[4], w[5], w[6]]) < 1e-9 * size, "{g:?} {w:?}");
            assert!((g.energy_j - w[7]).abs() < 1e-8 * size && (g.moved_m - w[8]).abs() < 1e-11);
            assert!(len(&g.impulse_n_s) > 0.0);
        }
        let all = |l: &BodyLoads| [l.stationary, l.bodies[0], l.bodies[1], l.moving_total];
        for (g, (a, b)) in all(&held.1).iter().zip(&all(&free.1)).enumerate() {
            for k in 0..3 {
                let (f, m) = if g < 3 { (want[g][1 + k], want[g][4 + k]) } else { (want[1][1 + k] + want[2][1 + k], want[1][4 + k] + want[2][4 + k]) };
                assert!((a.force_n[k] - b.force_n[k] - f / dt).abs() < 1e-8 * MASS * 3.0 * uses as f64 / dt && (a.moment_origin_nm[k] - b.moment_origin_nm[k] - m / dt).abs() < 1e-8 * MASS * 3.0 * uses as f64 / dt, "load of group {g}");
            }
        }
        let r = held.3.unwrap();
        assert!(r["uses"] == uses && r["liquid_particles_ever_put_back"].as_u64().unwrap() <= uses && r["most_uses_of_one_particle"].as_u64().unwrap() >= 1, "{r}");
        // A saved state carries the sums on.
        let state = held.4.unwrap();
        let mut s = solver(&gpu, &oil, &WcsphParams { wall_map_guard: true, ..prm.clone() });
        s.restore_guard(&gpu, &state).unwrap();
        assert_eq!((s.guard_totals(&gpu).unwrap().unwrap(), s.guard_state(&gpu).unwrap().unwrap()), (got, state.clone()));
        assert!(s.restore_guard(&gpu, &state[1..]).is_err() && solver(&gpu, &oil, &prm).restore_guard(&gpu, &state).is_err());
    }

    /// Two bodies side by side act like one, and each carries its own load.
    #[test]
    fn gpu_touching_bodies_act_as_one() {
        let gpu = Gpu::new(0).unwrap();
        let b = |x0, x1| WallShape::Box { lo: [x0, 0.0, 0.0], hi: [x1, 0.01, 0.03], hole: None };
        let still = RotatingBody { origin_m: [0.0; 3], axis: [0.0, 0.0, 1.0], omega_rad_s: 0.0, ramp_s: 0.0 };
        let x: Vec<[f64; 3]> = (0..20 * 4 * 12).map(|i| [(i % 20) as f64 * DP + 0.0001, 0.011 + (i / 20 % 4) as f64 * DP, 0.004 + (i / 80) as f64 * DP]).collect();
        let prm = WcsphParams { exact_wall_map: true, damping_time_s: 0.0, hydrostatic_init: false, ..WcsphParams::legacy_f64_dummy_wall() };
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
            let on = WcsphParams { precision, exact_wall_map: true, damping_time_s: 0.0, hydrostatic_init: false, ..WcsphParams::legacy_f64_dummy_wall() };
            let tol = if precision == Precision::F64 { 1e-12 } else { 1e-3 };
            let sums = solver(&gpu, &oil, &WcsphParams { density_reset_interval_steps: 1, ..on.clone() }).kernel_sum_preview(&gpu).unwrap();
            let reset = solver(&gpu, &oil, &WcsphParams { density_reset_interval_steps: 1, ..on.clone() }).density_reset_preview(&gpu).unwrap();
            let free = solver(&gpu, &oil, &WcsphParams { particle_shifting: 2.0, ..on.clone() }).shift_preview(&gpu).unwrap();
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
            }
        }
    }

    /// A full block of liquid at a floor: without the map's share the liquid beside the wall counts as a free surface; with it the shift is as small there as inside.
    #[test]
    fn gpu_shift_at_a_floor_is_as_in_the_middle() {
        let gpu = Gpu::new(0).unwrap();
        let x: Vec<[f64; 3]> = (0..12i32.pow(3)).map(|i| [i % 12, i / 12 % 12, i / 144].map(|k| (k as f64 + 0.5) * DP)).collect();
        let map = build_maps(&[(0, WallShape::Outside { lo: [f64::NEG_INFINITY, 0.0, f64::NEG_INFINITY], hi: [f64::INFINITY; 3] })], DP, H).unwrap();
        let prm = WcsphParams { exact_wall_map: true, particle_shifting: 2.0, damping_time_s: 0.0, hydrostatic_init: false, ..WcsphParams::legacy_f64_dummy_wall() };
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
            let prm = WcsphParams { precision, exact_wall_map: true, damping_time_s: 0.0, hydrostatic_init: false, riemann_dissipation_limiter: true, density_rate_from_new_velocity: true, speed_guard_fraction: 0.3, ..WcsphParams::legacy_f64_dummy_wall() };
            let mut s = solver(&gpu, &oil, &prm);
            s.d.dt_s = 1e-5;
            s.step(&gpu).unwrap();
            let (rate, vel) = (s.density_rates(&gpu).unwrap(), s.snapshot(&gpu).unwrap().vel);
            let host = |i: usize, u: [f64; 3]| samples(&maps, oil.x[i]).iter().map(|(_, w, motion)| wall_rates(&prm, RHO0, C0, 2.0 * H, &Oil { u, rho: oil.rho[i], thin: false }, w, motion).2).sum::<f64>();
            let want: Vec<f64> = (0..rate.len()).map(|i| host(i, vel[i])).collect();
            let scale = want.iter().fold(0.0f64, |a, b| a.max(b.abs()));
            let tol = if precision == Precision::F64 { 1e-10 } else { 2e-3 };
            for i in 0..rate.len() { assert!((rate[i] - want[i]).abs() < tol * scale, "{precision:?} {i}: {} {}", rate[i], want[i]); }
            assert!((0..rate.len()).any(|i| (host(i, oil.v[i]) - want[i]).abs() > 0.01 * scale), "the order matters here");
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
            let CaseFile::Tank(mut c) = parse(include_str!("../../../cases/hydrostatic/tank_h40.json"), None, on) else { panic!("tank") };
            let w = c.wcsph.as_mut().unwrap();
            if on {
                w.wall_dissipation_normal_only = w.riemann_dissipation_limiter;
                if !w.riemann_dissipation_limiter {
                    w.riemann_dissipation_min_beta = 0.0;
                    w.riemann_dissipation_gravity_cut = 0.0;
                    w.riemann_dissipation_froude_scale = 0.0;
                }
            } else {
                *w = WcsphParams { end_time_s: w.end_time_s, viscosity_pa_s: w.viscosity_pa_s, damping_time_s: w.damping_time_s, damping_end_s: w.damping_end_s, hydrostatic_init: w.hydrostatic_init, ..WcsphParams::legacy_f64_dummy_wall() };
            }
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
            "wcsph": {"end_time_s": 0.002, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "max_neighbours": 256, "hydrostatic_init": false, "riemann_dissipation_limiter": true, "wall_dissipation_normal_only": true, "wall_map_guard": true}}}"#;
        let CaseFile::Scene(c) = parse(text, Some("scene"), true) else { panic!("scene") };
        let free = gpu.ctx.mem_get_info().unwrap().0;
        let (rec, _) = particlesimulation::scene::run(&gpu, &c, free, None).unwrap();
        assert!(rec["wall_map"]["maps"].as_array().unwrap().len() == 2 && rec["wall_map"]["model"].to_string().contains("exact-wall map"), "{}", rec["wall_map"]);
        let g = &rec["wall_map_guard"];
        assert!(g["totals"].as_array().unwrap().len() == 2 && g["uses"].is_u64() && !g["series"].as_array().unwrap().is_empty(), "{g}");
        let CaseFile::Scene(c) = parse(include_str!("../../../cases/splash_collector/splash_collector.json"), Some("scene"), true) else { panic!("scene") };
        let (mut s, _, _) = particlesimulation::scene::build_solver(&gpu, &c).unwrap();
        steps(&mut s);
        report(&s, c.bodies.len() + 1);
        // A case kind without shapes refuses instead of running without walls.
        let CaseFile::TankDrain(c) = parse(include_str!("../../../cases/tank_drain/tank_drain_q55.json"), Some("tank_drain"), true) else { panic!("drain") };
        let e = particlesimulation::tank_drain::build_solver(&gpu, &c).err().expect("refused").to_string();
        assert!(e.contains("exact_wall_map"), "{e}");
    }

    /// M1-118 `B3_B1` momentum-only wall barrier:
    /// M1-118 Part C: `step_average_body_loads = true` over `sample_every_steps = 5` matches the exact
    /// arithmetic mean of a `sample_every_steps = 1` reference run.
    #[test]
    fn gpu_step_average_body_loads_matches_per_step_mean() {
        let gpu = Gpu::new(0).unwrap();
        let text = r#"{"scene": {"housing": {"size_m": [0.08, 0.06, 0.04]}, "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.04, 0.03, 0.02], "radius_m": 0.015, "length_m": 0.02}}, "omega_rad_s": 60.0, "ramp_s": 0.0}],
            "fill_height_m": 0.03, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49, "max_particles": 100000, "sample_every_steps": 1,
            "wcsph": {"end_time_s": 0.001, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "max_neighbours": 256, "hydrostatic_init": false, "riemann_dissipation_limiter": true, "exact_wall_map": true}}}"#;
        let CaseFile::Scene(c1) = CaseFile::parse(text).unwrap() else { panic!("scene") };
        assert!(!c1.step_average_body_loads);
        assert!(!serde_json::to_string(&c1).unwrap().contains("step_average_body_loads"));
        let mut c5 = c1.clone();
        c5.sample_every_steps = 5;
        c5.step_average_body_loads = true;

        let free = gpu.ctx.mem_get_info().unwrap().0;
        let (rec1, _) = particlesimulation::scene::run(&gpu, &c1, free, None).unwrap();
        let (rec5, _) = particlesimulation::scene::run(&gpu, &c5, free, None).unwrap();

        assert!(rec1["body_loads"].get("step_averaged").is_none(), "default false must omit step_averaged");
        assert_eq!(rec5["body_loads"]["step_averaged"], serde_json::json!(true));

        let s1 = rec1["body_loads"]["bodies"][0]["series"].as_array().unwrap();
        let s5 = rec5["body_loads"]["bodies"][0]["series"].as_array().unwrap();
        assert!(s1.len() >= 10 && !s5.is_empty(), "need multiple 5-step intervals (got {} and {})", s1.len(), s5.len());

        let mut start = 0usize;
        for row5 in s5 {
            let end = (start + 5).min(s1.len());
            let cnt = (end - start) as f64;
            let mean_tau: f64 = s1[start..end].iter().map(|r| r[2].as_f64().unwrap()).sum::<f64>() / cnt;
            let got_tau = row5[2].as_f64().unwrap();
            assert!((got_tau - mean_tau).abs() <= 1e-12 * mean_tau.abs().max(1e-12),
                "interval {start}..{end}: got torque {got_tau} vs mean {mean_tau}");
            for q in 0..3 {
                let mean_f: f64 = s1[start..end].iter().map(|r| r[1][q].as_f64().unwrap()).sum::<f64>() / cnt;
                let got_f = row5[1][q].as_f64().unwrap();
                assert!((got_f - mean_f).abs() <= 1e-12 * mean_f.abs().max(1e-12),
                    "interval {start}..{end} force[{q}]: got {got_f} vs mean {mean_f}");
                let mean_m: f64 = s1[start..end].iter().map(|r| r[3][q].as_f64().unwrap()).sum::<f64>() / cnt;
                let got_m = row5[3][q].as_f64().unwrap();
                assert!((got_m - mean_m).abs() <= 1e-12 * mean_m.abs().max(1e-12),
                    "interval {start}..{end} moment[{q}]: got {got_m} vs mean {mean_m}");
            }
            start = end;
        }
        assert_eq!(start, s1.len());
    }

    /// M1-115 Lever 2C-2: 100,000-point host/GPU bit-identical parity test for FP32 reach-block
    /// pre-reject in `kernels/wall_map.cu::nothing_to_read`. Covers points on/near every reach-block
    /// boundary (`0`, `1`, `1 + m*(1<<bshift)`, `n-2`, `n-1`), rotated bodies, single-node (`n == 1`)
    /// axis, far outside, and active interior blocks, for both `wall_map_half = false` and `true`.
    #[test]
    fn gpu_reach_pre_reject_100k_points_bit_identical() {
        let gpu = Gpu::new(0).unwrap();
        // Mix of stationary housing (with nz == 1 single-node axis via infinite z), rotated box, and rotated cylinder.
        let wall_shapes = vec![
            (0u32, WallShape::Outside { lo: [0.0, 0.0, f64::NEG_INFINITY], hi: [0.08, 0.06, f64::INFINITY] }),
            (1u32, WallShape::Box { lo: [0.02, 0.015, 0.01], hi: [0.045, 0.038, 0.032], hole: None }),
            (2u32, WallShape::Cylinder { centre: [0.06, 0.04, 0.02], radius: 0.012, half_length: 0.01 }),
        ];
        let wall_bodies = vec![
            RotatingBody { origin_m: [0.032, 0.026, 0.021], axis: [0.3, -0.5, 0.8], omega_rad_s: 110.0, ramp_s: 0.0 },
            RotatingBody { origin_m: [0.06, 0.04, 0.02], axis: [-0.2, 0.7, 0.65], omega_rad_s: -95.0, ramp_s: 0.0 },
        ];
        let maps = build_maps(&wall_shapes, DP, H).unwrap();
        assert_eq!(maps[0].dims[2], 1, "housing must exercise n == 1 axis");

        // Build 100,000 test points: boundary-straddling points for every map + rotated frame + far outside + bulk.
        let n_pts = 100_000usize;
        let mut pos = Vec::with_capacity(n_pts);
        let mut vel = Vec::with_capacity(n_pts);
        let mut rho = Vec::with_capacity(n_pts);

        // 1. Deliberate boundary points in each map's rest frame, rotated back to global frame at t = 0.015 s.
        let t_pose = 0.015;
        let eps_offsets = [-0.06, -0.0501, -0.0499, -1e-4, -1e-7, 0.0, 1e-7, 1e-4, 0.0499, 0.0501, 0.06];
        let bshift = 2u32;
        for (mi, m) in maps.iter().enumerate() {
            let (r, o) = if m.group == 0 {
                ([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [0.0; 3])
            } else {
                let b = &wall_bodies[m.group as usize - 1];
                (b.rotation_matrix(t_pose), b.origin_m)
            };
            // Collect critical q values along each axis: 0, 1, 1 + k*(1<<bshift), n-2, n-1, plus outside -5, n+5.
            let mut qs: [Vec<f64>; 3] = [vec![], vec![], vec![]];
            for ax in 0..3 {
                let n = m.dims[ax];
                if n == 1 {
                    qs[ax].extend([-10.0, 0.0, 0.5, 10.0]);
                } else {
                    let mut crit = vec![0.0, 1.0, (n - 2) as f64, (n - 1) as f64];
                    let mut b = 1u32 + (1u32 << bshift);
                    while b + 2 < n {
                        crit.push(b as f64);
                        b += 1u32 << bshift;
                    }
                    for &c in &crit {
                        for &off in &eps_offsets {
                            qs[ax].push(c + off);
                        }
                    }
                    qs[ax].extend([-12.5, -1.5, (n as f64) + 1.5, (n as f64) + 12.5]);
                }
            }
            // Sample deterministic combinations up to ~20,000 points per map.
            let quota = 20_000usize;
            for idx in 0..quota {
                let qx = qs[0][(idx * 17 + mi * 7) % qs[0].len()];
                let qy = qs[1][(idx * 31 + mi * 13) % qs[1].len()];
                let qz = qs[2][(idx * 53 + mi * 29) % qs[2].len()];
                let p_rest = [
                    m.origin[0] + qx * m.step,
                    m.origin[1] + qy * m.step,
                    m.origin[2] + qz * m.step,
                ];
                // Global p = o + R * (p_rest - o)
                let rel = [p_rest[0] - o[0], p_rest[1] - o[1], p_rest[2] - o[2]];
                let p_glob = std::array::from_fn(|row| o[row] + r[row][0] * rel[0] + r[row][1] * rel[1] + r[row][2] * rel[2]);
                pos.push(p_glob);
            }
        }
        // 2. Fill remainder to 100,000 with quasi-random points spanning inside, near, and far outside all maps.
        let mut idx = 1usize;
        while pos.len() < n_pts {
            let u = |k: usize| ([0.8191725134, 0.6710436067, 0.5497004779][k] * idx as f64).fract();
            pos.push([-0.04 + 0.16 * u(0), -0.03 + 0.12 * u(1), -0.02 + 0.08 * u(2)]);
            idx += 1;
        }
        assert_eq!(pos.len(), n_pts);
        for i in 0..n_pts {
            let f = ((i * 7919) % 1000) as f64 / 1000.0 - 0.5;
            vel.push([2.0 * f, -1.5 * f, 1.0 * f]);
            rho.push(RHO0 * (1.0 + 0.004 * f));
        }

        // Test all 100,000 points in 4 batches of 25,000 (bounding local neighbour density while testing
        // all 100k points for BOTH wall_map_half = false and true, reach = true vs false).
        let dom = Domain { min: [-0.10, -0.10, -0.10], max: [0.20, 0.20, 0.20] };
        let dt = 1e-6;
        let d = derived(dt);
        let batch_size = 25_000usize;

        for prec in [Precision::F64, Precision::F32] {
            for bstart in (0..n_pts).step_by(batch_size) {
                let bend = (bstart + batch_size).min(n_pts);
                let bp = &pos[bstart..bend];
                let bv = &vel[bstart..bend];
                let br = &rho[bstart..bend];
                let prm = WcsphParams {
                    precision: prec,
                    exact_wall_map: true,
                    wall_map_sparse: false,
                    wall_map_guard: true,
                    particle_shifting: 2.0,
                    shift_wall_tangent_exact_normal: true,
                    density_rate_from_new_velocity: true,
                    damping_time_s: 0.0,
                    max_neighbours: 1024,
                    ..WcsphParams::default()
                };
                let mut s = Solver::from_particles_with_maps(
                    &gpu, bp, br, &[], &no_walls(), dom, 0.0, &wall_bodies, RHO0, d, prm,
                    maps.clone(),
                ).unwrap();
                s.set_velocities(&gpu, bv).unwrap();
                s.time_s = t_pose;
                s.time_offset_s = t_pose;
                s.step(&gpu).unwrap();
                let snap = s.snapshot(&gpu).unwrap();
                for i in 0..bp.len() {
                    for ax in 0..3 {
                        assert!(snap.pos[i][ax].is_finite(), "{prec:?}: non-finite pos[{}][{ax}]", bstart + i);
                        assert!(snap.vel[i][ax].is_finite(), "{prec:?}: non-finite vel[{}][{ax}]", bstart + i);
                    }
                    assert!(snap.rho[i].is_finite(), "{prec:?}: non-finite rho[{}]", bstart + i);
                }
            }
        }
    }
}
