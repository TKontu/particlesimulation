//! M1-074, host only: the case file reaches the DualSPHysics-like profile, contradictions are refused, and the host rule for the mirror point is right.
use particlesimulation::case::CaseFile;
use particlesimulation::scene::SceneCase;
use particlesimulation::wcsph::*;
use serde_json::{json, Value};

fn file(path: &str) -> Value { serde_json::from_str(&std::fs::read_to_string(format!("{}/../../cases/{path}", env!("CARGO_MANIFEST_DIR"))).unwrap()).unwrap() }

fn splash(extra: Value) -> Result<SceneCase, String> {
    let mut c = file("splash_collector/splash_collector.json");
    let w = c["scene"]["wcsph"].as_object_mut().unwrap();
    for (k, v) in extra.as_object().unwrap() { w.insert(k.clone(), v.clone()); }
    match CaseFile::parse(&c.to_string())? { CaseFile::Scene(s) => Ok(s), _ => panic!("scene") }
}

#[test]
fn the_profile_sets_every_term_from_the_case_file() {
    let c = splash(json!({"scheme_profile": "dualsphysics_like", "precision": "f32"})).unwrap();
    let w = &c.wcsph;
    assert_eq!((w.wall_pressure, w.wall_velocity, w.viscosity_form, w.precision), (WallPressure::MirrorPoint, WallVelocity::MirrorPoint, ViscosityForm::Morris, Precision::F32));
    assert_eq!((w.density_diffusion_delta, w.particle_shifting, w.density_reset_interval_steps, w.tensile_pressure_floor_pa), (0.1, 0.0, 0, None));
    assert!(w.wall_density_prescribed_velocity && w.density_rate_from_new_velocity && w.wall_acceleration_pressure);
    assert!(!w.riemann_dissipation_limiter && !w.wall_pressure_non_negative && !w.wall_dissipation_normal_only && !w.wall_no_penetration);
    c.derive().unwrap();
    assert!(wall_density_note(w).contains("dualsphysics_like"));
    // The file written into a record or a saved state can be read again and means the same.
    let again = CaseFile::parse(&json!({"scene": c}).to_string()).unwrap();
    assert!(matches!(again, CaseFile::Scene(s) if s == c));
    // It reaches the tank and the ring too.
    for (path, block) in [("hydrostatic/tank_h40.json", None), ("couette/couette.json", Some("couette"))] {
        let mut c = file(path);
        let b = match block { Some(b) => &mut c[b], None => &mut c };
        b["wcsph"]["scheme_profile"] = json!("dualsphysics_like");
        if block.is_some() { // the bundled ring asks for another viscous form and wall velocity
            assert!(CaseFile::parse(&c.to_string()).unwrap_err().contains("leave"));
            for k in ["viscosity_form", "wall_velocity"] { c["couette"]["wcsph"].as_object_mut().unwrap().remove(k); }
        }
        let w = match CaseFile::parse(&c.to_string()).unwrap() { CaseFile::Tank(t) => t.wcsph.unwrap(), CaseFile::Couette(t) => t.wcsph, _ => panic!() };
        assert_eq!(w.wall_pressure, WallPressure::MirrorPoint, "{path}");
    }
    // Without it nothing changes, and old files gain no key.
    let plain = splash(json!({})).unwrap();
    assert_eq!(plain.wcsph.wall_pressure, WallPressure::Pair);
    assert!(serde_json::to_value(&plain.wcsph).unwrap().get("scheme_profile").is_none());
}

#[test]
fn a_contradicting_option_is_refused() {
    for (key, value) in [("riemann_dissipation_limiter", json!(true)), ("particle_shifting", json!(2.0)), ("density_diffusion_delta", json!(0.0)), ("wall_pressure", json!("adami")),
                         ("wall_pressure", json!("pair")), ("wall_velocity", json!("shepard")), ("viscosity_form", json!("monaghan_central")), ("wall_density_prescribed_velocity", json!(false)),
                         ("density_rate_from_new_velocity", json!(false)), ("wall_acceleration_pressure", json!(false)), ("wall_pressure_non_negative", json!(true)), ("tensile_pressure_floor_pa", json!(0.0)),
                         ("density_reset_interval_steps", json!(13)), ("no_suction_below_kernel_sum", json!(0.5)), ("wall_density_ghost_within_spacings", json!(1.0)),
                         ("wall_dissipation_normal_only", json!(true)), ("wall_no_penetration", json!(true)), ("no_shift_at_walls", json!(true))] {
        let mut o = json!({"scheme_profile": "dualsphysics_like"});
        o[key] = value;
        let e = splash(o).unwrap_err();
        assert!(e.contains("scheme_profile") && e.contains(key), "{key}: {e}");
    }
    // Saying the same as the profile is no contradiction, also as a whole number.
    splash(json!({"scheme_profile": "dualsphysics_like", "particle_shifting": 0, "density_diffusion_delta": 0.1})).unwrap();
    assert!(splash(json!({"scheme_profile": "sphinxsys"})).is_err());
    // The walls of the profile are no option of their own, and a program cannot change a term behind its back.
    for prm in [WcsphParams { wall_pressure: WallPressure::MirrorPoint, ..Default::default() }, WcsphParams { wall_velocity: WallVelocity::MirrorPoint, ..Default::default() }] { assert!(validate_run_controls(&prm).unwrap_err().contains("scheme_profile")); }
    let on = SchemeProfile::DualsphysicsLike.on(&WcsphParams::default());
    validate_run_controls(&on).unwrap();
    assert!(validate_run_controls(&WcsphParams { particle_shifting: 2.0, ..on }).unwrap_err().contains("particle_shifting"));
}

