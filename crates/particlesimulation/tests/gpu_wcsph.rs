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
