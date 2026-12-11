//! GPU tests of the particle pool (M1-011): slot reuse with unique ids, per-step ledger closure, the drain
//! decision against its host mirror. Ordinal 0 = first visible device.
#![cfg(feature = "gpu")]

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
