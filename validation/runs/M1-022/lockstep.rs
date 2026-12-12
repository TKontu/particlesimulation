//! M1-022 diagnostic (not production code): does the tank drain differ because of the list layout, or because the
//! drain pushes freed slots on the free stack in scheduling order (`atomicAdd` in kernels/pool.cu)?
//! Run: copy to crates/particlesimulation/examples/ and `cargo run --release --features gpu --example lockstep -- <mode>`.
//!   raw   : stored A, stored B and pooled, stepped together; first step at which each differs from stored A.
//!   canon : stored A and pooled to the flooding stop; after every step that drained >= 2 particles the slots pushed in
//!           that step are sorted on the free stack of both, which removes the scheduling order. Every step compared.
use particlesimulation::{tank_drain::*, wcsph::Solver, Gpu};

struct Run { name: &'static str, s: Solver, drained: u64 }
fn same(x: &[f64], y: &[f64]) -> bool { x.iter().zip(y).all(|(a, b)| a.to_bits() == b.to_bits()) }

fn main() {
    let canon = match std::env::args().nth(1).as_deref() { Some("raw") => false, Some("canon") => true, _ => panic!("raw | canon") };
    let v: serde_json::Value = serde_json::from_str(include_str!("../../../cases/tank_drain/tank_drain_q55.json")).unwrap();
    let case: TankDrainCase = serde_json::from_value(v["tank_drain"].clone()).unwrap();
    let gpu = Gpu::new(0).unwrap();
    let mk = |name, pool| {
        let mut c = case.clone();
        c.wcsph.neighbour_pool_entries = pool;
        Run { name, s: build_solver(&gpu, &c).unwrap().0, drained: 0 }
    };
    let mut runs = vec![mk("stored A", None)];
    if !canon { runs.push(mk("stored B", None)); }
    runs.push(mk("pooled", Some(128)));
    let steps = case.derive().unwrap().steps;
    let (mut multi, mut first) = (0u64, vec![[0u64; 3]; runs.len()]); // per run: first step of [stack, ids, state] difference
    let mut k = 0;
    while k < steps {
        k += 1;
        let mut dr = vec![];
        let mut stacks = vec![];
        for r in runs.iter_mut() {
            r.s.step(&gpu).unwrap();
            let l = r.s.ledger(&gpu).unwrap();
            let d = (l.drained - r.drained) as usize;
            r.drained = l.drained;
            let top = l.free_slots as usize;
            let p = r.s.pool.as_mut().unwrap();
            let mut st = gpu.stream.clone_dtoh(&p.free_stack).unwrap();
            if canon && d >= 2 {
                st[top - d..top].sort_unstable();
                gpu.stream.memcpy_htod(&st, &mut p.free_stack).unwrap();
            }
            st.truncate(top);
            stacks.push(st);
            dr.push(d);
        }
        if dr[0] >= 2 { multi += 1; }
        let a = runs[0].s.snapshot(&gpu).unwrap();
        let ia = runs[0].s.pool_ids(&gpu).unwrap().unwrap();
        for j in 1..runs.len() {
            let b = runs[j].s.snapshot(&gpu).unwrap();
            let ib = runs[j].s.pool_ids(&gpu).unwrap().unwrap();
            let state = same(a.pos.as_flattened(), b.pos.as_flattened()) && same(a.vel.as_flattened(), b.vel.as_flattened()) && same(&a.rho, &b.rho);
            for (q, (eq, what)) in [(stacks[0] == stacks[j], "free stack"), (ia == ib, "ids by slot"), (state, "pos/vel/rho by slot")].into_iter().enumerate() {
                if !eq && first[j][q] == 0 {
                    first[j][q] = k;
                    println!("step {k} t = {:.6} s: {} differs from stored A in {what} (drained in this step: {:?}; steps with >= 2 drained so far: {multi})", runs[0].s.time_s, runs[j].name, dr);
                    if q == 0 && stacks[0].len() == stacks[j].len() {
                        let (mut x, mut y) = (stacks[0].clone(), stacks[j].clone());
                        println!("  top of stack: {:?} vs {:?}", &x[x.len() - dr[0].min(8)..], &y[y.len() - dr[j].min(8)..]);
                        x.sort_unstable(); y.sort_unstable();
                        println!("  same set of free slots: {}", x == y);
                    }
                }
            }
        }
        if !canon && first[1..].iter().all(|f| f.iter().all(|s| *s > 0)) { println!("all runs differ, stop"); return; }
        let l = runs[0].s.ledger(&gpu).unwrap();
        if k % case.ledger_interval_steps as u64 == 0 && l.active as f64 * case.particle_volume_m3() > case.max_holdup_m3 {
            println!("flooding stop at step {k}, t = {:.6} s: active {}, drained {}, steps with >= 2 drained {multi}", runs[0].s.time_s, l.active, l.drained);
            break;
        }
    }
    for j in 1..runs.len() { println!("{}: first differing step [stack, ids, state] (0 = never) {:?} over {k} steps", runs[j].name, first[j]); }
    println!("pool: {:?}", runs.last().unwrap().s.timers.neighbour_pool);
}
