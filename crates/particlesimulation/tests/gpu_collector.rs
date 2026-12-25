//! GPU tests for the M1-004 collector: the device capture kernel decides exactly like the host mirror
//! `Collector::captures`, a captured particle is removed once (never counted twice), and inside the
//! solver removed particles stop moving while remaining + captured equals the initial count.
//! Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::collector::{Collector, DeviceCollector, MassBalance};
use particlesimulation::neighbours::Domain;
use particlesimulation::wcsph::{Derived, Solver, WallGeometry, WcsphParams};
use particlesimulation::Gpu;

fn opening() -> Collector {
    Collector { centre_m: [0.0; 3], normal: [0.0, 1.0, 0.0], axis_u: [1.0, 0.0, 0.0], half_extents_m: [0.01, 0.01],
                observation_start_s: 0.0, csv_interval_s: 0.001, mass_balance_tolerance_kg: 1e-12 }
}

/// Deterministic pseudo-random numbers in [0, 1) (xorshift64*).
fn rng(seed: &mut u64) -> f64 {
    *seed ^= *seed >> 12; *seed ^= *seed << 25; *seed ^= *seed >> 27;
    (seed.wrapping_mul(0x2545F4914F6CDD1D) >> 11) as f64 / (1u64 << 53) as f64
}

#[test]
fn gpu_capture_matches_host_and_never_counts_twice() {
    let gpu = Gpu::new(0).unwrap();
    let s = &gpu.stream;
    // A tilted opening so every component of the frame matters.
    let c = Collector { centre_m: [0.002, -0.001, 0.003], normal: [0.3, 1.0, -0.2], axis_u: [1.0, 0.0, 0.4], half_extents_m: [0.008, 0.005], ..opening() };
    let f = c.frame().unwrap();
    let n = 50_000usize;
    let mut seed = 0x9E3779B97F4A7C15u64;
    let (mut p0, mut p1) = (Vec::with_capacity(n), Vec::with_capacity(n));
    for _ in 0..n {
        let a: [f64; 3] = std::array::from_fn(|_| (rng(&mut seed) - 0.5) * 0.03);
        let b: [f64; 3] = std::array::from_fn(|k| a[k] + (rng(&mut seed) - 0.5) * 0.004);
        p0.push(a); p1.push(b);
    }
    // Hand-made cases appended: one-step traversal (in), outside the rectangle, wrong direction, short of the plane.
    let fixed = [([0.002, -0.0015, 0.003], [0.002, -0.0005, 0.003], true), ([0.02, -0.0015, 0.003], [0.02, 0.0, 0.003], false),
                 ([0.002, -0.0005, 0.003], [0.002, -0.0015, 0.003], false), ([0.002, -0.0030, 0.003], [0.002, -0.0020, 0.003], false)];
    for (a, b, _) in fixed { p0.push(a); p1.push(b); }
    let n = p0.len();
    let want: Vec<bool> = p0.iter().zip(&p1).map(|(a, b)| c.captures(&f, *a, *b)).collect();
    for (k, (_, _, w)) in fixed.iter().enumerate() { assert_eq!(want[n - 4 + k], *w, "host fixed case {k}"); }
    let expected = want.iter().filter(|&&w| w).count();
    assert!(expected > 100 && expected < n / 2, "fixture must exercise both outcomes: {expected}");

    let mut dc = DeviceCollector::new(&gpu, c.clone(), n as u32, 10.0, 0.01).unwrap();
    let col = |v: &[[f64; 3]], k: usize| -> Vec<f64> { v.iter().map(|p| p[k]).collect() };
    dc.px = s.clone_htod(&col(&p0, 0)).unwrap(); dc.py = s.clone_htod(&col(&p0, 1)).unwrap(); dc.pz = s.clone_htod(&col(&p0, 2)).unwrap();
    let (mut x, mut y, mut z) = (s.clone_htod(&col(&p1, 0)).unwrap(), s.clone_htod(&col(&p1, 1)).unwrap(), s.clone_htod(&col(&p1, 2)).unwrap());
    let ones = vec![1.0f64; n];
    let (mut vx, mut vy, mut vz) = (s.clone_htod(&ones).unwrap(), s.clone_htod(&ones).unwrap(), s.clone_htod(&ones).unwrap());
    let mut removed = s.alloc_zeros::<u32>(n).unwrap();
    dc.capture(&gpu, &mut x, &mut y, &mut z, &mut vx, &mut vy, &mut vz, &mut removed, n as u32).unwrap();
    let flags = s.clone_dtoh(&removed).unwrap();
    let mismatches = (0..n).filter(|&i| (flags[i] != 0) != want[i]).count();
    assert_eq!(mismatches, 0, "device and host capture decisions differ");
    assert_eq!(dc.captured_count(&gpu).unwrap() as usize, expected);
    let (hx, hvx, cap_x) = (s.clone_dtoh(&x).unwrap(), s.clone_dtoh(&vx).unwrap(), s.clone_dtoh(&dc.cap_x).unwrap());
    for i in 0..n {
        if want[i] {
            assert_eq!(hx[i], 10.0 + i as f64 * 0.01, "parked x");
            assert_eq!(hvx[i], 0.0);
            assert_eq!(cap_x[i], p1[i][0]);
        } else {
            assert_eq!(hx[i], p1[i][0]);
            assert_eq!(hvx[i], 1.0);
        }
    }
    // Second pass with the same previous positions: removed particles are skipped, nothing more is counted.
    dc.capture(&gpu, &mut x, &mut y, &mut z, &mut vx, &mut vy, &mut vz, &mut removed, n as u32).unwrap();
    assert_eq!(dc.captured_count(&gpu).unwrap() as usize, expected, "a captured particle was counted twice");
}

