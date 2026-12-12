//! GPU tests of the particle pool (M1-011): slot reuse with unique ids, per-step ledger closure, the drain
//! decision against its host mirror. Ordinal 0 = first visible device.
#![cfg(feature = "gpu")]

use particlesimulation::neighbours::Domain;
use particlesimulation::pool::{DevicePool, LedgerState, Outlet, Parking, PoolLayout};
use particlesimulation::tank_drain::{build_solver, id_check, TankDrainCase};
use particlesimulation::Gpu;

/// The bundled 70 mL/s tank at its own 2 mm lattice, started empty, with a low supply (20 mL/s: the head stays
/// below the floor thickness, so the hold-up is little more than the falling stream) and a small pool, so slots are
/// drained and reused within 1.5 s.
fn small_case() -> TankDrainCase {
    let text = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../../cases/tank_drain/tank_drain_q70.json")).unwrap();
    let v: serde_json::Value = serde_json::from_str(&text).unwrap();
    let mut c: TankDrainCase = serde_json::from_value(v["tank_drain"].clone()).unwrap();
    c.initial_fill_m = 0.0;
    c.pool_capacity = 3000;
    c.emitters[0].flow_m3_s = 2.0e-5;
    c.wcsph.end_time_s = 1.5;
    c.steady.window_s = 0.1;
    c
}

#[test]
fn slots_are_reused_with_unique_ids_and_the_ledger_closes_every_step() {
    let gpu = Gpu::new(0).unwrap();
    let case = small_case();
    let (mut solver, st, d) = build_solver(&gpu, &case).unwrap();
    assert_eq!(st.fluid.len(), 0);
    let cap = case.pool_capacity as u64;
    let mut reused_slot_seen = false;
    let mut first_id: Vec<Option<u64>> = vec![None; cap as usize];
    for k in 1..=d.steps {
        solver.step(&gpu).unwrap();
        if k % 50 == 0 || k == d.steps {
            let l = solver.ledger(&gpu).unwrap();
            assert_eq!(l.max_abs_residual, 0, "ledger residual at step {k}: {l:?}");
            assert_eq!(l.steps_checked, k);
            assert_eq!(l.active + l.drained, l.emitted, "{l:?}");
            assert_eq!(l.emit_deficit, 0, "pool too small for the test: {l:?}");
            let (ids, rem) = solver.pool_ids(&gpu).unwrap().unwrap();
            let (act, dup) = id_check(&ids, &rem);
            assert_eq!(dup, 0, "duplicate ids among active slots at step {k}");
            assert_eq!(act as u64, l.active);
            for i in 0..cap as usize {
                if rem[i] != 0 { continue; }
                match first_id[i] { None => first_id[i] = Some(ids[i]), Some(f) if f != ids[i] => { reused_slot_seen = true; assert!(ids[i] > f); } _ => {} }
            }
        }
    }
    let l = solver.ledger(&gpu).unwrap();
    assert!(l.drained > 0 && l.emitted > 0, "{l:?}");
    assert!(l.next_id > cap, "activations ({}) must exceed the capacity ({cap}) to prove reuse: {l:?}", l.next_id);
    assert!(reused_slot_seen, "no slot observed active under two different ids");
    assert_eq!(l.max_escaped, 0);
}

/// Half side length [m] of the capture rectangle in the direct drain tests; every test particle lies inside it.
const HALF: f64 = 1.0e3;

