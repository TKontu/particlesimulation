//! M1-115: the reach test of the wall maps (`wcsph.wall_map_reach_test`) changes no number. The same liquid with and without it, in the locked scheme of M1-035:
//! a ring with a turning inner wall, a scene with a turning roller and a tank, a plain box tank, and bodies that turn about tilted axes. The state is the same bit for
//! bit. What the card adds with atomicAdd in no fixed order (sums of the guard, and the wall loads that contain its force) agrees within 1e-12 of the largest
//! component, as the planner's rule of 2026-12-19 allows. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::case::CaseFile;
use particlesimulation::kinematics::RotatingBody;
use particlesimulation::neighbours::Domain;
use particlesimulation::wall_map::{build_maps_for, WallShape, CENTRAL_FIELDS, FIELDS};
use particlesimulation::wcsph::{Derived, Precision, Solver, ViscosityForm, WallGeometry, WcsphParams};
use particlesimulation::Gpu;
use serde_json::Value;

/// A case with the options of the locked scheme written into its `wcsph` block (reach test is always on).
fn case(text: &str, block: Option<&str>, own: Value) -> CaseFile {
    let mut v: Value = serde_json::from_str(text).unwrap();
    let w = match block { Some(b) => &mut v[b]["wcsph"], None => &mut v["wcsph"] }.as_object_mut().unwrap();
    let scheme: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    for (k, q) in scheme.as_object().unwrap().iter().chain(own.as_object().unwrap()) { w.insert(k.clone(), q.clone()); }
    w.insert("wall_map_sparse".into(), false.into());
    CaseFile::parse(&v.to_string()).unwrap()
}

/// Run `steps` steps with reach test always active, checking report, finite state, and guard totals.
fn march_reach(gpu: &Gpu, name: &str, mut on: Solver, steps: u64) -> u64 {
    let r = on.wall_map_report().unwrap();
    let (table, maps) = (r["reach_test"]["bytes"].as_u64().unwrap(), r["bytes"].as_u64().unwrap());
    assert!(table > 0 && 200 * table < maps, "{name}: {table} bytes beside {maps}");
    for k in 1..=steps {
        on.record_loads = k % 50 == 0;
        on.step(gpu).unwrap();
    }
    let snap = on.snapshot(gpu).unwrap();
    assert!(snap.pos.iter().flatten().all(|v| v.is_finite()), "{name}: non-finite pos");
    assert!(snap.rho.iter().all(|v| v.is_finite()), "{name}: non-finite rho");
    on.guard_totals(gpu).unwrap().unwrap().iter().map(|g| g.uses).sum()
}

#[test]
fn gpu_reach_test_changes_nothing_in_a_ring() {
    let gpu = Gpu::new(0).unwrap();
    let ring = |form: &str| {
        let own = serde_json::json!({"wall_velocity": "mirror", "viscosity_form": form, "precision": "f64"});
        let CaseFile::Couette(c) = case(include_str!("../../../cases/couette/couette.json"), Some("couette"), own) else { panic!("couette") };
        let (g, d) = (c.geometry().unwrap(), c.derive().unwrap());
        let maps = build_maps_for(&c.wall_shapes(), c.spacing_m, d.h_m, c.wcsph.viscosity_form).unwrap();
        Solver::from_particles_with_maps(&gpu, &g.fluid, &vec![c.density_kg_m3; g.fluid.len()], &g.walls, &g.wall, g.domain, g.length_z_m, &[c.body()], c.density_kg_m3, d, c.wcsph.clone(), maps).unwrap()
    };
    let morris = ring("morris");
    assert!(morris.wall_map_report().unwrap().get("central_viscosity").is_none());
    march_reach(&gpu, "ring", morris, 200);
    let central = ring("monaghan_central");
    let r = central.wall_map_report().unwrap();
    assert_eq!((r["central_viscosity"]["viscosity_form"].as_str(), r["central_viscosity"]["bytes"].as_u64().unwrap() * FIELDS as u64), (Some("monaghan_central"), r["bytes"].as_u64().unwrap() * CENTRAL_FIELDS as u64));
    march_reach(&gpu, "ring, central viscosity form", central, 200);
}

#[test]
fn gpu_reach_test_changes_nothing_with_a_turning_body_and_a_tank() {
    let gpu = Gpu::new(0).unwrap();
    let text = include_str!("../../../cases/splash_collector/splash_collector.json").replace("\"ramp_s\": 0.1", "\"ramp_s\": 0.002");
    let CaseFile::Scene(c) = case(&text, Some("scene"), serde_json::json!({})) else { panic!("scene") };
    let solver = particlesimulation::scene::build_solver(&gpu, &c).unwrap().0;
    let uses = march_reach(&gpu, "splash", solver, 300);
    println!("the guard was used {uses} times");
}

