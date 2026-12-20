//! Per-stage step timers (M1-007, finer stages M1-115). GPU stages are timed with CUDA events on the steps that read the guard back
//! (the readback synchronises the stream anyway, so timing adds no extra synchronisation) and on steps with a density reset, whose
//! events are read at the next guard readback. Host stages (guard readback, I/O done by the run loop) are timed with a wall clock on
//! every step. The total of a GPU stage is its mean over the timed steps it ran in, times the number of steps it ran in, which is
//! counted on every step ([`StageBook`]). Production callers: `Solver::step` (GPU stages, guard readback) and the run loops in
//! gear_sump.rs, couette.rs, dam_break.rs, tank_drain.rs, scene.rs and main.rs (I/O, the `performance` block of every solver run record).
use cudarc::driver::{sys, CudaContext, CudaEvent, CudaStream};
use serde_json::json;
use std::sync::Arc;

/// A group of launches of `Solver::step`. A mark ends the interval since the mark before it and gives it to its stage.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Stage {
    WallKinematics, NeighbourHash, NeighbourSort, CellOrder, NeighbourList, DensityReset, RateInputs, FluidRates, MapRates, Kick, SecondDensityRate,
    Integrate, MapSums, Shift, ShiftProjection, MapGuard, Collector,
}

/// Names of the GPU stages in a run record, in the order of [`Stage`].
pub const GPU_STAGES: [&str; 17] = [
    "wall_kinematics",     // and the emitters of the pool
    "neighbour_hash",      // cell hash + cell-table clear
    "neighbour_sort",      // CUB radix sort of (cell, id)
    "cell_order",          // look at the order in memory and, where it is lost, the move into cell order; in a record only when it ran (M1-115)
    "neighbour_list",      // cell bounds + fixed-radius traversal
    "density_reset",       // only on the steps with a reset; with its own kernel sums, map sums and surface flags
    "rate_inputs",         // kernel sums, tension switch, ghost velocity, wall pressure, mirror points, copies of the step start: what the case uses
    "fluid_rates",         // the rates kernel over the neighbour lists, the no-penetration correction, the readback of the per-body split
    "map_rates",           // the wall maps' part of the rates, both passes added up
    "kick",                // velocity update ahead of the second density rate
    "second_density_rate", // density rate from the new velocity over the neighbour lists, with its ghost velocity
    "integrate",           // symplectic Euler + guard folds, then runaways taken out
    "map_sums",            // kernel sums of the wall maps for the shift
    "shift",               // particle shift, density that follows it, and its application to the positions
    "shift_projection",    // the shift along the walls of the maps
    "map_guard",           // liquid behind the surface of a wall map put back
    "collector",           // capture test, drains and ledger
];

/// Stages of the records before M1-115 that were split, and what adds up to them. The two old names are not used again, so a reader of
/// the old stages stops on a new record instead of reading a smaller figure.
pub const FORMER_STAGES: [(&str, &[Stage]); 2] = [
    ("rates", &[Stage::DensityReset, Stage::RateInputs, Stage::FluidRates, Stage::MapRates, Stage::Kick, Stage::SecondDensityRate]),
    ("integration", &[Stage::Integrate, Stage::MapSums, Stage::Shift, Stage::ShiftProjection, Stage::MapGuard]),
];

/// Most marks of one timed step. A step of the locked M1-035 scheme has 17, one more with a look at the order in memory; only a per-body split that outgrows its list launches again.
pub const MAX_MARKS: usize = 32;

/// Stages marked in one timed step, until its event times are read.
struct TimedStep { stages: Vec<Stage>, too_many: bool, waiting: bool }

/// Which stage ran how often and how long: the part of the timers without a device.
pub struct StageBook {
    /// 0: the step that reads the guard back. 1: a step with a periodic stage, read at the next readback.
    timed: [TimedStep; 2],
    current: Option<usize>,
    in_step: bool,
    /// Bit per stage: already marked in this step.
    seen: u32,
    /// Steps each stage ran in, counted on every step.
    runs: [u64; GPU_STAGES.len()],
    /// Summed milliseconds over the timed steps, and the timed steps the stage ran in.
    ms: [f64; GPU_STAGES.len()],
    timed_runs: [u64; GPU_STAGES.len()],
    timed_steps: u64,
}

