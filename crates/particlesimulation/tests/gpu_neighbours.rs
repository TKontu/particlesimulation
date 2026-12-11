//! GPU neighbour-search tests (M0-002): need a CUDA device; built only with `--features gpu`.
//! Ordinal 0 is the first device visible under CUDA_VISIBLE_DEVICES.
#![cfg(feature = "gpu")]
use particlesimulation::neighbours::*;
use particlesimulation::*;

fn tank() -> TankCase {
    serde_json::from_str(include_str!("../../../cases/tank/tank.json")).unwrap()
}

fn gpu_lists(gpu: &Gpu, s: &mut NeighbourSearch, p: &DeviceParticles) -> Vec<Vec<u32>> {
    s.update(gpu, p).unwrap();
    s.read_lists(gpu).unwrap()
}

#[test]
fn gpu_tank_matches_oracle() {
    let c = tank();
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.fill(&plan, c.spacing_m).unwrap();
    let pos = gpu.read_back(&dev).unwrap();
    // 2.0 * spacing puts many pairs at r ~= h: exercises the shared convention, not just easy cases.
    for factor in [1.5, 2.0, 3.0] {
        let h = factor * c.spacing_m;
        let mut s = NeighbourSearch::new(&gpu, c.domain(), h, 128, plan.count).unwrap();
        let got = gpu_lists(&gpu, &mut s, &dev);
        let want = oracle_neighbours(&pos, h);
        assert_eq!(count_mismatches(&got, &want), 0, "h = {h}");
        assert!(want.iter().all(|v| !v.is_empty()), "tank lattice: every particle has neighbours");
    }
}

#[test]
fn gpu_fixture_isolated_boundary_and_cutoff() {
    let h = 0.5; // cell edge ~0.5: x = 0.5 is a cell boundary
    let pos = [
        [0.375, 1.0, 1.0],              // 0: cell x0
        [0.625, 1.0, 1.0],              // 1: cell x1, 0.25 from 0 (across the boundary)
        [1.125, 1.0, 1.0],              // 2: exactly 0.5 from 1 (dyadic, r == h) -> included
        [0.625, 1.5 + 1.0 / 1048576.0, 1.0], // 3: 0.5 + 2^-20 from 1 -> excluded
        [3.5, 3.5, 3.5],                // 4: isolated
    ];
    let want: Vec<Vec<u32>> = vec![vec![1], vec![0, 2], vec![1], vec![], vec![]];
    assert_eq!(oracle_neighbours(&pos, h), want, "oracle convention r <= h");
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.upload(&pos).unwrap();
    let dom = Domain { min: [0.0; 3], max: [4.0; 3] };
    let mut s = NeighbourSearch::new(&gpu, dom, h, 8, 5).unwrap();
    assert_eq!(gpu_lists(&gpu, &mut s, &dev), want);
    // Shrinking the radius by one ulp drops the exact-cutoff pair: the boundary is r <= h.
    let h_less = f64::from_bits(h.to_bits() - 1);
    let mut s = NeighbourSearch::new(&gpu, dom, h_less, 8, 5).unwrap();
    assert_eq!(gpu_lists(&gpu, &mut s, &dev), vec![vec![1], vec![0], vec![], vec![], vec![]]);
}

