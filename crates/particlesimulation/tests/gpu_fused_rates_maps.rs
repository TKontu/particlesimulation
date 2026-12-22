//! M1-115 (Tier-1 Step 1): opt-in `wcsph.fused_rates_maps` (requires `exact_wall_map` + `wall_map_reach_test`).
//! Host tests verify default-off serialization, validation in `wall_map::check_settings`, and saved-state case-hash
//! invariance. GPU tests (`--features gpu`) verify bit-exact particle states (`pos, vel, rho`) and `<= 1e-12`
//! wall-load / guard-total parity comparing `fused_rates_maps: false` vs `true` across `ring` (`morris` and
//! `monaghan_central`), `splash` (`f32`, with `shift_single_precision: true` and `false`), `tank`, and
//! `tilted_bodies` (`f32`/`f64`, `morris`/`monaghan_central`, plus `wall_map_half: true` with `morris`).
use particlesimulation::case::CaseFile;
use particlesimulation::saved_state::case_hash;
use particlesimulation::wcsph::{validate_run_controls, WcsphParams};
use serde_json::{json, Value};

const OPTION: &str = "fused_rates_maps";

#[test]
fn host_fused_rates_maps_default_off_and_serialization() {
    let def = WcsphParams::default();
    assert!(!def.fused_rates_maps);
    let v = serde_json::to_value(&def).unwrap();
    assert!(v.get(OPTION).is_none(), "false must be omitted from serialized records");
    let mut on = def.clone();
    on.fused_rates_maps = true;
    assert_eq!(serde_json::to_value(&on).unwrap()[OPTION], true);
}

#[test]
fn host_fused_rates_maps_validation() {
    let mut p = WcsphParams::default();
    p.fused_rates_maps = true;
    let err = validate_run_controls(&p).unwrap_err();
    assert!(err.contains(OPTION) && err.contains("exact_wall_map"), "{err}");

    p.exact_wall_map = true;
    let err = validate_run_controls(&p).unwrap_err();
    assert!(err.contains(OPTION) && err.contains("wall_map_reach_test"), "{err}");

    p.wall_map_reach_test = true;
    validate_run_controls(&p).unwrap();

    // Also accepted with locked M1-035 scheme + wall_map_reach_test + shift_single_precision.
    let mut scheme: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    scheme["wall_map_reach_test"] = json!(true);
    scheme["shift_single_precision"] = json!(true);
    scheme[OPTION] = json!(true);
    let prm: WcsphParams = serde_json::from_value(scheme).unwrap();
    validate_run_controls(&prm).unwrap();
}