#[test]
fn gpu_solver_removes_captured_particles_once_and_balances_mass() {
    let gpu = Gpu::new(0).unwrap();
    // Isolated particles (5 mm apart > support 3 mm), 2 mm below the opening plane y = 0, accelerated
    // towards it along +y by a body force; 4 of 8 cross inside the rectangle |x| <= 10 mm.
    let fluid: Vec<[f64; 3]> = (0..8).map(|k| [-0.0175 + 0.005 * k as f64, -0.002, 0.0]).collect();
    let nf = fluid.len();
    let (dt, steps) = (1e-4, 300u64);
    let prm = WcsphParams { viscosity_pa_s: 0.0, ..WcsphParams::legacy_f64_dummy_wall() };
    let h = 1.5e-3;
    let d = Derived { h_m: h, support_m: 2.0 * h, c0_m_s: 100.0, particle_mass_kg: 1e-6, wall_volume_m3: 1e-9, dt_s: dt,
                      dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: dt, steps, depth_m: 0.0,
                      pressure_scale_pa: 0.0, residual_velocity_threshold_m_s: 0.0 };
    let dom = Domain { min: [-0.05; 3], max: [0.05; 3] };
    let wg = WallGeometry::default();
    let mut s = Solver::from_particles(&gpu, &fluid, &vec![1000.0; nf], &[], &wg, dom, 0.0, &[], 1000.0, d, prm).unwrap();
    s.gravity = [0.0, 100.0, 0.0];
    s.attach_collector(&gpu, opening(), dom.max[0]).unwrap();
    s.collector.as_mut().unwrap().active = true;
    // 0.5 * 100 * t^2 = 2 mm at t = 6.3 ms: all cross the plane by step 64.
    for _ in 0..steps { s.step(&gpu).unwrap(); }
    let dc = s.collector.as_ref().unwrap();
    let captured = dc.captured_count(&gpu).unwrap();
    assert_eq!(captured, 4);
    let flags = s.removed_flags(&gpu).unwrap();
    assert_eq!(flags, vec![0, 0, 1, 1, 1, 1, 0, 0]);
    let snap = s.snapshot(&gpu).unwrap();
    for (i, p) in snap.pos.iter().enumerate() {
        if flags[i] != 0 {
            // Parked and frozen: not advanced by the integrator after capture.
            assert_eq!(p[0], dom.max[0] + 1.0 + i as f64 * 10.0 * 2.0 * h);
            assert_eq!(snap.vel[i], [0.0; 3]);
        } else {
            assert!(p[1] > 0.0 && snap.vel[i][1] > 1.0, "missed particles keep moving: {p:?}");
        }
    }
    let remaining = flags.iter().filter(|&&f| f == 0).count() as u64;
    let bal = MassBalance::new(nf as u64, remaining, captured, 1e-6, 1e-15);
    assert!(bal.pass, "{bal:?}");
}
