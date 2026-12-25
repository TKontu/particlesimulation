//! GPU WCSPH tests (M1-001): need a CUDA device; built only with `--features gpu`.
#![cfg(feature = "gpu")]
use particlesimulation::wcsph::*;
use particlesimulation::*;

fn tank() -> TankCase {
    serde_json::from_str(include_str!("../../../cases/tank/tank.json")).unwrap()
}

/// The bundled tank advances on the device: neighbour lists rebuilt every step on the same
/// buffers, state stays finite, particles stay in the tank, count (hence mass) is unchanged.
#[test]
fn gpu_bundled_tank_advances_and_conserves_particles() {
    let c = tank();
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let prm = WcsphParams { end_time_s: 0.05, damping_end_s: 0.05, ..WcsphParams::legacy_f64_dummy_wall() };
    let mut s = Solver::new(&gpu, &c, &plan, prm).unwrap();
    assert_eq!(s.n_fluid, 32);
    assert!(s.particles.count > 32, "wall particles appended");
    let steps = 200;
    for _ in 0..steps {
        let u = s.step(&gpu).unwrap();
        assert!(u.is_finite());
    }
    assert_eq!(s.steps_done, steps);
    let snap = s.snapshot(&gpu).unwrap();
    assert_eq!(snap.pos.len(), 32);
    for x in &snap.pos {
        assert!(x[0] > 0.0 && x[0] < c.tank_length_x_m && x[1] > 0.0 && x[1] < c.tank_width_y_m && x[2] > 0.0, "{x:?}");
    }
    // Walls never move.
    let all = gpu.read_back(&s.particles).unwrap();
    assert_eq!(&all[32..], &wall_positions(&c, s.prm.wall_layers)[..]);
}

/// One symmetric fluid layer on the floor: the first step is finite and keeps zero net horizontal
/// momentum (wall and pair forces are antisymmetric), with relaxation off.
#[test]
fn gpu_first_step_symmetric_layer() {
    let c = TankCase { fill_height_m: 0.01, ..tank() }; // one layer: 16 particles
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let prm = WcsphParams { damping_time_s: 0.0, hydrostatic_init: false, ..WcsphParams::legacy_f64_dummy_wall() };
    let mut s = Solver::new(&gpu, &c, &plan, prm).unwrap();
    s.step(&gpu).unwrap();
    let snap = s.snapshot(&gpu).unwrap();
    assert!(snap.vel.iter().flatten().all(|v| v.is_finite()));
    let sum_x: f64 = snap.vel.iter().map(|v| v[0]).sum();
    assert!(sum_x.abs() < 1e-9, "x momentum by symmetry: {sum_x}");
}

