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
    let prm = WcsphParams { end_time_s: 0.05, damping_end_s: 0.05, ..Default::default() };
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
    let prm = WcsphParams { damping_time_s: 0.0, hydrostatic_init: false, ..Default::default() };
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
    let prm = WcsphParams { particle_shifting: 2.0, ..Default::default() };
    let gpu = Gpu::new(0).unwrap();
    let dom = particlesimulation::neighbours::Domain { min: [-0.02; 3], max: [0.06; 3] };
    let wg = WallGeometry::default();
    let rho = vec![rho0; fluid.len()];
    let mut s = Solver::from_particles(&gpu, &fluid, &rho, &[], &wg, dom, 0.0, None, rho0, d, prm).unwrap();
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
