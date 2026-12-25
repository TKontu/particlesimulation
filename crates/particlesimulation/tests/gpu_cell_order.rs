//! M1-115: the particle state in cell order (`wcsph.reorder_every`). Moved only where the order in memory is lost; then only the places in memory change: every particle keeps its id and, bit for bit,
//! its values; the next step and its loads are the same within rounding; the ledger closes; runs are resumed with and without it. Needs a CUDA
//! device (`--features gpu`). Ordinal 0 = first visible device.
#![cfg(feature = "gpu")]
use particlesimulation::case::CaseFile;
use particlesimulation::cell_order::{order_seen, OrderSeen, IN_ORDER_FROM};
use particlesimulation::collector::Collector;
use particlesimulation::saved_state::{SavedState, Saver};
use particlesimulation::scene::{build_solver, circulate, run_with, Continuation, SceneCase};
use particlesimulation::tank_drain::id_check;
use particlesimulation::wcsph::{Precision, Solver};
use particlesimulation::Gpu;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

/// The small window case of gpu_saved_state.rs: count and return, shifting, a moving body.
fn small(precision: Precision, every: u32) -> SceneCase {
    let case = r#"{"scene": {
        "housing": {"size_m": [0.12, 0.06, 0.04]},
        "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.02, 0.024, 0.02], "radius_m": 0.01, "length_m": 0.02}}, "omega_rad_s": 50.0, "ramp_s": 0.03},
                   {"label": "tank", "shape": {"box": {"centre_m": [0.06, 0.03, 0.02], "size_m": [0.03, 0.06, 0.024]}}}],
        "circulation": {
            "window": {"body": "tank", "centre_m": [0.045, 0.024, 0.02], "normal": [1, 0, 0], "axis_u": [0, 1, 0], "half_extents_m": [0.006, 0.006]},
            "return": {"centre_m": [0.1, 0.048, 0.02], "normal": [0, -1, 0], "axis_u": [1, 0, 0], "half_extents_m": [0.006, 0.01], "max_flow_m3_s": 2e-4, "averaging_s": 0.02},
            "gauges": [{"name": "near", "min_m": [0, 0, 0], "max_m": [0.04, 0.05, 0.04]}],
            "readback_interval_steps": 20},
        "fill_height_m": 0.036, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49,
        "max_particles": 100000, "sample_every_steps": 70,
        "wcsph": {"end_time_s": 0.06, "viscosity_pa_s": 0.02, "damping_time_s": 0.0, "max_neighbours": 256, "guard_interval_steps": 50,
            "cfl": 0.25, "shift_interval_steps": 1, "shift_wall_tangent_exact_normal": false,
            "riemann_dissipation_limiter": true, "riemann_dissipation_min_beta": 0.0, "riemann_dissipation_gravity_cut": 0.0, "riemann_dissipation_froude_scale": 0.0,
            "density_diffusion_delta": 0.1, "particle_shifting": 2.0,
            "density_rate_from_new_velocity": false, "density_reset_interval_steps": 0, "density_reset_two_sided": false, "density_reset_relaxation": 1.0,
            "wall_dissipation_normal_only": false, "exact_wall_map": false, "wall_map_guard": false,
            "wall_map_sparse": false, "wall_map_ksum_lattice": false, "wall_map_corner_exact_normal": false, "wall_map_pinch_relief": false,
            "wall_pressure_non_negative": true, "tensile_pressure_floor_pa": 0.0}}}"#;
    let CaseFile::Scene(mut c) = CaseFile::parse(case).unwrap() else { panic!("scene") };
    (c.wcsph.precision, c.wcsph.reorder_every) = (precision, every);
    c
}

/// With the exact wall map, its guard, and the second density rate of the locked scheme: no wall particles.
fn mapped(precision: Precision, every: u32) -> SceneCase {
    let mut c = small(precision, every);
    (c.wcsph.exact_wall_map, c.wcsph.wall_map_guard, c.wcsph.density_rate_from_new_velocity) = (true, true, true);
    c
}

fn steps(gpu: &Gpu, c: &SceneCase, s: &mut Solver, n: u64) {
    for _ in 0..n {
        s.step(gpu).unwrap();
        if s.steps_done.is_multiple_of(20) { circulate(gpu, c.circulation.as_ref().unwrap(), s).unwrap(); }
    }
}

