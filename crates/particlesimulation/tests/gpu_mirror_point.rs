//! M1-074: the DualSPHysics-like profile on the device follows the host rules: wall density and velocity from the mirror point (fixed and turning walls, with
//! liquid there, little of it, and none), the forces, and the density rate from the new velocity; both precisions, with and without a period along z and the
//! per-body loads. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::case::CaseFile;
use particlesimulation::kinematics::RotatingBody;
use particlesimulation::neighbours::Domain;
use particlesimulation::scene::{build_solver, run};
use particlesimulation::wcsph::*;
use particlesimulation::Gpu;

const DP: f64 = 0.004;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const C0: f64 = 100.0;
const MU: f64 = 0.1;
const MASS: f64 = RHO0 * DP * DP * DP;
const VW: f64 = DP * DP * DP;
const G: [f64; 3] = [1.0, -9.81, 0.5];
const NZ: i32 = 12;
const LZ: f64 = NZ as f64 * DP;
/// Just after the start: at t = 0 itself a body still stands; later it would have turned by more than the tolerance.
const T0: f64 = 1e-18;
const DT: f64 = 1e-6;

type V3 = [f64; 3];
fn dot(a: V3, b: V3) -> f64 { a[0] * b[0] + a[1] * b[1] + a[2] * b[2] }
fn cross(a: V3, b: V3) -> V3 { [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]] }

struct Setup { pos: Vec<V3>, vel: Vec<V3>, rho: Vec<f64>, walls: Vec<V3>, geo: WallGeometry, bodies: Vec<RotatingBody>, period: f64 }

/// Floor y < 0. Liquid: a deep block at x < 8 dp, a film one particle thick to 12 dp, two single particles at 16 dp height and above, nothing beyond.
fn setup(turning: bool, periodic: bool) -> Setup {
    let mut s = 11u64;
    let mut r = move || { s = s.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (s >> 33) as f64 / (1u64 << 31) as f64 - 0.5 };
    let at = |i: i32, j: i32, k: i32| [(i as f64 + 0.5) * DP, (j as f64 + 0.5) * DP, (k as f64 + 0.5) * DP];
    let mut pos: Vec<V3> = (0..8).flat_map(|i| (0..7).flat_map(move |j| (0..NZ).map(move |k| at(i, j, k)))).collect();
    pos.extend((8..12).flat_map(|i| (0..NZ).map(move |k| at(i, 0, k))));
    pos.extend([at(16, 2, 4), at(18, 5, 7)]);
    for p in &mut pos { for v in p.iter_mut() { *v += 0.2 * DP * r(); } if periodic { p[2] = p[2].rem_euclid(LZ); } }
    let vel: Vec<V3> = pos.iter().map(|_| [2.0 * r(), 2.0 * r(), 2.0 * r()]).collect();
    let rho = pos.iter().map(|p| RHO0 + 3.0 * r() - 20.0 * p[1]).collect();
    let z = if periodic { 0..NZ } else { -3..NZ + 3 };
    let walls: Vec<V3> = (-3..24).flat_map(|i| { let z = z.clone(); (-3..0).flat_map(move |j| z.clone().map(move |k| at(i, j, k))) }).collect();
    let n = walls.len();
    // Two bodies turn about axes along z, so normals and points turn with them.
    let body = |x: f64, w: f64| RotatingBody { origin_m: [x, -0.05, 0.0], axis: [0.0, 0.0, 1.0], omega_rad_s: w, ramp_s: 0.0 };
    Setup { geo: WallGeometry { groups: walls.iter().map(|p| if !turning { 0 } else if p[0] < 5.0 * DP { 1 } else { 2 }).collect(), normals: vec![[0.0, 1.0, 0.0]; n], depths: walls.iter().map(|p| -p[1]).collect() },
        bodies: if turning { vec![body(0.0, 60.0), body(0.03, -40.0)] } else { vec![] }, pos, vel, rho, walls, period: if periodic { LZ } else { 0.0 } }
}

fn params(precision: Precision) -> WcsphParams {
    SchemeProfile::DualsphysicsLike.on(&WcsphParams { viscosity_pa_s: MU, damping_time_s: 0.0, precision, max_neighbours: 256, speed_guard_fraction: 0.3, ..Default::default() })
}