#[test]
fn gpu_update_after_move_on_live_buffers() {
    let c = tank();
    let plan = c.plan().unwrap();
    let h = 1.5 * c.spacing_m;
    let gpu = Gpu::new(0).unwrap();
    let mut dev = gpu.fill(&plan, c.spacing_m).unwrap();
    let mut s = NeighbourSearch::new(&gpu, c.domain(), h, 128, plan.count).unwrap();
    let before = gpu_lists(&gpu, &mut s, &dev);
    let mut pos = gpu.read_back(&dev).unwrap();
    assert_eq!(count_mismatches(&before, &oracle_neighbours(&pos, h)), 0);

    // Move particle 0 from (0.005, 0.005, 0.005) to (0.025, 0.005, 0.025): it changes grid cell,
    // leaves the support of particle 1 and enters the support of particle 18 (0.025, 0.005, 0.015).
    let (moved, lost, gained) = (0u32, 1u32, 18u32);
    let new_p = [0.025, 0.005, 0.025];
    let cell = |p: [f64; 3]| p.map(|v| (v / h).floor() as i64);
    assert_ne!(cell(pos[0]), cell(new_p), "move must cross a cell boundary");
    gpu.set_position(&mut dev, moved, new_p).unwrap();
    pos[moved as usize] = new_p;
    assert_eq!(gpu.read_back(&dev).unwrap(), pos, "only particle 0 changed on the device");

    let after = gpu_lists(&gpu, &mut s, &dev); // same search object, same device buffers
    let want = oracle_neighbours(&pos, h);
    assert_eq!(count_mismatches(&after, &want), 0);
    let has = |l: &Vec<Vec<u32>>, a: u32, b: u32| l[a as usize].contains(&b);
    assert!(has(&before, moved, lost) && has(&before, lost, moved));
    assert!(!has(&after, moved, lost) && !has(&after, lost, moved), "lost neighbour by identity");
    assert!(!has(&before, moved, gained) && !has(&before, gained, moved));
    assert!(has(&after, moved, gained) && has(&after, gained, moved), "gained neighbour by identity");
}

#[test]
fn gpu_overflow_is_an_error() {
    let c = tank();
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.fill(&plan, c.spacing_m).unwrap();
    let mut s = NeighbourSearch::new(&gpu, c.domain(), 1.5 * c.spacing_m, 3, plan.count).unwrap();
    match s.update(&gpu, &dev) {
        Err(NeighbourError::Overflow { max_count, max_neighbours: 3 }) => assert!(max_count > 3),
        other => panic!("expected overflow, got {other:?}"),
    }
}

#[test]
fn gpu_multi_block_matches_oracle() {
    // 1001 particles (partial tail block) on a jittered lattice: unequal cell occupancy.
    let n = 1001usize;
    let pos: Vec<[f64; 3]> = (0..n)
        .map(|i| {
            let f = |k: usize| ((i * 2654435761 + k * 40503) % 1000) as f64 / 1000.0;
            [f(1) * 0.1, f(2) * 0.1, f(3) * 0.05]
        })
        .collect();
    let h = 0.012;
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.upload(&pos).unwrap();
    let mut s = NeighbourSearch::new(&gpu, Domain { min: [0.0; 3], max: [0.1, 0.1, 0.05] }, h, 256, n as u32).unwrap();
    let got = gpu_lists(&gpu, &mut s, &dev);
    assert_eq!(count_mismatches(&got, &oracle_neighbours(&pos, h)), 0);
}

/// M1-014: wall lists. FluidOnly(w) keeps fluid lists exact and gives walls (ids >= w) only their fluid
/// neighbours; Skip(w) gives walls no list. Reference: the oracle, filtered.
#[test]
fn gpu_wall_lists_fluid_only_and_skip() {
    let c = tank();
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.fill(&plan, c.spacing_m).unwrap();
    let pos = gpu.read_back(&dev).unwrap();
    let h = 2.0 * c.spacing_m;
    let w = plan.count / 2; // treat the upper half of the ids as walls
    let full = oracle_neighbours(&pos, h);
    let mut s = NeighbourSearch::new(&gpu, c.domain(), h, 128, plan.count).unwrap();
    s.wall_lists = WallLists::FluidOnly(w);
    let want: Vec<Vec<u32>> = full.iter().enumerate()
        .map(|(i, v)| if i as u32 >= w { v.iter().copied().filter(|&j| j < w).collect() } else { v.clone() }).collect();
    assert_eq!(count_mismatches(&gpu_lists(&gpu, &mut s, &dev), &want), 0);
    s.wall_lists = WallLists::Skip(w);
    let want: Vec<Vec<u32>> = full.iter().enumerate()
        .map(|(i, v)| if i as u32 >= w { Vec::new() } else { v.clone() }).collect();
    assert_eq!(count_mismatches(&gpu_lists(&gpu, &mut s, &dev), &want), 0);
}