/// Everything the solver keeps per slot, plus what names slots.
struct Slots { v: Vec<[u64; 8]>, ids: Vec<u64>, removed: Vec<u32>, stack: Vec<u32>, over: Vec<u32> }

fn slots(gpu: &Gpu, s: &mut Solver) -> Slots {
    let n = s.n_fluid as usize;
    let guard = s.guard_state(gpu).unwrap();
    let uses: Vec<u64> = guard.map_or(vec![0; n], |g| g[g.len() - n..].iter().map(|u| *u as u64).collect());
    let free = s.ledger(gpu).unwrap().free_slots as usize;
    let c = s.carried().unwrap();
    let col: Vec<Vec<f64>> = c.fluid.iter().map(|b| gpu.stream.clone_dtoh(*b).unwrap()).collect();
    let pool = c.pool.unwrap();
    let mut stack = gpu.stream.clone_dtoh(&pool.free_stack).unwrap();
    stack.truncate(free);
    Slots { v: (0..n).map(|i| std::array::from_fn(|k| if k < 7 { col[k][i].to_bits() } else { uses[i] })).collect(), ids: gpu.stream.clone_dtoh(&pool.ids).unwrap(),
        removed: gpu.stream.clone_dtoh(&*c.removed).unwrap(), stack, over: gpu.stream.clone_dtoh(&*c.first_over).unwrap() }
}

/// Place of each slot's particle in a list sorted by id.
fn by_id(s: &Slots) -> Vec<usize> { let mut v: Vec<usize> = (0..s.ids.len()).collect(); v.sort_by_key(|i| s.ids[*i]); v }

/// Cell of a slot in the grid of the solver; housing and bath of `small`: the grid starts three spacings outside the housing.
fn cell(s: &Solver, v: &[u64; 8]) -> u64 {
    let (edge, d) = (s.search.cell_z(), s.search.grid_dims());
    let c: [u64; 3] = std::array::from_fn(|k| (((f64::from_bits(v[k]) + 0.006) / edge).floor().max(0.0) as u64).min(d[k] as u64 - 1));
    c[0] + d[0] as u64 * (c[1] + d[1] as u64 * c[2])
}

/// Put every particle in the place of another one, drawn at random: the order in memory is lost, and the oil is the same.
fn mix(gpu: &Gpu, s: &mut Solver) {
    let removed = s.removed_flags(gpu).unwrap();
    let live: Vec<usize> = (0..removed.len()).filter(|i| removed[*i] == 0).collect();
    let (mut to, mut r) = (live.clone(), 115u64);
    for i in (1..to.len()).rev() { r = r.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); to.swap(i, ((r >> 33) % (i as u64 + 1)) as usize); }
    fn put<T: Copy>(v: &mut [T], live: &[usize], to: &[usize]) { let old = v.to_vec(); for (i, j) in live.iter().zip(to) { v[*j] = old[*i]; } }
    if let Some(mut g) = s.guard_state(gpu).unwrap() {
        let at = g.len() - removed.len();
        put(&mut g[at..], &live, &to);
        s.restore_guard(gpu, &g).unwrap();
    }
    let c = s.carried().unwrap();
    for b in c.fluid { let mut v = gpu.stream.clone_dtoh(&*b).unwrap(); put(&mut v, &live, &to); gpu.stream.memcpy_htod(&v, b).unwrap(); }
    let pool = c.pool.unwrap();
    let mut v = gpu.stream.clone_dtoh(&pool.ids).unwrap();
    put(&mut v, &live, &to);
    gpu.stream.memcpy_htod(&v, &mut pool.ids).unwrap();
}

/// What the host counts in the present places.
fn seen(gpu: &Gpu, s: &mut Solver) -> OrderSeen {
    let q = slots(gpu, s);
    order_seen(&q.v.iter().map(|v| cell(s, v) as u32).collect::<Vec<_>>(), &q.removed, s.search.grid_dims())
}

