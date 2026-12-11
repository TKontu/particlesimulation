//! GPU tests for the M1-002 motion path: moving wall particles follow the host kinematics, the
//! periodic-z neighbour search matches a minimum-image host oracle. Need a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::couette::CouetteCase;
use particlesimulation::neighbours::{Domain, NeighbourSearch};
use particlesimulation::wcsph::Solver;
use particlesimulation::Gpu;

fn coarse() -> CouetteCase {
    let v: serde_json::Value = serde_json::from_str(include_str!("../../../cases/couette/couette.json")).unwrap();
    let mut c: CouetteCase = serde_json::from_value(v["couette"].clone()).unwrap();
    c.spacing_m = 0.001; // 10 particles across the gap
    c.length_z_m = 0.01; // >= 3 cells of 2h = 3 mm
    c.sample_radii_m = vec![0.013, 0.014, 0.015, 0.016, 0.017];
    c
}

#[test]
fn gpu_moving_walls_follow_prescribed_rotation() {
    let c = coarse();
    let geo = c.geometry().unwrap();
    let d = c.derive().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let body = c.body();
    let mut s = Solver::from_particles(&gpu, &geo.fluid, &vec![c.density_kg_m3; geo.fluid.len()], &geo.walls, &geo.wall,
        geo.domain, geo.length_z_m, Some(body), c.density_kg_m3, d, c.wcsph.clone()).unwrap();
    let steps = 40;
    for _ in 0..steps { s.step(&gpu).unwrap(); }
    // Walls were last placed at the start of the last step, t = (steps - 1) dt.
    let t = (steps - 1) as f64 * d.dt_s;
    let all = gpu.read_back(&s.particles).unwrap();
    let nf = geo.fluid.len();
    let mut moved = 0;
    for (k, w0) in geo.walls.iter().enumerate() {
        let want = if geo.wall.groups[k] == 1 { moved += 1; body.position(*w0, t) } else { *w0 };
        for q in 0..3 { assert!((all[nf + k][q] - want[q]).abs() < 1e-15, "wall {k}: {:?} vs {want:?}", all[nf + k]); }
    }
    assert!(moved > 0 && body.angle(t) > 0.0);
    let snap = s.snapshot(&gpu).unwrap();
    assert!(snap.pos.iter().all(|x| x[2] >= 0.0 && x[2] < geo.length_z_m));
    // The inner wall drags the fluid in the +θ direction.
    let lth: f64 = snap.pos.iter().zip(&snap.vel).map(|(x, v)| x[0] * v[1] - x[1] * v[0]).sum();
    assert!(lth > 0.0);
}

#[test]
fn gpu_periodic_z_neighbours_match_minimum_image_oracle() {
    // Jittered lattice in a 6 x 6 x 9 box (spacing 1), periodic in z over 9, radius 2.2.
    let mut pos = Vec::new();
    let mut seed = 12345u64;
    let mut rnd = || { seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); ((seed >> 33) as f64 / (1u64 << 31) as f64) - 0.5 };
    for k in 0..9 { for j in 0..6 { for i in 0..6 {
        pos.push([i as f64 + 0.5 + 0.3 * rnd(), j as f64 + 0.5 + 0.3 * rnd(), (k as f64 + 0.5 + 0.4 * rnd()).rem_euclid(9.0)]);
    }}}
    let (h, lz) = (2.2, 9.0);
    let gpu = Gpu::new(0).unwrap();
    let p = gpu.upload(&pos).unwrap();
    let mut s = NeighbourSearch::new(&gpu, Domain { min: [0.0; 3], max: [6.0, 6.0, lz] }, h, 128, p.count).unwrap();
    s.set_periodic_z(lz).unwrap();
    s.update(&gpu, &p).unwrap();
    let got = s.read_lists(&gpu).unwrap();
    for i in 0..pos.len() {
        let want: Vec<u32> = (0..pos.len()).filter(|&j| {
            let dx = pos[j][0] - pos[i][0];
            let dy = pos[j][1] - pos[i][1];
            let mut dz = pos[j][2] - pos[i][2];
            dz -= lz * (dz / lz).round();
            j != i && dx * dx + dy * dy + dz * dz <= h * h
        }).map(|j| j as u32).collect();
        assert_eq!(got[i], want, "particle {i}");
    }
    // Too short a period for 3 cells is refused.
    let mut s2 = NeighbourSearch::new(&gpu, Domain { min: [0.0; 3], max: [6.0, 6.0, 5.0] }, h, 128, p.count).unwrap();
    assert!(s2.set_periodic_z(5.0).is_err());
}
