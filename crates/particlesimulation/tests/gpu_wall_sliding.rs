//! M1-056: with `wall_dissipation_normal_only` a wall that slides past the liquid neither pushes nor drags it by the dissipation
//! part of p*, and motion along the normal gives the same force as before. Flat and turning walls, every ghost velocity rule,
//! both precisions, plain and per-body kernels. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::kinematics::RotatingBody;
use particlesimulation::neighbours::Domain;
use particlesimulation::wcsph::*;
use particlesimulation::{Gpu, TankCase};

const DP: f64 = 0.005;
const H: f64 = 1.5 * DP;
const C0: f64 = 50.0;
const RHO0: f64 = 1000.0;
const N: i32 = 6;
const UP: [f64; 3] = [0.0, 1.0, 0.0];
/// Just after the start: at t = 0 itself a body still stands (RotatingBody::omega).
const T0: f64 = 1e-12;

struct Setup { fluid: Vec<[f64; 3]>, walls: Vec<[f64; 3]>, normals: Vec<[f64; 3]>, groups: Vec<u32>, vel: [f64; 3], bodies: Vec<RotatingBody> }

/// A liquid sheet half a spacing above a floor (y < 0). One velocity and no pressure, so without viscosity the only force is the
/// wall's dissipation term. Floor halves are groups 1 and 2, turning about `axis` (none: the floor stands still).
fn floor(vel: [f64; 3], axis: Option<[f64; 3]>) -> Setup {
    let at = |i: i32, j: f64, k: i32| [(i as f64 + 0.5) * DP, j * DP, (k as f64 + 0.5) * DP];
    let fluid = (0..N).flat_map(|i| (0..N).map(move |k| at(i, 0.5, k))).collect();
    let (mut walls, mut groups) = (Vec::new(), Vec::new());
    for half in 0..2 { for i in -3..N + 3 { if (i >= N / 2) as i32 != half { continue; } for j in 1..=3 { for k in -3..N + 3 {
        walls.push(at(i, 0.5 - j as f64, k));
        groups.push(if axis.is_some() { half as u32 + 1 } else { 0 });
    } } } }
    let body = |axis, x: f64| RotatingBody { origin_m: [x, 0.0, -0.2], axis, omega_rad_s: 8.0, ramp_s: 0.0 };
    Setup { fluid, normals: vec![UP; walls.len()], walls, groups, vel, bodies: axis.map_or(vec![], |a| vec![body(a, 0.0), body(a, 0.03)]) }
}

/// Accelerations of one step that starts at `t0` (the step that sets the wall velocities must not move anything).
fn acceleration(gpu: &Gpu, s: &Setup, prm: WcsphParams, by_body: bool, t0: f64) -> Vec<[f64; 3]> {
    let dt = 1e-9;
    let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: RHO0 * DP.powi(3), wall_volume_m3: DP.powi(3), dt_s: dt,
        dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 10, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
    let wg = WallGeometry { groups: s.groups.clone(), normals: s.normals.clone(), depths: s.walls.iter().map(|w| (-w[1]).max(0.0)).collect() };
    let mut v = Solver::from_particles(gpu, &s.fluid, &vec![RHO0; s.fluid.len()], &s.walls, &wg, Domain { min: [-0.06; 3], max: [0.07; 3] }, 0.0, &s.bodies, RHO0, d, prm).unwrap();
    v.gravity = [0.0; 3];
    v.time_s = t0;
    v.set_velocities(gpu, &vec![s.vel; s.fluid.len()]).unwrap();
    v.record_loads = by_body;
    v.step(gpu).unwrap();
    v.snapshot(gpu).unwrap().vel.iter().map(|a| std::array::from_fn(|k| (a[k] - s.vel[k]) / dt)).collect()
}

fn prm(on: bool, precision: Precision) -> WcsphParams {
    WcsphParams { viscosity_pa_s: 0.0, damping_time_s: 0.0, riemann_dissipation_limiter: true, wall_dissipation_normal_only: on, precision, ..WcsphParams::legacy_f64_dummy_wall() }
}
fn largest(a: &[[f64; 3]]) -> f64 { a.iter().flatten().fold(0.0, |m, v| m.max(v.abs())) }
fn apart(a: &[[f64; 3]], b: &[[f64; 3]]) -> f64 { a.iter().flatten().zip(b.iter().flatten()).fold(0.0, |m, (x, y)| m.max((x - y).abs())) }

#[test]
fn gpu_sliding_wall_neither_pushes_nor_drags_by_dissipation() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F64, Precision::F32] {
        // The oil slides over a wall at rest; the wall slides under oil at rest (turning about its normal, two bodies).
        for (s, by_body) in [(floor([1.5, 0.0, -0.7], None), false), (floor([0.0; 3], Some(UP)), false), (floor([0.0; 3], Some(UP)), true)] {
            let (off, on) = (acceleration(&gpu, &s, prm(false, precision), by_body, T0), acceleration(&gpu, &s, prm(true, precision), by_body, T0));
            assert!(off.iter().all(|a| a[1] > 50.0), "today the sliding wall pushes: {:?}", off[0]);
            assert!(largest(&on) < 1e-5 * largest(&off), "{precision:?}, per body {by_body}: left {} of {}", largest(&on), largest(&off));
            // The viscous term is untouched: with viscosity the rest is a drag only, as large as the pair sum gives.
            let mu = WcsphParams { viscosity_pa_s: 0.1, ..prm(true, precision) };
            let drag = acceleration(&gpu, &s, mu, by_body, T0);
            assert!(drag.iter().all(|a| a[1].abs() < 1e-5 * largest(&drag)) && largest(&drag) > 1.0, "{:?}", drag[0]);
        }
    }
}