impl Default for StageBook {
    fn default() -> Self {
        let step = || TimedStep { stages: Vec::with_capacity(MAX_MARKS), too_many: false, waiting: false };
        StageBook { timed: [step(), step()], current: None, in_step: false, seen: 0, runs: [0; GPU_STAGES.len()],
            ms: [0.0; GPU_STAGES.len()], timed_runs: [0; GPU_STAGES.len()], timed_steps: 0 }
    }
}

impl StageBook {
    /// A step starts. Returns the event set to time it with: every step that reads the guard back (`guard`), and a step with a stage that
    /// does not run on every step (`periodic`) unless an earlier one still waits for its readback.
    pub fn begin(&mut self, guard: bool, periodic: bool) -> Option<usize> {
        (self.in_step, self.seen) = (true, 0);
        self.current = if guard { Some(0) } else if periodic && !self.timed[1].waiting { Some(1) } else { None };
        if let Some(q) = self.current { let t = &mut self.timed[q]; t.stages.clear(); (t.too_many, t.waiting) = (false, false); }
        self.current
    }

    /// The launches since the last mark belong to `stage`. Returns the event set and the interval number if the step is timed.
    /// Outside a step (the previews of the solver) it does nothing.
    pub fn mark(&mut self, stage: Stage) -> Option<(usize, usize)> {
        if !self.in_step { return None; }
        let k = stage as usize;
        if self.seen & (1 << k) == 0 { self.seen |= 1 << k; self.runs[k] += 1; }
        let q = self.current?;
        let t = &mut self.timed[q];
        if t.stages.len() == MAX_MARKS { t.too_many = true; return None; }
        t.stages.push(stage);
        Some((q, t.stages.len() - 1))
    }

    /// The last launch of the step is marked.
    pub fn end(&mut self) {
        if let Some(q) = self.current.take() { self.timed[q].waiting = true; }
        self.in_step = false;
    }

    /// Number of intervals of event set `q` to read now.
    pub fn waiting(&self, q: usize) -> Option<usize> { self.timed[q].waiting.then(|| self.timed[q].stages.len()) }

    /// Intervals [ms] of event set `q`, in the order of its marks. A step with too many marks is left out.
    pub fn fold(&mut self, q: usize, ms: &[f64]) {
        let t = &mut self.timed[q];
        t.waiting = false;
        if t.too_many { return; }
        let mut seen = 0u32;
        for (stage, ms) in t.stages.iter().zip(ms) {
            let k = *stage as usize;
            self.ms[k] += ms;
            if seen & (1 << k) == 0 { seen |= 1 << k; self.timed_runs[k] += 1; }
        }
        self.timed_steps += 1;
    }

    /// Estimated time of stage `k` over all steps [ms]: its mean over the timed steps it ran in, times the steps it ran in. So a stage that
    /// skips steps is never scaled to the steps it skipped. None: it ran, but in no timed step.
    fn total_ms(&self, k: usize) -> Option<f64> {
        if self.runs[k] == 0 { return Some(0.0); }
        (self.timed_runs[k] > 0).then(|| self.ms[k] / self.timed_runs[k] as f64 * self.runs[k] as f64)
    }
}

/// Use of the pooled neighbour lists (M1-014, M1-022), in list entries; set by `Solver::step` at every guard readback
/// and written to `performance.neighbour_pool` of the run record by [`StepTimers::report`].
#[derive(Debug, Clone, Copy)]
pub struct NeighbourPoolUse {
    pub entries: u64,
    /// Largest use seen at a guard readback.
    pub used_at_readbacks: u64,
    /// Demand of the initial build (before step 1; always includes the wall lists).
    pub initial_demand: u64,
    /// Largest demand over the builds of every step so far, and the simulated time of the first such build [s].
    pub max_step_demand: u64,
    pub max_step_time_s: f64,
    /// Largest neighbour count of one particle over all builds.
    pub longest_list: u32,
}

