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
    let (r, _) = particlesimulation::scene::run(&gpu, &c, gpu.ctx.mem_get_info().unwrap().0).unwrap();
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
