//! M1-060: density rate from the velocity after the kick (`density_rate_from_new_velocity`). A small pressure wave in a
//! block periodic along z grows with the old update order and not with the new one, on the host and on the device.
//! The host test needs no device; the others need one (`--features gpu`).

const DP: f64 = 0.004;
const H: f64 = 1.5 * DP;
const C0: f64 = 15.0;
const RHO0: f64 = 1000.0;
const MU: f64 = 1e-3;
const M: f64 = RHO0 * DP * DP * DP;
const DT: f64 = 0.25 * H / (1.1 * C0);
/// Cross-section (free sides) and length (periodic) in spacings.
const N: [usize; 3] = [4, 4, 10];
const LZ: f64 = N[2] as f64 * DP;

#[derive(Clone)]
struct State { pos: Vec<[f64; 3]>, vel: Vec<[f64; 3]>, rho: Vec<f64> }

/// The block at rest, 22.5 Pa above zero on average, with one wave along z on top.
fn block() -> State {
    let mut pos = Vec::new();
    for i in 0..N[0] { for j in 0..N[1] { for k in 0..N[2] { pos.push([i, j, k].map(|q| (q as f64 + 0.5) * DP)); } } }
    let rho = pos.iter().map(|x| RHO0 * (1.0 + 1e-4 * (1.0 + 0.3 * (2.0 * std::f64::consts::PI * x[2] / LZ).cos()))).collect();
    State { vel: vec![[0.0; 3]; pos.len()], pos, rho }
}

/// Host oracle: one step with the limiter on, no walls, no gravity, every pair visited; formulas of kernels/wcsph.cu.
fn host_step(s: &mut State, new_order: bool) {
    use particlesimulation::wcsph::wendland_dw;
    let n = s.pos.len();
    let p: Vec<f64> = s.rho.iter().map(|r| C0 * C0 * (r - RHO0)).collect();
    // Calls f(i, j, e, dW/dr, r) for every pair in reach at the step-start positions.
    let pairs = |f: &mut dyn FnMut(usize, usize, [f64; 3], f64, f64)| {
        for i in 0..n { for j in 0..n {
            let mut d: [f64; 3] = std::array::from_fn(|k| s.pos[j][k] - s.pos[i][k]);
            d[2] -= LZ * (d[2] / LZ).round();
            let r = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
            if i != j && r < 2.0 * H { f(i, j, d.map(|x| x / r), wendland_dw(r, H), r); }
        } }
    };
    let closing = |v: &[[f64; 3]], i: usize, j: usize, e: [f64; 3]| (0..3).map(|k| (v[i][k] - v[j][k]) * e[k]).sum::<f64>();
    let mut acc = vec![[0.0; 3]; n];
    pairs(&mut |i, j, e, dw, r| {
        let (ri, rj, vj) = (s.rho[i], s.rho[j], M / s.rho[j]);
        let du = closing(&s.vel, i, j, e);
        let beta = (3.0 * du.max(0.0) / C0).min(1.0);
        let pstar = (rj * p[i] + ri * p[j]) / (ri + rj) + 0.5 * beta * 0.5 * (ri + rj) * C0 * du;
        for k in 0..3 { acc[i][k] += 2.0 * pstar * vj * dw / ri * e[k] + 2.0 * MU * vj * dw / (r * ri) * (s.vel[i][k] - s.vel[j][k]); }
    });
    let new: Vec<[f64; 3]> = (0..n).map(|i| std::array::from_fn(|k| s.vel[i][k] + DT * acc[i][k])).collect();
    let mut rate = vec![0.0; n];
    let seen = if new_order { &new } else { &s.vel };
    pairs(&mut |i, j, e, dw, _| {
        let (ri, rj) = (s.rho[i], s.rho[j]);
        rate[i] -= ri * M / rj * (closing(seen, i, j, e) - (p[i] - p[j]) / (0.5 * (ri + rj) * C0)) * dw;
    });
    for i in 0..n {
        s.rho[i] += DT * rate[i];
        for k in 0..3 { s.pos[i][k] += DT * new[i][k]; }
        s.pos[i][2] -= LZ * (s.pos[i][2] / LZ).floor();
    }
    s.vel = new;
}

fn largest_pressure(rho: &[f64]) -> f64 { rho.iter().map(|r| (C0 * C0 * (r - RHO0)).abs()).fold(0.0, f64::max) }

/// Largest pressure in steps 1-50 and in steps 151-200 of a run (later the old order trips the speed guard).
fn early_and_late(mut step: impl FnMut() -> Vec<f64>) -> (f64, f64) {
    let p: Vec<f64> = (0..200).map(|_| largest_pressure(&step())).collect();
    let top = |r: std::ops::Range<usize>| p[r].iter().cloned().fold(0.0, f64::max);
    (top(0..50), top(150..200))
}

