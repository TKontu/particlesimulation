//! GPU test for the M1-013 N-body path: in the two-body scene each body's wall particles follow its own
//! prescribed rotation (opposite senses), the housing stays put and no fluid enters either body over a
//! short coarse run. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::case::CaseFile;
use particlesimulation::wcsph::{Solver, WallGeometry};
use particlesimulation::Gpu;

#[test]
fn gpu_two_bodies_follow_their_own_motions() {
    let CaseFile::Scene(mut c) = CaseFile::parse(include_str!("../../../cases/two_body/two_gears.json")).unwrap() else { panic!("scene") };
    c.spacing_m = 0.0015;
    for b in &mut c.bodies { b.ramp_s = 0.0; }
    let st = c.initial_state().unwrap();
    let d = c.derive().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let m = c.motions();
    assert!(m[0].omega_rad_s > 0.0 && m[1].omega_rad_s < 0.0);
    let wg = WallGeometry { groups: st.groups.clone(), normals: vec![[0.0; 3]; st.walls.len()], depths: vec![0.0; st.walls.len()] };
    let rho = vec![c.density_kg_m3; st.fluid.len()];
    let mut s = Solver::from_particles(&gpu, &st.fluid, &rho, &st.walls, &wg, st.domain, 0.0, &m, c.density_kg_m3, d, c.wcsph.clone()).unwrap();
    s.gravity = [0.0, -c.wcsph.gravity_m_s2, 0.0];
    let steps = 60;
    for _ in 0..steps { s.step(&gpu).unwrap(); }
    let t = (steps - 1) as f64 * d.dt_s;
    let all = gpu.read_back(&s.particles).unwrap();
    let nf = st.fluid.len();
    for (k, w0) in st.walls.iter().enumerate() {
        let g = st.groups[k] as usize;
        let want = if g == 0 { *w0 } else { m[g - 1].position(*w0, t) };
        for q in 0..3 { assert!((all[nf + k][q] - want[q]).abs() < 1e-15, "wall {k} group {g}"); }
    }
    let snap = s.snapshot(&gpu).unwrap();
    let angles: Vec<f64> = m.iter().map(|b| b.angle(t)).collect();
    assert!(angles[0] > 0.0 && angles[1] < 0.0);
    for (b, (inside, deep)) in c.inside_counts(&snap.pos, &angles, c.spacing_m).into_iter().enumerate() {
        assert_eq!(deep, 0, "body {b}: {inside} inside, {deep} deeper than a spacing");
    }
}

/// M1-018: the scene record names each body's own load series and its torque axis; the series add up to the
/// moving-body total the record already had. (At 5c24579 the record has only the total: no `body_loads`.)
#[test]
fn gpu_scene_record_reports_each_body_load() {
    let CaseFile::Scene(mut c) = CaseFile::parse(include_str!("../../../cases/two_body/two_gears.json")).unwrap() else { panic!("scene") };
    c.spacing_m = 0.0015;
    c.wcsph.end_time_s = 0.004;
    c.sample_every_steps = 20;
    for b in &mut c.bodies { b.ramp_s = 0.0; }
    let gpu = Gpu::new(0).unwrap();
    let (r, _) = particlesimulation::scene::run(&gpu, &c, gpu.ctx.mem_get_info().unwrap().0, None).unwrap();
    let total = r["history"].as_array().unwrap();
    let bodies = r["body_loads"]["bodies"].as_array().expect("one load series per body");
    assert_eq!(bodies.len(), 2);
    assert!(total.len() > 2);
    let f = |v: &serde_json::Value, q: usize| v[q].as_f64().unwrap();
    for (b, spec) in bodies.iter().zip(&c.bodies) {
        assert_eq!(b["label"], spec.label);
        for q in 0..3 { assert_eq!(f(&b["torque_axis"]["origin_m"], q), spec.shape.centre()[q]); }
        assert_eq!(b["series"].as_array().unwrap().len(), total.len());
    }
    for (k, row) in total.iter().enumerate() {
        let (a, b) = (&bodies[0]["series"][k], &bodies[1]["series"][k]);
        assert!(f(a, 0) == f(row, 0) && f(b, 0) == f(row, 0));
        for q in 0..3 {
            let (x, y, t) = (f(&a[1], q), f(&b[1], q), f(&row[2], q));
            assert!((x + y - t).abs() <= 1e-12 * (x.abs() + y.abs() + 1.0), "sample {k} axis {q}: {x} + {y} vs {t}");
        }
    }
    // Opposite rotations: the fluid drags against each body, so the torques have opposite signs.
    let last = total.len() - 1;
    let (t0, t1) = (f(&bodies[0]["series"][last], 2), f(&bodies[1]["series"][last], 2));
    assert!(t0 < 0.0 && t1 > 0.0, "{t0} {t1}");
    assert_eq!(r["body_loads"]["sum_check"]["within_tolerance"], true);
}

