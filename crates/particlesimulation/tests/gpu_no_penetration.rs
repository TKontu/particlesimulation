//! M1-069: with `wall_no_penetration` liquid that drifts into a wall without pressure is turned back before it is half a spacing deep: fixed and
//! moving floor, edge, corner and outer edge, slow and fast, both precisions. Liquid that leaves the wall or slides along it is not touched. The
//! device follows the host rule, and its sums are what the liquid got. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::case::CaseFile;
use particlesimulation::kinematics::RotatingBody;
use particlesimulation::neighbours::Domain;
use particlesimulation::saved_state::{SavedState, Saver};
use particlesimulation::scene::{run_with, Continuation};
use particlesimulation::wcsph::*;
use particlesimulation::Gpu;

const DP: f64 = 0.005;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 1000.0;
const MASS: f64 = RHO0 * DP * DP * DP;
/// Just after the start: at t = 0 itself a body still stands.
const T0: f64 = 1e-12;

#[derive(Clone)]
struct Walls { pos: Vec<[f64; 3]>, geo: WallGeometry, bodies: Vec<RotatingBody> }

/// Lattice walls three layers thick below and beside the box [0, inf) along the axes named, around the liquid near the origin.
fn concave(axes: [bool; 3]) -> Walls {
    let r = |d: usize| if axes[d] { -3..8 } else { -8..8 };
    let at = |i: i32| (i as f64 + 0.5) * DP;
    let pos: Vec<[f64; 3]> = r(0).flat_map(|i| r(1).flat_map(move |j| r(2).map(move |k| [i, j, k])))
        .filter(|q| (0..3).any(|d| axes[d] && q[d] < 0)).map(|q| q.map(at)).collect();
    // `box_wall_geometry` takes the box from 0; an axis without a wall is moved far inside it.
    let far = axes.map(|a| if a { 0.0 } else { 1.0 });
    let (normals, depths) = box_wall_geometry(&pos.iter().map(|p| std::array::from_fn(|d| p[d] + far[d])).collect::<Vec<_>>(), [f64::INFINITY; 3]);
    Walls { geo: WallGeometry { groups: vec![0; pos.len()], normals, depths }, pos, bodies: vec![] }
}

/// Liquid outside a solid quarter x < 0, y < 0: two faces and the edge between them.
fn convex() -> Walls {
    let at = |i: i32| (i as f64 + 0.5) * DP;
    let pos: Vec<[f64; 3]> = (-6..0).flat_map(|i| (-6..0).flat_map(move |j| (-8..8).map(move |k| [at(i), at(j), at(k)]))).collect();
    let normals = pos.iter().map(|p| if p[0] > p[1] + 1e-9 { [1.0, 0.0, 0.0] } else if p[1] > p[0] + 1e-9 { [0.0, 1.0, 0.0] } else { [0.5f64.sqrt(), 0.5f64.sqrt(), 0.0] }).collect();
    Walls { geo: WallGeometry { groups: vec![0; pos.len()], normals, depths: pos.iter().map(|p| -p[0].max(p[1])).collect() }, pos, bodies: vec![] }
}

/// The floor y < 0, turning about a far axis along z so that it rises at about 1 m/s at the origin.
fn rising() -> Walls {
    let mut w = concave([false, true, false]);
    w.geo.groups = vec![1; w.pos.len()];
    w.bodies = vec![RotatingBody { origin_m: [-0.5, 0.0, 0.0], axis: [0.0, 0.0, 1.0], omega_rad_s: 2.0, ramp_s: 0.0 }];
    w
}

/// No pressure, no friction: a sound speed of 1 um/s leaves the walls nothing but the rule under test.
fn prm(on: bool, precision: Precision, new_order: bool) -> WcsphParams {
    WcsphParams { viscosity_pa_s: 0.0, damping_time_s: 0.0, wall_no_penetration: on, precision, density_rate_from_new_velocity: new_order, guard_interval_steps: 10_000, max_neighbours: 256, riemann_dissipation_limiter: true, ..Default::default() }
}

fn solver(gpu: &Gpu, w: &Walls, pos: &[[f64; 3]], vel: &[[f64; 3]], dt: f64, c0: f64, prm: WcsphParams) -> Solver {
    let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: c0, particle_mass_kg: MASS, wall_volume_m3: DP.powi(3), dt_s: dt,
        dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
    let mut v = Solver::from_particles(gpu, pos, &vec![RHO0; pos.len()], &w.pos, &w.geo, Domain { min: [-0.06; 3], max: [0.06; 3] }, 0.0, &w.bodies, RHO0, d, prm).unwrap();
    v.gravity = [0.0; 3];
    v.time_s = T0;
    v.set_velocities(gpu, vel).unwrap();
    v
}