fn check_growth(what: &str, old: (f64, f64), new: (f64, f64)) {
    eprintln!("{what}: largest pressure, steps 1-50 and 151-200: old order {old:.3?} Pa, new order {new:.3?} Pa");
    assert!(old.1 > 10.0 * old.0, "{what}: the old order must amplify the wave, {old:?}");
    assert!(new.1 < 0.5 * new.0, "{what}: the new order must not, {new:?}");
}

#[test]
fn host_pressure_wave_grows_only_with_the_old_order() {
    let run = |new_order| { let mut s = block(); early_and_late(|| { host_step(&mut s, new_order); s.rho.clone() }) };
    check_growth("host", run(false), run(true));
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::tank_drain::{build_solver, TankDrainCase};
    use particlesimulation::wcsph::*;
    use particlesimulation::Gpu;

    const BOTH: [Precision; 2] = [Precision::F64, Precision::F32];

    fn derived(dt: f64) -> Derived {
        Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: M, wall_volume_m3: DP.powi(3), dt_s: dt, dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 }
    }

    fn solver(gpu: &Gpu, precision: Precision, new_order: bool) -> Solver {
        let s = block();
        let prm = WcsphParams { precision, viscosity_pa_s: MU, riemann_dissipation_limiter: true, damping_time_s: 0.0, density_rate_from_new_velocity: new_order, ..WcsphParams::legacy_f64_dummy_wall() };
        let dom = Domain { min: [-0.02, -0.02, 0.0], max: [0.04, 0.04, LZ] };
        let mut v = Solver::from_particles(gpu, &s.pos, &s.rho, &[], &WallGeometry::default(), dom, LZ, &[], RHO0, derived(DT), prm).unwrap();
        v.gravity = [0.0; 3];
        v
    }

    #[test]
    fn gpu_pressure_wave_grows_only_with_the_old_order() {
        let gpu = Gpu::new(0).unwrap();
        for precision in BOTH {
            let run = |new_order| { let mut v = solver(&gpu, precision, new_order); early_and_late(|| { v.step(&gpu).unwrap(); v.snapshot(&gpu).unwrap().rho }) };
            check_growth(&format!("{precision:?}"), run(false), run(true));
        }
    }

    /// Both orders follow the host oracle for 100 steps.
    #[test]
    fn gpu_steps_follow_the_host_oracle() {
        let gpu = Gpu::new(0).unwrap();
        for precision in BOTH { for new_order in [false, true] {
            let (mut v, mut host) = (solver(&gpu, precision, new_order), block());
            for _ in 0..100 { v.step(&gpu).unwrap(); host_step(&mut host, new_order); }
            let dev = v.snapshot(&gpu).unwrap();
            let speed = host.vel.iter().flatten().fold(0.0, |a: f64, b| a.max(b.abs()));
            let swing = largest_pressure(&host.rho) / (C0 * C0);
            let dv = dev.vel.iter().flatten().zip(host.vel.iter().flatten()).map(|(a, b)| (a - b).abs()).fold(0.0, f64::max) / speed;
            let dr = dev.rho.iter().zip(&host.rho).map(|(a, b)| (a - b).abs()).fold(0.0, f64::max) / swing;
            eprintln!("{precision:?}, new order {new_order}: velocity off by {dv:.2e}, density swing by {dr:.2e}");
            let tol = if precision == Precision::F64 { 1e-8 } else { 1e-2 };
            assert!(dv < tol && dr < tol, "{precision:?}, new order {new_order}: velocity {dv:e}, density {dr:e}");
        } }
    }

    /// One step with the option against the solver without it, for moving walls of two bodies, every ghost velocity rule, both
    /// wall pressures, plain and per-body loads, damping and shifting. Forces, velocities, wall loads and wall pressure are the
    /// old ones; the density rate is the one the old solver finds for the same positions and densities and the new velocities.
    #[test]
    fn gpu_only_the_density_rate_sees_the_new_velocity() {
        let gpu = Gpu::new(0).unwrap();
        let at = |i: i32, j: i32, k: i32| [i, j, k].map(|q| (q as f64 + 0.5) * DP);
        let (mut fluid, mut walls, mut groups) = (Vec::new(), Vec::new(), Vec::new());
        for j in -3..3 { for i in -3..8 { for k in -3..8 {
            if j >= 0 { if (0..5).contains(&i) && (0..5).contains(&k) { fluid.push(at(i, j, k)); } } else { walls.push(at(i, j, k)); groups.push(1 + (i >= 2) as u32); }
        } } }
        let rho: Vec<f64> = (0..fluid.len()).map(|i| RHO0 * (1.0 + 1e-4 * ((i * 7919) % 101) as f64 - 2e-3)).collect();
        let vel: Vec<[f64; 3]> = (0..fluid.len()).map(|i| [0.05, -0.2, 0.1].map(|q| q * (1.0 + 0.01 * ((i * 31) % 17) as f64))).collect();
        let body = |x: f64| RotatingBody { origin_m: [x, 0.0, 0.01], axis: [0.0, 0.6, 0.8], omega_rad_s: 4.0, ramp_s: 0.0 };
        let wg = WallGeometry { groups, normals: vec![[0.0, 1.0, 0.0]; walls.len()], depths: walls.iter().map(|w| -w[1]).collect() };
        let dom = Domain { min: [-0.03; 3], max: [0.06; 3] };
        let one_step = |prm: &WcsphParams, v0: &[[f64; 3]], loads: bool| {
            let mut s = Solver::from_particles(&gpu, &fluid, &rho, &walls, &wg, dom, 0.0, &[body(0.0), body(0.03)], RHO0, derived(DT), prm.clone()).unwrap();
            s.set_velocities(&gpu, v0).unwrap();
            s.record_loads = loads;
            s.step(&gpu).unwrap();
            (s.snapshot(&gpu).unwrap(), s.density_rates(&gpu).unwrap(), s.wall_loads_by_body(&gpu).unwrap())
        };
        for precision in BOTH { for wall_velocity in [WallVelocity::Mirror, WallVelocity::Shepard, WallVelocity::Extrapolated] {
            for wall_pressure in [WallPressure::Pair, WallPressure::Adami] { for shift in [0.0, 2.0] { for loads in [false, true] {
                let off = WcsphParams { precision, wall_velocity, wall_pressure, particle_shifting: shift, riemann_dissipation_limiter: true, density_diffusion_delta: 0.1,
                    damping_time_s: 0.01, speed_guard_fraction: 0.3, ..WcsphParams::legacy_f64_dummy_wall() };
                let on = WcsphParams { density_rate_from_new_velocity: true, ..off.clone() };
                let what = format!("{precision:?}, {wall_velocity:?}, {wall_pressure:?}, shifting {shift}, loads {loads}");
                let (a, rate_a, load_a) = one_step(&off, &vel, loads);
                let (b, rate_b, load_b) = one_step(&on, &vel, loads);
                assert_eq!(a.vel, b.vel, "{what}: the force pass and the damping are unchanged");
                if shift == 0.0 { assert_eq!(a.pos, b.pos, "{what}"); }
                assert_eq!(load_a, load_b, "{what}: wall loads come from the force pass, once");
                assert_eq!(loads, load_a.bodies.iter().all(|l| l.force_n[1] != 0.0), "{what}");
                let want = one_step(&off, &a.vel, false).1;
                let scale = want.iter().fold(0.0, |m: f64, r| m.max(r.abs()));
                let apart = |x: &[f64]| x.iter().zip(&want).map(|(p, q)| (p - q).abs()).fold(0.0, f64::max) / scale;
                let tol = if precision == Precision::F64 { 1e-12 } else { 1e-5 };
                assert!(apart(&rate_a) > 1e-3, "{what}: the two velocities must give different rates, {:e}", apart(&rate_a));
                assert!(apart(&rate_b) < tol, "{what}: density rate off by {:e}", apart(&rate_b));
                for i in 0..rho.len() { assert!((b.rho[i] - rho[i] - DT * rate_b[i]).abs() < 1e-12 * RHO0, "{what}: density of particle {i}"); }
            } } }
        } }
    }

    /// The bundled 55 mL/s tank with the limiter alone: the old order stops at step 931 (M1-054), the new one passes 1000 steps.
    #[test]
    fn gpu_tank_with_limiter_passes_its_first_1000_steps() {
        let gpu = Gpu::new(0).unwrap();
        let text = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../../cases/tank_drain/tank_drain_q55.json")).unwrap();
        let v: serde_json::Value = serde_json::from_str(&text).unwrap();
        let base: TankDrainCase = serde_json::from_value(v["tank_drain"].clone()).unwrap();
        for precision in BOTH {
            let run = |new_order| -> Result<(), String> {
                let mut c = base.clone();
                c.wcsph = WcsphParams { precision, riemann_dissipation_limiter: true, density_rate_from_new_velocity: new_order, ..c.wcsph.clone() };
                let mut s = build_solver(&gpu, &c).unwrap().0;
                for _ in 0..1000 { s.force_guard = true; s.step(&gpu).map_err(|e| e.to_string())?; }
                Ok(())
            };
            let old = run(false).expect_err("the old order stops");
            assert!(old.contains("at step 931"), "{precision:?}: {old}");
            assert_eq!(run(true), Ok(()), "{precision:?}: the new order");
        }
    }
}