/// M1-050: a small tank with its window below the level. Liquid runs in by itself, is counted once and comes back behind the
/// tank; the ledger closes on every step, ids stay unique and no liquid is inside the tank. Opt-in scheme of M1-045: with the
/// default one the same window passes about a tenth of the flow (validation/runs/M1-050/NOTES.md).
#[test]
fn gpu_window_flow_is_counted_and_returned() {
    let case = r#"{"scene": {
        "housing": {"size_m": [0.12, 0.06, 0.04]},
        "bodies": [{"label": "tank", "shape": {"box": {"centre_m": [0.06, 0.03, 0.02], "size_m": [0.03, 0.06, 0.024]}}}],
        "circulation": {
            "window": {"body": "tank", "centre_m": [0.045, 0.024, 0.02], "normal": [1, 0, 0], "axis_u": [0, 1, 0], "half_extents_m": [0.006, 0.006]},
            "return": {"centre_m": [0.1, 0.048, 0.02], "normal": [0, -1, 0], "axis_u": [1, 0, 0], "half_extents_m": [0.006, 0.01], "max_flow_m3_s": 2e-4, "averaging_s": 0.02},
            "gauges": [{"name": "near", "min_m": [0, 0, 0], "max_m": [0.04, 0.05, 0.04]}],
            "readback_interval_steps": 20},
        "fill_height_m": 0.036, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49,
        "max_particles": 100000, "sample_every_steps": 100,
        "wcsph": {"end_time_s": 0.12, "viscosity_pa_s": 0.02, "damping_time_s": 0.0, "max_neighbours": 256, "guard_interval_steps": 50,
            "riemann_dissipation_limiter": true, "density_diffusion_delta": 0.1, "particle_shifting": 2.0,
            "wall_pressure_non_negative": true, "tensile_pressure_floor_pa": 0.0}}}"#;
    let CaseFile::Scene(c) = CaseFile::parse(case).unwrap() else { panic!("scene") };
    let gpu = Gpu::new(0).unwrap();
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let (r, pass) = particlesimulation::scene::run(&gpu, &c, free, None).unwrap();
    let k = &r["circulation"];
    println!("{} {} {}", k["ledger"], k["stopped"], r["fluid_inside_bodies_end"]);
    assert!(pass, "{}", r["acceptance"]);
    let n = |v: &serde_json::Value| v.as_u64().unwrap();
    let l = &k["ledger"];
    assert_eq!((n(&l["max_abs_residual"]), n(&l["steps_checked"]), n(&l["emit_deficit"]), n(&l["max_escaped"])), (0, n(&r["steps"]), 0, 0));
    let (n0, counted, returned) = (n(&k["initial_particles"]), n(&l["drained"]), n(&l["emitted"]));
    assert!(counted > 300 && returned > counted / 2 && returned <= counted && n(&l["active"]) + counted == n0 + returned, "{l}");
    assert_eq!(n(&l["next_id"]), n0 + returned, "every returned particle has a new id");
    assert_eq!(r["fluid_inside_bodies_end"][0]["inside"], 0, "liquid in the tank");
    let w = &r["fluid_inside_housing_walls_end"];
    println!("inside the housing walls: {w}");
    assert!(w["inside"].is_u64() && w["deeper_than_spacing"].as_u64() <= w["inside"].as_u64() && w["max_depth_m"].is_f64(), "{w}");
    // Every readback: never more returned than counted.
    for row in k["series"].as_array().unwrap() { assert!(row[2].as_f64() <= row[1].as_f64(), "{row}"); }
    // Counting only: the same case without the return loses what it counts.
    let mut open = c.clone();
    open.circulation.as_mut().unwrap().return_flow = None;
    open.wcsph.end_time_s = 0.04;
    let (r, pass) = particlesimulation::scene::run(&gpu, &open, free, None).unwrap();
    let l = &r["circulation"]["ledger"];
    assert!(pass && n(&l["emitted"]) == 0 && n(&l["drained"]) > 50 && n(&l["active"]) + n(&l["drained"]) == n0, "{l}");
    // A return that asks for more than was counted finds the pool empty: a clear error, no silent loss.
    let circ = c.circulation.clone().unwrap();
    let (mut solver, _, _) = particlesimulation::scene::build_solver(&gpu, &c).unwrap();
    solver.pool.as_mut().unwrap().update_return(0, circ.return_flow.as_ref().unwrap(), 1_000_000);
    for _ in 0..80 { solver.step(&gpu).unwrap(); }
    let e = particlesimulation::scene::circulate(&gpu, &circ, &mut solver).unwrap_err().to_string();
    assert!(e.contains("particle pool empty"), "{e}");
}