/// M1-015: the device particle shift (`ps_particle_shift`) matches the host oracle `shift_displacement` on a
/// fluid block (bulk, free-surface and corner particles) with one displaced particle, and is zero at rest.
#[test]
fn gpu_particle_shift_matches_oracle() {
    let (dp, n) = (0.005f64, 8i32);
    let h = 1.5 * dp;
    let mut fluid = Vec::new();
    for i in 0..n { for j in 0..n { for k in 0..n {
        fluid.push([(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp]);
    }}}
    fluid[(4 * n * n + 4 * n + 4) as usize][0] += 0.2 * dp;
    fluid[(2 * n * n + 5 * n + 3) as usize][1] -= 0.15 * dp;
    let rho0 = 1000.0;
    let dt = 3.4e-5;
    let d = Derived { h_m: h, support_m: 2.0 * h, c0_m_s: 50.0, particle_mass_kg: rho0 * dp.powi(3), wall_volume_m3: dp.powi(3), dt_s: dt,
        dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 10, depth_m: 0.04, pressure_scale_pa: 1.0,
        residual_velocity_threshold_m_s: 0.0 };
    let prm = WcsphParams { particle_shifting: 2.0, ..WcsphParams::legacy_f64_dummy_wall() };
    let gpu = Gpu::new(0).unwrap();
    let dom = particlesimulation::neighbours::Domain { min: [-0.02; 3], max: [0.06; 3] };
    let wg = WallGeometry::default();
    let rho = vec![rho0; fluid.len()];
    let mut s = Solver::from_particles(&gpu, &fluid, &rho, &[], &wg, dom, 0.0, &[], rho0, d, prm).unwrap();
    assert!(s.shift_preview(&gpu).unwrap().iter().all(|v| *v == [0.0; 3]), "at rest: no shift");
    let vel: Vec<[f64; 3]> = (0..fluid.len()).map(|i| [3.0, -1.0 + 0.001 * i as f64, 0.5]).collect();
    s.set_velocities(&gpu, &vel).unwrap();
    let dev = s.shift_preview(&gpu).unwrap();
    let mut moved = 0;
    for (i, p) in fluid.iter().enumerate() {
        let nb: Vec<([f64; 3], f64)> = fluid.iter().enumerate().filter(|(j, _)| *j != i)
            .map(|(_, q)| ([q[0] - p[0], q[1] - p[1], q[2] - p[2]], dp.powi(3))).collect();
        let u = (vel[i][0].powi(2) + vel[i][1].powi(2) + vel[i][2].powi(2)).sqrt();
        let (want, _) = shift_displacement(&nb, dp.powi(3), u, h, dp, 2.0, dt);
        for k in 0..3 { assert!((dev[i][k] - want[k]).abs() <= 1e-12 * dp, "particle {i}: device {:?} host {want:?}", dev[i]); }
        if want != [0.0; 3] { moved += 1; }
    }
    assert!(moved > 0);
    // The solver step path runs the shift (stays finite).
    s.gravity = [0.0; 3];
    s.step(&gpu).unwrap();
    assert!(s.snapshot(&gpu).unwrap().pos.iter().flatten().all(|v| v.is_finite()));
}

/// M1-016: the device Adami wall pressure (`ps_wall_pressure`) matches the host oracle `adami_wall_pressure` on a
/// fluid block over a floor of wall particles, with a perturbed (partly negative) pressure field, with and without
/// the non-negative floor; the solver step path runs the treatment (stays finite).
#[test]
fn gpu_adami_wall_pressure_matches_oracle() {
    let (dp, n) = (0.005f64, 6i32);
    let h = 1.5 * dp;
    let mut fluid = Vec::new();
    for i in 0..n { for j in 0..n { for k in 0..n {
        fluid.push([(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp]);
    }}}
    let mut walls = Vec::new();
    for i in -2..n + 2 { for j in 1..=3 { for k in -2..n + 2 {
        walls.push([(i as f64 + 0.5) * dp, -(j as f64 - 0.5) * dp, (k as f64 + 0.5) * dp]);
    }}}
    let (rho0, c0, g) = (1000.0, 50.0, 9.81);
    let rho: Vec<f64> = fluid.iter().enumerate().map(|(i, p)| rho0 + rho0 * g * (0.03 - p[1]) / (c0 * c0) - 0.2 * (i % 7) as f64).collect();
    let dt = 3.4e-5;
    let d = Derived { h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: rho0 * dp.powi(3), wall_volume_m3: dp.powi(3), dt_s: dt,
        dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 10, depth_m: 0.03, pressure_scale_pa: 1.0,
        residual_velocity_threshold_m_s: 0.0 };
    let gpu = Gpu::new(0).unwrap();
    let dom = particlesimulation::neighbours::Domain { min: [-0.03; 3], max: [0.06; 3] };
    let nw = walls.len();
    let wg = WallGeometry { groups: vec![0; nw], normals: vec![[0.0; 3]; nw], depths: vec![0.0; nw] };
    for clamp in [false, true] {
        let prm = WcsphParams { wall_pressure: WallPressure::Adami, wall_pressure_non_negative: clamp, density_diffusion_delta: 0.1,
                                riemann_dissipation_limiter: true, ..WcsphParams::legacy_f64_dummy_wall() };
        let mut s = Solver::from_particles(&gpu, &fluid, &rho, &walls, &wg, dom, 0.0, &[], rho0, d, prm).unwrap();
        s.gravity = [0.0, -g, 0.0];
        let dev = s.wall_pressure_preview(&gpu).unwrap();
        let (mut seen, mut neg) = (0, 0);
        for (k, w) in walls.iter().enumerate() {
            let nb: Vec<(f64, f64, f64, [f64; 3])> = fluid.iter().zip(&rho).filter_map(|(p, &r)| {
                let dv = [w[0] - p[0], w[1] - p[1], w[2] - p[2]];
                let dist = (dv[0] * dv[0] + dv[1] * dv[1] + dv[2] * dv[2]).sqrt();
                (dist < 2.0 * h).then(|| (wendland(dist, h), eos_pressure(r, rho0, c0), r, dv))
            }).collect();
            let want = adami_wall_pressure(&nb, [0.0, -g, 0.0], clamp);
            assert!((dev[k] - want).abs() <= 1e-9 * want.abs().max(1.0), "wall {k}: device {} host {want}", dev[k]);
            if !nb.is_empty() { seen += 1; }
            if want < 0.0 { neg += 1; }
        }
        assert!(seen > 0);
        if !clamp { assert!(neg > 0, "the perturbed field must exercise negative wall pressures"); } else { assert_eq!(neg, 0); }
        s.step(&gpu).unwrap();
        assert!(s.snapshot(&gpu).unwrap().pos.iter().flatten().all(|v| v.is_finite()));
    }
}

/// M1-017: the device Riemann pressure acceleration with the tensile cut-off (`tensile_pressure_floor_pa`) matches
/// the host oracle `rest_pressure_acceleration` on a fluid block at rest with a partly negative pressure field, for
/// the option off, a partial floor and a floor at 0; the speed guard names the first exceeding particle.
#[test]
fn gpu_tensile_cutoff_matches_oracle_and_guard_names_particle() {
    let (dp, n) = (0.005f64, 6i32);
    let h = 1.5 * dp;
    let mut fluid = Vec::new();
    for i in 0..n { for j in 0..n { for k in 0..n {
        fluid.push([(i as f64 + 0.5) * dp, (j as f64 + 0.5) * dp, (k as f64 + 0.5) * dp]);
    }}}
    let (rho0, c0) = (1000.0, 50.0);
    // p from +2.5 kPa to about -45 kPa: exercises both sides of every floor.
    let rho: Vec<f64> = fluid.iter().enumerate().map(|(i, p)| rho0 + 1.0 - 600.0 * p[0] - 0.3 * (i % 5) as f64).collect();
    let dt = 3.4e-5;
    let m = rho0 * dp.powi(3);
    let d = Derived { h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: m, wall_volume_m3: dp.powi(3), dt_s: dt,
        dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 10, depth_m: 0.03, pressure_scale_pa: 1.0,
        residual_velocity_threshold_m_s: 0.0 };
    let gpu = Gpu::new(0).unwrap();
    let dom = particlesimulation::neighbours::Domain { min: [-0.03; 3], max: [0.06; 3] };
    let wg = WallGeometry::default();
    let mut differs = 0;
    for floor in [None, Some(-2.0e4), Some(0.0)] {
        let prm = WcsphParams { tensile_pressure_floor_pa: floor, viscosity_pa_s: 0.0, riemann_dissipation_limiter: true,
                                density_diffusion_delta: 0.1, ..WcsphParams::legacy_f64_dummy_wall() };
        let mut s = Solver::from_particles(&gpu, &fluid, &rho, &[], &wg, dom, 0.0, &[], rho0, d.clone(), prm).unwrap();
        s.gravity = [0.0; 3];
        let dev = s.rates_preview(&gpu).unwrap();
        for (i, p) in fluid.iter().enumerate() {
            let nb: Vec<([f64; 3], f64)> = fluid.iter().zip(&rho).enumerate().filter(|(j, _)| *j != i)
                .map(|(_, (q, &r))| ([q[0] - p[0], q[1] - p[1], q[2] - p[2]], r)).collect();
            let want = rest_pressure_acceleration(rho[i], &nb, m, h, rho0, c0, floor);
            let raw = rest_pressure_acceleration(rho[i], &nb, m, h, rho0, c0, None);
            let scale = want.iter().chain(raw.iter()).fold(1.0f64, |a, v| a.max(v.abs()));
            for k in 0..3 { assert!((dev[i][k] - want[k]).abs() <= 1e-9 * scale, "floor {floor:?} particle {i}: device {:?} host {want:?}", dev[i]); }
            if floor.is_some() && (0..3).any(|k| (want[k] - raw[k]).abs() > 1e-6 * scale) { differs += 1; }
        }
        // Step path runs the treatment (stays finite).
        s.step(&gpu).unwrap();
        assert!(s.snapshot(&gpu).unwrap().pos.iter().flatten().all(|v| v.is_finite()));
    }
    assert!(differs > 0, "the floors must change some accelerations");
    // Speed guard: one particle above 0.1 c0 is named in the error and in `first_exceed`.
    let prm = WcsphParams { viscosity_pa_s: 0.0, guard_interval_steps: 5, ..WcsphParams::legacy_f64_dummy_wall() };
    let mut s = Solver::from_particles(&gpu, &fluid, &vec![rho0; fluid.len()], &[], &wg, dom, 0.0, &[], rho0, d, prm).unwrap();
    s.gravity = [0.0; 3];
    let mut vel = vec![[0.0; 3]; fluid.len()];
    vel[77] = [6.0, 0.0, 0.0];
    s.set_velocities(&gpu, &vel).unwrap();
    let mut err = None;
    for _ in 0..5 { if let Err(e) = s.step(&gpu) { err = Some(e.to_string()); break; } }
    let e = err.expect("guard trips at the readback");
    assert_eq!(s.first_exceed, Some((77, 1)), "{e}");
    assert!(e.contains("first exceeding particle 77 at step 1"), "{e}");
}
