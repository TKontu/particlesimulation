//! Per-stage step timers (M1-007). GPU stages are timed with CUDA events on the steps that read the guard
//! back (the readback synchronises the stream anyway, so timing adds no extra synchronisation); host stages
//! (guard readback, I/O done by the run loop) are timed with a wall clock on every step. Totals for GPU
//! stages are the sampled mean per step times the number of steps. Production callers: `Solver::step`
//! (GPU stages, guard readback) and the run loops in gear_sump.rs, couette.rs and main.rs (I/O, the
//! `performance` block of every solver run record).
use cudarc::driver::{sys, CudaContext, CudaEvent, CudaStream};
use serde_json::json;
use std::sync::Arc;

/// GPU stages in step order. Each is the interval between consecutive event marks.
pub const GPU_STAGES: [&str; 7] = [
    "wall_kinematics",
    "neighbour_hash",          // cell hash + cell-table clear
    "neighbour_sort",          // CUB radix sort of (cell, id)
    "neighbour_list",          // cell bounds + fixed-radius traversal
    "rates",                   // ghost velocity (Shepard only) + fused density rate / pressure / viscous forces
    "integration",             // previous-position copy (collector) + symplectic Euler + guard folds
    "collector",               // capture test
];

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
    events: Vec<CudaEvent>,
    /// Summed milliseconds per GPU stage over the sampled steps.
    gpu_ms: [f64; GPU_STAGES.len()],
    sampled_steps: u64,
    /// Host wall time of the guard readbacks (includes waiting for the stream).
    pub guard_readback_s: f64,
    pub guard_readbacks: u64,
    /// Host wall time spent by the run loop outside `Solver::step` (CSV rows, frames, load readback, history).
    pub io_s: f64,
    /// Neighbour-list layout and size (M1-024, `NeighbourSearch::layout_report`); set by `wcsph::Solver::from_particles`.
    pub neighbour_lists: serde_json::Value,
    /// Use of the pooled neighbour lists. None: stored layout, or no guard readback yet.
    pub neighbour_pool: Option<NeighbourPoolUse>,
    armed: bool,
}

impl StepTimers {
    pub fn new(ctx: &Arc<CudaContext>) -> Result<Self, cudarc::driver::DriverError> {
        let events = (0..=GPU_STAGES.len())
            .map(|_| ctx.new_event(Some(sys::CUevent_flags::CU_EVENT_DEFAULT)))
            .collect::<Result<Vec<_>, _>>()?;
        Ok(Self { events, gpu_ms: [0.0; GPU_STAGES.len()], sampled_steps: 0, guard_readback_s: 0.0, guard_readbacks: 0, io_s: 0.0, neighbour_lists: serde_json::Value::Null, neighbour_pool: None, armed: false })
    }

    /// Start timing this step (call before its first launch); `sample` = this step reads the guard back.
    pub fn begin(&mut self, stream: &CudaStream, sample: bool) -> Result<(), cudarc::driver::DriverError> {
        self.armed = sample;
        if sample { self.events[0].record(stream)?; }
        Ok(())
    }

    /// End of GPU stage `k` (index into [`GPU_STAGES`]).
    pub fn mark(&mut self, stream: &CudaStream, k: usize) -> Result<(), cudarc::driver::DriverError> {
        if self.armed { self.events[k + 1].record(stream)?; }
        Ok(())
    }

    /// After the stream has synchronised: fold the event intervals of a sampled step.
    pub fn collect(&mut self) -> Result<(), cudarc::driver::DriverError> {
        if !self.armed { return Ok(()); }
        for k in 0..GPU_STAGES.len() {
            self.gpu_ms[k] += self.events[k].elapsed_ms(&self.events[k + 1])? as f64;
        }
        self.sampled_steps += 1;
        self.armed = false;
        Ok(())
    }

    /// The `performance` block of a run record.
    pub fn report(&self, steps: u64, n_fluid: u64, n_total: u64, wall_s: f64, guard_interval: u32, precision: &str) -> serde_json::Value {
        let per_step_ms: Vec<f64> = self.gpu_ms.iter().map(|&t| if self.sampled_steps > 0 { t / self.sampled_steps as f64 } else { 0.0 }).collect();
        let mut stages = serde_json::Map::new();
        for (k, name) in GPU_STAGES.iter().enumerate() {
            let total = per_step_ms[k] * steps as f64 / 1000.0;
            stages.insert((*name).into(), json!({ "kind": "gpu (CUDA events, sampled)", "mean_ms_per_step": per_step_ms[k], "total_s_estimate": total,
                "fraction_of_wall": if wall_s > 0.0 { total / wall_s } else { 0.0 } }));
        }
        stages.insert("guard_readback".into(), json!({ "kind": "host wall clock, every readback (includes the wait for the stream)",
            "total_s": self.guard_readback_s, "readbacks": self.guard_readbacks }));
        stages.insert("io".into(), json!({ "kind": "host wall clock, run loop outside Solver::step (CSV rows, frames, wall-load readback, history)",
            "total_s": self.io_s }));
        let gpu_sum: f64 = per_step_ms.iter().sum::<f64>() * steps as f64 / 1000.0;
        json!({
            "precision": precision,
            "guard_interval_steps": guard_interval,
            "steps": steps,
            "fluid_particles": n_fluid,
            "all_particles": n_total,
            "wall_time_s": wall_s,
            "particle_steps_per_second": if wall_s > 0.0 { (n_fluid * steps) as f64 / wall_s } else { 0.0 },
            "particle_steps_per_second_definition": "fluid particles * steps / wall_time_s of the step loop (the M1-003 basis: 38 248 particles * 11 264 steps / 204 s ~ 2.1e6)",
            "all_particle_steps_per_second": if wall_s > 0.0 { (n_total * steps) as f64 / wall_s } else { 0.0 },
            "neighbour_lists": self.neighbour_lists,
            "neighbour_pool": self.neighbour_pool.map(|u| u.report(n_total)),
            "timed_gpu_steps": self.sampled_steps,
            "gpu_stage_sum_s_estimate": gpu_sum,
            "stages": stages,
            "method": "GPU stages: CUDA event intervals on the steps that read the guard back (every guard_interval_steps, load-recording and last steps), mean per sampled step x steps; the sample over-represents load-recording steps (wall-load writes add to rates). Host stages: wall clock.",
        })
    }
}