impl NeighbourPoolUse {
    /// The `neighbour_pool` block of a run record (callers: [`StepTimers::report`], `scene::run`).
    pub fn report(&self, n_total: u64) -> serde_json::Value {
        let all = self.initial_demand.max(self.max_step_demand);
        json!({ "entries": self.entries, "max_used_at_guard_readbacks": self.used_at_readbacks,
            "max_demand_all_builds": all, "max_demand_per_particle": if n_total > 0 { all as f64 / n_total as f64 } else { 0.0 },
            "initial_build_demand": self.initial_demand, "max_demand_step_builds": self.max_step_demand,
            "max_demand_step_builds_time_s": self.max_step_time_s, "longest_list": self.longest_list })
    }
}

pub struct StepTimers {
    /// Events of the two sets of [`StageBook`]: one at the start of the step, one per mark.
    events: [Vec<CudaEvent>; 2],
    book: StageBook,
    /// Host wall time of the guard readbacks (includes waiting for the stream).
    pub guard_readback_s: f64,
    pub guard_readbacks: u64,
    /// Host wall time spent by the run loop outside `Solver::step` (CSV rows, frames, load readback, history).
    pub io_s: f64,
    /// Neighbour-list layout and size (M1-024, `NeighbourSearch::layout_report`); set by `wcsph::Solver::from_particles`.
    pub neighbour_lists: serde_json::Value,
    /// Use of the pooled neighbour lists. None: stored layout, or no guard readback yet.
    pub neighbour_pool: Option<NeighbourPoolUse>,
}

impl StepTimers {
    pub fn new(ctx: &Arc<CudaContext>) -> Result<Self, cudarc::driver::DriverError> {
        let set = || (0..=MAX_MARKS).map(|_| ctx.new_event(Some(sys::CUevent_flags::CU_EVENT_DEFAULT))).collect::<Result<Vec<_>, _>>();
        Ok(Self { events: [set()?, set()?], book: StageBook::default(), guard_readback_s: 0.0, guard_readbacks: 0, io_s: 0.0, neighbour_lists: serde_json::Value::Null, neighbour_pool: None })
    }

    /// Start of a step, before its first launch. `guard`: it reads the guard back; `periodic`: it has a stage that does not run on every step.
    pub fn begin(&mut self, stream: &CudaStream, guard: bool, periodic: bool) -> Result<(), cudarc::driver::DriverError> {
        if let Some(q) = self.book.begin(guard, periodic) { self.events[q][0].record(stream)?; }
        Ok(())
    }

    /// The launches since the last mark belong to `stage`.
    pub fn mark(&mut self, stream: &CudaStream, stage: Stage) -> Result<(), cudarc::driver::DriverError> {
        if let Some((q, k)) = self.book.mark(stage) { self.events[q][k + 1].record(stream)?; }
        Ok(())
    }

    /// After the last mark of a step.
    pub fn end(&mut self) { self.book.end(); }

    /// After the stream has synchronised: read the events of the timed steps.
    pub fn collect(&mut self) -> Result<(), cudarc::driver::DriverError> {
        for (q, events) in self.events.iter().enumerate() {
            let Some(n) = self.book.waiting(q) else { continue };
            let mut ms = [0.0; MAX_MARKS];
            for (ms, e) in ms[..n].iter_mut().zip(events.windows(2)) { *ms = e[0].elapsed_ms(&e[1])? as f64; }
            self.book.fold(q, &ms[..n]);
        }
        Ok(())
    }

    /// Where the time of `steps` steps went: the timing part of a `performance` block. `wall_s`: wall time of the step loop of these steps.
    /// Callers: [`StepTimers::report`], `scene::run_timed` (there for the steps since the start or the resume).
    pub fn step_times(&self, steps: u64, n_fluid: u64, wall_s: f64) -> serde_json::Map<String, serde_json::Value> {
        let mut out = stage_report(&self.book, steps, wall_s);
        let stages = out["stages"].as_object_mut().expect("stages");
        stages.insert("guard_readback".into(), json!({ "kind": "host wall clock, every readback (includes the wait for the stream)",
            "total_s": self.guard_readback_s, "readbacks": self.guard_readbacks }));
        stages.insert("io".into(), json!({ "kind": "host wall clock, run loop outside Solver::step (CSV rows, frames, wall-load readback, history)",
            "total_s": self.io_s }));
        out.insert("steps".into(), json!(steps));
        out.insert("wall_time_s".into(), json!(wall_s));
        out.insert("particle_steps_per_second".into(), json!(if wall_s > 0.0 { (n_fluid * steps) as f64 / wall_s } else { 0.0 }));
        out
    }