/// Greatest depth [spacings] of one particle over a path of four spacings towards the wall, one step in between at most 0.03 spacings.
fn deepest(gpu: &Gpu, w: &Walls, from: [f64; 3], vel: [f64; 3], closing: f64, p: WcsphParams, depth: impl Fn([f64; 3], f64) -> f64) -> f64 {
    let dt = 0.03 * DP / closing;
    let mut s = solver(gpu, w, &[from.map(|x| x * DP)], &[vel], dt, 1e-6, p);
    (0..134).map(|_| { s.step(gpu).unwrap(); depth(s.snapshot(gpu).unwrap().pos[0], s.time_s) / DP }).fold(f64::MIN, f64::max)
}

#[test]
fn gpu_drifting_liquid_stays_within_half_a_spacing() {
    let gpu = Gpu::new(0).unwrap();
    let low = |axes: [bool; 3]| move |p: [f64; 3], _: f64| (0..3).filter(|&d| axes[d]).map(|d| -p[d]).fold(f64::MIN, f64::max);
    for precision in [Precision::F64, Precision::F32] { for new_order in [false, true] { for speed in [0.02, 5.0] {
        let check = |name: &str, f: &dyn Fn(bool) -> f64| {
            let (off, on) = (f(false), f(true));
            assert!(off > 1.0, "{name}: without the rule nothing stops it, {off}");
            assert!(on < 0.5, "{name}, {precision:?}, new order {new_order}, {speed} m/s: {on} spacings deep");
        };
        let p = |on| prm(on, precision, new_order);
        let floor = [false, true, false];
        check("floor", &|on| deepest(&gpu, &concave(floor), [0.1, 1.0, 0.2], [0.4 * speed, -speed, 0.0], speed, p(on), low(floor)));
        let edge = [true, true, false];
        check("edge", &|on| deepest(&gpu, &concave(edge), [0.6, 0.8, 0.2], [-0.7 * speed, -speed, 0.0], 1.3 * speed, p(on), low(edge)));
        let corner = [true; 3];
        check("corner", &|on| deepest(&gpu, &concave(corner), [0.6, 0.8, 0.7], [-0.7 * speed, -speed, -0.9 * speed], 1.6 * speed, p(on), low(corner)));
        check("outer edge", &|on| deepest(&gpu, &convex(), [0.7, 0.6, 0.2], [-speed, -speed, 0.0], 1.5 * speed, p(on), |q, _| -q[0].max(q[1])));
        // Into the rising floor: the depth is that below the turned plane.
        let turned = |q: [f64; 3], t: f64| { let (s, c) = (2.0 * t).sin_cos(); (q[0] + 0.5) * s - q[1] * c };
        check("moving floor", &|on| deepest(&gpu, &rising(), [0.1, 1.0, 0.2], [0.0, -speed, 0.0], 1.0 + speed, p(on), turned));
    } } }
}

#[test]
fn gpu_leaving_and_sliding_liquid_is_left_alone() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F64, Precision::F32] {
        for (w, pos, vel) in [(concave([false, true, false]), [0.1, 0.1, 0.2], [0.0, 2.0, 0.0]), (concave([false, true, false]), [0.1, 0.1, 0.2], [3.0, 0.0, 1.0]),
                              (concave([true, true, false]), [0.1, 0.1, 0.2], [0.0, 0.0, 2.0]), (rising(), [0.1, 0.1, 0.2], [0.0, 2.0, 0.0]),
                              // Closing, but not yet near.
                              (concave([false, true, false]), [0.1, 0.3, 0.2], [0.0, -2.0, 0.0])] {
            let run = |on| { let mut s = solver(&gpu, &w, &[pos.map(|x: f64| x * DP)], &[vel], 1e-6, 50.0, prm(on, precision, false)); s.step(&gpu).unwrap();
                let n = s.snapshot(&gpu).unwrap(); (n.pos[0].map(f64::to_bits), n.vel[0].map(f64::to_bits), n.rho[0].to_bits(), s.no_penetration_totals(&gpu).unwrap()) };
            let (off, on) = (run(false), run(true));
            assert_eq!((off.0, off.1, off.2), (on.0, on.1, on.2), "{pos:?} {vel:?}");
            assert!(off.3.is_none() && on.3.unwrap().iter().all(|t| *t == NoPenetrationTotals::default()));
        }
    }
}

