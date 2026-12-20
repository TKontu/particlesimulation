//! M1-118: `no_evening_under_suction`. Two liquid particles whose pressures add up to suction keep their densities apart: the density rate of the pair has neither
//! the pressure jump nor the density diffusion. Everything else stays. The host tests need no device, the others need one (`--features gpu`).
use particlesimulation::case::CaseFile;
use particlesimulation::wcsph::*;
use serde_json::json;
use std::io::Write;
use std::process::{Command, Stdio};

const DP: f64 = 0.002;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const C0: f64 = 10.0;
const M: f64 = RHO0 * DP * DP * DP;
const G: [f64; 3] = [1.0, -9.0, 3.0];

fn prm(on: bool) -> WcsphParams { serde_json::from_value(json!({"density_diffusion_delta": 0.1, "no_evening_under_suction": on})).unwrap() }

fn derived(h: f64, c0: f64, mass: f64, dt: f64) -> Derived {
    Derived { h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: mass, wall_volume_m3: DP.powi(3), dt_s: dt, dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0,
        steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 }
}

#[test]
fn host_off_by_default_absent_from_old_records_and_read_from_the_case_file() {
    let d = serde_json::to_value(WcsphParams::default()).unwrap();
    assert!(d.get("no_evening_under_suction").is_none(), "earlier records keep their text");
    assert!(serde_json::to_value(prm(false)).unwrap().get("no_evening_under_suction").is_none());
    assert_eq!(serde_json::to_value(prm(true)).unwrap()["no_evening_under_suction"], true);
    validate_run_controls(&prm(true)).unwrap();
    let mut c: serde_json::Value = serde_json::from_str(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap();
    c["scene"]["wcsph"]["no_evening_under_suction"] = true.into();
    let CaseFile::Scene(s) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("scene") };
    assert_eq!(serde_json::to_value(&s).unwrap()["wcsph"]["no_evening_under_suction"], true, "from the case file to the record");
}

#[test]
fn host_refused_by_name_with_what_it_cannot_go_with() {
    let with = |k: &str, v: serde_json::Value| { let mut p = serde_json::to_value(prm(true)).unwrap(); p[k] = v; serde_json::from_value::<WcsphParams>(p).unwrap() };
    let e = validate_run_controls(&with("tension_control", true.into())).unwrap_err();
    assert!(e.contains("no_evening_under_suction") && e.contains("tension_control") && e.contains("no form"), "{e}");
    let e = validate_run_controls(&SchemeProfile::DualsphysicsLike.on(&prm(true))).unwrap_err();
    assert!(e.contains("no_evening_under_suction") && e.contains("scheme_profile") && e.contains("no pressure jump"), "{e}");
    // With the locked scheme and with the pressure floors of the ring it goes.
    let locked: serde_json::Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    let mut p = serde_json::to_value(prm(true)).unwrap();
    p.as_object_mut().unwrap().extend(locked.as_object().unwrap().clone());
    validate_run_controls(&serde_json::from_value(p.clone()).unwrap()).unwrap();
    p["tensile_pressure_floor_pa"] = 0.0.into();
    p["wall_pressure_non_negative"] = true.into();
    validate_run_controls(&serde_json::from_value(p).unwrap()).unwrap();
}

/// Numbers worked out apart from the program: h = 1 m, distance 1 m along x, 1 kg each, 10 m/s, 1000 kg/m3, gravity -2 m/s2 along the pair, delta 0.1, speeds 0.02
/// and -0.01 m/s. Weight -dW/dr = 0.625 x 21 / (16 pi). Columns: p_i, p_j [Pa]; for i and for j the motion term alone and the whole rate with jump and diffusion.
const BY_HAND: [[f64; 6]; 5] = [
    [300.0, 100.0, 0.00784905851885, 0.0643445522825, 0.00781778740046, -0.0484713128206],    // both under pressure
    [-300.0, -100.0, 0.0078177248581, 0.0766586496254, 0.00784912131188, -0.0612451562689],   // both under suction
    [-300.0, 100.0, 0.00780210502821, 0.0827502893115, 0.00786483526846, -0.0676355090875],   // one of each, suction wins
    [-100.0, 300.0, 0.00780216744561, 0.0827050783899, 0.00786477234972, -0.067588928327],    // one of each, pressure wins
    [100.0, -100.0, 0.00784908985251, 0.0643531272923, 0.00781775619176, -0.048479479087],    // sum zero: no suction
];