/// The solver looks in every step: at its start lattice, at cell order, and at oil in places drawn at random. It moves only the last, and counts what
/// the host counts.
#[test]
fn gpu_good_order_is_left_alone_and_lost_order_is_moved() {
    let gpu = Gpu::new(0).unwrap();
    for c in [small(Precision::F64, 1), mapped(Precision::F32, 1)] {
        let (mut s, _, _) = build_solver(&gpu, &c).unwrap();
        for (k, name) in ["start lattice", "cell order", "mixed"].into_iter().enumerate() {
            if k == 1 { s.put_in_cell_order(&gpu).unwrap(); }
            if k == 2 { mix(&gpu, &mut s); }
            let (want, before, done) = (seen(&gpu, &mut s), slots(&gpu, &mut s).ids, s.cell_order.as_ref().unwrap().done);
            s.step(&gpu).unwrap();
            let order = s.cell_order.as_ref().unwrap();
            let l = *order.looks.rows.last().unwrap();
            println!("{name}: {l:?}");
            assert_eq!((l.step, OrderSeen { pairs: l.pairs, near: l.near }), (k as u64, want), "{name}");
            assert_eq!((l.moved, order.done - done), (k == 2, u64::from(k == 2)), "{name}: {l:?}");
            assert_eq!(slots(&gpu, &mut s).ids != before, k == 2, "{name}");
        }
        s.step(&gpu).unwrap();
        assert!(!s.cell_order.as_ref().unwrap().looks.rows[3].moved, "put in order by the step before");
    }
}

#[test]
fn gpu_one_reorder_moves_every_particle_whole() {
    let gpu = Gpu::new(0).unwrap();
    for c in [small(Precision::F64, 1_000_000), mapped(Precision::F32, 1_000_000)] {
        let (mut s, _, d) = build_solver(&gpu, &c).unwrap();
        // One particle above the speed limit: its slot becomes empty without going on the free stack.
        let mut u = vec![[0.0; 3]; s.n_fluid as usize];
        let high = s.snapshot(&gpu).unwrap().pos.iter().enumerate().max_by(|a, b| a.1[1].total_cmp(&b.1[1])).unwrap().0;
        u[high] = [0.0, 2.0, 0.0];
        s.set_velocities(&gpu, &u).unwrap();
        steps(&gpu, &c, &mut s, d.steps);
        assert_eq!(s.cell_order.as_ref().unwrap().looks.count, 1, "in the first step, and not again");
        mix(&gpu, &mut s);
        // Another number of uses for every slot, and a speed record that names a particle.
        if let Some(mut g) = s.guard_state(&gpu).unwrap() {
            let at = g.len() - s.n_fluid as usize;
            for (i, u) in g[at..].iter_mut().enumerate() { *u = (i % 977) as f64; }
            s.restore_guard(&gpu, &g).unwrap();
        }
        let named = slots(&gpu, &mut s).removed.iter().rposition(|r| *r == 0).unwrap() as u32;
        gpu.stream.memcpy_htod(&[named, 12], s.carried().unwrap().first_over).unwrap();

        let a = slots(&gpu, &mut s);
        s.put_in_cell_order(&gpu).unwrap();
        let b = slots(&gpu, &mut s);
        let empty = a.removed.iter().filter(|r| **r != 0).count();
        assert!(!a.stack.is_empty() && empty > a.stack.len(), "{empty} empty slots, {} on the free stack", a.stack.len());
        assert_eq!((&a.removed, &a.stack), (&b.removed, &b.stack), "empty slots stay where they are");
        for i in 0..a.ids.len() { if a.removed[i] != 0 { assert_eq!((a.v[i], a.ids[i]), (b.v[i], b.ids[i]), "empty slot {i}"); } }
        let (old, new) = (by_id(&a), by_id(&b));
        for (i, j) in old.iter().zip(&new) { assert_eq!((a.ids[*i], a.removed[*i], a.v[*i]), (b.ids[*j], b.removed[*j], b.v[*j])); }
        assert_eq!((a.ids[a.over[0] as usize], a.over[1]), (b.ids[b.over[0] as usize], b.over[1]), "the speed record names the same particle");
        let cells = |q: &Slots| (0..q.ids.len()).filter(|i| q.removed[*i] == 0).map(|i| cell(&s, &q.v[i])).collect::<Vec<_>>();
        assert!(cells(&b).windows(2).all(|w| w[0] <= w[1]) && !cells(&a).windows(2).all(|w| w[0] <= w[1]), "in cell order after it and not before");
        assert_eq!(id_check(&b.ids, &b.removed).1, 0);
        // The lists built for the new places are those of a search from nothing (stored/pooled only).
        if !s.search.is_listless() {
            let lists = s.search.read_lists(&gpu).unwrap();
            s.search.update(&gpu, &s.particles).unwrap();
            assert!(lists == s.search.read_lists(&gpu).unwrap(), "neighbour lists");
        }
        // Once more: nothing is left to move.
        s.put_in_cell_order(&gpu).unwrap();
        let again = slots(&gpu, &mut s);
        assert!(again.v == b.v && again.ids == b.ids);
    }
}