/// Points and velocities without order but the same every time.
fn scattered(n: usize) -> (Vec<[f64; 3]>, Vec<[f64; 3]>) {
    let mut s = 7u64;
    let mut r = || { s = s.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (s >> 33) as f64 / (1u64 << 31) as f64 };
    (0..n).map(|_| (std::array::from_fn(|_| DP * (-0.4 + 1.8 * r())), std::array::from_fn(|_| 4.0 * r() - 2.0))).unzip()
}

#[test]
fn gpu_correction_and_its_sums_match_the_host_rule() {
    let gpu = Gpu::new(0).unwrap();
    let (pos, vel) = scattered(120);
    let dt = 1e-5;
    let mut tilted = concave([true; 3]);
    // Two bodies turning about oblique axes: the walls move along and across their normals.
    tilted.geo.groups = tilted.pos.iter().map(|p| if p[0] < 0.0 { 1 } else { 2 }).collect();
    tilted.bodies = vec![RotatingBody { origin_m: [0.1, 0.0, -0.1], axis: [0.0, 0.6, 0.8], omega_rad_s: 8.0, ramp_s: 0.0 }, RotatingBody { origin_m: [-0.1, 0.05, 0.0], axis: [0.6, 0.0, 0.8], omega_rad_s: -6.0, ramp_s: 0.0 }];
    for w in [concave([false, true, false]), concave([true; 3]), convex(), tilted] { for precision in [Precision::F64, Precision::F32] { for new_order in [false, true] {
        let run = |on: bool| { let mut s = solver(&gpu, &w, &pos, &vel, dt, 50.0, prm(on, precision, new_order)); s.record_loads = true; s.prm.speed_guard_fraction = 0.3; s.step(&gpu).unwrap();
            let l = s.wall_loads_by_body(&gpu).unwrap(); (s.snapshot(&gpu).unwrap().vel, l, s.no_penetration_totals(&gpu).unwrap()) };
        let ((v0, l0, _), (v1, l1, t)) = (run(false), run(true));
        assert_eq!(l0, l1, "the wall loads hold the pair forces only");
        let t = t.unwrap();
        let mut host = vec![[0.0f64; 8]; w.bodies.len() + 1];
        let mut touched = 0;
        for i in 0..pos.len() {
            let near: Vec<NearWall> = (0..w.pos.len()).map(|j| {
                let (p, g) = (w.pos[j], w.geo.groups[j] as usize);
                let velocity = if g == 0 { [0.0; 3] } else { let b = &w.bodies[g - 1]; let o = b.angular_velocity(T0); let r: [f64; 3] = std::array::from_fn(|k| p[k] - b.origin_m[k]);
                    [o[1] * r[2] - o[2] * r[1], o[2] * r[0] - o[0] * r[2], o[0] * r[1] - o[1] * r[0]] };
                NearWall { r: std::array::from_fn(|k| pos[i][k] - p[k]), normal: w.geo.normals[j], depth: w.geo.depths[j], velocity }
            }).collect();
            let a: [f64; 3] = std::array::from_fn(|k| (v0[i][k] - vel[i][k]) / dt);
            let (b, faces) = no_penetration(vel[i], a, dt, DP, &near);
            for k in 0..3 { assert!((v1[i][k] - (vel[i][k] + dt * b[k])).abs() < 1e-9, "{i} {precision:?}: {:?}", faces); }
            touched += !faces.is_empty() as usize;
            for &f in &faces {
                assert!(faces.len() <= 3);
                host[w.geo.groups[f] as usize][0] += 1.0;
            }
            // The whole change of the particle belongs to one wall group on the fixed walls; on two bodies only the sum is compared.
            let j: [f64; 3] = std::array::from_fn(|k| -MASS * (v1[i][k] - v0[i][k]));
            let x = pos[i];
            let m = [x[1] * j[2] - x[2] * j[1], x[2] * j[0] - x[0] * j[2], x[0] * j[1] - x[1] * j[0]];
            let e = 0.5 * MASS * (0..3).map(|k| v1[i][k].powi(2) - v0[i][k].powi(2)).sum::<f64>();
            for (q, v) in j.iter().chain(&m).chain([&e]).enumerate() { host[0][q + 1] += v; }
        }
        assert!(touched > 5 && touched < pos.len(), "{touched}");
        for (h, d) in host.iter().zip(&t) { assert_eq!(h[0] as u64, d.corrections); }
        let sum = |f: &dyn Fn(&NoPenetrationTotals) -> f64| t.iter().map(f).sum::<f64>();
        for k in 0..3 {
            assert!((sum(&|t| t.impulse_n_s[k]) - host[0][1 + k]).abs() < 1e-12 && (sum(&|t| t.moment_origin_nm_s[k]) - host[0][4 + k]).abs() < 1e-13, "{t:?} {host:?}");
        }
        assert!((sum(&|t| t.energy_j) - host[0][7]).abs() < 1e-11, "{t:?} {host:?}");
    } } }
}