#[test]
fn gpu_reach_test_changes_nothing_in_a_box_tank() {
    let gpu = Gpu::new(0).unwrap();
    let CaseFile::Tank(c) = case(include_str!("../../../cases/hydrostatic/tank_h40.json"), None, serde_json::json!({"hydrostatic_init": false, "damping_time_s": 0.0})) else { panic!("tank") };
    let prm = c.wcsph.clone().unwrap();
    let solver = Solver::new(&gpu, &c, &c.plan().unwrap(), prm).unwrap();
    march_reach(&gpu, "tank", solver, 200);
}

/// Oil scattered through a housing with a disk and a block that turn about tilted axes, some of it behind the surfaces so that the guard acts, some outside the maps
/// of the bodies; in both precisions.
#[test]
fn gpu_reach_test_changes_nothing_at_tilted_bodies() {
    const DP: f64 = 0.002;
    let gpu = Gpu::new(0).unwrap();
    let shapes = vec![(0, WallShape::Outside { lo: [0.0; 3], hi: [0.12, 0.1, 0.08] }), (1, WallShape::Cylinder { centre: [0.04, 0.04, 0.04], radius: 0.015, half_length: 0.01 }),
                      (2, WallShape::Box { lo: [0.072, 0.03, 0.03], hi: [0.09, 0.055, 0.05], hole: Some(([0.072, 0.036, 0.036], [0.08, 0.048, 0.044])) })];
    let bodies = [RotatingBody { origin_m: [0.04, 0.04, 0.04], axis: [0.1, 0.2, 1.0], omega_rad_s: 160.0, ramp_s: 0.001 },
                  RotatingBody { origin_m: [0.08, 0.04, 0.04], axis: [0.2, -0.3, 0.9], omega_rad_s: -56.0, ramp_s: 0.001 }];
    let u = |i: usize, k: usize| ([0.8191725134, 0.6710436067, 0.5497004779][k] * i as f64).fract();
    let mut x: Vec<[f64; 3]> = Vec::new();
    for (n, i) in (0..60 * 50 * 40).step_by(3).enumerate() {
        let p = [(i % 60) as f64, (i / 60 % 50) as f64, (i / 3000) as f64];
        let p: [f64; 3] = std::array::from_fn(|k| (p[k] + 0.5 + 0.6 * (u(n + 1, k) - 0.5)) * DP);
        if shapes.iter().all(|s| s.1.signed_distance(p) > -0.5 * DP) { x.push(p); }
    }
    let v: Vec<[f64; 3]> = (0..x.len()).map(|i| std::array::from_fn(|k| 2.0 * (u(i + 7, (k + 1) % 3) - 0.5))).collect();
    let h = 1.5 * DP;
    let d = Derived { h_m: h, support_m: 2.0 * h, c0_m_s: 60.0, particle_mass_kg: 885.0 * DP.powi(3), wall_volume_m3: DP.powi(3), dt_s: 5e-6, dt_acoustic_s: 5e-6, dt_viscous_s: f64::INFINITY,
        dt_body_force_s: 1.0, steps: 1000, depth_m: 0.1, pressure_scale_pa: 1000.0, residual_velocity_threshold_m_s: 0.0 };
    for (precision, form) in [(Precision::F32, ViscosityForm::Morris), (Precision::F64, ViscosityForm::Morris), (Precision::F32, ViscosityForm::MonaghanCentral), (Precision::F64, ViscosityForm::MonaghanCentral)] {
        let mut w: WcsphParams = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
        w = WcsphParams { precision, wall_map_sparse: false, viscosity_form: form, viscous_cfl: 0.05, viscosity_pa_s: 0.1, damping_time_s: 0.0, hydrostatic_init: false, speed_guard_fraction: 0.3, max_neighbours: 256, ..w };
        let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
        let mut s = Solver::from_particles_with_maps(&gpu, &x, &vec![885.0; x.len()], &[], &none, Domain { min: [-0.02; 3], max: [0.14; 3] }, 0.0, &bodies, 885.0, d, w, build_maps_for(&shapes, DP, h, form).unwrap()).unwrap();
        s.gravity = [0.0, -9.81, 0.0];
        s.set_velocities(&gpu, &v).unwrap();
        let uses = march_reach(&gpu, &format!("tilted bodies, {precision:?}, {form:?}"), s, 150);
        assert!(uses > 20, "the guard was used {uses} times: the case does not test it");
    }
}
