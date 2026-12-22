//! Particle state in cell order (M1-115, decision 0032), the opt-in `wcsph.reorder_every`: every N steps the solver looks how far the order in memory
//! is lost, and where it is lost ([`OrderSeen::lost`]) the particles change places so that those of one cell lie side by side. Nothing else about them
//! changes. Oil whose order is still good is left alone: on its start lattice it runs faster than in cell order (first check, 2026-12-20).
//!
//! The look counts the pairs of neighbouring slots that both hold a particle, and among them those whose particles lie in the same cell or in cells
//! that touch. It reads the cell of every slot, which the hash of the step has just computed, once. Integers, so the same state gives the same answer.
//!
//! Order: the one the grid sort of the step has just computed (`NeighbourSearch::sorted_vals`), so there is no second sort. The r-th particle of
//! that visit goes to the r-th slot that holds a particle. Slots without one stay as they are, because their parked position is computed
//! from their slot number (`pool::Parking`) and the free stack names them; a particle taken out for its speed is such a slot too. This is the order of
//! validation/runs/M1-115/order_test/reorder_state.py, whose result on a small state the test below repeats.
//!
//! When: after the emitters and the sort of a step, before the cell ranges and the neighbour lists. Nothing indexed by slot is alive there but
//! what is moved here: position, velocity, density and id, the wall guard's uses per particle, and the slot numbers in the visited order and in
//! the speed record. An array by slot that a later change keeps from one step to the next must be added to [`Moved`].
//!
//! Memory: the lists lie in the hash buffers of the search, the spare copies in the accelerations, the density rate and the neighbour list, all
//! written again later in the same step before they are read. Only the scratch of the selection and three counters are new.
use std::ffi::c_void;