/// One step's drain on a bare `DevicePool` of `cap` active slots: the slots in `sets[k]` cross the plane of outlet k
/// (outlet k sits at z = -10 k), all others stay. Returns (free stack up to its top, removal flags, counters) after it.
fn drain_once(gpu: &Gpu, cap: u32, sets: &[Vec<u32>]) -> (Vec<u32>, Vec<u32>, LedgerState) {
    let s = &gpu.stream;
    let outlets: Vec<Outlet> = (0..sets.len()).map(|k| Outlet {
        centre_m: [0.0, 0.0, -10.0 * k as f64], normal: [0.0, 0.0, -1.0], axis_u: [1.0, 0.0, 0.0], half_extents_m: [1.0, 1.0],
        hole_depth_m: 0.0, capture_half_extents_m: Some([HALF, HALF]),
    }).collect();
    let bounds = Domain { min: [-HALF; 3], max: [HALF; 3] };
    let layout = PoolLayout::new(cap, cap).unwrap();
    let mut pool = DevicePool::new(gpu, &layout, cap, Parking::new(&bounds, 1.0), bounds, 1.0, 1000.0, &[], &outlets, &[]).unwrap();
    // dt = 1: the step segment of slot i is (z + 1, z) when it falls at 1 m/s. Non-draining slots are at rest at z = 5.
    let (mut hz, mut hw) = (vec![5.0f64; cap as usize], vec![0.0f64; cap as usize]);
    for (k, set) in sets.iter().enumerate() { for &i in set { hz[i as usize] = -10.0 * k as f64 - 0.5; hw[i as usize] = -1.0; } }
    let zeros = vec![0.0f64; cap as usize];
    let (mut x, mut y, mut z) = (s.clone_htod(&zeros).unwrap(), s.clone_htod(&zeros).unwrap(), s.clone_htod(&hz).unwrap());
    let (mut vx, mut vy, mut vz) = (s.clone_htod(&zeros).unwrap(), s.clone_htod(&zeros).unwrap(), s.clone_htod(&hw).unwrap());
    let mut removed = s.clone_htod(&layout.removed).unwrap();
    pool.drain_and_ledger(gpu, 1.0, &mut x, &mut y, &mut z, &mut vx, &mut vy, &mut vz, &mut removed, None).unwrap();
    let l = pool.ledger(gpu, None).unwrap();
    let mut st = s.clone_dtoh(&pool.free_stack).unwrap();
    st.truncate(l.free_slots as usize);
    (st, s.clone_dtoh(&removed).unwrap(), l)
}

/// Slots freed in one step, whatever outlet took them, lie on the free stack in descending order: lowest index on top.
fn check_order(gpu: &Gpu, cap: u32, sets: &[Vec<u32>]) -> bool {
    let mut want: Vec<u32> = sets.concat();
    want.sort_unstable_by(|a, b| b.cmp(a));
    let (st, removed, l) = drain_once(gpu, cap, sets);
    // Which slots drain, and the ledger, do not depend on the order.
    let mut set = st.clone();
    set.sort_unstable_by(|a, b| b.cmp(a));
    assert_eq!(set, want, "the freed slots themselves are wrong");
    assert_eq!(removed.iter().filter(|r| **r == 1).count(), want.len());
    assert!(want.iter().all(|i| removed[*i as usize] == 1));
    assert_eq!((l.drained, l.active, l.max_abs_residual), (want.len() as u64, cap as u64 - want.len() as u64, 0), "{l:?}");
    st == want
}

/// M1-023: the order on the stack must not depend on GPU scheduling. Every case is repeated; all repeats must hold.
#[test]
fn slots_freed_in_one_step_are_stacked_in_descending_order() {
    let gpu = Gpu::new(0).unwrap();
    let every = |cap: u32, n: usize| (0..cap).step_by(n).collect::<Vec<u32>>();
    let cases: Vec<(&str, u32, Vec<Vec<u32>>, usize)> = vec![
        ("two slots of one thread block", 18_000, vec![vec![185, 205]], 200),
        ("two slots far apart", 18_000, vec![vec![31, 17_999]], 200),
        ("none", 18_000, vec![vec![]], 2),
        ("two outlets, interleaved slots", 18_000, vec![vec![7, 9_000, 17_000], vec![3, 8, 8_191, 8_192, 17_999]], 100),
        ("every third slot", 100_003, vec![every(100_003, 3)], 20),
        // 300 groups of 8192 slots: more groups than threads in a block.
        ("all slots", 300 * 8192 + 5, vec![(0..300 * 8192 + 5).collect()], 3),
        ("one-slot pool", 1, vec![vec![0]], 2),
    ];
    let mut failed = vec![];
    for (name, cap, sets, repeats) in &cases {
        let bad = (0..*repeats).filter(|_| !check_order(&gpu, *cap, sets)).count();
        println!("{name}: wrong order in {bad} of {repeats} repeats");
        if bad > 0 { failed.push(format!("{name}: {bad} of {repeats}")); }
    }
    assert!(failed.is_empty(), "stack order differs from descending slot index: {failed:?}");
}
