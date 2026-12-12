//! M1-053: factor of the Riemann dissipation limiter (`riemann_dissipation_factor`). Device accelerations against the host rule
//! for several factors, both precisions and the plain and per-body kernels. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::kinematics::RotatingBody;
use particlesimulation::neighbours::Domain;
use particlesimulation::wcsph::*;
use particlesimulation::Gpu;

const DP: f64 = 0.005;
const H: f64 = 1.5 * DP;
const C0: f64 = 50.0;
const RHO0: f64 = 1000.0;
const N: i32 = 6;

/// Fluid block on a resting floor whose halves are wall groups 1 and 2 (the per-body kernel needs two bodies).
struct Setup { fluid: Vec<[f64; 3]>, vel: Vec<[f64; 3]>, walls: Vec<[f64; 3]>, groups: Vec<u32> }

fn setup() -> Setup {
    let at = |i: i32, j: i32, k: i32| [(i as f64 + 0.5) * DP, (j as f64 + 0.5) * DP, (k as f64 + 0.5) * DP];
    let fluid: Vec<_> = (0..N).flat_map(|i| (0..N).flat_map(move |j| (0..N).map(move |k| at(i, j, k)))).collect();
    // Scattered velocities up to 9 m/s per component: pairs below and above the cap of every factor used here.
    let vel = (0..fluid.len()).map(|i| std::array::from_fn(|k| 9.0 * (12.9898 * i as f64 + 78.233 * k as f64).sin())).collect();
    let (mut walls, mut groups) = (Vec::new(), Vec::new());
    for half in 0..2 { for i in -3..N + 3 { if (i >= N / 2) as i32 != half { continue; } for j in 1..=3 { for k in -3..N + 3 {
        walls.push(at(i, -j, k));
        groups.push(half as u32 + 1);
    } } } }
    Setup { fluid, vel, walls, groups }
}

/// Accelerations and density rates of one launch. Density rho0, no gravity, no viscosity: only the dissipation accelerates.
fn rates(gpu: &Gpu, s: &Setup, limiter: bool, factor: Option<f64>, precision: Precision, by_body: bool) -> (Vec<[f64; 3]>, Vec<f64>) {
    let nw = s.walls.len();
    let dt = 1e-9;
    let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: RHO0 * DP.powi(3), wall_volume_m3: DP.powi(3), dt_s: dt,
        dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 10, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
    let wg = WallGeometry { groups: s.groups.clone(), normals: vec![[0.0, 1.0, 0.0]; nw], depths: s.walls.iter().map(|w| -w[1]).collect() };
    let dom = Domain { min: [-0.03; 3], max: [0.06; 3] };
    let body = |x: f64| RotatingBody { origin_m: [x, 0.0, 0.01], axis: [0.0, 0.0, 1.0], omega_rad_s: 0.0, ramp_s: 0.0 };
    let prm = WcsphParams { riemann_dissipation_limiter: limiter, riemann_dissipation_factor: factor, precision, viscosity_pa_s: 0.0, ..Default::default() };
    let mut v = Solver::from_particles(gpu, &s.fluid, &vec![RHO0; s.fluid.len()], &s.walls, &wg, dom, 0.0, &[body(0.0), body(0.03)], RHO0, d, prm).unwrap();
    v.gravity = [0.0; 3];
    v.set_velocities(gpu, &s.vel).unwrap();
    v.record_loads = by_body;
    let a = v.rates_preview(gpu).unwrap();
    (a, v.density_rates(gpu).unwrap())
}

/// Host accelerations: a_i = sum_j beta c0 du V_j dW e (rho_i = rho_j = rho0). Also the pairs at and below the cap.
fn host(s: &Setup, factor: Option<f64>) -> (Vec<[f64; 3]>, usize, usize) {
    let (mut capped, mut free) = (0, 0);
    let a = s.fluid.iter().zip(&s.vel).map(|(p, u)| {
        let mut a = [0.0; 3];
        let ghosts = s.walls.iter().map(|w| (w, ghost_velocity(*u, [0.0; 3])));
        for (q, uj) in s.fluid.iter().zip(s.vel.iter().copied()).chain(ghosts) {
            let d: [f64; 3] = std::array::from_fn(|k| q[k] - p[k]);
            let r = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
            if r <= 1e-12 * H || r >= 2.0 * H { continue; }
            let du = (0..3).map(|k| (u[k] - uj[k]) * d[k] / r).sum::<f64>();
            let beta = riemann_dissipation_beta(factor, du, C0);
            if beta >= 1.0 { capped += 1 } else if beta > 0.0 { free += 1 }
            let f = beta * C0 * du * DP.powi(3) * wendland_dw(r, H);
            for k in 0..3 { a[k] += f * d[k] / r; }
        }
        a
    }).collect();
    (a, capped, free)
}

#[test]
fn gpu_dissipation_factor_matches_host_rule() {
    let gpu = Gpu::new(0).unwrap();
    let s = setup();
    for precision in [Precision::F64, Precision::F32] {
        for by_body in [false, true] {
            let what = format!("{precision:?}, per body {by_body}");
            let (base, dens) = rates(&gpu, &s, true, None, precision, by_body);
            assert_eq!(rates(&gpu, &s, true, Some(3.0), precision, by_body), (base.clone(), dens.clone()), "{what}: 3 is the default");
            for (limiter, set, factor) in [(true, None, Some(3.0)), (true, Some(1.5), Some(1.5)), (true, Some(6.0), Some(6.0)), (false, None, None)] {
                let (dev, rate) = rates(&gpu, &s, limiter, set, precision, by_body);
                let (want, capped, free) = host(&s, factor);
                assert!(factor.is_none() || free > 1000, "{what}, {factor:?}: {free} pairs below the cap");
                assert!(factor != Some(6.0) || capped > 100, "{what}: {capped} pairs at the cap");
                let scale = want.iter().flatten().fold(0.0f64, |m, v| m.max(v.abs()));
                let tol = if precision == Precision::F64 { 1e-11 } else { 1e-5 };
                for i in 0..want.len() { for k in 0..3 {
                    assert!((dev[i][k] - want[i][k]).abs() <= tol * scale, "{what}, factor {factor:?}, particle {i}: device {:?} host {:?}", dev[i], want[i]);
                } }
                assert_eq!(rate, dens, "{what}, factor {factor:?}: the density rate does not depend on it");
            }
        }
    }
}
