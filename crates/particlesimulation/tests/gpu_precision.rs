//! GPU tests for the M1-007 performance controls: FP32 particle maths and the guard readback interval.
#![cfg(feature = "gpu")]
use particlesimulation::wcsph::*;
use particlesimulation::*;

fn hydro() -> TankCase {
    serde_json::from_str(include_str!("../../../cases/hydrostatic/tank_h40.json")).unwrap()
}

fn run(prm: WcsphParams, steps: u64) -> (Vec<f64>, Snapshot) {
    let c = hydro();
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let mut s = Solver::new(&gpu, &c, &plan, prm).unwrap();
    let u: Vec<f64> = (0..steps).map(|_| s.step(&gpu).unwrap()).collect();
    (u, s.snapshot(&gpu).unwrap())
}

/// A guard interval only changes when max |u| is read: the state is bit-identical, and each readback
/// returns the maximum of the per-step values since the previous one.
#[test]
fn gpu_guard_interval_keeps_state_and_reports_interval_max() {
    let base = WcsphParams { damping_time_s: 0.0, ..WcsphParams::legacy_f64_dummy_wall() };
    let (u1, s1) = run(base.clone(), 40);
    let (u5, s5) = run(WcsphParams { guard_interval_steps: 5, ..base }, 40);
    assert_eq!(s1.pos, s5.pos);
    assert_eq!(s1.rho, s5.rho);
    for k in (4..40).step_by(5) {
        let want = u1[k - 4..=k].iter().cloned().fold(0.0, f64::max);
        assert_eq!(u5[k], want, "readback at step {}", k + 1);
    }
    // Between readbacks the last read value is returned.
    assert_eq!(u5[6], u5[4]);
}

/// FP32 particle maths follows the FP64 path closely over 200 steps of the hydrostatic tank
/// (relaxation on, as in the regression): density within 1e-5 relative, positions within 1e-3 dp.
#[test]
fn gpu_f32_rates_follow_f64() {
    let c = hydro();
    let base = WcsphParams::legacy_f64_dummy_wall();
    let (_, a) = run(base.clone(), 200);
    let (_, b) = run(WcsphParams { precision: Precision::F32, ..base }, 200);
    let drho = a.rho.iter().zip(&b.rho).map(|(x, y)| ((x - y) / x).abs()).fold(0.0, f64::max);
    let dpos = a.pos.iter().zip(&b.pos).map(|(x, y)| (0..3).map(|k| (x[k] - y[k]).abs()).fold(0.0, f64::max)).fold(0.0, f64::max);
    eprintln!("f32 vs f64 after 200 steps: max rel density {drho:.3e}, max position {dpos:.3e} m");
    assert!(drho < 1e-5, "{drho}");
    assert!(dpos < 1e-3 * c.spacing_m, "{dpos}");
    assert_ne!(a.rho, b.rho, "the f32 kernel must actually run");
}

/// M1-010: with a guard interval N > 1, an overflow in the initial neighbour build is raised by the
/// constructor, before any step runs on truncated lists.
#[test]
fn gpu_initial_build_overflow_raised_before_first_step() {
    let c = hydro();
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let prm = WcsphParams { max_neighbours: 3, guard_interval_steps: 50, ..WcsphParams::legacy_f64_dummy_wall() };
    match Solver::new(&gpu, &c, &plan, prm) {
        Err(e) => assert!(e.to_string().contains("above max_neighbours = 3"), "unexpected error: {e}"),
        Ok(_) => panic!("initial-build overflow not raised before the first step"),
    }
}
