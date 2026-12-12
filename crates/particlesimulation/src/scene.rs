//! Data-driven N-body case (M1-013): a closed box housing, liquid up to a fill level along +y (gravity
//! along −y, as the gear sump), and any number of bodies ([`crate::case::BodySpec`]: gear or cylinder,
//! each optionally rotating about its own z axis). Particles come from [`crate::case::lattice_state`];
//! body k drives wall group k + 1.
//!
//! Production caller: the CLI `run` path (`main.rs`) for a case file with a `"scene"` block
//! (`--init-only` builds the initial state and reports it without a device).
//!
//! The run checks what the schema adds, not physics: every body's wall particles follow its own
//! prescribed rotation (pose error against the host kinematics at the end), no fluid particle is inside a
//! body deeper than one spacing at the end pose, the state stays finite and the fluid count is conserved.
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::f64::consts::PI;

use crate::case::{lattice_state, Boundary, BodySpec, LatticeState};
use crate::gear_sump::Housing;
use crate::kinematics::RotatingBody;
use crate::wcsph::{eos_density, Derived, Solver, WallGeometry, WcsphParams};
use crate::Gpu;

type DynErr = Box<dyn std::error::Error>;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SceneCase {
    pub housing: Housing,
    pub bodies: Vec<BodySpec>,
    /// Liquid level above the housing floor (y) [m].
    pub fill_height_m: f64,
    pub spacing_m: f64,
    pub density_kg_m3: f64,
    pub sound_speed_m_s: f64,
    /// Liquid lattice points closer than clearance_spacings · spacing_m to a solid surface are not filled.
    pub clearance_spacings: f64,
    pub max_particles: u64,
    /// History samples (loads, max |u|) every this many steps.
    pub sample_every_steps: u64,
    /// Solver controls: gravity_m_s2 acts along −y; end_time_s is the run end.
    pub wcsph: WcsphParams,
}

impl SceneCase {
    pub fn validate(&self) -> Result<(), String> {
        for (n, v) in [("spacing_m", self.spacing_m), ("density_kg_m3", self.density_kg_m3), ("sound_speed_m_s", self.sound_speed_m_s),
                       ("wcsph.end_time_s", self.wcsph.end_time_s), ("wcsph.cfl", self.wcsph.cfl), ("wcsph.h_ratio", self.wcsph.h_ratio),
                       ("wcsph.viscosity_pa_s", self.wcsph.viscosity_pa_s), ("wcsph.viscous_cfl", self.wcsph.viscous_cfl),
                       ("wcsph.gravity_m_s2", self.wcsph.gravity_m_s2)] {
            if !(v.is_finite() && v > 0.0) { return Err(format!("scene.{n} must be finite and > 0 (got {v})")); }
        }
        let h = self.housing.size_m;
        if !h.iter().all(|v| v.is_finite() && *v > 0.0) { return Err("scene.housing.size_m must be positive".into()); }
        if !(self.fill_height_m > 0.0 && self.fill_height_m <= h[1]) { return Err("scene.fill_height_m must lie in (0, housing height]".into()); }
        if !(self.clearance_spacings >= 0.0) { return Err("scene.clearance_spacings must be >= 0".into()); }
        if self.sample_every_steps == 0 { return Err("scene.sample_every_steps must be >= 1".into()); }
        if self.bodies.is_empty() || self.bodies.len() > crate::case::MAX_BODIES {
            return Err(format!("scene.bodies: 1..={} bodies", crate::case::MAX_BODIES));
        }
        let support = 2.0 * self.wcsph.h_ratio * self.spacing_m;
        if (self.wcsph.wall_layers as f64) * self.spacing_m < support - 1e-12 { return Err("scene: wall_layers do not cover the support 2h".into()); }
        for (k, b) in self.bodies.iter().enumerate() {
            b.validate()?;
            let (c, (r, hz)) = (b.shape.centre(), b.shape.extent());
            if c[0] - r < support || c[0] + r > h[0] - support || c[1] - r < support || c[1] + r > h[1] - support
                || c[2] - hz < support || c[2] + hz > h[2] - support {
                return Err(format!("scene: body {} must stay at least one kernel support ({support} m) inside the housing", b.label));
            }
            // Swept discs (rotation about z) must keep one support of liquid between bodies.
            for o in &self.bodies[k + 1..] {
                let (co, (ro, _)) = (o.shape.centre(), o.shape.extent());
                if ((c[0] - co[0]).powi(2) + (c[1] - co[1]).powi(2)).sqrt() < r + ro + support {
                    return Err(format!("scene: bodies {} and {} overlap or are closer than one kernel support", b.label, o.label));
                }
            }
        }
        Ok(())
    }