    /// The `performance` block of a run record.
    pub fn report(&self, steps: u64, n_fluid: u64, n_total: u64, wall_s: f64, guard_interval: u32, precision: &str) -> serde_json::Value {
        let mut r = json!({
            "precision": precision,
            "guard_interval_steps": guard_interval,
            "fluid_particles": n_fluid,
            "all_particles": n_total,
            "particle_steps_per_second_definition": "fluid particles * steps / wall_time_s of the step loop (the M1-003 basis: 38 248 particles * 11 264 steps / 204 s ~ 2.1e6)",
            "all_particle_steps_per_second": if wall_s > 0.0 { (n_total * steps) as f64 / wall_s } else { 0.0 },
            "neighbour_lists": self.neighbour_lists,
            "neighbour_pool": self.neighbour_pool.map(|u| u.report(n_total)),
        });
        r.as_object_mut().expect("object").extend(self.step_times(steps, n_fluid, wall_s));
        r
    }
}

/// The GPU stages of a record, their sum and the share of the wall time outside them.
fn stage_report(book: &StageBook, steps: u64, wall_s: f64) -> serde_json::Map<String, serde_json::Value> {
    let of_wall = |s: f64| if wall_s > 0.0 { s / wall_s } else { 0.0 };
    let (mut stages, mut sum) = (serde_json::Map::new(), 0.0);
    for (k, name) in GPU_STAGES.iter().enumerate() {
        // Opt-in: without it a record is as before.
        if k == Stage::CellOrder as usize && book.runs[k] == 0 { continue; }
        let total = book.total_ms(k).map(|ms| ms / 1000.0);
        sum += total.unwrap_or(0.0);
        stages.insert((*name).into(), json!({ "kind": "gpu (CUDA events, sampled)", "runs": book.runs[k], "timed_runs": book.timed_runs[k],
            "mean_ms_per_run": (book.timed_runs[k] > 0).then(|| book.ms[k] / book.timed_runs[k] as f64),
            "mean_ms_per_step": total.map(|s| if steps > 0 { 1000.0 * s / steps as f64 } else { 0.0 }), "total_s_estimate": total, "fraction_of_wall": total.map(of_wall) }));
    }
    let former: serde_json::Map<_, _> = FORMER_STAGES.iter().map(|(old, new)| ((*old).to_string(), json!(new.iter().map(|s| GPU_STAGES[*s as usize]).collect::<Vec<_>>()))).collect();
    let mut out = serde_json::Map::new();
    out.insert("timed_gpu_steps".into(), json!(book.timed_steps));
    out.insert("gpu_stage_sum_s_estimate".into(), json!(sum));
    out.insert("uncovered_fraction_of_wall".into(), json!(if wall_s > 0.0 { 1.0 - sum / wall_s } else { 0.0 }));
    out.insert("stages".into(), serde_json::Value::Object(stages));
    out.insert("former_stages".into(), serde_json::Value::Object(former));
    out.insert("method".into(), json!("GPU stages: CUDA event intervals on the steps that read the guard back (every guard_interval_steps, load-recording and last steps) and on steps with a density reset. total_s_estimate = mean over the timed steps the stage ran in (timed_runs) x steps it ran in (runs, counted on every step); mean_ms_per_step = that total / steps; null: it ran in no timed step. The sample over-represents load-recording steps (wall-load writes add to fluid_rates and map_rates). uncovered_fraction_of_wall = 1 - sum of the GPU stages / wall_time_s: host work and waiting between the last mark of a step and the first of the next; guard_readback and io overlap the GPU stages and are not added. former_stages: what adds up to a stage name of older records. Host stages: wall clock."));
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    /// One step as `Solver::step` drives the book: the marks with their times. The events of a step are read at the next guard step.
    struct Run { book: StageBook, held: [Vec<f64>; 2] }
    impl Run {
        fn new() -> Self { Run { book: StageBook::default(), held: Default::default() } }
        fn step(&mut self, guard: bool, periodic: bool, marks: &[(Stage, f64)]) {
            if let Some(q) = self.book.begin(guard, periodic) { self.held[q].clear(); }
            for (stage, ms) in marks {
                if let Some((q, k)) = self.book.mark(*stage) { assert_eq!(k, self.held[q].len()); self.held[q].push(*ms); }
            }
            self.book.end();
            if !guard { return; }
            for q in 0..2 { if let Some(n) = self.book.waiting(q) { assert_eq!(n, self.held[q].len()); let ms = self.held[q].clone(); self.book.fold(q, &ms); } }
        }
    }
    fn total(r: &serde_json::Map<String, serde_json::Value>, stage: &str) -> f64 { r["stages"][stage]["total_s_estimate"].as_f64().unwrap() }
    fn near(a: f64, b: f64) -> bool { (a - b).abs() <= 1e-12 * a.abs().max(b.abs()) }

    #[test]
    fn a_stage_marked_twice_adds_up_and_a_skipped_one_reads_zero() {
        let mut r = Run::new();
        for _ in 0..4 { r.step(true, false, &[(Stage::FluidRates, 3.0), (Stage::MapRates, 2.0), (Stage::Kick, 0.5), (Stage::SecondDensityRate, 1.0), (Stage::MapRates, 4.0)]); }
        let p = stage_report(&r.book, 4, 1.0);
        assert!(near(total(&p, "map_rates"), 4.0 * 6.0 / 1000.0) && near(total(&p, "second_density_rate"), 4.0 * 1.0 / 1000.0), "{p:?}");
        assert!(near(total(&p, "fluid_rates"), 4.0 * 3.0 / 1000.0) && near(total(&p, "kick"), 4.0 * 0.5 / 1000.0), "{p:?}");
        assert_eq!((p["stages"]["map_rates"]["runs"].as_u64(), p["stages"]["map_rates"]["timed_runs"].as_u64()), (Some(4), Some(4)));
        for skipped in ["density_reset", "shift_projection", "map_guard"] { assert_eq!((total(&p, skipped), &p["stages"][skipped]["runs"]), (0.0, &json!(0)), "{skipped}"); }
    }

    /// The locked scheme: a reset in steps 1, 101, 201, ... and a guard readback in steps 50, 100, ...: they never meet.
    #[test]
    fn a_periodic_stage_counts_the_steps_it_ran_in() {
        let (mut r, steps) = (Run::new(), 1000u64);
        for k in 1..=steps {
            let reset = k % 100 == 1;
            let marks: &[(Stage, f64)] = if reset { &[(Stage::NeighbourList, 2.0), (Stage::DensityReset, 30.0), (Stage::FluidRates, 5.0)] } else { &[(Stage::NeighbourList, 2.0), (Stage::FluidRates, 5.0)] };
            r.step(k % 50 == 0, reset, marks);
        }
        let p = stage_report(&r.book, steps, 10.0);
        assert!(near(total(&p, "density_reset"), 10.0 * 30.0 / 1000.0), "10 resets of 30 ms, read {} s", total(&p, "density_reset"));
        assert!(near(total(&p, "fluid_rates"), 5.0) && near(total(&p, "neighbour_list"), 2.0), "{p:?}");
        let q = &p["stages"]["density_reset"];
        assert_eq!((&q["runs"], &q["timed_runs"]), (&json!(10), &json!(10)));
        assert!(near(q["mean_ms_per_run"].as_f64().unwrap(), 30.0) && near(q["mean_ms_per_step"].as_f64().unwrap(), 0.3));
        assert_eq!(p["timed_gpu_steps"], 30);
        assert!(near(p["gpu_stage_sum_s_estimate"].as_f64().unwrap(), 7.3) && near(p["uncovered_fraction_of_wall"].as_f64().unwrap(), 1.0 - 0.73));
    }

    /// Resets closer together than the readbacks: some are not timed, all are counted.
    #[test]
    fn a_reset_that_finds_the_events_in_use_is_counted_and_not_timed() {
        let mut r = Run::new();
        for k in 1..=40u64 {
            let reset = k % 4 == 1;
            r.step(k % 20 == 0, reset, if reset { &[(Stage::DensityReset, 8.0), (Stage::FluidRates, 1.0)] } else { &[(Stage::FluidRates, 1.0)] });
        }
        let p = stage_report(&r.book, 40, 1.0);
        assert_eq!((&p["stages"]["density_reset"]["runs"], &p["stages"]["density_reset"]["timed_runs"]), (&json!(10), &json!(2)));
        assert!(near(total(&p, "density_reset"), 0.08) && near(total(&p, "fluid_rates"), 0.04), "{p:?}");
    }

    #[test]
    fn a_stage_that_ran_untimed_is_unknown_not_zero() {
        let mut r = Run::new();
        r.step(false, true, &[(Stage::DensityReset, 8.0)]);
        let p = stage_report(&r.book, 1, 1.0);
        assert!(p["stages"]["density_reset"]["total_s_estimate"].is_null() && p["stages"]["density_reset"]["mean_ms_per_step"].is_null(), "{p:?}");
        assert_eq!(total(&p, "shift"), 0.0);
    }

    /// M1-115: a look at the order in memory every 1000 steps from the first step on, beside the resets; a run without the option says nothing about it.
    #[test]
    fn the_cell_order_is_a_stage_only_where_it_ran() {
        let mut r = Run::new();
        for done in 0..2000u64 {
            let (reset, reorder) = (done % 100 == 0, crate::cell_order::look_due(1000, (done > 0).then_some(if done > 1000 { 1000 } else { 0 }), done));
            let marks = [(Stage::NeighbourSort, 1.0), (Stage::CellOrder, 12.0), (Stage::NeighbourList, 2.0)];
            r.step((done + 1) % 50 == 0, reset || reorder, if reorder { &marks } else { &[(Stage::NeighbourSort, 1.0), (Stage::NeighbourList, 2.0)] });
        }
        let p = stage_report(&r.book, 2000, 10.0);
        assert_eq!((&p["stages"]["cell_order"]["runs"], &p["stages"]["cell_order"]["timed_runs"]), (&json!(2), &json!(2)));
        assert!(near(total(&p, "cell_order"), 0.024) && near(p["gpu_stage_sum_s_estimate"].as_f64().unwrap(), 6.024), "{p:?}");
        let plain = stage_report(&StageBook::default(), 0, 0.0);
        assert_eq!(plain["stages"].as_object().unwrap().len(), 16);
        assert!(plain["stages"].get("cell_order").is_none());
    }

    #[test]
    fn marks_outside_a_step_and_beyond_the_bound_change_nothing() {
        let mut r = Run::new();
        assert_eq!(r.book.mark(Stage::FluidRates), None);
        r.step(true, false, &[(Stage::FluidRates, 1.0)]);
        assert_eq!(r.book.mark(Stage::FluidRates), None);                       // a preview after a step
        r.step(true, false, &[(Stage::FluidRates, 1.0); MAX_MARKS + 1]);          // not timed
        let p = stage_report(&r.book, 2, 1.0);
        assert_eq!((&p["stages"]["fluid_rates"]["runs"], &p["stages"]["fluid_rates"]["timed_runs"], &p["timed_gpu_steps"]), (&json!(2), &json!(1), &json!(1)));
        assert!(near(total(&p, "fluid_rates"), 0.002));
    }

    #[test]
    fn names_follow_the_stages_and_the_old_names_stay_derivable() {
        assert_eq!((Stage::Collector as usize + 1, GPU_STAGES[Stage::DensityReset as usize], GPU_STAGES[Stage::MapGuard as usize]), (GPU_STAGES.len(), "density_reset", "map_guard"));
        let mut parts: Vec<usize> = FORMER_STAGES.iter().flat_map(|(old, new)| { assert!(!GPU_STAGES.contains(old)); new.iter().map(|s| *s as usize) }).collect();
        parts.sort();
        assert_eq!(parts, (Stage::DensityReset as usize..=Stage::MapGuard as usize).collect::<Vec<_>>(), "each split stage belongs to one old one");
        let p = stage_report(&StageBook::default(), 0, 0.0);
        assert_eq!(p["former_stages"]["integration"], json!(["integrate", "map_sums", "shift", "shift_projection", "map_guard"]));
    }
}