#[test]
fn gpu_motion_along_the_normal_is_as_before() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F64, Precision::F32] {
        for v in [-1.0, 1.0] {
            let s = floor([0.0, v, 0.0], None);
            let (off, on) = (acceleration(&gpu, &s, prm(false, precision), false, T0), acceleration(&gpu, &s, prm(true, precision), false, T0));
            assert!(apart(&on, &off) <= 1e-5 * largest(&off), "v {v}: {:?} {:?}", on[0], off[0]);
            assert_eq!(largest(&off) > 0.0, v < 0.0, "the limiter acts on approach only");
        }
    }
}

#[test]
fn gpu_wall_dissipation_matches_host_rule() {
    let gpu = Gpu::new(0).unwrap();
    // Oil moving obliquely, the floor halves tilting: velocities along and across the normal.
    let s = floor([0.3, -1.0, 0.2], Some([0.0, 0.6, 0.8]));
    let wall_velocity = |j: usize| -> [f64; 3] {
        let (b, p) = (&s.bodies[s.groups[j] as usize - 1], s.walls[j]);
        let (w, r) = (b.angular_velocity(T0), [p[0] - b.origin_m[0], p[1] - b.origin_m[1], p[2] - b.origin_m[2]]);
        [w[1] * r[2] - w[2] * r[1], w[2] * r[0] - w[0] * r[2], w[0] * r[1] - w[1] * r[0]]
    };
    for rule in [WallVelocity::Mirror, WallVelocity::Shepard, WallVelocity::Extrapolated] {
        for on in [false, true] {
            let host: Vec<[f64; 3]> = s.fluid.iter().map(|p| (0..s.walls.len()).fold([0.0; 3], |a, j| {
                let d: [f64; 3] = std::array::from_fn(|k| s.walls[j][k] - p[k]);
                let r = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
                let vw = wall_velocity(j);
                // One velocity everywhere: the Shepard mean is the particle's own velocity (a wall without liquid near it is out of reach).
                let ghost = if rule == WallVelocity::Extrapolated { extrapolated_ghost_velocity(s.vel, vw, *p, s.walls[j], UP, -s.walls[j][1], 0.5 * DP) } else { ghost_velocity(s.vel, vw) };
                let du = wall_approach_speed(on.then_some(UP), s.vel, ghost, d.map(|v| v / r));
                let f = wall_dissipation_acceleration(du, d, DP.powi(3), H, C0);
                std::array::from_fn(|k| a[k] + f[k])
            })).collect();
            for precision in [Precision::F64, Precision::F32] { for by_body in [false, true] {
                let dev = acceleration(&gpu, &s, WcsphParams { wall_velocity: rule, ..prm(on, precision) }, by_body, T0);
                let tol = if precision == Precision::F64 { 1e-8 } else { 1e-5 };
                assert!(largest(&host) > 100.0 && apart(&dev, &host) < tol * largest(&host), "{rule:?}, option {on}, {precision:?}, per body {by_body}: {:?} {:?}", dev[0], host[0]);
            } }
        }
    }
}

/// The normals turn with the body: after a turn of 1 rad a cylinder still only slides past oil at rest.
#[test]
fn gpu_normals_turn_with_the_body() {
    let gpu = Gpu::new(0).unwrap();
    let ring = |r: f64, n: i32| (0..n).flat_map(move |i| (-3..4).map(move |k| { let a = i as f64 / n as f64 * std::f64::consts::TAU; [r * a.cos(), r * a.sin(), k as f64 * DP] }));
    let walls: Vec<[f64; 3]> = [0.5, 1.5, 2.5].iter().flat_map(|q| ring(0.03 - q * DP, 36)).collect();
    let normals = walls.iter().map(|p| { let r = p[0].hypot(p[1]); [p[0] / r, p[1] / r, 0.0] }).collect();
    let s = Setup { fluid: (0..40).map(|i| { let a = i as f64 / 40.0 * std::f64::consts::TAU; [(0.03 + 0.5 * DP) * a.cos(), (0.03 + 0.5 * DP) * a.sin(), 0.0] }).collect(), groups: vec![1; walls.len()],
        walls, normals, vel: [0.0; 3], bodies: vec![RotatingBody { origin_m: [0.0; 3], axis: [0.0, 0.0, 1.0], omega_rad_s: 50.0, ramp_s: 0.0 }] };
    for precision in [Precision::F64, Precision::F32] {
        let (off, on) = (acceleration(&gpu, &s, prm(false, precision), false, 0.02), acceleration(&gpu, &s, prm(true, precision), false, 0.02));
        assert!(largest(&off) > 50.0 && largest(&on) < 1e-5 * largest(&off), "{precision:?}: left {} of {}", largest(&on), largest(&off));
    }
}

/// Cases without wall normals refuse the option; a missing limiter is refused too.
#[test]
fn gpu_option_is_refused_without_normals() {
    let gpu = Gpu::new(0).unwrap();
    let c: TankCase = serde_json::from_str(include_str!("../../../cases/tank/tank.json")).unwrap();
    let e = Solver::new(&gpu, &c, &c.plan().unwrap(), WcsphParams { damping_time_s: 0.05, viscosity_pa_s: 1e-3, ..prm(true, Precision::F64) }).err().unwrap().to_string();
    assert!(e.contains("unit normal at every wall particle"), "{e}");
    let e = Solver::new(&gpu, &c, &c.plan().unwrap(), WcsphParams { wall_dissipation_normal_only: true, ..WcsphParams::legacy_f64_dummy_wall() }).err().unwrap().to_string();
    assert!(e.contains("needs riemann_dissipation_limiter"), "{e}");
}