#[test]
fn host_pair_rule_is_the_one_worked_out_by_hand() {
    let d = derived(1.0, 10.0, 1.0, 1.0);
    for [pi, pj, motion_i, whole_i, motion_j, whole_j] in BY_HAND {
        let (rho, u) = ([pi, pj].map(|p| eos_density(p, 1000.0, 10.0)), [[0.02, 0.0, 0.0], [-0.01, 0.0, 0.0]]);
        for on in [false, true] {
            let rate = |i: usize, j: usize, x: f64| liquid_pair_density_rate(&prm(on), &d, 1000.0, [-2.0, 0.0, 0.0], [rho[i], rho[j]], [u[i], u[j]], [x, 0.0, 0.0]);
            let want = if on && pi + pj < 0.0 { [motion_i, motion_j] } else { [whole_i, whole_j] };
            for (got, want) in [rate(0, 1, 1.0), rate(1, 0, -1.0)].into_iter().zip(want) { assert!((got / want - 1.0).abs() < 1e-9, "{pi} and {pj} Pa, option {on}: {got}, by hand {want}"); }
        }
    }
}

/// Liquid in a block of 5 x 5 x 5, each moved by up to 10 % of the spacing, at pressures from -2500 to 3000 Pa; velocities up to 0.1 m/s; three layers of wall under it.
struct Oil { x: Vec<[f64; 3]>, u: Vec<[f64; 3]>, rho: Vec<f64>, walls: Vec<[f64; 3]> }
fn at(i: i32, j: i32, k: i32) -> [f64; 3] { [i, j, k].map(|q| (q as f64 + 0.5) * DP) }
fn noise(i: usize, k: usize) -> f64 { ((i * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0 }
fn oil(walls: bool) -> Oil {
    let n = 125;
    Oil { x: (0..n).map(|q| { let p = at(q as i32 / 25, q as i32 / 5 % 5, q as i32 % 5); std::array::from_fn(|k| p[k] + 0.1 * DP * noise(q, k)) }).collect(),
        u: (0..n).map(|q| std::array::from_fn(|k| 0.1 * noise(q + 500, k))).collect(), rho: (0..n).map(|q| eos_density(3000.0 - 500.0 * ((q * 31) % 12) as f64, RHO0, C0)).collect(),
        walls: if walls { (-3..0).flat_map(|j| (0..25).map(move |q| at(q / 5, j, q % 5))).collect() } else { vec![] } }
}

/// Density rates from the liquid pairs, by the host rule.
fn host_rates(o: &Oil, u: &[[f64; 3]], on: bool) -> Vec<f64> {
    let (d, p) = (derived(H, C0, M, 1.0), prm(on));
    (0..o.x.len()).map(|i| (0..o.x.len()).filter(|&j| j != i).map(|j|
        liquid_pair_density_rate(&p, &d, RHO0, G, [o.rho[i], o.rho[j]], [u[i], u[j]], std::array::from_fn(|k| o.x[j][k] - o.x[i][k]))).sum()).collect()
}
fn largest(v: &[f64]) -> f64 { v.iter().fold(0.0, |m: f64, v| m.max(v.abs())) }

/// What the option changes in the rates of a kernel is what the host rule says; a particle without a neighbour it shares suction with keeps its rate bit for bit.
fn only_the_rule(o: &Oil, u: &[[f64; 3]], off: &[f64], on: &[f64], tol: f64, what: &str) {
    let (a, b) = (host_rates(o, u, false), host_rates(o, u, true));
    let (big, mut same) = (largest(&a).max(largest(off)), 0);
    for i in 0..o.x.len() {
        if a[i] == b[i] { same += 1; assert_eq!(on[i].to_bits(), off[i].to_bits(), "{what}: {i} has no such pair"); }
        assert!((on[i] - off[i] - (b[i] - a[i])).abs() < tol * big, "{what}: {i} changes by {}, the rule says {}", on[i] - off[i], b[i] - a[i]);
        if o.walls.is_empty() { assert!((off[i] - a[i]).abs() < tol * big && (on[i] - b[i]).abs() < tol * big, "{what}: {i}: {} and {}, the rule says {} and {}", off[i], on[i], a[i], b[i]); }
    }
    assert!(same < o.x.len() / 2 && largest(&(0..a.len()).map(|i| a[i] - b[i]).collect::<Vec<_>>()) > 0.1 * big, "{what}: the option must do something here");
}

struct Passes { rate: Vec<f64>, acceleration: Vec<f64>, load: Vec<f64> }

/// The kernel source compiled for the host: the twelve passes in pairs without and with the option, double precision first. fused: the compiler joins products and
/// sums into one rounding where it can, as the card's compilers may.
fn kernel_on_host(o: &Oil, g: [f64; 3], fused: bool) -> Vec<(String, Passes)> {
    static PROGRAM: [std::sync::OnceLock<std::path::PathBuf>; 2] = [const { std::sync::OnceLock::new() }; 2];
    let program = PROGRAM[fused as usize].get_or_init(|| {
        let out = std::path::Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!("kernel_on_host_{fused}_{}", std::process::id()));
        let cxx = std::env::var("CXX").unwrap_or_else(|_| "g++".into());
        let r = Command::new(&cxx).args(["-std=c++17", "-O1"]).args(if fused { &["-mfma", "-ffp-contract=fast"][..] } else { &[] }).arg("-o").arg(&out).arg(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/kernel_on_host.cpp")).output().expect("a C++ compiler (nvcc needs one too; CXX)");
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        out
    });
    let n = o.x.len();
    let mut v = vec![n as f64, o.walls.len() as f64, H, 21.0 / (16.0 * std::f64::consts::PI * H.powi(3)), M, DP.powi(3), RHO0, C0, 0.1, g[0], g[1], g[2], 0.1];
    for k in 0..3 { v.extend(o.x.iter().chain(&o.walls).map(|x| x[k])); }
    for k in 0..3 { v.extend(o.u.iter().map(|u| u[k])); }
    v.extend(&o.rho);
    let mut p = Command::new(program).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().unwrap();
    let mut to = p.stdin.take().unwrap();
    to.write_all(&v.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<_>>()).unwrap();
    drop(to);
    let r = p.wait_with_output().unwrap();
    assert!(r.status.success() && r.stdout.len() == 12 * 16 * n * 8, "{:?}, {} bytes", r.status, r.stdout.len());
    let out: Vec<f64> = r.stdout.chunks_exact(8).map(|b| f64::from_le_bytes(b.try_into().unwrap())).collect();
    let names = ["f64", "f32"].iter().flat_map(|p| ["rates", "rates by body", "density rate"].iter().flat_map(move |k| ["off", "on"].iter().map(move |o| format!("{k}, {p}, {o}"))));
    names.zip(out.chunks_exact(16 * n)).map(|(k, c)| (k, Passes { rate: c[..n].to_vec(), acceleration: c[n..4 * n].to_vec(), load: c[4 * n..].to_vec() })).collect()
}

#[test]
fn host_kernel_source_follows_the_rule_in_every_pass_and_changes_nothing_else() {
    for walls in [false, true] {
        let o = oil(walls);
        for pair in kernel_on_host(&o, G, false).chunks_exact(2) {
            let ((name, off), (_, on)) = (&pair[0], &pair[1]);
            only_the_rule(&o, &o.u, &off.rate, &on.rate, if name.contains("f64") { 1e-11 } else { 3e-6 }, name);
            let bits = |v: &[f64]| v.iter().map(|v| v.to_bits()).collect::<Vec<_>>();
            assert!(bits(&off.acceleration) == bits(&on.acceleration) && bits(&off.load) == bits(&on.load), "{name}: forces and loads stay bit for bit");
            assert!(name.contains("density") || largest(&off.acceleration) > 1.0 && (largest(&off.load) > 0.0) == walls, "{name}");
        }
    }
}

/// Many pairs far from each other, at rest, without gravity, many of them with a sum within rounding of zero: both sides of a pair decide alike and as the host rule, so
/// either both lose the evening-out or neither does, in both precisions, also where products and sums are fused. Without the option both are evened out, against each other.
#[test]
fn host_kernel_source_decides_alike_on_both_sides_of_a_pair() {
    let n = 600;
    let mut o = Oil { x: vec![], u: vec![[0.0; 3]; 2 * n], rho: vec![], walls: vec![] };
    for q in 0..n {
        let e: [f64; 3] = std::array::from_fn(|k| noise(q, k) + 0.01);
        let l = e.iter().map(|v| v * v).sum::<f64>().sqrt();
        let a = [20.0 * H * q as f64, 0.0, 0.0];
        o.x.extend([a, std::array::from_fn(|k| a[k] + (0.8 + 0.5 * noise(q, 3).abs()) * DP * e[k] / l)]);
        let p = 40.0 + 13.7 * (q % 50) as f64;
        let sum = match q % 3 { 0 => 1e-5 * noise(q, 4), 1 => 1e-12 * noise(q, 4), _ => 500.0 * noise(q, 4) };
        let (a, b) = if q % 2 == 0 { (p, sum - p) } else { (sum - p, p) };
        o.rho.extend([a, b].map(|p| eos_density(p, RHO0, C0)));
    }
    #[cfg(target_arch = "x86_64")]
    let builds = if std::is_x86_feature_detected!("fma") { &[false, true][..] } else { &[false] };
    #[cfg(not(target_arch = "x86_64"))]
    let builds = &[false];
    for &fused in builds { for pair in kernel_on_host(&o, [0.0; 3], fused).chunks_exact(2) {
        let ((name, off), (_, on)) = (&pair[0], &pair[1]);
        let mut kept = 0;
        for q in 0..n {
            let ([a, b], [c, d]) = ([off.rate[2 * q], off.rate[2 * q + 1]], [on.rate[2 * q], on.rate[2 * q + 1]]);
            assert!(a * b < 0.0, "{name}: pair {q} is evened out without the option: {a}, {b}");
            let suction = (o.rho[2 * q] - RHO0) + (o.rho[2 * q + 1] - RHO0) < 0.0;
            assert!((c == 0.0, d == 0.0) == (suction, suction), "{name}, fused {fused}: pair {q}: {c}, {d} with the option, {a}, {b} without");
            assert!(suction || fused || (c, d) == (a, b), "{name}: pair {q}: {c}, {d} with the option, {a}, {b} without");
            kept += (c == 0.0) as usize;
        }
        assert!((n / 4..3 * n / 4).contains(&kept), "{name}: {kept} of {n}");
    } }
}

/// Printed for suction_evening.py (validation/runs/M1-118/suction_evening), which takes this program only together with the release program of the same revision.
#[test]
fn host_tells_its_revision() { println!("revision {}", particlesimulation::CODE_REVISION); }

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::scene;
    use particlesimulation::Gpu;

    const DT: f64 = 1e-5;
    const BOTH: [(Precision, f64); 2] = [(Precision::F64, 1e-11), (Precision::F32, 3e-6)];

    fn solver(gpu: &Gpu, o: &Oil, bodies: &[RotatingBody], precision: Precision, new_order: bool, on: bool) -> Solver {
        let p = WcsphParams { precision, viscosity_pa_s: 0.1, riemann_dissipation_limiter: true, damping_time_s: 0.0, tensile_pressure_floor_pa: Some(-1e5), density_rate_from_new_velocity: new_order, speed_guard_fraction: 0.3, ..prm(on) };
        let groups = o.walls.iter().enumerate().map(|(i, _)| (i % (bodies.len() + 1)) as u32).collect();
        let wg = WallGeometry { groups, normals: vec![[0.0, 1.0, 0.0]; o.walls.len()], depths: vec![0.5 * DP; o.walls.len()] };
        let mut s = Solver::from_particles(gpu, &o.x, &o.rho, &o.walls, &wg, Domain { min: [-0.02; 3], max: [0.03; 3] }, 0.0, bodies, RHO0, derived(H, C0, M, DT), p).unwrap();
        s.gravity = G;
        s
    }

    /// With fixed walls and with two turning bodies (the kernel that splits the loads): the density rate changes by the host rule, forces and loads not by a bit.
    #[test]
    fn gpu_only_the_density_rate_changes_and_by_the_host_rule() {
        let gpu = Gpu::new(0).unwrap();
        let body = |axis, omega_rad_s| RotatingBody { origin_m: [0.005, -0.005, 0.005], axis, omega_rad_s, ramp_s: 0.0 };
        let turning = vec![body([0.0, 1.0, 0.0], 30.0), body([1.0, 0.0, 0.0], 10.0)];
        for (walls, bodies) in [(false, vec![]), (true, vec![]), (true, turning)] { for (precision, tol) in BOTH {
            let o = oil(walls);
            let run = |on| { let mut s = solver(&gpu, &o, &bodies, precision, false, on); s.record_loads = true;
                (s.rates_preview(&gpu).unwrap(), s.density_rates(&gpu).unwrap(), s.wall_loads_by_body(&gpu).unwrap()) };
            let (off, on) = (run(false), run(true));
            let what = format!("{precision:?}, walls {walls}, {} bodies", bodies.len());
            only_the_rule(&o, &vec![[0.0; 3]; o.x.len()], &off.1, &on.1, tol, &what);
            assert!(off.0 == on.0 && off.2 == on.2, "{what}: forces and loads stay");
        } }
    }

    /// The second pass of the locked scheme, which takes the density rate from the new velocity.
    #[test]
    fn gpu_the_pass_after_the_kick_has_the_rule() {
        let gpu = Gpu::new(0).unwrap();
        let o = oil(false);
        for (precision, tol) in BOTH {
            let run = |on| { let mut s = solver(&gpu, &o, &[], precision, true, on);
                let a = s.rates_preview(&gpu).unwrap();
                s.step(&gpu).unwrap();
                (a, s.density_rates(&gpu).unwrap()) };
            let (off, on) = (run(false), run(true));
            assert_eq!(off.0, on.0);
            let new: Vec<[f64; 3]> = off.0.iter().map(|a| a.map(|a| DT * a)).collect();
            only_the_rule(&o, &new, &off.1, &on.1, tol, &format!("{precision:?}"));
        }
    }

    /// Case file to run record with the locked scheme and its wall maps: the option is in the case of the record, and the run is another one.
    #[test]
    fn gpu_scene_with_the_locked_scheme_runs_with_it() {
        let gpu = Gpu::new(0).unwrap();
        let locked: serde_json::Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
        let run = |on: bool| {
            let mut c = json!({"scene": {"housing": {"size_m": [0.08, 0.06, 0.04]}, "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.04, 0.03, 0.02], "radius_m": 0.015, "length_m": 0.02}}, "omega_rad_s": 60.0, "ramp_s": 0.0}],
                "fill_height_m": 0.03, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49, "max_particles": 100000, "sample_every_steps": 20,
                "wcsph": {"end_time_s": 0.01, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "max_neighbours": 256}}});
            c["scene"]["wcsph"].as_object_mut().unwrap().extend(locked.as_object().unwrap().clone());
            if on { c["scene"]["wcsph"]["no_evening_under_suction"] = true.into(); }
            let CaseFile::Scene(c) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("scene") };
            scene::run(&gpu, &c, 0, None).unwrap().0
        };
        let (on, off) = (run(true), run(false));
        assert_ne!(on["history"], off["history"]);
    }
}