fn dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("ps_gpu_cell_order_{}_{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn part(gpu: &Gpu, c: &SceneCase, dir: &Path, name: &str, every_s: Option<f64>, resume: Option<&Path>) -> Value {
    let resume = resume.map(|p| { let s = SavedState::open(p).unwrap(); s.check(c, true).unwrap(); s });
    let save = every_s.map(|t| Saver::new(&dir.join(format!("{name}.json")), t, None).unwrap());
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let (r, pass) = run_with(gpu, c, free, None, Continuation { save, resume, ..Default::default() }).unwrap();
    assert!(pass, "{name}: {} {}", r["acceptance"], r["circulation"]);
    r
}

fn states(dir: &Path, name: &str) -> Vec<PathBuf> {
    let mut v: Vec<_> = std::fs::read_dir(dir).unwrap().map(|e| e.unwrap().path())
        .filter(|p| p.file_name().unwrap().to_str().unwrap().starts_with(&format!("{name}.state_"))).collect();
    v.sort();
    v
}

/// A state saved in the middle of a run, and the same oil saved with its order in memory lost.
fn saved_mixed(gpu: &Gpu, c: &SceneCase, d: &Path) -> PathBuf {
    part(gpu, c, d, "run", Some(0.033), None);
    let state = SavedState::open(&states(d, "run")[0]).unwrap();
    let (mut s, _, _) = build_solver(gpu, c).unwrap();
    state.restore(gpu, &mut s).unwrap();
    mix(gpu, &mut s);
    Saver::new(&d.join("mixed.json"), 1.0, None).unwrap().save(gpu, c, &mut s, &state.host, &[], &[]);
    states(d, "mixed").remove(0)
}

/// One step from one state whose order in memory is lost, with and without a reorder in it. The lists hold the same particles in the same order, so equality to the last bit is
/// expected; what is required is rounding.
#[test]
fn gpu_the_step_with_the_reorder_is_the_step_without_it() {
    let gpu = Gpu::new(0).unwrap();
    for (k, case) in [small as fn(Precision, u32) -> SceneCase, mapped].into_iter().enumerate() {
        for precision in [Precision::F32, Precision::F64] {
            let d = dir(&format!("step{k}{precision:?}"));
            part(&gpu, &case(precision, 0), &d, "run", Some(0.04), None);
            let state = SavedState::open(&states(&d, "run")[0]).unwrap();
            let (mut seen, mut loads, mut forces) = (vec![], vec![], vec![]);
            for every in [0, 1000] {
                let (mut s, _, _) = build_solver(&gpu, &case(precision, every)).unwrap();
                state.restore(&gpu, &mut s).unwrap();
                mix(&gpu, &mut s);
                s.record_loads = true;
                s.step(&gpu).unwrap();
                assert_eq!(s.cell_order.as_ref().map(|c| c.done), (every > 0).then_some(1));
                loads.push(s.wall_loads_by_body(&gpu).unwrap());
                let a = s.rates_preview(&gpu).unwrap();
                let q = slots(&gpu, &mut s);
                forces.push(by_id(&q).into_iter().map(|i| a[i]).collect::<Vec<_>>());
                seen.push(q);
            }
            let (old, new) = (by_id(&seen[0]), by_id(&seen[1]));
            assert_ne!(seen[0].ids, seen[1].ids, "the reorder must have moved something");
            let mut worst = [0.0f64; 8];
            for (i, j) in old.iter().zip(&new) {
                let (a, b) = (&seen[0], &seen[1]);
                assert_eq!((a.ids[*i], a.removed[*i]), (b.ids[*j], b.removed[*j]));
                for (q, w) in worst.iter_mut().enumerate().take(7) { *w = w.max((f64::from_bits(a.v[*i][q]) - f64::from_bits(b.v[*j][q])).abs()); }
            }
            let size = forces[0].iter().flatten().fold(0.0f64, |m, a| m.max(a.abs()));
            worst[7] = forces[0].iter().flatten().zip(forces[1].iter().flatten()).fold(0.0f64, |m, (a, b)| m.max((a - b).abs())) / size;
            println!("{precision:?}, {}: largest difference of x y z [m], u v w [m/s], density [kg/m3], acceleration [largest one]: {worst:?}", ["wall particles", "wall map"][k]);
            // Parts in 1e9 of the spacing, of the sound speed and of the density; single precision sums in another order would give 1e-7 of an acceleration.
            assert!(worst[..3].iter().all(|w| *w <= 2e-12) && worst[3..6].iter().all(|w| *w <= 1.5e-8) && worst[6] <= 8.85e-7 && worst[7] <= 1e-5, "{worst:?}");
            for (a, b) in loads[0].bodies.iter().zip(&loads[1].bodies) {
                for q in 0..3 { assert!((a.force_n[q] - b.force_n[q]).abs() <= 1e-9 * loads[0].bodies.iter().flat_map(|l| l.force_n).fold(0.0, |m: f64, v| m.max(v.abs())), "{a:?} {b:?}"); }
            }
            std::fs::remove_dir_all(d).unwrap();
        }
    }
}

