//! M1-047: density rate at walls. With `wall_density_prescribed_velocity` a particle moving towards a wall gains density at
//! the rate its spacing to the wall particles closes, for resting and moving walls, every ghost velocity rule, both
//! precisions and the plain and per-body kernels. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::kinematics::RotatingBody;
use particlesimulation::neighbours::Domain;
use particlesimulation::wcsph::*;
use particlesimulation::Gpu;

const DP: f64 = 0.005;
const H: f64 = 1.5 * DP;
const C0: f64 = 50.0;
const RHO0: f64 = 1000.0;
const OMEGA: f64 = 4.0;
const N: i32 = 6;
/// Start of the one step: an impulsively started body still rests at t = 0, so a step from 0 would only test resting walls.
const T: f64 = 1e-12;

struct Setup { fluid: Vec<[f64; 3]>, walls: Vec<[f64; 3]>, groups: Vec<u32>, rho: Vec<f64>, vel: Vec<[f64; 3]>, bodies: Vec<RotatingBody> }

/// A fluid sheet one particle thick, half a spacing above a floor (y < 0). All fluid has ONE velocity, so fluid pairs add
/// nothing to the plain continuity sum and equal densities leave no pressure jump: the whole rate is the wall's. Floor
/// halves x < and > the middle are groups 1 and 2 when moving (rotation about y through different axes), 0 at rest.
fn setup(moving: bool) -> Setup {
    let at = |i: i32, j: f64, k: i32| [(i as f64 + 0.5) * DP, j * DP, (k as f64 + 0.5) * DP];
    let fluid: Vec<_> = (0..N).flat_map(|i| (0..N).map(move |k| at(i, 0.5, k))).collect();
    let mut walls = Vec::new();
    let mut groups = Vec::new();
    for half in 0..2 { for i in -3..N + 3 { if (i >= N / 2) as i32 != half { continue; } for j in 1..=3 { for k in -3..N + 3 {
        walls.push(at(i, 0.5 - j as f64, k));
        groups.push(if moving { half as u32 + 1 } else { 0 });
    } } } }
    // Axes tilted in x-z, so the walls also move up and down (a wall velocity with a normal part).
    let body = |x: f64| RotatingBody { origin_m: [x, 0.0, 0.01], axis: [0.0, 0.6, 0.8], omega_rad_s: OMEGA, ramp_s: 0.0 };
    let n = fluid.len();
    Setup { fluid, walls, groups, rho: vec![RHO0 + 2.0; n], vel: vec![[0.3, -1.0, 0.2]; n], bodies: if moving { vec![body(0.0), body(0.03)] } else { vec![] } }
}

/// Density rates of one launch: (rates, wall positions, wall velocities, accelerations).
fn rates(gpu: &Gpu, s: &Setup, prm: WcsphParams, by_body: bool) -> (Vec<f64>, Vec<[f64; 3]>) {
    let nw = s.walls.len();
    let dt = 1e-9; // the step that sets the wall velocities must not move anything
    let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: RHO0 * DP.powi(3), wall_volume_m3: DP.powi(3), dt_s: dt,
        dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 10, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
    let wg = WallGeometry { groups: s.groups.clone(), normals: vec![[0.0, 1.0, 0.0]; nw], depths: s.walls.iter().map(|w| -w[1]).collect() };
    let dom = Domain { min: [-0.03; 3], max: [0.06; 3] };
    let mut v = Solver::from_particles(gpu, &s.fluid, &s.rho, &s.walls, &wg, dom, 0.0, &s.bodies, RHO0, d, prm).unwrap();
    v.gravity = [0.0; 3];
    v.set_velocities(gpu, &s.vel).unwrap();
    v.record_loads = by_body;
    v.time_s = T;
    v.step(gpu).unwrap();
    let acc: Vec<[f64; 3]> = v.snapshot(gpu).unwrap().vel.iter().zip(&s.vel).map(|(a, b)| std::array::from_fn(|k| (a[k] - b[k]) / dt)).collect();
    (v.density_rates(gpu).unwrap(), acc)
}

fn wall_velocity(s: &Setup, j: usize) -> [f64; 3] {
    let g = s.groups[j] as usize;
    if g == 0 { return [0.0; 3]; }
    let (b, p) = (&s.bodies[g - 1], s.walls[j]);
    let w = b.angular_velocity(T);
    let r: [f64; 3] = std::array::from_fn(|k| p[k] - b.origin_m[k]);
    [w[1] * r[2] - w[2] * r[1], w[2] * r[0] - w[0] * r[2], w[0] * r[1] - w[1] * r[0]]
}