fn solver(gpu: &Gpu, s: &Setup, prm: WcsphParams) -> Solver {
    let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: MASS, wall_volume_m3: VW, dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
        dt_body_force_s: 1.0, steps: 1000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
    let (lo, hi) = if s.period > 0.0 { (0.0, s.period) } else { (-4.0 * DP, LZ + 4.0 * DP) };
    let dom = Domain { min: [-4.0 * DP, -4.0 * DP, lo], max: [24.0 * DP, 12.0 * DP, hi] };
    let mut v = Solver::from_particles(gpu, &s.pos, &s.rho, &s.walls, &s.geo, dom, s.period, &s.bodies, RHO0, d, prm).unwrap();
    v.gravity = G;
    v.time_s = T0;
    v.set_velocities(gpu, &s.vel).unwrap();
    v
}

/// r_b - r_a with the period.
fn sep(s: &Setup, a: V3, b: V3) -> V3 {
    let mut d: V3 = std::array::from_fn(|k| b[k] - a[k]);
    if s.period > 0.0 { d[2] -= s.period * (d[2] / s.period).round(); }
    d
}

struct HostWall { density: f64, ghost: V3, velocity: V3, rule: MirrorRule }

fn host_walls(s: &Setup) -> Vec<HostWall> {
    (0..s.walls.len()).map(|j| {
        let (p, n, depth) = (s.walls[j], s.geo.normals[j], s.geo.depths[j]);
        let (velocity, acc) = match s.geo.groups[j] {
            0 => ([0.0; 3], [0.0; 3]),
            g => { let b = &s.bodies[g as usize - 1]; let w = b.angular_velocity(T0); let v = cross(w, sep(&Setup { period: 0.0, pos: vec![], vel: vec![], rho: vec![], walls: vec![], geo: Default::default(), bodies: vec![] }, b.origin_m, p)); (v, cross(w, v)) }
        };
        let m: V3 = std::array::from_fn(|k| p[k] + 2.0 * depth * n[k]);
        let nb: Vec<_> = s.pos.iter().zip(&s.vel).zip(&s.rho).map(|((x, u), r)| (sep(s, m, *x), *u, *r)).collect();
        let v = mirror_point_values(&nb, MASS, H, RHO0, C0, &MirrorWall { normal: n, depth, velocity, g_eff: std::array::from_fn(|k| G[k] - acc[k]) });
        HostWall { density: v.density, ghost: v.velocity, velocity, rule: v.rule }
    }).collect()
}

const CASES: [(bool, bool); 4] = [(false, false), (true, false), (false, true), (true, true)];
const BOTH: [Precision; 2] = [Precision::F64, Precision::F32];

#[test]
fn gpu_wall_values_at_the_mirror_point_match_the_host_rule() {
    let gpu = Gpu::new(0).unwrap();
    for (turning, periodic) in CASES { for precision in BOTH {
        let s = setup(turning, periodic);
        let mut v = solver(&gpu, &s, params(precision));
        v.step(&gpu).unwrap();
        let got = v.mirror_point_values(&gpu).unwrap();
        let host = host_walls(&s);
        let (tol_rho, tol_u) = if precision == Precision::F64 { (1e-8, 1e-9) } else { (2e-3, 2e-5) };
        let mut seen = std::collections::HashMap::new();
        for (j, (h, (rho, u))) in host.iter().zip(&got).enumerate() {
            *seen.entry(h.rule).or_insert(0) += 1;
            assert!((h.density - rho).abs() < tol_rho, "turning {turning}, period {periodic}, {precision:?}, wall {j} {:?}: device {rho} host {} ({:?})", s.walls[j], h.density, h.rule);
            if h.rule != MirrorRule::Off { for k in 0..3 { assert!((h.ghost[k] - u[k]).abs() < tol_u, "wall {j}: device {u:?} host {:?}", h.ghost); } }
        }
        for rule in [MirrorRule::Off, MirrorRule::Thin, MirrorRule::FirstOrder] { assert!(seen.get(&rule).copied().unwrap_or(0) > 3, "{rule:?} not tested: {seen:?}"); }
    } }
}

/// Acceleration and density rate of liquid i by the formulas of the profile; `u`: velocities the rate sees.
fn host_rates(s: &Setup, w: &[HostWall], i: usize, u: &[V3]) -> (V3, f64) {
    let (p_i, ri, pi) = (s.pos[i], s.rho[i], eos_pressure(s.rho[i], RHO0, C0));
    let (mut a, mut dr) = (G, 0.0);
    let mut pair = |d: V3, rj: f64, u_force: V3, u_rate: V3, liquid: bool| {
        let r = dot(d, d).sqrt();
        if r < 1e-12 || r >= 2.0 * H { return; }
        let (dw, e, vj) = (wendland_dw(r, H), d.map(|x| x / r), MASS / rj);
        let mean = (rj * pi + ri * eos_pressure(rj, RHO0, C0)) / (ri + rj);
        for k in 0..3 { a[k] += 2.0 * mean * vj * dw * e[k] / ri + 2.0 * MU * vj * dw / (r * ri) * (s.vel[i][k] - u_force[k]); }
        dr += ri * vj * dot(std::array::from_fn(|k| u[i][k] - u_rate[k]), e) * -dw;
        if liquid { dr += 0.1 * H * C0 * 2.0 * (rj - ri - RHO0 * dot(G, d) / (C0 * C0)) * vj * -dw / r; }
    };
    for j in 0..s.pos.len() { if j != i { pair(sep(s, p_i, s.pos[j]), s.rho[j], s.vel[j], u[j], true); } }
    for (j, h) in w.iter().enumerate() { if h.rule != MirrorRule::Off { pair(sep(s, p_i, s.walls[j]), h.density, h.ghost, h.velocity, false); } }
    (a, dr)
}

