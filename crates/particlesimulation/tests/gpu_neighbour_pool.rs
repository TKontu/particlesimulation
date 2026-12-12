//! M1-014 step 3: the pooled (compact) neighbour lists against the exhaustive oracle and the stored layout.
#![cfg(feature = "gpu")]
use particlesimulation::neighbours::*;
use particlesimulation::wcsph::*;
use particlesimulation::*;

const BOX: Domain = Domain { min: [0.0; 3], max: [0.1, 0.1, 0.05] };

/// Pseudo-random points in BOX: unequal cell occupancy, partial tail block.
fn cloud(n: usize) -> Vec<[f64; 3]> {
    (0..n).map(|i| {
        let f = |k: usize| ((i * 2654435761 + k * 40503) % 1000) as f64 / 1000.0;
        [f(1) * 0.1, f(2) * 0.1, f(3) * 0.05]
    }).collect()
}

fn pooled(gpu: &Gpu, dom: Domain, h: f64, max_nb: u32, n: u32, k: u32) -> NeighbourSearch {
    NeighbourSearch::with_layout(gpu, dom, h, max_nb, n, Some(k)).unwrap()
}

#[test]
fn gpu_pooled_matches_oracle_and_rebuilds() {
    let (pos, h) = (cloud(1001), 0.012);
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.upload(&pos).unwrap();
    let want = oracle_neighbours(&pos, h);
    let total: usize = want.iter().map(Vec::len).sum();
    let mut s = pooled(&gpu, BOX, h, 256, 1001, (total as u32).div_ceil(1001));
    for _ in 0..3 { // the claim cursor restarts with every build
        s.update(&gpu, &dev).unwrap();
        assert_eq!(count_mismatches(&s.read_lists(&gpu).unwrap(), &want), 0);
        assert_eq!(s.pool_used, total as u64);
    }
    // Wall modes of the solver: fluid-only and no wall lists.
    let w = 600u32;
    s.wall_lists = WallLists::FluidOnly(w);
    s.update(&gpu, &dev).unwrap();
    let fo: Vec<Vec<u32>> = want.iter().enumerate()
        .map(|(i, v)| if i as u32 >= w { v.iter().copied().filter(|&j| j < w).collect() } else { v.clone() }).collect();
    assert_eq!(count_mismatches(&s.read_lists(&gpu).unwrap(), &fo), 0);
    s.wall_lists = WallLists::Skip(w);
    s.update(&gpu, &dev).unwrap();
    let sk: Vec<Vec<u32>> = want.iter().enumerate().map(|(i, v)| if i as u32 >= w { vec![] } else { v.clone() }).collect();
    assert_eq!(count_mismatches(&s.read_lists(&gpu).unwrap(), &sk), 0);
}

#[test]
fn gpu_pooled_periodic_z_matches_minimum_image() {
    let (pos, h, lz) = (cloud(700), 0.012, 0.05);
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.upload(&pos).unwrap();
    let mut s = pooled(&gpu, BOX, h, 256, 700, 128);
    s.set_periodic_z(lz).unwrap();
    s.update(&gpu, &dev).unwrap();
    let want: Vec<Vec<u32>> = (0..pos.len()).map(|i| (0..pos.len()).filter(|&j| {
        let d: [f64; 3] = std::array::from_fn(|k| pos[j][k] - pos[i][k]);
        let dz = d[2] - lz * (d[2] / lz).round_ties_even();
        j != i && (d[0] * d[0] + d[1] * d[1]) + dz * dz <= h * h
    }).map(|j| j as u32).collect()).collect();
    assert_eq!(count_mismatches(&s.read_lists(&gpu).unwrap(), &want), 0);
    assert!(want != oracle_neighbours(&pos, h), "some pairs must wrap");
}

#[test]
fn gpu_pooled_empty_and_isolated() {
    let gpu = Gpu::new(0).unwrap();
    let dom = Domain { min: [0.0; 3], max: [4.0; 3] };
    let none = gpu.upload(&[]).unwrap();
    let mut s = pooled(&gpu, dom, 0.5, 8, 4, 1);
    s.update(&gpu, &none).unwrap();
    assert!(s.read_lists(&gpu).unwrap().is_empty());
    let lone = gpu.upload(&[[0.2; 3], [3.0; 3], [1.5; 3]]).unwrap();
    s.update(&gpu, &lone).unwrap();
    assert_eq!(s.read_lists(&gpu).unwrap(), vec![Vec::<u32>::new(); 3]);
    assert_eq!(s.pool_used, 0);
}

/// Neither limit truncates silently: a particle above max_neighbours and a pool one entry per particle too small
/// are errors, in the immediate and in the deferred check, and a deferred fault survives later good builds.
#[test]
fn gpu_pooled_overflow_and_exhaustion_are_errors() {
    let (pos, h) = (cloud(1001), 0.012);
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.upload(&pos).unwrap();
    let total: u64 = oracle_neighbours(&pos, h).iter().map(|v| v.len() as u64).sum();
    let mut s = pooled(&gpu, BOX, h, 3, 1001, 3);
    assert!(matches!(s.update(&gpu, &dev), Err(NeighbourError::Overflow { max_neighbours: 3, .. })));
    let k = (total / 1001) as u32; // floor of the mean: too small unless it divides exactly
    assert!(k > 0 && total % 1001 != 0);
    let mut s = pooled(&gpu, BOX, h, 256, 1001, k);
    match s.update(&gpu, &dev) {
        Err(NeighbourError::PoolExhausted { demand, entries, .. }) => { assert_eq!(demand, total); assert_eq!(entries, 1001 * k as u64); }
        other => panic!("expected exhaustion, got {other:?}"),
    }
    s.defer_overflow_check = true;
    s.reset_pool_peak(&gpu).unwrap();
    s.build_time_s = 0.25;
    s.update(&gpu, &dev).unwrap();
    s.build_time_s = 0.5;
    let lone = gpu.upload(&[[0.01; 3]]).unwrap();
    s.update(&gpu, &lone).unwrap();
    assert!(matches!(s.check_overflow(&gpu), Err(NeighbourError::PoolExhausted { .. })));
    s.check_overflow(&gpu).unwrap(); // reported once, then reset
    assert_eq!(s.pool_peak(&gpu).unwrap(), (total, 0.25)); // M1-022: the demand of a build that did not fit counts
}