/// The ghost velocity of the forces, by the host rules.
fn ghost(s: &Setup, rule: WallVelocity, i: usize, j: usize) -> [f64; 3] {
    let vw = wall_velocity(s, j);
    match rule {
        WallVelocity::Mirror => ghost_velocity(s.vel[i], vw),
        WallVelocity::Shepard => shepard_ghost_velocity(&s.fluid.iter().zip(&s.vel).map(|(p, u)| {
            let w = s.walls[j];
            (wendland(((p[0] - w[0]).powi(2) + (p[1] - w[1]).powi(2) + (p[2] - w[2]).powi(2)).sqrt(), H), *u)
        }).collect::<Vec<_>>(), vw),
        WallVelocity::Extrapolated => extrapolated_ghost_velocity(s.vel[i], vw, s.fluid[i], s.walls[j], [0.0, 1.0, 0.0], -s.walls[j][1], 0.5 * DP),
        WallVelocity::MirrorPoint => unreachable!("only with scheme_profile: gpu_mirror_point.rs"),
    }
}

/// Rate at which the wall part of the kernel sum V_w sum_w W grows, by a central difference of the moving positions, times rho.
fn closing(s: &Setup, i: usize) -> f64 {
    let e = 1e-7;
    let sum = |t: f64| -> f64 { s.walls.iter().enumerate().map(|(j, w)| {
        let vw = wall_velocity(s, j);
        let q: [f64; 3] = std::array::from_fn(|k| w[k] + t * vw[k] - s.fluid[i][k] - t * s.vel[i][k]);
        wendland((q[0] * q[0] + q[1] * q[1] + q[2] * q[2]).sqrt(), H) * DP.powi(3)
    }).sum() };
    s.rho[i] * (sum(e) - sum(-e)) / (2.0 * e)
}

#[test]
fn gpu_density_at_walls_rises_as_the_spacing_closes() {
    let gpu = Gpu::new(0).unwrap();
    for moving in [false, true] {
        let s = setup(moving);
        let fastest = (0..s.walls.len()).map(|j| wall_velocity(&s, j)[1].abs()).fold(0.0, f64::max);
        assert!(if moving { fastest > 0.03 } else { fastest == 0.0 }, "moving {moving}: normal wall speed {fastest}");
        for rule in [WallVelocity::Mirror, WallVelocity::Shepard, WallVelocity::Extrapolated] {
            for wall_pressure in [WallPressure::Pair, WallPressure::Adami] {
                for precision in [Precision::F64, Precision::F32] {
                    for by_body in [false, true] {
                        if by_body && !moving { continue; } // the per-body kernel needs two bodies
                        let on = WcsphParams { wall_velocity: rule, wall_pressure, precision, wall_density_prescribed_velocity: true, ..Default::default() };
                        let off = WcsphParams { wall_density_prescribed_velocity: false, ..on.clone() };
                        let tol = if precision == Precision::F64 { 1e-6 } else { 1e-5 };
                        let what = format!("moving {moving}, {rule:?}, {wall_pressure:?}, {precision:?}, per body {by_body}");
                        let ((r_on, a_on), (r_off, a_off)) = (rates(&gpu, &s, on, by_body), rates(&gpu, &s, off, by_body));
                        assert_eq!(a_on, a_off, "{what}: the forces keep the ghost velocity");
                        let scale = (0..s.fluid.len()).map(|i| closing(&s, i).abs()).fold(0.0, f64::max);
                        assert!(scale > 1e4, "{what}: the wall must matter ({scale})");
                        for i in 0..s.fluid.len() {
                            let want = closing(&s, i);
                            assert!((r_on[i] - want).abs() < tol * scale, "{what}: particle {i} gains {} kg/m3/s, the spacing closes at {want}", r_on[i]);
                            // Both settings against the host rule, pair by pair (equal pressures on both sides: no jump).
                            for (on, got) in [(true, r_on[i]), (false, r_off[i])] {
                                let host: f64 = (0..s.walls.len()).map(|j| {
                                    let uw = wall_density_velocity(on, wall_velocity(&s, j), ghost(&s, rule, i, j));
                                    // Adami: rho_w = rho0 + p_w / c0^2 = rho_i here, up to rounding.
                                    wall_pair_density_rate(s.rho[i], s.vel[i], uw, std::array::from_fn(|k| s.walls[j][k] - s.fluid[i][k]), DP.powi(3), H, C0, 0.0)
                                }).sum();
                                assert!((got - host).abs() < tol * scale, "{what}, option {on}: particle {i} device {got} host {host}");
                            }
                        }
                    }
                }
            }
        }
    }
}