use cudarc::driver::{CudaFunction, CudaSlice, DevicePtr, DevicePtrMut, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;
use serde::{Deserialize, Serialize};

use crate::neighbours::NeighbourSearch;
use crate::{Gpu, BLOCK_SIZE};

type DynErr = Box<dyn std::error::Error>;

pub const CELL_ORDER_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/cell_order.ptx"));

extern "C" {
    fn ps_cub_live_slots_temp_bytes(n: u32, n_fluid: u32, bytes: *mut usize) -> i32;
    #[allow(clippy::too_many_arguments)]
    fn ps_cub_live_slots(temp: *mut c_void, bytes: usize, visited: *const u32, removed: *const u32, n: u32, n_fluid: u32,
                         from: *mut u32, to: *mut u32, live: *mut u32, stream: *mut c_void) -> i32;
}

/// Whether the step after `steps_done` steps looks at the order in memory: the first step after a start or a resume (`last`: none yet), then `every` steps
/// after the last look. Counted from there and not from step 0, because states are saved one step before a round number: the next step would do it again.
/// Caller: `wcsph::Solver::step`.
pub fn look_due(every: u32, last: Option<u64>, steps_done: u64) -> bool { every > 0 && last.is_none_or(|k| steps_done >= k + every as u64) }

/// The order needs particles that are known by an id and not by their slot. Callers: `case::CaseFile::parse`, `scene::SceneCase::validate`,
/// `wcsph::Solver::step`.
pub fn check(every: u32, has_ids: bool) -> Result<(), String> {
    if every == 0 || has_ids { return Ok(()); }
    Err("wcsph.reorder_every (--reorder-every) needs a case with a particle pool (a scene with \"circulation\", a tank_drain): without one a particle is known by its place in memory".into())
}

/// Particles are moved when fewer than this share of the pairs lie near each other: [numerator, denominator]. Source: order_threshold.py and its
/// CALIBRATION.md in validation/runs/M1-115/cell_order. Oil on its start lattice reads 0.98 to 0.99, the splash 0.96 to 0.98, oil in cell order 0.99,
/// oil mixed for 3 s 0.41; below about 0.96 unsorted oil runs slower than sorted oil (2 mm and 4 mm).
pub const IN_ORDER_FROM: [u64; 2] = [19, 20];

/// What a look counts, in slots that follow each other in memory and both hold a particle: all such pairs, and those in the same cell or in two that touch.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OrderSeen { pub pairs: u32, pub near: u32 }

impl OrderSeen {
    /// Too many neighbours in memory lie apart in the bath. Caller: [`CellOrder::look`].
    pub fn lost(self) -> bool { (self.near as u64) * IN_ORDER_FROM[1] < (self.pairs as u64) * IN_ORDER_FROM[0] }
    pub fn near_share(self) -> f64 { self.near as f64 / self.pairs.max(1) as f64 }
}

/// Host oracle of `ps_order_seen`. `keys`: cell of every slot on a grid of `dims` cells, wall particles behind the `removed.len()` liquid slots or not.
pub fn order_seen(keys: &[u32], removed: &[u32], dims: [u32; 3]) -> OrderSeen {
    let at = |k: u32| [k % dims[0], k / dims[0] % dims[1], k / dims[0] / dims[1]];
    let both = keys.windows(2).zip(removed.windows(2)).filter(|(_, r)| r[0] == 0 && r[1] == 0);
    let mut s = OrderSeen { pairs: 0, near: 0 };
    for (k, _) in both {
        s.pairs += 1;
        s.near += u32::from(at(k[0]).iter().zip(at(k[1])).all(|(a, b)| a.abs_diff(b) <= 1));
    }
    s
}

/// One look: steps done before it, what it counted, and whether the particles were moved.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct Look { pub step: u64, pub pairs: u32, pub near: u32, pub near_share: f64, pub moved: bool }

/// Most rows of looks in a record: the first and the last half of them.
pub const LOOKS_KEPT: usize = 100;

/// The looks since the start or the resume.
#[derive(Debug, Clone, Default)]
pub struct Looks { pub count: u64, pub rows: Vec<Look>, lowest: Option<f64> }

impl Looks {
    fn note(&mut self, step: u64, seen: OrderSeen) -> bool {
        let l = Look { step, pairs: seen.pairs, near: seen.near, near_share: seen.near_share(), moved: seen.lost() };
        if self.rows.len() == LOOKS_KEPT { self.rows.remove(LOOKS_KEPT / 2); }
        self.rows.push(l);
        self.count += 1;
        self.lowest = Some(self.lowest.map_or(l.near_share, |v| v.min(l.near_share)));
        l.moved
    }

    /// `cell_order.looks` of a run record. Caller: `scene::run_timed`.
    pub fn report(&self) -> serde_json::Value {
        serde_json::json!({
            "definition": "pairs: slots that follow each other in memory and both hold a particle; near: those whose particles lie in the same grid cell or in two that touch; moved when near / pairs is below moved_below. step: steps done before the look",
            "moved_below": IN_ORDER_FROM[0] as f64 / IN_ORDER_FROM[1] as f64, "count": self.count, "lowest_near_share": self.lowest,
            "rows": self.rows, "rows_left_out_in_the_middle": self.count - self.rows.len() as u64})
    }
}

/// Interval in force from a step on; 0 = off.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Part { pub from_step: u64, pub every: u32 }

/// Note the interval of this part of a run; nothing while the option has never been on. Caller: `scene::run_timed`.
pub fn note_part(parts: &mut Vec<Part>, from_step: u64, every: u32) {
    if parts.last().map_or(0, |p| p.every) != every { parts.push(Part { from_step, every }); }
}

/// Host oracle of `ps_cub_live_slots`: what lies in slot `from[r]` goes to slot `to[r]`. `visited`: slots as the grid sort visits them, wall
/// particles (slot >= `removed.len()`) among them.
pub fn places(visited: &[u32], removed: &[u32]) -> (Vec<u32>, Vec<u32>) {
    let holds = |j: &u32| removed.get(*j as usize) == Some(&0);
    (visited.iter().copied().filter(holds).collect(), (0..removed.len() as u32).filter(holds).collect())
}

/// Host oracle of one moved array.
pub fn moved<T: Copy>(v: &[T], (from, to): &(Vec<u32>, Vec<u32>)) -> Vec<T> {
    let mut out = v.to_vec();
    for (f, t) in from.iter().zip(to) { out[*t as usize] = v[*f as usize]; }
    out
}

/// Every array that a particle takes with it, and the spare room. `fluid`: x, y, z, vx, vy, vz, rho.
pub struct Moved<'a> {
    pub fluid: [&'a mut CudaSlice<f64>; 7],
    pub ids: &'a mut CudaSlice<u64>,
    /// Uses of the wall guard per particle (M1-087), with that option.
    pub guard_uses: Option<&'a mut CudaSlice<u32>>,
    /// [slot, step] of the speed record.
    pub first_over: &'a mut CudaSlice<u32>,
    /// Four buffers of n_fluid entries that this step writes before it reads them.
    pub spare: [&'a mut CudaSlice<f64>; 4],
    /// Optional u32 scratch (>= n_fluid entries) used in place of `search.counts`/`search.list` when listless.
    pub scratch_u32: Option<&'a mut CudaSlice<u32>>,
}

pub struct CellOrder {
    temp: CudaSlice<u8>,
    temp_bytes: usize,
    live: CudaSlice<u32>,
    /// [pairs, near] of the last look.
    seen: CudaSlice<u32>,
    f_seen: CudaFunction,
    f_new: CudaFunction,
    f_rename: CudaFunction,
    f_out8: CudaFunction,
    f_in8: CudaFunction,
    f_out4: CudaFunction,
    f_in4: CudaFunction,
    /// Moves since the start or the resume.
    pub done: u64,
    /// Looks since then, and the steps done before the last of them.
    pub looks: Looks,
    pub last: Option<u64>,
}

fn cfg(n: u32) -> LaunchConfig {
    LaunchConfig { grid_dim: (n.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

fn cub_check(code: i32) -> Result<(), DynErr> {
    if code == 0 { Ok(()) } else { Err(format!("cell order: CUB DeviceSelect returned cudaError {code}").into()) }
}

impl CellOrder {
    /// `n`: all particles of the search, `n_fluid`: liquid slots. Caller: `wcsph::Solver::attach_pool`, with the option on.
    pub fn new(gpu: &Gpu, n: u32, n_fluid: u32) -> Result<Self, DynErr> {
        gpu.ctx.bind_to_thread()?;
        let mut temp_bytes = 0usize;
        // SAFETY: size query only; no device memory is touched.
        cub_check(unsafe { ps_cub_live_slots_temp_bytes(n, n_fluid, &mut temp_bytes) })?;
        let m = gpu.ctx.load_module(Ptx::from_src(CELL_ORDER_PTX))?;
        let f = |name: &str| m.load_function(name);
        Ok(CellOrder { temp: gpu.stream.alloc_zeros(temp_bytes.max(1))?, temp_bytes, live: gpu.stream.alloc_zeros(1)?, seen: gpu.stream.alloc_zeros(2)?,
            f_seen: f("ps_order_seen")?, f_new: f("ps_order_new_places")?,
            f_rename: f("ps_order_rename")?, f_out8: f("ps_order_out8")?, f_in8: f("ps_order_in8")?, f_out4: f("ps_order_out4")?, f_in4: f("ps_order_in4")?,
            done: 0, looks: Looks::default(), last: None })
    }

    /// Device memory that only the option needs.
    pub fn extra_bytes(&self) -> usize { self.temp.len() + 4 * (self.live.len() + self.seen.len()) }

    /// Look at the order in memory, note it, and say whether it is lost. The search must hold the hash of the present positions (`NeighbourSearch::sort_timed`
    /// leaves it as it is). Waits for the card to read two numbers back. Caller: `wcsph::Solver::step`.
    pub fn look(&mut self, gpu: &Gpu, search: &NeighbourSearch, n_fluid: u32, removed: &CudaSlice<u32>, steps_done: u64) -> Result<bool, DynErr> {
        let (s, [nx, ny, _]) = (&gpu.stream, search.grid_dims());
        s.memset_zeros(&mut self.seen)?;
        // SAFETY: argument order/types match ps_order_seen; keys and removed hold >= n_fluid entries, seen two.
        unsafe {
            let mut b = s.launch_builder(&self.f_seen);
            b.arg(&search.keys).arg(removed).arg(&n_fluid).arg(&nx).arg(&ny).arg(&mut self.seen);
            b.launch(cfg(n_fluid))?;
        }
        let v = s.clone_dtoh(&self.seen)?;
        self.last = Some(steps_done);
        Ok(self.looks.note(steps_done, OrderSeen { pairs: v[0], near: v[1] }))
    }

    /// Move the particles. The search must hold the sort of the present positions and not yet the cell ranges and lists: its visited order is renamed, so
    /// those come out for the new places, with every list in the order it would have had. Caller: `wcsph::Solver::step`.
    pub fn run(&mut self, gpu: &Gpu, search: &mut NeighbourSearch, n: u32, n_fluid: u32, removed: &CudaSlice<u32>, m: Moved) -> Result<(), DynErr> {
        let s = gpu.stream.clone();
        {
            let (temp, _a) = self.temp.device_ptr_mut(&s);
            let (visited, _b) = search.sorted_vals.device_ptr(&s);
            let (gone, _c) = removed.device_ptr(&s);
            let (from, _d) = search.keys.device_ptr_mut(&s);
            let (to, _e) = search.vals.device_ptr_mut(&s);
            let (live, _f) = self.live.device_ptr_mut(&s);
            gpu.ctx.bind_to_thread()?;
            // SAFETY: live device allocations: visited, from and to hold >= n entries (the capacity of the search), removed n_fluid, live one, temp what the
            // query for the same n and n_fluid asked for; ordered on the same stream as the kernels.
            cub_check(unsafe {
                ps_cub_live_slots(temp as *mut c_void, self.temp_bytes, visited as *const u32, gone as *const u32, n, n_fluid, from as *mut u32, to as *mut u32,
                    live as *mut u32, s.cu_stream() as *mut c_void)
            })?;
        }
        let Moved { fluid: [x, y, z, vx, vy, vz, rho], ids, guard_uses, first_over, spare: [sa, sb, sc, sd], mut scratch_u32 } = m;
        let (from, to, live) = (&search.keys, &search.vals, &self.live);
        // SAFETY (all launches): argument order/types match kernels/cell_order.cu, whose 8-byte arguments are f64 or u64 copied as bits. Slots in from and
        // to are below n_fluid; every moved array, the spare buffers, the new places and the neighbour list/scratch hold >= n_fluid entries.
        unsafe {
            {
                let new_place: &mut CudaSlice<u32> = match scratch_u32.as_deref_mut() {
                    Some(buf) => buf,
                    None => &mut search.counts,
                };
                let mut b = s.launch_builder(&self.f_new);
                b.arg(from).arg(to).arg(live).arg(&n_fluid).arg(&mut *new_place);
                b.launch(cfg(n_fluid))?;
                for (slots, k) in [(&mut search.sorted_vals, n), (first_over, 1)] {
                    let mut b = s.launch_builder(&self.f_rename);
                    b.arg(&*new_place).arg(removed).arg(&n_fluid).arg(&k).arg(slots);
                    b.launch(cfg(k))?;
                }
            }
            let mut b = s.launch_builder(&self.f_out8);
            b.arg(from).arg(live).arg(&n_fluid).arg(&*x).arg(&*y).arg(&*z).arg(&*ids).arg(&mut *sa).arg(&mut *sb).arg(&mut *sc).arg(&mut *sd);
            b.launch(cfg(n_fluid))?;
            let mut b = s.launch_builder(&self.f_in8);
            b.arg(to).arg(live).arg(&n_fluid).arg(&*sa).arg(&*sb).arg(&*sc).arg(&*sd).arg(x).arg(y).arg(z).arg(ids);
            b.launch(cfg(n_fluid))?;
            let mut b = s.launch_builder(&self.f_out8);
            b.arg(from).arg(live).arg(&n_fluid).arg(&*vx).arg(&*vy).arg(&*vz).arg(&*rho).arg(&mut *sa).arg(&mut *sb).arg(&mut *sc).arg(&mut *sd);
            b.launch(cfg(n_fluid))?;
            let mut b = s.launch_builder(&self.f_in8);
            b.arg(to).arg(live).arg(&n_fluid).arg(&*sa).arg(&*sb).arg(&*sc).arg(&*sd).arg(vx).arg(vy).arg(vz).arg(rho);
            b.launch(cfg(n_fluid))?;
            if let Some(uses) = guard_uses {
                let scratch: &mut CudaSlice<u32> = match scratch_u32.as_deref_mut() {
                    Some(buf) => buf,
                    None => &mut search.list,
                };
                let mut b = s.launch_builder(&self.f_out4);
                b.arg(from).arg(live).arg(&n_fluid).arg(&*uses).arg(&mut *scratch);
                b.launch(cfg(n_fluid))?;
                let mut b = s.launch_builder(&self.f_in4);
                b.arg(to).arg(live).arg(&n_fluid).arg(&*scratch).arg(uses);
                b.launch(cfg(n_fluid))?;
            }
        }
        self.done += 1;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;

    fn numbers(v: &Value) -> Vec<u32> { v.as_array().unwrap().iter().map(|x| x.as_u64().unwrap() as u32).collect() }
    fn renamed(slots: &[u32], (from, to): &(Vec<u32>, Vec<u32>)) -> Vec<u32> {
        slots.iter().map(|j| from.iter().position(|f| f == j).map_or(*j, |r| to[r])).collect()
    }

    /// The state and its result come from order_test/reorder_state.py (validation/runs/M1-115/cell_order/small_state.py), the tool whose order was timed.
    #[test]
    fn the_order_is_that_of_the_order_test() {
        let f: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-115/cell_order/small_state.json")).unwrap();
        let (a, b, dims, top) = (&f["before"], &f["after"], numbers(&f["grid_dims"]), f["free_slots"].as_u64().unwrap() as usize);
        let removed = numbers(&a["removed"]);
        let n = removed.len();
        // ps_cell_hash on a grid of 1 m cells, then the stable sort; three wall particles behind the liquid slots take part in both.
        let axis = |q: &str, i: usize, k: usize| if i < n { (a[q][i].as_f64().unwrap().floor().max(0.0) as u32).min(dims[k] - 1) } else { (i - n) as u32 % dims[k] };
        let cell = |i: u32| axis("x", i as usize, 0) + dims[0] * (axis("y", i as usize, 1) + dims[1] * axis("z", i as usize, 2));
        let mut visited: Vec<u32> = (0..n as u32 + 3).collect();
        visited.sort_by_key(|i| cell(*i));
        let p = places(&visited, &removed);
        // What the solver would see in it, before and after, against the count of order_threshold.py.
        let seen = |slot: &dyn Fn(u32) -> u32| order_seen(&(0..n as u32).map(|i| cell(slot(i))).collect::<Vec<_>>(), &removed, [dims[0], dims[1], dims[2]]);
        let taken = numbers(&f["taken_from"]);
        for (s, k) in [(seen(&|i| i), "before"), (seen(&|i| taken[i as usize]), "after")] { assert_eq!(vec![s.pairs, s.near], numbers(&f["order_seen"][k]), "{k}"); }

        // A permutation of the slots with a particle; the empty ones are in neither list, whether on the free stack or taken out for speed.
        let live: Vec<u32> = (0..n as u32).filter(|i| removed[*i as usize] == 0).collect();
        let mut sorted = p.0.clone();
        sorted.sort();
        assert_eq!((&sorted, &p.1, live.len()), (&live, &live, 30));
        assert_eq!(moved(&(0..n as u32).collect::<Vec<_>>(), &p), numbers(&f["taken_from"]));
        assert_ne!(p.0, p.1, "the made-up state must not be in order already");

        // Every array a particle takes with it, the flags that stay, and the slot numbers kept elsewhere.
        for k in ["x", "y", "z", "vx", "vy", "vz", "rho"] {
            let v = |s: &Value| s[k].as_array().unwrap().iter().map(|x| x.as_f64().unwrap().to_bits()).collect::<Vec<_>>();
            assert_eq!(moved(&v(a), &p), v(b), "{k}");
        }
        for k in ["ids", "guard_uses", "removed"] { assert_eq!(moved(&numbers(&a[k]), &p), numbers(&b[k]), "{k}"); }
        assert_eq!(numbers(&b["removed"]), removed);
        let stack = numbers(&a["free_stack"]);
        assert_eq!((&renamed(&stack[..top], &p)[..], &stack), (&stack[..top], &numbers(&b["free_stack"])), "the free stack names empty slots only");
        let over = numbers(&a["first_over"]);
        assert_eq!(vec![renamed(&over[..1], &p)[0], over[1]], numbers(&b["first_over"]));
        assert_ne!(over[0], numbers(&b["first_over"])[0]);

        // The renamed visit names the same particles in the same order, walls and empty slots where they were, and now runs through memory in order.
        let (ids, new_ids, after) = (numbers(&a["ids"]), numbers(&b["ids"]), renamed(&visited, &p));
        for (old, new) in visited.iter().zip(&after) { if (*old as usize) < n { assert_eq!(ids[*old as usize], new_ids[*new as usize]); } else { assert_eq!(old, new); } }
        assert_eq!(places(&after, &removed), (live.clone(), live), "a second reorder moves nothing");
    }

    #[test]
    fn a_pool_without_particles_and_a_full_one() {
        assert_eq!(places(&[2, 0, 1, 3], &[1, 1, 1]), (vec![], vec![]));
        assert_eq!(places(&[2, 4, 0, 1], &[0, 0, 0]), (vec![2, 0, 1], vec![0, 1, 2]));
        assert_eq!(moved(&[7, 8, 9], &(vec![2, 0, 1], vec![0, 1, 2])), [9, 7, 8]);
    }

    /// The start of the splash collector on its lattice, the same oil in cell order, and the same oil in places drawn at random.
    #[test]
    fn good_order_is_left_alone_and_lost_order_is_moved() {
        let crate::case::CaseFile::Scene(c) = crate::case::CaseFile::parse(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap() else { panic!("scene") };
        let (st, d) = (c.initial_state().unwrap(), c.derive().unwrap());
        let edge = d.support_m * (1.0 + 1e-6);
        let dims: [u32; 3] = std::array::from_fn(|k| ((st.domain.max[k] - st.domain.min[k]) / edge).floor() as u32 + 1);
        let lattice: Vec<u32> = st.fluid.iter().map(|x| { let q: [u32; 3] = std::array::from_fn(|k| ((x[k] - st.domain.min[k]) / edge).floor() as u32); q[0] + dims[0] * (q[1] + dims[1] * q[2]) }).collect();
        let removed = vec![0; lattice.len()];
        let mut sorted = lattice.clone();
        sorted.sort();
        let (mut mixed, mut r) = (lattice.clone(), 1u64);
        for i in (1..mixed.len()).rev() { r = r.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); mixed.swap(i, ((r >> 33) % (i as u64 + 1)) as usize); }
        for (name, keys, lost) in [("start lattice", &lattice, false), ("cell order", &sorted, false), ("mixed", &mixed, true)] {
            let s = order_seen(keys, &removed, dims);
            println!("{name}: {s:?} {:.4}", s.near_share());
            assert_eq!(s.pairs as usize, lattice.len() - 1);
            assert_eq!(s.lost(), lost, "{name}: {s:?} {:.4}", s.near_share());
        }
    }

    #[test]
    fn the_threshold_and_the_empty_slots() {
        for (pairs, near, lost) in [(100, 95, false), (100, 94, true), (0, 0, false), (u32::MAX, u32::MAX, false), (u32::MAX, 0, true)] { assert_eq!(OrderSeen { pairs, near }.lost(), lost, "{near} of {pairs}"); }
        // Cells of a 4 x 3 x 2 grid: 0 beside 1, and 0 below 12; a pair with an empty slot is none. 3 and 4 touch by number only: the row ends between them.
        assert_eq!(order_seen(&[0, 1, 0, 12, 5], &[0, 0, 0, 0, 1], [4, 3, 2]), OrderSeen { pairs: 3, near: 3 });
        assert_eq!(order_seen(&[3, 4, 5, 2], &[0, 0, 1, 0], [4, 3, 2]), OrderSeen { pairs: 1, near: 0 });
        assert_eq!(order_seen(&[0, 8, 9], &[0, 0, 0], [4, 3, 2]), OrderSeen { pairs: 2, near: 1 });
    }

    #[test]
    fn the_record_keeps_the_first_and_the_last_looks() {
        let mut l = Looks::default();
        for k in 0..250 { l.note(1000 * k, OrderSeen { pairs: 100, near: if k == 120 { 40 } else { 99 } }); }
        let r = l.report();
        let rows = r["rows"].as_array().unwrap();
        assert_eq!((rows.len(), &r["count"], &r["rows_left_out_in_the_middle"], &r["lowest_near_share"], &r["moved_below"]), (LOOKS_KEPT, &250.into(), &150.into(), &0.4.into(), &0.95.into()));
        assert_eq!([0, 49, 50, 99].map(|i| rows[i]["step"].as_u64().unwrap()), [0, 49_000, 200_000, 249_000]);
        assert_eq!(serde_json::to_string(&l.rows[0]).unwrap(), r#"{"step":0,"pairs":100,"near":99,"near_share":0.99,"moved":false}"#);
    }

    #[test]
    fn it_comes_first_and_then_every_so_many_steps() {
        let due = |every, start: u64, end| { let mut last = None; (start..end).filter(|k| { let d = look_due(every, last, *k); if d { last = Some(*k); } d }).collect::<Vec<_>>() };
        assert_eq!(due(1000, 0, 2500), [0, 1000, 2000]);
        assert_eq!(due(1000, 439_999, 440_399), [439_999], "the 400 steps of mixed_2mm contain one");
        assert_eq!(due(200, 439_999, 440_399), [439_999, 440_199]);
        assert!(due(0, 0, 100).is_empty());
    }

    #[test]
    fn the_record_names_every_change_of_the_interval() {
        let mut parts = vec![];
        for (step, every) in [(0, 0), (100, 0), (200, 1000), (300, 1000), (400, 200), (500, 0), (600, 0)] { note_part(&mut parts, step, every); }
        assert_eq!(parts, [(200, 1000), (400, 200), (500, 0)].map(|(from_step, every)| Part { from_step, every }));
    }

    #[test]
    fn it_needs_particles_with_ids() {
        assert!(check(0, false).is_ok() && check(1000, true).is_ok());
        assert!(check(1000, false).unwrap_err().contains("particle pool"));
    }
}
