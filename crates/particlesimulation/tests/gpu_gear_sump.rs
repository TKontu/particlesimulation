//! GPU test for the M1-003 gear-sump path: the gear's wall particles follow the prescribed rotation
//! through the M1-002 motion path, gravity acts along −y, and no fluid enters the gear over a short
//! coarse run with the wall-acceleration pressure term on. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::gear_sump::{check_geometry, GearSumpCase};
use particlesimulation::wcsph::{Solver, WallGeometry};
use particlesimulation::Gpu;

#[test]
fn gpu_gear_walls_rotate_and_fluid_stays_outside() {
    let v: serde_json::Value = serde_json::from_str(include_str!("../../../cases/gear_sump/gear_sump.json")).unwrap();
    let mut c: GearSumpCase = serde_json::from_value(v["gear_sump"].clone()).unwrap();
    c.spacing_m = 0.0015; // coarse: 3.3 particles across a tooth
    c.ramp_s = 0.0; // impulsive start so the gear turns visibly in a few steps
    let fill = c.fill_height_m;
    let st = c.initial_state(fill).unwrap();
    let d = c.derive(fill).unwrap();
    let gpu = Gpu::new(0).unwrap();
    let body = c.body();
    let wg = WallGeometry { groups: st.groups.clone(), normals: vec![[0.0; 3]; st.walls.len()], depths: vec![0.0; st.walls.len()] };
    let rho = vec![c.density_kg_m3; st.fluid.len()];
    let mut s = Solver::from_particles(&gpu, &st.fluid, &rho, &st.walls, &wg, st.domain, 0.0, Some(body), c.density_kg_m3, d, c.wcsph.clone()).unwrap();
    assert!(s.prm.wall_acceleration_pressure);
    s.gravity = [0.0, -c.wcsph.gravity_m_s2, 0.0];
    let steps = 60;
    for _ in 0..steps { s.step(&gpu).unwrap(); }
    let t = (steps - 1) as f64 * d.dt_s;
    let all = gpu.read_back(&s.particles).unwrap();
    let nf = st.fluid.len();
    for (k, w0) in st.walls.iter().enumerate() {
        let want = if st.groups[k] == 1 { body.position(*w0, t) } else { *w0 };
        for q in 0..3 { assert!((all[nf + k][q] - want[q]).abs() < 1e-15, "wall {k}"); }
    }
    let snap = s.snapshot(&gpu).unwrap();
    // Liquid started at uniform rho0 (no hydrostatic init): gravity pulls it down along −y first.
    let vy: f64 = snap.vel.iter().map(|v| v[1]).sum::<f64>() / nf as f64;
    let vz: f64 = snap.vel.iter().map(|v| v[2]).sum::<f64>() / nf as f64; // signed: ~0 by z symmetry
    assert!(vy < 0.0 && vy.abs() > 10.0 * vz.abs(), "mean vy {vy}, mean vz {vz}");
    let chk = check_geometry(&snap.pos, &all[nf..], &c.housing, &c.gear, body.angle(t), 3.0 * c.spacing_m);
    assert!(chk.pass, "{chk:?}");
}