const DP: f64 = 0.004;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const C0: f64 = 100.0;
const MASS: f64 = RHO0 * DP * DP * DP;

/// Liquid lattice around a point at the origin, shifted so that nothing is symmetric, kept where `keep` holds.
fn around(keep: impl Fn([f64; 3]) -> bool) -> Vec<[f64; 3]> {
    let r = || -5..5;
    r().flat_map(|i| r().flat_map(move |j| r().map(move |k| [(i as f64 + 0.31) * DP, (j as f64 + 0.17) * DP, (k as f64 + 0.43) * DP]))).filter(|p| keep(*p)).collect()
}

fn state(pos: &[[f64; 3]], rho: impl Fn([f64; 3]) -> f64, u: impl Fn([f64; 3]) -> [f64; 3], w: &MirrorWall) -> MirrorValues {
    let nb: Vec<_> = pos.iter().map(|p| (*p, u(*p), rho(*p))).collect();
    mirror_point_values(&nb, MASS, H, RHO0, C0, w)
}

#[test]
fn the_mirror_point_rule() {
    let n = [0.6, 0.0, 0.8];
    let wall = MirrorWall { normal: n, depth: 1.5 * DP, velocity: [1.0, 2.0, -0.5], g_eff: [3.0, -9.81, 40.0] };
    let gn = wall.g_eff[0] * n[0] + wall.g_eff[2] * n[2];
    // A linear density field is read exactly at the point, also with a free surface through the support; then the weight of the liquid down to the wall.
    let field = |p: [f64; 3]| RHO0 + 2.0 + 150.0 * p[0] - 90.0 * p[1] + 60.0 * p[2];
    for keep in [None, Some(-0.6 * DP)] {
        let pos = around(|p| keep.is_none_or(|z| p[2] > z));
        let v = state(&pos, field, |_| [0.0; 3], &wall);
        let want = C0 * C0 * 2.0 - RHO0 * gn * 2.0 * wall.depth;
        assert_eq!(v.rule, MirrorRule::FirstOrder);
        assert!((C0 * C0 * (v.density - RHO0) - want).abs() < 1e-6, "{v:?} {want}");
    }
    // No slip: 2 v_w - u at the point, without its part along the normal.
    let u = [0.3, -1.0, 0.7];
    let v = state(&around(|_| true), field, |_| u, &wall);
    let full: [f64; 3] = std::array::from_fn(|k| 2.0 * wall.velocity[k] - u[k]);
    let along: f64 = (0..3).map(|k| full[k] * n[k]).sum();
    for k in 0..3 { assert!((v.velocity[k] - (full[k] - along * n[k])).abs() < 1e-12, "{v:?}"); }
    // Little liquid: no suction from it, pressure is kept; nothing in reach: the wall particle is off.
    let far = around(|p| p[2] > 2.0 * DP);
    for (rho, want) in [(RHO0 - 1.0, RHO0), (RHO0 + 1.0, RHO0 + 1.0)] {
        let v = state(&far, |_| rho, |_| u, &MirrorWall { g_eff: [0.0; 3], ..wall });
        assert_eq!(v.rule, MirrorRule::Thin);
        assert!((v.density - want).abs() < 1e-9, "{v:?}");
    }
    // Enough of it but in one plane: the matrix has no inverse, the plain mean is taken, suction included.
    let sheet = around(|p| (p[2] - 0.43 * DP).abs() < 1e-9);
    let v = state(&sheet, |_| RHO0 - 1.0, |_| u, &MirrorWall { g_eff: [0.0; 3], ..wall });
    assert_eq!(v.rule, MirrorRule::Mean);
    assert!((v.density - (RHO0 - 1.0)).abs() < 1e-9, "{v:?}");
    let v = state(&[[2.0 * H, 0.0, 0.0]], |_| RHO0 + 5.0, |_| u, &wall);
    assert_eq!((v.rule, v.density), (MirrorRule::Off, 0.0));
}