/// The second half of a run with window and return, from a state whose order in memory is lost, with a look every 50 steps: ledger closed on every step, ids
/// unique, nothing lost, and the record says what was done.
#[test]
fn gpu_a_run_with_reorders_keeps_its_books() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F32, Precision::F64] {
        let (off, on) = (small(precision, 0), small(precision, 50));
        let d = dir(&format!("books{precision:?}"));
        let mixed = saved_mixed(&gpu, &off, &d);
        let k0 = SavedState::open(&mixed).unwrap().header.step;
        let (a, b) = (part(&gpu, &off, &d, "off", None, Some(&mixed)), part(&gpu, &on, &d, "on", None, Some(&mixed)));
        let (l, m) = (&a["circulation"]["ledger"], &b["circulation"]["ledger"]);
        assert!(m["drained"].as_u64().unwrap() > 50 && m["emitted"].as_u64().unwrap() > 0, "the window must count and return: {m}");
        assert_eq!((&m["max_abs_residual"], &m["steps_not_closing"], &m["steps_checked"]), (&json!(0), &json!(0), &b["steps"]), "{m}");
        assert_eq!((&b["circulation"]["ids_unique"], &b["circulation"]["ledger_closes_every_step"]), (&json!(true), &json!(true)));
        println!("{precision:?}: drained and returned {} {} without, {} {} with reorders", l["drained"], l["emitted"], m["drained"], m["emitted"]);
        assert!(a.get("cell_order").is_none(), "off: the record is as before");
        let k = &b["cell_order"];
        let (rows, looks) = (k["looks"]["rows"].as_array().unwrap(), (b["steps"].as_u64().unwrap() - k0).div_ceil(50));
        assert_eq!((&k["intervals"], &k["looks"]["count"]), (&json!([{"from_step": k0, "every": 50}]), &json!(looks)), "{k}");
        assert!(looks < 100 && rows.len() as u64 == looks && rows[0]["moved"] == true && rows[0]["step"] == k0, "{k}");
        assert_eq!(k["reorders_since_start_or_resume"], rows.iter().filter(|r| r["moved"] == true).count() as u64);
        for r in rows { assert_eq!(r["moved"] == true, r["near"].as_u64().unwrap() * IN_ORDER_FROM[1] < r["pairs"].as_u64().unwrap() * IN_ORDER_FROM[0], "{r}"); }
        println!("{}", k["looks"]);
        println!("extra device memory: {} bytes for {} slots", k["extra_device_bytes"], a["initial_state"]["fluid_particles"]);
        std::fs::remove_dir_all(d).unwrap();
    }
}