#[test]
fn host_fused_rates_maps_saved_state_case_hash_invariant() {
    let mut base_v: Value = serde_json::from_str(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap();
    let scheme: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    {
        let w = base_v["scene"]["wcsph"].as_object_mut().unwrap();
        for (k, q) in scheme.as_object().unwrap() { w.insert(k.clone(), q.clone()); }
        w.insert("wall_map_reach_test".into(), json!(true));
    }
    let CaseFile::Scene(off_case) = CaseFile::parse(&base_v.to_string()).unwrap() else { panic!("scene") };
    base_v["scene"]["wcsph"].as_object_mut().unwrap().insert(OPTION.into(), json!(true));
    let CaseFile::Scene(on_case) = CaseFile::parse(&base_v.to_string()).unwrap() else { panic!("scene") };
    assert!(!off_case.wcsph.fused_rates_maps);
    assert!(on_case.wcsph.fused_rates_maps);
    assert_eq!(case_hash(&off_case).unwrap(), case_hash(&on_case).unwrap(), "saved states must resume directly across fused_rates_maps");
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps_for, WallShape};
    use particlesimulation::wcsph::{BodyLoads, Derived, Precision, Solver, ViscosityForm, WallGeometry, WallLoad};
    use particlesimulation::Gpu;

    fn case(text: &str, block: Option<&str>, own: Value, fused: bool) -> CaseFile {
        let mut v: Value = serde_json::from_str(text).unwrap();
        let w = match block { Some(b) => &mut v[b]["wcsph"], None => &mut v["wcsph"] }.as_object_mut().unwrap();
        let scheme: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
        for (k, q) in scheme.as_object().unwrap().iter().chain(own.as_object().unwrap()) { w.insert(k.clone(), q.clone()); }
        w.insert("wall_map_reach_test".into(), true.into());
        if fused { w.insert(OPTION.into(), true.into()); }
        CaseFile::parse(&v.to_string()).unwrap()
    }

    fn bits(v: &[[f64; 3]]) -> Vec<[u64; 3]> { v.iter().map(|p| p.map(f64::to_bits)).collect() }

    fn near(a: &[f64], b: &[f64], what: &str) {
        let most = a.iter().chain(b).fold(0.0f64, |m, v| m.max(v.abs()));
        for (x, y) in a.iter().zip(b) {
            assert!((x - y).abs() <= 1e-12 * most.max(1e-30), "{what}: {a:?} vs {b:?}");
        }
    }

    fn same_loads(a: &BodyLoads, b: &BodyLoads, what: &str) {
        let all = |l: &BodyLoads| -> Vec<WallLoad> {
            [l.stationary, l.moving_total].into_iter().chain(l.bodies.iter().copied()).collect()
        };
        let (a, b) = (all(a), all(b));
        assert_eq!(a.len(), b.len());
        for (p, q) in a.iter().zip(&b) {
            near(&p.force_n, &q.force_n, what);
            near(&p.moment_origin_nm, &q.moment_origin_nm, what);
        }
    }

    /// Runs `steps` steps on `off` (`fused_rates_maps: false`) and `on` (`fused_rates_maps: true`), verifying
    /// bit-exact particle state (`pos, vel, rho`) and `<= 1e-12` wall-load and guard-total parity.
    fn march(gpu: &Gpu, name: &str, mut off: Solver, mut on: Solver, steps: u64) -> u64 {
        for k in 1..=steps {
            for s in [&mut off, &mut on] {
                s.record_loads = k % 50 == 0;
                s.step(gpu).unwrap();
            }
            if k % 50 != 0 { continue; }
            let (a, b) = (off.snapshot(gpu).unwrap(), on.snapshot(gpu).unwrap());
            let differ = (0..a.pos.len())
                .filter(|&i| {
                    bits(&a.pos[i..i + 1]) != bits(&b.pos[i..i + 1])
                        || bits(&a.vel[i..i + 1]) != bits(&b.vel[i..i + 1])
                        || a.rho[i].to_bits() != b.rho[i].to_bits()
                })
                .count();
            assert_eq!(differ, 0, "{name}, step {k}: {differ} of {} particles differ", a.pos.len());
            same_loads(
                &off.wall_loads_by_body(gpu).unwrap(),
                &on.wall_loads_by_body(gpu).unwrap(),
                &format!("{name}, step {k}: loads"),
            );
            let bit = |v: Vec<f64>| v.into_iter().map(f64::to_bits).collect::<Vec<_>>();
            assert!(
                bit(off.density_rates(gpu).unwrap()) == bit(on.density_rates(gpu).unwrap()),
                "{name}, step {k}: post-step density rates"
            );
        }
        let (a, b) = (off.guard_totals(gpu).unwrap().unwrap(), on.guard_totals(gpu).unwrap().unwrap());
        for (p, q) in a.iter().zip(&b) {
            assert_eq!(p.uses, q.uses, "{name}");
            near(&p.impulse_n_s, &q.impulse_n_s, name);
            near(&p.moment_origin_nm_s, &q.moment_origin_nm_s, name);
            near(&[p.energy_j], &[q.energy_j], name);
            near(&[p.moved_m], &[q.moved_m], name);
        }
        let (u, v) = (off.guard_state(gpu).unwrap().unwrap(), on.guard_state(gpu).unwrap().unwrap());
        assert_eq!(u[9 * a.len()..], v[9 * a.len()..], "{name}: guard uses per particle");
        assert!(
            bits(&off.rates_preview(gpu).unwrap()) == bits(&on.rates_preview(gpu).unwrap()),
            "{name}: rates_preview accelerations"
        );
        a.iter().map(|g| g.uses).sum()
    }

    #[test]
    fn gpu_fused_rates_maps_ring_morris_and_central() {
        let gpu = Gpu::new(0).unwrap();
        let ring = |fused: bool, form: &str| {
            let own = json!({"wall_velocity": "mirror", "viscosity_form": form});
            let CaseFile::Couette(c) = case(include_str!("../../../cases/couette/couette.json"), Some("couette"), own, fused) else {
                panic!("couette")
            };
            let (g, d) = (c.geometry().unwrap(), c.derive().unwrap());
            let maps = build_maps_for(&c.wall_shapes(), c.spacing_m, d.h_m, c.wcsph.viscosity_form).unwrap();
            Solver::from_particles_with_maps(
                &gpu, &g.fluid, &vec![c.density_kg_m3; g.fluid.len()], &g.walls, &g.wall,
                g.domain, g.length_z_m, &[c.body()], c.density_kg_m3, d, c.wcsph.clone(), maps,
            ).unwrap()
        };
        march(&gpu, "ring morris", ring(false, "morris"), ring(true, "morris"), 400);
        march(&gpu, "ring monaghan_central", ring(false, "monaghan_central"), ring(true, "monaghan_central"), 400);
    }

    #[test]
    fn gpu_fused_rates_maps_splash_shift_f32_and_f64() {
        let gpu = Gpu::new(0).unwrap();
        let text = include_str!("../../../cases/splash_collector/splash_collector.json").replace("\"ramp_s\": 0.1", "\"ramp_s\": 0.002");
        for shift_f32 in [false, true] {
            let scene = |fused: bool| {
                let own = json!({"shift_single_precision": shift_f32});
                let CaseFile::Scene(c) = case(&text, Some("scene"), own, fused) else { panic!("scene") };
                particlesimulation::scene::build_solver(&gpu, &c).unwrap().0
            };
            let uses = march(&gpu, &format!("splash shift_f32={shift_f32}"), scene(false), scene(true), 400);
            println!("splash shift_f32={shift_f32}: guard uses = {uses}");
        }
    }

    #[test]
    fn gpu_fused_rates_maps_tank() {
        let gpu = Gpu::new(0).unwrap();
        let tank = |fused: bool| {
            let CaseFile::Tank(c) = case(
                include_str!("../../../cases/hydrostatic/tank_h40.json"),
                None,
                json!({"hydrostatic_init": false, "damping_time_s": 0.0}),
                fused,
            ) else { panic!("tank") };
            let prm = c.wcsph.clone().unwrap();
            Solver::new(&gpu, &c, &c.plan().unwrap(), prm).unwrap()
        };
        march(&gpu, "tank", tank(false), tank(true), 400);
    }

    #[test]
    fn gpu_fused_rates_maps_tilted_bodies_all_modes() {
        const DP: f64 = 0.002;
        let gpu = Gpu::new(0).unwrap();
        let shapes = vec![
            (0, WallShape::Outside { lo: [0.0; 3], hi: [0.12, 0.1, 0.08] }),
            (1, WallShape::Cylinder { centre: [0.04, 0.04, 0.04], radius: 0.015, half_length: 0.01 }),
            (2, WallShape::Box { lo: [0.072, 0.03, 0.03], hi: [0.09, 0.055, 0.05], hole: Some(([0.072, 0.036, 0.036], [0.08, 0.048, 0.044])) }),
        ];
        let bodies = [
            RotatingBody { origin_m: [0.04, 0.04, 0.04], axis: [0.1, 0.2, 1.0], omega_rad_s: 160.0, ramp_s: 0.001 },
            RotatingBody { origin_m: [0.08, 0.04, 0.04], axis: [0.2, -0.3, 0.9], omega_rad_s: -56.0, ramp_s: 0.001 },
        ];
        let u = |i: usize, k: usize| ([0.8191725134, 0.6710436067, 0.5497004779][k] * i as f64).fract();
        let mut x: Vec<[f64; 3]> = Vec::new();
        for (n, i) in (0..60 * 50 * 40).step_by(3).enumerate() {
            let p = [(i % 60) as f64, (i / 60 % 50) as f64, (i / 3000) as f64];
            let p: [f64; 3] = std::array::from_fn(|k| (p[k] + 0.5 + 0.6 * (u(n + 1, k) - 0.5)) * DP);
            if shapes.iter().all(|s| s.1.signed_distance(p) > -0.5 * DP) { x.push(p); }
        }
        let v: Vec<[f64; 3]> = (0..x.len()).map(|i| std::array::from_fn(|k| 2.0 * (u(i + 7, (k + 1) % 3) - 0.5))).collect();
        let h = 1.5 * DP;
        let d = Derived {
            h_m: h, support_m: 2.0 * h, c0_m_s: 60.0, particle_mass_kg: 885.0 * DP.powi(3), wall_volume_m3: DP.powi(3),
            dt_s: 5e-6, dt_acoustic_s: 5e-6, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: 1000,
            depth_m: 0.1, pressure_scale_pa: 1000.0, residual_velocity_threshold_m_s: 0.0,
        };
        let configs = [
            (Precision::F32, ViscosityForm::Morris, false),
            (Precision::F64, ViscosityForm::Morris, false),
            (Precision::F32, ViscosityForm::MonaghanCentral, false),
            (Precision::F64, ViscosityForm::MonaghanCentral, false),
            (Precision::F32, ViscosityForm::Morris, true),
        ];
        for (precision, form, wall_map_half) in configs {
            let solver = |fused: bool| {
                let mut w: WcsphParams = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
                w = WcsphParams {
                    precision,
                    viscosity_form: form,
                    viscous_cfl: 0.05,
                    wall_map_reach_test: true,
                    wall_map_half,
                    fused_rates_maps: fused,
                    viscosity_pa_s: 0.1,
                    damping_time_s: 0.0,
                    hydrostatic_init: false,
                    speed_guard_fraction: 0.3,
                    max_neighbours: 256,
                    ..w
                };
                let none = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };
                let mut s = Solver::from_particles_with_maps(
                    &gpu, &x, &vec![885.0; x.len()], &[], &none,
                    Domain { min: [-0.02; 3], max: [0.14; 3] }, 0.0, &bodies, 885.0, d, w,
                    build_maps_for(&shapes, DP, h, form).unwrap(),
                ).unwrap();
                s.gravity = [0.0, -9.81, 0.0];
                s.set_velocities(&gpu, &v).unwrap();
                s
            };
            let label = format!("tilted bodies, {precision:?}, {form:?}, half={wall_map_half}");
            let uses = march(&gpu, &label, solver(false), solver(true), 250);
            assert!(uses > 20, "{label}: guard used {uses} times");
        }
    }
}