    pub fn motions(&self) -> Vec<RotatingBody> {
        self.bodies.iter().map(|b| b.motion().unwrap_or(RotatingBody { origin_m: b.shape.centre(), axis: [0.0, 0.0, 1.0], omega_rad_s: 0.0, ramp_s: 0.0 })).collect()
    }

    pub fn particle_mass_kg(&self) -> f64 { self.density_kg_m3 * self.spacing_m.powi(3) }

    pub fn speed_scale(&self) -> f64 {
        let tip = self.bodies.iter().map(|b| b.omega_rad_s.unwrap_or(0.0).abs() * b.shape.extent().0).fold(0.0, f64::max);
        (2.0 * self.wcsph.gravity_m_s2 * self.fill_height_m).sqrt().max(tip)
    }

    pub fn initial_state(&self) -> Result<LatticeState, String> {
        self.validate()?;
        let dp = self.spacing_m;
        let nfill = ((self.fill_height_m / dp) * (1.0 + 1e-9)).floor() as i64;
        let bodies: Vec<&dyn Boundary> = self.bodies.iter().map(|b| b as &dyn Boundary).collect();
        let st = lattice_state(&self.housing, dp, self.wcsph.wall_layers, self.clearance_spacings * dp, &bodies,
            |p| ((p[1] / dp - 0.5).round() as i64) < nfill)?;
        let total = (st.fluid.len() + st.walls.len()) as u64;
        if total > self.max_particles.min(u32::MAX as u64) {
            return Err(format!("scene needs {total} particles, above max_particles = {}", self.max_particles));
        }
        Ok(st)
    }

    /// Time step from acoustic (u_max = 0.1 c0), viscous and body-force criteria (as gear_sump).
    pub fn derive(&self) -> Result<Derived, String> {
        self.validate()?;
        let prm = &self.wcsph;
        let dp = self.spacing_m;
        let h = prm.h_ratio * dp;
        let c0 = self.sound_speed_m_s;
        let u = self.speed_scale();
        if c0 < 10.0 * u { return Err(format!("scene: sound_speed_m_s = {c0} is below 10 x the speed scale {u} m/s")); }
        let g = prm.gravity_m_s2;
        let dt_acoustic = prm.cfl * h / (c0 + 0.1 * c0);
        let dt_viscous = prm.viscous_cfl * h * h * self.density_kg_m3 / prm.viscosity_pa_s;
        let dt_body = 0.25 * (h / g).sqrt();
        let dt = dt_acoustic.min(dt_viscous).min(dt_body);
        let steps = (prm.end_time_s / dt).ceil() as u64;
        Ok(Derived {
            h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: self.particle_mass_kg(), wall_volume_m3: dp.powi(3),
            dt_s: prm.end_time_s / steps as f64, dt_acoustic_s: dt_acoustic, dt_viscous_s: dt_viscous, dt_body_force_s: dt_body,
            steps, depth_m: self.fill_height_m, pressure_scale_pa: self.density_kg_m3 * g * self.fill_height_m, residual_velocity_threshold_m_s: 0.0,
        })
    }

    /// Per body: fluid particles inside it turned by `angles[k]` (beyond its start angle) and those deeper than `depth` below its surface.
    pub fn inside_counts(&self, fluid: &[[f64; 3]], angles: &[f64], depth: f64) -> Vec<(usize, usize)> {
        self.bodies.iter().zip(angles).map(|(b, &a)| {
            let sol = b.solid(depth + self.spacing_m);
            let mut n = (0usize, 0usize);
            for p in fluid {
                if sol.near(*p, 0.0) && b.contains_turned(*p, a) {
                    n.0 += 1;
                    // Distance in the rest frame of the turned body.
                    let c = b.shape.centre();
                    let (s, co) = a.sin_cos();
                    let (x, y) = (p[0] - c[0], p[1] - c[1]);
                    if sol.distance([c[0] + co * x + s * y, c[1] - s * x + co * y, p[2]]) > depth { n.1 += 1; }
                }
            }
            n
        }).collect()
    }

    /// Initial-state report (no device).
    pub fn init_report(&self, st: &LatticeState) -> serde_json::Value {
        let inside = self.inside_counts(&st.fluid, &vec![0.0; self.bodies.len()], self.spacing_m / 3.0);
        json!({
            "fluid_particles": st.fluid.len(),
            "wall_particles": st.walls.len(),
            "housing_wall_particles": st.housing_walls,
            "body_wall_particles": self.bodies.iter().zip(&st.body_walls).map(|(b, n)| json!({"label": b.label, "walls": n})).collect::<Vec<_>>(),
            "excluded_inside_bodies": st.excluded_inside,
            "excluded_by_clearance": st.excluded_clearance,
            "fluid_inside_bodies": inside.iter().map(|x| x.0).sum::<usize>(),
            "realised_mass_kg": st.fluid.len() as f64 * self.particle_mass_kg(),
        })
    }
}