/// The stored layout refuses 3M particles at 192 neighbours (MAX_LIST_ENTRIES); the pool takes them.
#[test]
fn gpu_pooled_capacity_above_stored_cap() {
    let gpu = Gpu::new(0).unwrap();
    let n = 3_000_000;
    assert!(matches!(NeighbourSearch::new(&gpu, BOX, 0.012, 192, n), Err(NeighbourError::ListTooLarge { .. })));
    let s = pooled(&gpu, BOX, 0.012, 192, n, 100);
    assert_eq!(s.pool_entries(), Some(300_000_000));
    for (max_nb, k) in [(192, 0), (POOLED_MAX_NEIGHBOURS + 1, 100)] {
        assert!(matches!(NeighbourSearch::with_layout(&gpu, BOX, 0.012, max_nb, 10, Some(k)), Err(NeighbourError::InvalidPool { .. })));
    }
    assert!(matches!(NeighbourSearch::with_layout(&gpu, BOX, 0.012, 192, 50_000_000, Some(128)), Err(NeighbourError::ListTooLarge { limit: MAX_POOL_ENTRIES, .. })));
}

/// Solver state is bit-identical in both layouts with every list consumer on: rates, Shepard ghost velocity,
/// Adami wall pressure and particle shifting, in both precisions.
#[test]
fn gpu_pooled_solver_state_is_bit_identical() {
    let c: TankCase = serde_json::from_str(include_str!("../../../cases/hydrostatic/tank_h40.json")).unwrap();
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F64, Precision::F32] {
        let run = |pool: Option<u32>| {
            let prm = WcsphParams { precision, neighbour_pool_entries: pool, wall_velocity: WallVelocity::Shepard, wall_pressure: WallPressure::Adami,
                particle_shifting: 2.0, hydrostatic_init: false, damping_time_s: 0.0, guard_interval_steps: 10, ..Default::default() };
            let mut s = Solver::new(&gpu, &c, &plan, prm).unwrap();
            for _ in 0..60 { s.step(&gpu).unwrap(); }
            s.snapshot(&gpu).unwrap()
        };
        let (a, b) = (run(None), run(Some(128)));
        assert!(a.vel.iter().flatten().any(|v| *v != 0.0));
        assert!(a.pos == b.pos && a.vel == b.vel && a.rho == b.rho, "{precision:?}");
    }
}

/// M1-022: the run record reports the largest pool demand over ALL builds and when it occurred, not only the use at
/// guard readbacks. Reference: the same run with a readback after every build.
#[test]
fn gpu_record_reports_largest_pool_demand_over_all_builds() {
    let c: TankCase = serde_json::from_str(include_str!("../../../cases/hydrostatic/tank_h40.json")).unwrap();
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let solver = |guard: u32| {
        let prm = WcsphParams { neighbour_pool_entries: Some(128), hydrostatic_init: false, damping_time_s: 0.0, guard_interval_steps: guard, ..Default::default() };
        Solver::new(&gpu, &c, &plan, prm).unwrap()
    };
    let (steps, mut s) = (170u64, solver(1));
    let initial: u64 = s.search.read_lists(&gpu).unwrap().iter().map(|v| v.len() as u64).sum();
    let (mut best, mut at, mut longest, mut uses) = (0u64, 0.0f64, 0usize, vec![]);
    for _ in 0..steps {
        let t = s.time_s; // the positions the build of this step reads
        s.step(&gpu).unwrap();
        let lists = s.search.read_lists(&gpu).unwrap();
        let total: u64 = lists.iter().map(|v| v.len() as u64).sum();
        longest = longest.max(lists.iter().map(Vec::len).max().unwrap());
        if total > best { (best, at) = (total, t); }
        uses.push(total);
    }
    let n = s.particles.count as u64;
    let mut s = solver(50);
    for _ in 0..steps { s.step(&gpu).unwrap(); }
    s.force_guard = true; // the run loops read back on the last step
    let last = s.time_s;
    s.step(&gpu).unwrap();
    let r = s.timers.report(s.steps_done, s.n_fluid as u64, n, 1.0, 50, "f64")["neighbour_pool"].clone();
    let seen = [50, 100, 150].map(|k| uses[k - 1]).into_iter().max().unwrap();
    assert!(best > seen, "the case must peak between readbacks ({best} vs {seen})");
    assert!(at < last);
    assert_eq!(r["max_demand_step_builds"], best, "{r}");
    assert_eq!(r["max_demand_step_builds_time_s"], at, "{r}");
    assert_eq!(r["initial_build_demand"], initial, "{r}");
    assert_eq!(r["max_demand_all_builds"], best.max(initial), "{r}");
    assert_eq!(r["max_demand_per_particle"], best.max(initial) as f64 / n as f64, "{r}");
    assert!(r["longest_list"].as_u64().unwrap() >= longest as u64, "{r}");
}