#[test]
fn gpu_forces_and_density_rates_match_the_host_formulas() {
    let gpu = Gpu::new(0).unwrap();
    for (turning, periodic) in CASES { for precision in BOTH { for loads in [false, true] {
        let s = setup(turning, periodic);
        let mut v = solver(&gpu, &s, params(precision));
        v.record_loads = loads;
        v.step(&gpu).unwrap();
        let (end, rates) = (v.snapshot(&gpu).unwrap(), v.density_rates(&gpu).unwrap());
        let w = host_walls(&s);
        let tol = if precision == Precision::F64 { 1e-8 } else { 1e-4 };
        let host: Vec<_> = (0..s.pos.len()).map(|i| host_rates(&s, &w, i, &end.vel)).collect();
        let big = |f: &dyn Fn(&(V3, f64)) -> f64| host.iter().map(f).fold(0.0, f64::max);
        let (sa, sr) = (big(&|h| dot(h.0, h.0).sqrt()), big(&|h| h.1.abs()));
        let mut force = [0.0; 3];
        for (i, h) in host.iter().enumerate() {
            for k in 0..3 { let a = (end.vel[i][k] - s.vel[i][k]) / DT; force[k] += MASS * (a - G[k]);
                assert!((a - h.0[k]).abs() < tol * sa + 1e-8, "turning {turning}, period {periodic}, {precision:?}, loads {loads}, {i}: device {a} host {} (largest {sa})", h.0[k]); }
            assert!((rates[i] - h.1).abs() < tol * sr, "turning {turning}, {precision:?}, {i}: device {} host {} (largest {sr})", rates[i], h.1);
        }
        // Liquid pairs cancel up to their density weights, so what is left is the force of the walls: the recorded loads.
        if loads && !turning { let l = v.wall_loads(&gpu).unwrap()[0].force_n; for k in 0..3 { assert!((l[k] + force[k]).abs() < 0.02 * dot(force, force).sqrt(), "{l:?} {force:?}"); } }
    } } }
}

#[test]
fn gpu_profile_reaches_the_solver_from_the_case_file() {
    let gpu = Gpu::new(0).unwrap();
    let text = r#"{"scene": {
        "housing": {"size_m": [0.08, 0.06, 0.04]}, "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.04, 0.03, 0.02], "radius_m": 0.015, "length_m": 0.02}}, "omega_rad_s": 20.0, "ramp_s": 0.01}],
        "fill_height_m": 0.03, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49, "max_particles": 100000, "sample_every_steps": 50,
        "wcsph": {"end_time_s": 0.005, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "max_neighbours": 256, "precision": "f32", "scheme_profile": "dualsphysics_like"}}}"#;
    let CaseFile::Scene(c) = CaseFile::parse(text).unwrap() else { panic!("scene") };
    let (mut s, st, _) = build_solver(&gpu, &c).unwrap();
    s.step(&gpu).unwrap();
    let on = s.mirror_point_values(&gpu).unwrap().iter().filter(|v| v.0 > 0.0).count();
    assert!(on > st.walls.len() / 10 && on < st.walls.len(), "{on} of {}", st.walls.len());
    drop(s);
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let (r, ok) = run(&gpu, &c, free, None).unwrap();
    assert!(ok, "{}", r["acceptance"]);
    // Walls without normals are refused.
    let mut w = setup(false, false);
    w.geo.normals = vec![[0.0; 3]; w.walls.len()];
    let d = solver(&gpu, &setup(false, false), params(Precision::F64)).d;
    let e = Solver::from_particles(&gpu, &w.pos, &w.rho, &w.walls, &w.geo, Domain { min: [-0.02; 3], max: [0.1; 3] }, 0.0, &[], RHO0, d, params(Precision::F64)).err().unwrap().to_string();
    assert!(e.contains("scheme_profile needs a unit normal"), "{e}");
}