/// The per-body loads and the moving-body total add the same terms in a different order: they may differ by
/// summation round-off only (M1-018).
const SUM_CHECK_RTOL: f64 = 1e-12;

#[derive(Debug, Clone, Copy, Default)]
struct SumCheck { max_abs: f64, max_rel: f64 }

impl SumCheck {
    fn add(&mut self, bodies: impl Iterator<Item = [f64; 3]>, total: [f64; 3]) {
        let (mut sum, mut scale) = ([0.0; 3], 0.0);
        for b in bodies {
            for q in 0..3 { sum[q] += b[q]; }
            scale += b.iter().map(|x| x * x).sum::<f64>().sqrt();
        }
        let d = (0..3).map(|q| (sum[q] - total[q]).abs()).fold(0.0, f64::max);
        self.max_abs = self.max_abs.max(d);
        // Dry bodies (scale 0) must match exactly: a nonzero difference gives infinity.
        if d > 0.0 { self.max_rel = self.max_rel.max(d / scale); }
    }
}

/// Run a scene case on the device; returns the result block and whether its checks passed.
pub fn run(gpu: &Gpu, case: &SceneCase, mem_free_at_start: usize) -> Result<(serde_json::Value, bool), DynErr> {
    let st = case.initial_state()?;
    let d = case.derive()?;
    let init = case.init_report(&st);
    if init["fluid_inside_bodies"].as_u64() != Some(0) { return Err(format!("initial state has fluid inside a body: {init}").into()); }
    let rho0 = case.density_kg_m3;
    let g = case.wcsph.gravity_m_s2;
    let fill = case.fill_height_m;
    let rho_init: Vec<f64> = st.fluid.iter().map(|x| if case.wcsph.hydrostatic_init { eos_density(rho0 * g * (fill - x[1]), rho0, d.c0_m_s) } else { rho0 }).collect();
    let wg = WallGeometry { groups: st.groups.clone(), normals: vec![[0.0; 3]; st.walls.len()], depths: vec![0.0; st.walls.len()] };
    let motions = case.motions();
    let mut solver = Solver::from_particles(gpu, &st.fluid, &rho_init, &st.walls, &wg, st.domain, 0.0, &motions, rho0, d.clone(), case.wcsph.clone())?;
    solver.gravity = [0.0, -g, 0.0];
    let nf = solver.n_fluid as usize;
    eprintln!("scene: {} bodies, {} fluid + {} wall particles, dt = {:.3e} s, {} steps to t = {} s",
        case.bodies.len(), nf, solver.n_wall(), d.dt_s, d.steps, case.wcsph.end_time_s);
    let t0 = std::time::Instant::now();
    let mut history = Vec::new();
    // M1-018: per-body rows, the moving total's moment and the largest |sum of bodies - total| (force, moment)
    // with the scale sum_k |load of body k| it is judged against.
    let mut body_rows: Vec<Vec<serde_json::Value>> = vec![Vec::new(); case.bodies.len()];
    let mut total_moment = Vec::new();
    let mut sum_check = [SumCheck::default(); 2];
    let mut shared_max = 0usize;
    let mut umax_all: f64 = 0.0;
    let mut mem_min = gpu.ctx.mem_get_info()?.0;
    while solver.steps_done < d.steps {
        let k = solver.steps_done + 1;
        let sample = k % case.sample_every_steps == 0 || k == d.steps;
        solver.record_loads = sample;
        let t_start = solver.time_s;
        let umax = solver.step(gpu)?;
        umax_all = umax_all.max(umax);
        if sample {
            let l = solver.wall_loads_by_body(gpu)?;
            history.push(json!([t_start, umax, l.moving_total.force_n, l.stationary.force_n]));
            total_moment.push(json!(l.moving_total.moment_origin_nm));
            for ((b, m), rows) in l.bodies.iter().zip(&motions).zip(&mut body_rows) {
                rows.push(json!([t_start, b.force_n, b.torque_about(m.origin_m, m.unit_axis()), b.moment_origin_nm]));
            }
            sum_check[0].add(l.bodies.iter().map(|b| b.force_n), l.moving_total.force_n);
            sum_check[1].add(l.bodies.iter().map(|b| b.moment_origin_nm), l.moving_total.moment_origin_nm);
            shared_max = shared_max.max(solver.shared_contacts().map_or(0, |s| s.0));
            mem_min = mem_min.min(gpu.ctx.mem_get_info()?.0);
        }
    }
    let elapsed = t0.elapsed().as_secs_f64();
    let t_end = solver.time_s;
    // The last kinematics update ran at the start of the last step.
    let t_pose = t_end - d.dt_s;
    let all = gpu.read_back(&solver.particles)?;
    let snap = solver.snapshot(gpu)?;
    let walls_now = &all[nf..];
    let mut pose = Vec::new();
    let mut pose_ok = true;
    let mut off = st.housing_walls;
    for (b, (spec, m)) in case.bodies.iter().zip(&motions).enumerate() {
        let n = st.body_walls[b];
        let err = (off..off + n).map(|k| (0..3).map(|q| (walls_now[k][q] - m.position(st.walls[k], t_pose)[q]).abs()).fold(0.0, f64::max)).fold(0.0, f64::max);
        let moved = (off..off + n).map(|k| (0..3).map(|q| (walls_now[k][q] - st.walls[k][q]).powi(2)).sum::<f64>().sqrt()).fold(0.0, f64::max);
        pose_ok &= err <= 1e-12;
        pose.push(json!({"label": spec.label, "wall_particles": n, "angle_rad": m.angle(t_pose), "revolutions": m.angle(t_pose) / (2.0 * PI),
            "max_pose_error_m": err, "max_wall_displacement_m": moved}));
        off += n;
    }
    let housing_err = (0..st.housing_walls).map(|k| (0..3).map(|q| (walls_now[k][q] - st.walls[k][q]).abs()).fold(0.0, f64::max)).fold(0.0, f64::max);
    let angles: Vec<f64> = motions.iter().map(|m| m.angle(t_pose)).collect();
    let inside = case.inside_counts(&snap.pos, &angles, case.spacing_m);
    let finite = snap.pos.iter().chain(&snap.vel).all(|v| v.iter().all(|x| x.is_finite())) && snap.rho.iter().all(|r| r.is_finite());
    let deep: usize = inside.iter().map(|x| x.1).sum();
    let pass = pose_ok && housing_err == 0.0 && deep == 0 && finite && snap.pos.len() == st.fluid.len();
    let result = json!({
        "bodies": case.bodies.len(),
        "initial_state": init,
        "steps": d.steps, "dt_s": d.dt_s, "end_time_s": t_end,
        "max_speed_m_s": umax_all, "guard_speed_m_s": 0.1 * d.c0_m_s,
        "body_poses": pose,
        "housing_max_displacement_m": housing_err,
        "fluid_inside_bodies_end": inside.iter().zip(&case.bodies).map(|(x, b)| json!({"label": b.label, "inside": x.0, "deeper_than_spacing": x.1})).collect::<Vec<_>>(),
        "history_columns": ["t_s", "max_u_m_s", "moving_bodies_force_n", "housing_force_n"],
        "history": history,
        "performance": {"neighbour_lists": solver.timers.neighbour_lists, "neighbour_pool": solver.timers.neighbour_pool.map(|u| u.report(solver.particles.count as u64)), "elapsed_s": elapsed, "steps_per_s": d.steps as f64 / elapsed,
            "peak_device_memory_mib": (mem_free_at_start.saturating_sub(mem_min)) as f64 / 1048576.0},
        "acceptance": {
            "pass": pass,
            "criteria": "each body's walls at its prescribed pose (max error <= 1e-12 m), housing walls unmoved, no fluid deeper than one spacing inside a body at the end pose, finite state, fluid count conserved",
            "pose_ok": pose_ok, "finite": finite, "fluid_deeper_than_spacing_inside_bodies": deep,
        },
        "loads_note": "history holds [housing, all moving bodies together]; body_loads holds each body's own load (M1-018)",
        "body_loads": {
            "series_columns": ["t_s", "force_n", "torque_about_axis_nm", "moment_about_global_origin_nm"],
            "definition": "force and moment the fluid exerts on the body's wall particles; torque = moment about the axis through torque_axis.origin_m along torque_axis.direction (right-handed), the body's own rotation axis",
            "bodies": case.bodies.iter().zip(&motions).zip(&body_rows).map(|((b, m), rows)| json!({
                "label": b.label, "torque_axis": {"origin_m": m.origin_m, "direction": m.unit_axis()}, "series": rows})).collect::<Vec<_>>(),
            "moving_bodies_moment_about_global_origin_nm": total_moment,
            "max_shared_contact_records": shared_max,
            "sum_check": {
                "definition": "largest |sum over bodies - moving-body total| of any component and sample, relative to the sum of the bodies' load magnitudes in that sample",
                "relative_tolerance": SUM_CHECK_RTOL,
                "force_max_abs_n": sum_check[0].max_abs, "force_max_relative": sum_check[0].max_rel,
                "moment_max_abs_nm": sum_check[1].max_abs, "moment_max_relative": sum_check[1].max_rel,
                "within_tolerance": sum_check.iter().all(|c| c.max_rel <= SUM_CHECK_RTOL),
            },
        },
    });
    Ok((result, pass))
}