/// The pressure jump of u* stays: fluid in suction against a wall floored at 0 gains the same jump part with both settings,
/// and fluid at rest at a resting wall has the same rate with both.
#[test]
fn gpu_pressure_jump_stays_and_rest_is_unchanged() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F64, Precision::F32] {
        let mut s = setup(false);
        s.rho = vec![RHO0 - 1.0; s.fluid.len()]; // p = -2500 Pa, wall floored at 0
        let prm = |on| WcsphParams { precision, wall_pressure_non_negative: true, wall_density_prescribed_velocity: on, ..Default::default() };
        let jump = (s.rho[0] - RHO0) * C0 * C0;
        let moving = rates(&gpu, &s, prm(true), false).0;
        let host: f64 = s.walls.iter().map(|w| wall_pair_density_rate(s.rho[0], s.vel[0], [0.0; 3], std::array::from_fn(|k| w[k] - s.fluid[0][k]), DP.powi(3), H, C0, jump)).sum();
        assert!((moving[0] - host).abs() < 1e-5 * host.abs(), "device {} host {host}", moving[0]);
        s.vel = vec![[0.0; 3]; s.fluid.len()];
        let (on, off) = (rates(&gpu, &s, prm(true), false).0, rates(&gpu, &s, prm(false), false).0);
        assert!(on.iter().all(|r| r.abs() > 1.0), "the jump acts");
        assert_eq!(on, off);
    }
}

/// Fluid at several heights below and at its normal place, shifted along the wall, with normal velocities of both signs, some
/// smaller than those of the turning walls: pairs inside and outside one spacing, closing and opening.
fn near_setup(moving: bool) -> Setup {
    let mut s = setup(moving);
    for (i, (p, u)) in s.fluid.iter_mut().zip(&mut s.vel).enumerate() {
        p[0] += 0.2 * DP;
        p[1] = [0.5, 0.3, 0.15, 0.05][i % 4] * DP;
        *u = [0.05, [-1.0, 0.6, -0.004, 0.004, -0.2][i % 5], -0.04];
    }
    s
}

/// M1-055: with a distance set, a closing pair within it gains density by the old rule and every other wall pair by the M1-047
/// rule. Fluid pairs are the same with and without it, so the difference of the two device rates is that of the host rule.
#[test]
fn gpu_closing_pairs_near_the_wall_keep_the_ghost_velocity() {
    let gpu = Gpu::new(0).unwrap();
    for moving in [false, true] {
        let s = near_setup(moving);
        for rule in [WallVelocity::Mirror, WallVelocity::Shepard, WallVelocity::Extrapolated] {
            for (precision, tol) in [(Precision::F64, 1e-9), (Precision::F32, 1e-5)] {
                for by_body in [false, true] {
                    if by_body && !moving { continue; }
                    for spacings in [1.0, 1.25] {
                        let base = WcsphParams { wall_velocity: rule, precision, wall_density_prescribed_velocity: true, ..Default::default() };
                        let near = WcsphParams { wall_density_ghost_within_spacings: spacings, ..base.clone() };
                        let what = format!("moving {moving}, {rule:?}, {precision:?}, per body {by_body}, within {spacings}");
                        let ((r0, a0), (r1, a1)) = (rates(&gpu, &s, base, by_body), rates(&gpu, &s, near, by_body));
                        assert_eq!(a0, a1, "{what}: the forces do not change");
                        let scale = r0.iter().fold(0.0f64, |m, r| m.max(r.abs()));
                        let (mut inside, mut opening, mut by_wall_speed) = (0, 0, 0);
                        for i in 0..s.fluid.len() {
                            let host: f64 = (0..s.walls.len()).map(|j| {
                                let d: [f64; 3] = std::array::from_fn(|k| s.walls[j][k] - s.fluid[i][k]);
                                let (vw, g) = (wall_velocity(&s, j), ghost(&s, rule, i, j));
                                let un = |u: [f64; 3]| (0..3).map(|k| u[k] * d[k]).sum::<f64>();
                                if d.iter().map(|x| x * x).sum::<f64>().sqrt() < spacings * DP {
                                    if un(s.vel[i]) > un(vw) { inside += 1; } else { opening += 1; }
                                    if (un(s.vel[i]) > un(vw)) != (un(s.vel[i]) > 0.0) { by_wall_speed += 1; }
                                }
                                let rate = |near| wall_pair_density_rate(s.rho[i], s.vel[i], wall_density_velocity_near(true, near, s.vel[i], vw, g, d), d, DP.powi(3), H, C0, 0.0);
                                rate(spacings * DP) - rate(0.0)
                            }).sum();
                            assert!((r1[i] - r0[i] - host).abs() < tol * scale, "{what}: particle {i} gains {} kg/m3/s more, the host rule says {host}", r1[i] - r0[i]);
                        }
                        assert!(inside > 5 && opening > 5 && (by_wall_speed > 0) == moving, "{what}: {inside} closing, {opening} opening, {by_wall_speed} decided by the wall's speed");
                    }
                }
            }
        }
    }
}