#[test]
fn gpu_option_is_refused_without_normals() {
    let gpu = Gpu::new(0).unwrap();
    let mut w = concave([false, true, false]);
    w.geo.normals = vec![[0.0; 3]; w.pos.len()];
    let d = solver(&gpu, &w, &[[0.0; 3]], &[[0.0; 3]], 1e-6, 1.0, prm(false, Precision::F64, false)).d;
    let e = Solver::from_particles(&gpu, &[[0.0; 3]], &[RHO0], &w.pos, &w.geo, Domain { min: [-0.06; 3], max: [0.06; 3] }, 0.0, &[], RHO0, d, prm(true, Precision::F64, false)).err().unwrap().to_string();
    assert!(e.contains("wall_no_penetration needs a unit normal"), "{e}");
}

/// A small closed box with a roller: the option is read from the case file, shows in the record, and a resumed run keeps its sums.
#[test]
fn gpu_scene_records_the_correction_and_resumes() {
    let gpu = Gpu::new(0).unwrap();
    let mut j: serde_json::Value = serde_json::from_str(r#"{"scene": {
        "housing": {"size_m": [0.08, 0.06, 0.04]}, "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.04, 0.03, 0.02], "radius_m": 0.015, "length_m": 0.02}}, "omega_rad_s": 60.0, "ramp_s": 0.0}],
        "fill_height_m": 0.03, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49, "max_particles": 100000, "sample_every_steps": 50,
        "wcsph": {"end_time_s": 0.04, "viscosity_pa_s": 0.02, "damping_time_s": 0.0, "max_neighbours": 256, "riemann_dissipation_limiter": true, "density_diffusion_delta": 0.1, "particle_shifting": 2.0}}}"#).unwrap();
    j["scene"]["wcsph"]["wall_no_penetration"] = true.into();
    let CaseFile::Scene(c) = CaseFile::parse(&j.to_string()).unwrap() else { panic!("scene") };
    let d = std::env::temp_dir().join(format!("ps_no_penetration_{}", std::process::id()));
    std::fs::create_dir_all(&d).unwrap();
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let save = Some(Saver::new(&d.join("a.json"), 0.021, None).unwrap());
    let (whole, _) = run_with(&gpu, &c, free, None, Continuation { save, resume: None, ..Default::default() }).unwrap();
    let file = std::fs::read_dir(&d).unwrap().map(|e| e.unwrap().path()).find(|p| p.to_str().unwrap().contains("state_")).unwrap();
    let state = SavedState::open(&file).unwrap();
    state.check(&c, true).unwrap();
    let save = Some(Saver::new(&d.join("b.json"), 1.0, None).unwrap());
    let (on, _) = run_with(&gpu, &c, free, None, Continuation { save, resume: Some(state), ..Default::default() }).unwrap();
    std::fs::remove_dir_all(d).unwrap();
    assert_eq!(on["final_state_fnv1a64"], whole["final_state_fnv1a64"]);
    let (a, b) = (&whole["no_penetration"], &on["no_penetration"]);
    assert_eq!(a["wall_groups"], serde_json::json!(["housing", "roller"]));
    assert_eq!(a["series"].as_array().unwrap().len(), whole["history"].as_array().unwrap().len());
    assert_eq!(a["series"].as_array().unwrap().len(), b["series"].as_array().unwrap().len());
    let mut acted = 0;
    for (p, q) in a["totals"].as_array().unwrap().iter().zip(b["totals"].as_array().unwrap()) {
        acted += p["corrections"].as_u64().unwrap();
        assert_eq!(p["corrections"], q["corrections"]);
        let (e, f) = (p["energy_j"].as_f64().unwrap(), q["energy_j"].as_f64().unwrap());
        assert!((e - f).abs() <= 1e-9 * e.abs().max(1e-12), "{e} {f}");
    }
    assert!(acted > 0, "the correction never acted");
}
