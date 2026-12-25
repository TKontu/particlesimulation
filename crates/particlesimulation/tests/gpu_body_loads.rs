//! M1-018: per-body wall loads. Oracle for body k: the same state with every other body relabelled stationary
//! (group 0), so the moving total of the unsplit kernel is body k's load. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::case::CaseFile;
use particlesimulation::kinematics::RotatingBody;
use particlesimulation::neighbours::Domain;
use particlesimulation::wcsph::*;
use particlesimulation::Gpu;

const DP: f64 = 1e-3;

/// Two fluid layers of `n` x `n` between plate 1 (below) and plate 2 (above), with block 3 beyond the +x edge and a
/// stationary wall (group 0) beyond the -x edge: every fluid particle touches two bodies, those near +x three.
fn sandwich(n: i32) -> (Vec<[f64; 3]>, Vec<[f64; 3]>, Vec<u32>) {
    let at = |i: i32, j: i32, k: i32| [(i as f64 + 0.5) * DP, (j as f64 + 0.5) * DP, (k as f64 + 0.5) * DP];
    let (mut fluid, mut walls) = (Vec::new(), Vec::new());
    for k in -3..5 { for j in 0..n { for i in -3..n + 3 {
        let g = if k < 0 { 1 } else if k > 1 { 2 } else if i >= n { 3 } else if i < 0 { 0 } else { fluid.push(at(i, j, k)); continue };
        walls.push((g, at(i, j, k)));
    } } }
    walls.sort_by_key(|w| w.0);
    (fluid, walls.iter().map(|w| w.1).collect(), walls.iter().map(|w| w.0).collect())
}

/// Loads of the third step (nonzero velocities) of the sandwich with the given wall groups.
fn loads(gpu: &Gpu, n: i32, precision: Precision, pool: Option<u32>, relabel: impl Fn(u32) -> u32, n_bodies: usize) -> (BodyLoads, [WallLoad; 2], Option<(usize, usize)>) {
    let CaseFile::Scene(c) = CaseFile::parse(include_str!("../../../cases/two_body/two_gears.json")).unwrap() else { panic!("scene") };
    let (fluid, walls, groups) = sandwich(n);
    let prm = WcsphParams { precision, neighbour_pool_entries: pool, ..c.wcsph.clone() };
    let d = c.derive().unwrap();
    assert_eq!(d.wall_volume_m3, DP.powi(3));
    // Uneven overpressure, so the bodies' loads differ in every component.
    let rho: Vec<f64> = (0..fluid.len()).map(|i| 900.0 * (1.0 + 1e-4 * ((i * 7919) % 101) as f64)).collect();
    let wg = WallGeometry { groups: groups.iter().map(|&g| relabel(g)).collect(), normals: vec![[0.0; 3]; walls.len()], depths: vec![0.0; walls.len()] };
    let still = RotatingBody { origin_m: [0.0; 3], axis: [0.0, 0.0, 1.0], omega_rad_s: 0.0, ramp_s: 0.0 };
    let hi = (n as f64 + 4.0) * DP;
    let dom = Domain { min: [-4.0 * DP; 3], max: [hi, hi, 6.0 * DP] };
    let mut s = Solver::from_particles(gpu, &fluid, &rho, &walls, &wg, dom, 0.0, &vec![still; n_bodies], 900.0, d, prm).unwrap();
    s.step(gpu).unwrap();
    s.step(gpu).unwrap();
    s.record_loads = true;
    s.step(gpu).unwrap();
    (s.wall_loads_by_body(gpu).unwrap(), s.wall_loads(gpu).unwrap(), s.shared_contacts())
}

fn six(l: &WallLoad) -> [f64; 6] { std::array::from_fn(|q| if q < 3 { l.force_n[q] } else { l.moment_origin_nm[q - 3] }) }

/// Largest component difference relative to the larger load's force (moments: moment) magnitude.
fn rel(a: &WallLoad, b: &WallLoad) -> f64 {
    let (x, y) = (six(a), six(b));
    let m = |r: std::ops::Range<usize>| {
        let s = r.clone().map(|q| y[q] * y[q]).sum::<f64>().sqrt();
        r.map(|q| (x[q] - y[q]).abs()).fold(0.0, f64::max) / s
    };
    m(0..3).max(m(3..6))
}

#[test]
fn gpu_particles_touching_several_bodies_split_exactly_once() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F64, Precision::F32] {
        for n in [12, 60] {
            let (l, totals, shared) = loads(&gpu, n, precision, None, |g| g, 3);
            let (used, cap) = shared.unwrap();
            let nf = 2 * (n * n) as usize;
            // Two bodies each, three within the support of the block (lattice columns n-3..n: 2h = 3 dp, the
            // third column at exactly 2h has no kernel weight, so it may or may not be listed).
            assert!(used >= 2 * nf + 4 * n as usize && used <= 2 * nf + 6 * n as usize, "{used} records for {nf}");
            assert!(used <= cap);
            if n == 60 { assert!(used > 4096, "the list must have grown"); }
            assert_eq!([l.stationary, l.moving_total], totals);
            for (k, body_load) in l.bodies.iter().enumerate().take(3) {
                let (_, one, none) = loads(&gpu, n, precision, None, |g| (g == k as u32 + 1) as u32, 1);
                assert!(none.is_none());
                assert!(six(&one[1]).iter().any(|x| x.abs() > 0.0));
                let e = rel(body_load, &one[1]);
                println!("{precision:?} n {n} body {k}: {:?} relative difference to oracle {e:e}", body_load.force_n);
                assert!(e <= 1e-12, "body {k}: {:?} vs {:?}", body_load, one[1]);
            }
            let scale: f64 = l.bodies.iter().map(|b| six(b)[..3].iter().map(|x| x * x).sum::<f64>().sqrt()).sum();
            for q in 0..3 {
                let s: f64 = l.bodies.iter().map(|b| b.force_n[q]).sum();
                assert!((s - l.moving_total.force_n[q]).abs() <= 1e-12 * scale);
            }
        }
    }
}

#[test]
fn gpu_body_loads_same_in_pooled_and_stored_layout_and_repeatable() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F64, Precision::F32] {
        let stored = loads(&gpu, 60, precision, Some(0), |g| g, 3);
        assert_eq!(stored, loads(&gpu, 60, precision, Some(192), |g| g, 3), "pooled");
        assert_eq!(stored, loads(&gpu, 60, precision, Some(0), |g| g, 3), "repeat: record order must not matter");
    }
}

#[test]
fn gpu_single_body_load_is_the_moving_total() {
    let gpu = Gpu::new(0).unwrap();
    let (l, totals, shared) = loads(&gpu, 12, Precision::F64, None, |g| (g > 0) as u32, 1);
    assert_eq!(l.bodies, vec![totals[1]]);
    assert!(shared.is_none());
}