/// Oil that stays in order is looked at and never moved, and every number of the run is that of the run without the option.
#[test]
fn gpu_a_run_that_never_moves_is_the_run_without_the_option() {
    let gpu = Gpu::new(0).unwrap();
    for case in [small as fn(Precision, u32) -> SceneCase, mapped] {
        let d = dir(&format!("still{}", case(Precision::F32, 0).wcsph.exact_wall_map));
        let [mut a, mut b] = [("off", 0), ("on", 20)].map(|(name, every)| {
            let mut c = case(Precision::F32, every);
            c.wcsph.end_time_s = 0.02;
            part(&gpu, &c, &d, name, Some(1.0), None)
        });
        let k = b.as_object_mut().unwrap().remove("cell_order").unwrap();
        println!("{k}");
        assert!(k["looks"]["count"].as_u64().unwrap() >= 5 && k["reorders_since_start_or_resume"] == 0, "{k}");
        assert!(a["final_state_fnv1a64"].is_string() && a["final_state_fnv1a64"] == b["final_state_fnv1a64"]);
        // The rest of the record, apart from times, memory and names of files. What the wall guard adds on the card comes in no fixed order (RULES.md), and the loads contain it.
        for r in [&mut a, &mut b] {
            for q in ["elapsed_s", "device_memory", "saved_states", "performance", "wall_map_guard", "body_loads", "history"] { r.as_object_mut().unwrap().remove(q); }
            assert!(r["circulation"].as_object_mut().unwrap().remove("particle_steps_per_s").is_some(), "a speed, so a time");
        }
        assert_eq!(a, b);
        std::fs::remove_dir_all(d).unwrap();
    }
}

/// A state saved without the option goes on with it, and the other way round; the run without it stays bit for bit what it was.
#[test]
fn gpu_a_run_goes_on_with_and_without_the_cell_order() {
    let gpu = Gpu::new(0).unwrap();
    let (off, on) = (small(Precision::F32, 0), small(Precision::F32, 50));
    let d = dir("resume");
    let whole = part(&gpu, &off, &d, "whole", Some(0.033), None);
    let file = states(&d, "whole").remove(0);
    let k = SavedState::open(&file).unwrap().header.step;
    let same = part(&gpu, &off, &d, "same", None, Some(&file));
    assert_eq!(same["final_state_fnv1a64"], whole["final_state_fnv1a64"]);
    let n = whole["steps"].as_u64().unwrap();
    let with = part(&gpu, &on, &d, "with", Some(1.0), Some(&file));
    assert_eq!((&with["cell_order"]["intervals"], &with["cell_order"]["looks"]["count"]), (&json!([{"from_step": k, "every": 50}]), &json!((n - k).div_ceil(50))));
    let last = states(&d, "with").remove(0);
    assert_eq!(SavedState::open(&last).unwrap().header.step, n - 1);
    let back = part(&gpu, &off, &d, "back", None, Some(&last));
    assert_eq!((&back["cell_order"]["intervals"], &back["cell_order"]["reorders_since_start_or_resume"]), (&json!([{"from_step": k, "every": 50}, {"from_step": n - 1, "every": 0}]), &json!(0)));
    assert!(back["cell_order"].get("looks").is_none(), "off: no look");
    for r in [&with, &back] { assert_eq!((&r["circulation"]["ledger"]["max_abs_residual"], &r["circulation"]["ledger"]["steps_checked"]), (&json!(0), &json!(n))); }
    std::fs::remove_dir_all(d).unwrap();
}

#[test]
fn gpu_it_is_refused_beside_a_collector_and_without_a_pool() {
    let gpu = Gpu::new(0).unwrap();
    let mut c = small(Precision::F32, 100);
    let (mut s, st, _) = build_solver(&gpu, &c).unwrap();
    let plane: Collector = serde_json::from_value(json!({"centre_m": [0.1, 0.048, 0.02], "normal": [0, -1, 0], "axis_u": [1, 0, 0], "half_extents_m": [0.006, 0.006],
        "observation_start_s": 0.0, "csv_interval_s": 0.01, "mass_balance_tolerance_kg": 1e-9})).unwrap();
    assert!(s.attach_collector(&gpu, plane, st.domain.max[0]).unwrap_err().to_string().contains("collector"));
    c.circulation = None;
    let e = build_solver(&gpu, &c).err().expect("refused before a solver exists"); // SceneCase::validate, seen on the first GPU run (2026-12-20)
    assert!(e.to_string().contains("particle pool"), "{e}");
}
