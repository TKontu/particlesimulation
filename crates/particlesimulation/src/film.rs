//! Thin film of oil on the outside of a turning horizontal cylinder (M1-118, cases film_roll and film_thin): the ring case of
//! [`crate::couette`] without its outer cylinder, with gravity across the axis and the steady film of the thin-film equation as start state.
//! LLM-built, not expert-reviewed.
//!
//! The wall turns counter-clockwise about +z with speed U, gravity is (0, -g, 0), and the angle a is counted from +x, so the wall rises at
//! a = 0, its top is at 90 degrees and it goes down at 180. The steady film of thickness h(a) that carries the flow q per length obeys
//!   U h - g h^3 cos(a) / (3 nu) = q,    u(y) = U - (g cos(a) / nu) (h y - y^2 / 2),    q <= 2/3 U sqrt(U nu / g),
//! with y the height above the wall (Moffatt, J. Mecanique 16 (1977) 651-673, read in arXiv:2508.21525). Inertia, surface tension and h / R are neglected.
//!
//! **What h means on a round wall.** Here h is the oil volume per wall area. The surface then lies s = sqrt(R^2 + 2 R h) - R above the wall, a little
//! less than h. The equation leaves this open, since the difference is of the order h / R that it neglects; validation/metrics/small_set/CASES.md
//! section 9 gives the size of the choice and the reason for it.
//!
//! Production caller: [`crate::couette::run`] for a case with a `"film"` block inside `"couette"`.
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::f64::consts::PI;

use crate::couette::CouetteCase;
use crate::wcsph::Solver;
use crate::Gpu;

/// Angles at which the film is tabulated.
const ANGLES: usize = 3600;
/// Most samples in the averaging window; each reads the state to the host.
pub const MAX_WINDOW_SAMPLES: u64 = 2000;
/// Oil deeper than this many spacings behind the wall counts as lost (the limit of the ring case of the small set).
const BEHIND_SPACINGS: f64 = 0.5;

/// The film start of a ring case (`"film"` block). With it there is no outer cylinder, and gravity acts across the axis.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FilmCase {
    /// Flow q per length over the largest one a steady film can carry; in (0, 1].
    pub flow_over_largest: f64,
    /// Open space between the wall and the edge of the domain [m], on all sides.
    pub room_m: f64,
    /// Sectors for thickness against angle, a multiple of 4; sector k is centred on k x 360 / sectors degrees.
    pub sectors: u32,
    /// A particle is thrown off once its centre is more than this many spacings beyond the surface of the steady film at its angle.
    pub off_film_spacings: f64,
}

/// The steady film of the module text.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct FilmFlow {
    pub radius_m: f64,
    pub wall_speed_m_s: f64,
    pub kinematic_viscosity_m2_s: f64,
    pub gravity_m_s2: f64,
    pub flow_m2_s: f64,
}

impl FilmFlow {
    /// The largest flow a steady film can carry, 2/3 U sqrt(U nu / g).
    pub fn largest_flow(u: f64, nu: f64, g: f64) -> f64 { 2.0 / 3.0 * u * (u * nu / g).sqrt() }

    pub fn of(case: &CouetteCase, film: &FilmCase) -> Self {
        let (u, nu, g) = (case.omega_rad_s * case.r_inner_m, case.wcsph.viscosity_pa_s / case.density_kg_m3, case.wcsph.gravity_m_s2);
        FilmFlow { radius_m: case.r_inner_m, wall_speed_m_s: u, kinematic_viscosity_m2_s: nu, gravity_m_s2: g, flow_m2_s: film.flow_over_largest * Self::largest_flow(u, nu, g) }
    }

    /// Left side of the film equation minus its right side.
    pub fn residual(&self, a: f64, h: f64) -> f64 { self.wall_speed_m_s * h - self.gravity_m_s2 * h.powi(3) * a.cos() / (3.0 * self.kinematic_viscosity_m2_s) - self.flow_m2_s }

    /// Film thickness: the smaller root of the equation. It is at most 3/2 q / U, and below that the left side rises with h.
    pub fn thickness(&self, a: f64) -> f64 {
        let (mut lo, mut hi) = (0.0, 1.5 * self.flow_m2_s / self.wall_speed_m_s);
        for _ in 0..60 {
            let mid = 0.5 * (lo + hi);
            if self.residual(a, mid) < 0.0 { lo = mid } else { hi = mid }
        }
        0.5 * (lo + hi)
    }

    /// Speed along the wall at height y; above the surface that of the surface.
    pub fn speed(&self, a: f64, y: f64) -> f64 {
        let h = self.thickness(a);
        let y = y.clamp(0.0, h);
        self.wall_speed_m_s - self.gravity_m_s2 * a.cos() / self.kinematic_viscosity_m2_s * (h * y - 0.5 * y * y)
    }

    /// Height of the surface above the wall when h is the volume per wall area.
    pub fn surface(&self, a: f64) -> f64 { let r = self.radius_m; (r * r + 2.0 * r * self.thickness(a)).sqrt() - r }

    fn around(f: impl Fn(f64) -> f64) -> f64 { (0..ANGLES).map(|k| f(2.0 * PI * (k as f64 + 0.5) / ANGLES as f64)).sum::<f64>() * 2.0 * PI / ANGLES as f64 }

    /// Oil volume per length [m^2].
    pub fn volume_per_length(&self) -> f64 { self.radius_m * Self::around(|a| self.thickness(a)) }

    /// Torque per length of the thin-film solution [N]: friction rho g h cos(a) on the wall times R. This is the reference of the small set.
    pub fn torque_per_length(&self, rho: f64) -> f64 { rho * self.gravity_m_s2 * self.radius_m.powi(2) * Self::around(|a| self.thickness(a) * a.cos()) }

    /// Moment of the film's weight about the axis per length [N], with the oil where it lies on the round wall. In a steady state the torque equals it.
    pub fn weight_moment_per_length(&self, rho: f64) -> f64 {
        let r = self.radius_m;
        rho * self.gravity_m_s2 * Self::around(|a| ((r + self.surface(a)).powi(3) - r.powi(3)) / 3.0 * a.cos())
    }

    /// Sizes of what the equation leaves out, each over the part of gravity that drives the film.
    fn neglected(&self) -> serde_json::Value {
        let (h, r, u) = (self.thickness(0.5 * PI), self.radius_m, self.wall_speed_m_s);
        json!({ "inertia_h2_u_over_nu_r": h * h * u / (self.kinematic_viscosity_m2_s * r), "centrifugal_u2_over_g_r": u * u / (self.gravity_m_s2 * r), "curvature_h_over_r": h / r,
            "surface_tension": "neither in the equation nor in the program; CASES.md gives its size for a real oil" })
    }
}

/// The oil at the start: places and velocities.
pub struct Start { pub pos: Vec<[f64; 3]>, pub vel: Vec<[f64; 3]> }

/// Multiplier that shares out the phases of `nz` layers: about 0.3 nz, without a common divisor with nz.
fn stride(nz: u32) -> u32 {
    let gcd = |mut a: u32, mut b: u32| { while b > 0 { (a, b) = (b, a % b); } a };
    let want = (0.3 * nz as f64).round().max(1.0) as u32;
    (want..).find(|m| gcd(*m, nz) == 1).expect("nz + 1 has no common divisor with nz")
}

/// Fill the steady film. The places are those of [`crate::couette::ring_points`]: rings at R + (k + 1/2) dp. Below the surface every place is taken. In the ring
/// that the surface cuts, each place should carry the fraction of its volume that lies in the film; going round, the fractions are added up and a particle is
/// set each time the sum passes a whole number. The layers along the axis begin that sum at evenly shared values, so that their particles do not lie side by
/// side and the number up to any angle is right to about one particle for all layers together. No random numbers.
pub fn start(case: &CouetteCase, film: &FilmCase, nz: u32) -> Start {
    let (f, r0, dp) = (FilmFlow::of(case, film), case.r_inner_m, case.spacing_m);
    let rings = (f.surface(0.0) / dp).ceil() as u32; // the film is thickest at a = 0
    let (mut pos, mut vel) = (Vec::new(), Vec::new());
    let m = stride(nz);
    for kz in 0..nz {
        let z = (kz as f64 + 0.5) * dp;
        for k in 0..rings {
            let (low, r) = (k as f64 * dp, r0 + (k as f64 + 0.5) * dp);
            let n = ((2.0 * PI * r / dp).round() as usize).max(1);
            let off = if (k + kz) % 2 == 1 { 0.5 } else { 0.0 };
            let mut sum = ((m * kz) % nz) as f64 / nz as f64 + 0.5 / nz as f64;
            for i in 0..n {
                let a = 2.0 * PI * (i as f64 + off) / n as f64;
                let s = f.surface(a);
                if s < low + dp {
                    sum += ((r0 + s.max(low)).powi(2) - (r0 + low).powi(2)) * PI / n as f64 / (dp * dp);
                    if sum < 1.0 { continue; }
                    sum -= 1.0;
                }
                let u = f.speed(a, r - r0);
                pos.push([r * a.cos(), r * a.sin(), z]);
                vel.push([-u * a.sin(), u * a.cos(), 0.0]);
            }
        }
    }
    Start { pos, vel }
}

/// Moment of the weight of these particles about the axis per length [N].
fn weight_moment(pos: &[[f64; 3]], rho: f64, g: f64, dp: f64, length: f64) -> f64 { rho * g * dp.powi(3) * pos.iter().map(|x| x[0]).filter(|x| x.is_finite()).sum::<f64>() / length }

/// What one look at the particles shows.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Look { pub thrown_off: u64, pub lost: u64, pub weight_moment_n: f64 }

/// Follows every particle over the looks taken: where the oil stands, and what left the film.
pub struct Watch {
    flow: FilmFlow,
    surface: Vec<f64>,
    rho: f64,
    dp: f64,
    length: f64,
    edge: f64,
    off: f64,
    /// Particle-looks per sector inside the window, and the looks.
    sectors: Vec<u64>,
    looks: u64,
    ever_off: Vec<bool>,
    ever_lost: Vec<bool>,
    pub first_off_s: Option<f64>,
    pub first_lost_s: Option<f64>,
    /// First time a particle was outside the domain, and the most at one look that were outside, behind the wall, not finite.
    pub first_outside_s: Option<f64>,
    pub most: [u64; 3],
    /// Farthest any oil was behind the wall surface [m]; negative: none was.
    pub deepest: f64,
}

impl Watch {
    pub fn new(case: &CouetteCase, film: &FilmCase, length: f64, n: usize) -> Self {
        let flow = FilmFlow::of(case, film);
        Watch { surface: (0..ANGLES).map(|k| flow.surface(2.0 * PI * k as f64 / ANGLES as f64)).collect(), flow, rho: case.density_kg_m3, dp: case.spacing_m, length,
            edge: case.r_inner_m + film.room_m, off: film.off_film_spacings * case.spacing_m, sectors: vec![0; film.sectors as usize], looks: 0,
            ever_off: vec![false; n], ever_lost: vec![false; n], first_off_s: None, first_lost_s: None, first_outside_s: None, most: [0; 3], deepest: f64::NEG_INFINITY }
    }

    /// Look at all particles; `window`: count them for the thickness too.
    pub fn look(&mut self, t: f64, pos: &[[f64; 3]], window: bool) -> Look {
        let (r0, m) = (self.flow.radius_m, self.sectors.len());
        let (mut now, mut bad) = (Look { weight_moment_n: weight_moment(pos, self.rho, self.flow.gravity_m_s2, self.dp, self.length), ..Look::default() }, [0u64; 3]);
        for (i, x) in pos.iter().enumerate() {
            let (r, turn) = (x[0].hypot(x[1]), x[1].atan2(x[0]) / (2.0 * PI));
            let finite = x.iter().all(|v| v.is_finite());
            let which = if !finite { Some(2) } else if x[0].abs() > self.edge || x[1].abs() > self.edge { Some(0) } else if r0 - r > BEHIND_SPACINGS * self.dp { Some(1) } else { None };
            if finite { self.deepest = self.deepest.max(r0 - r); }
            if let Some(k) = which { bad[k] += 1; now.lost += 1; self.ever_lost[i] = true; }
            let angle = |n: usize| ((turn * n as f64).round() as i64).rem_euclid(n as i64) as usize;
            if finite && r - r0 > self.surface[angle(ANGLES)] + self.off { now.thrown_off += 1; self.ever_off[i] = true; }
            else if which.is_none() && window { self.sectors[angle(m)] += 1; }
        }
        if window { self.looks += 1; }
        if now.thrown_off > 0 { self.first_off_s.get_or_insert(t); }
        if now.lost > 0 { self.first_lost_s.get_or_insert(t); }
        if bad[0] > 0 { self.first_outside_s.get_or_insert(t); }
        for (most, b) in self.most.iter_mut().zip(bad) { *most = (*most).max(b); }
        now
    }

    pub fn ever_thrown_off(&self) -> usize { self.ever_off.iter().filter(|v| **v).count() }
    pub fn ever_lost(&self) -> usize { self.ever_lost.iter().filter(|v| **v).count() }

    /// Mean oil volume per wall area of each sector over the window [m]; None before the first look in it.
    pub fn thickness(&self) -> Option<Vec<f64>> {
        let area = 2.0 * PI * self.flow.radius_m / self.sectors.len() as f64 * self.length;
        (self.looks > 0).then(|| self.sectors.iter().map(|n| *n as f64 * self.dp.powi(3) / self.looks as f64 / area).collect())
    }

    /// Mean of the steady film over sector k.
    pub fn steady_thickness(&self, k: usize) -> f64 {
        let w = 2.0 * PI / self.sectors.len() as f64;
        (0..100).map(|i| self.flow.thickness(w * (k as f64 - 0.5 + (i as f64 + 0.5) / 100.0))).sum::<f64>() / 100.0
    }
}

/// Checks of a case with a film block, beside those every ring case has ([`CouetteCase::validate`]).
pub fn validate(case: &CouetteCase, film: &FilmCase) -> Result<(), String> {
    let (w, no) = (&case.wcsph, |what: &str| Err(format!("couette.film: {what}")));
    if case.r_outer_m != 0.0 || !case.sample_radii_m.is_empty() || case.profile_tolerance != 0.0 { return no("there is no outer cylinder and no gap profile; leave out r_outer_m, sample_radii_m and profile_tolerance"); }
    if !(w.gravity_m_s2.is_finite() && w.gravity_m_s2 > 0.0) { return no("wcsph.gravity_m_s2 must be > 0, it acts along -y"); }
    if case.omega_rad_s <= 0.0 { return no("omega_rad_s must be > 0: the rising side is the one at +x"); }
    if case.ramp_s != 0.0 { return no("ramp_s must be 0: the steady film belongs to a wall at full speed"); }
    if !w.exact_wall_map { return no("needs wcsph.exact_wall_map; the case has no wall particles"); }
    if w.damping_time_s != 0.0 { return no("wcsph.damping_time_s must be 0: damping would brake the film"); }
    if w.hydrostatic_init { return no("wcsph.hydrostatic_init must be false: there is no fill level, the oil starts at rest density"); }
    if !(film.flow_over_largest > 0.0 && film.flow_over_largest <= 1.0) { return no(&format!("flow_over_largest must be in (0, 1] (got {}): above 1 there is no steady film", film.flow_over_largest)); }
    if !(film.sectors >= 4 && film.sectors <= 360 && film.sectors.is_multiple_of(4)) { return no("sectors must be a multiple of 4 from 4 to 360"); }
    if !(film.off_film_spacings.is_finite() && film.off_film_spacings >= 1.0) { return no("off_film_spacings must be >= 1: oil nearer than one spacing is on the film"); }
    let need = FilmFlow::of(case, film).surface(0.0) + film.off_film_spacings * case.spacing_m;
    if !(film.room_m.is_finite() && film.room_m > need) { return no(&format!("room_m must be above {need:.4} m, so that oil is seen to be thrown off before it leaves the domain")); }
    Ok(())
}

type DynErr = Box<dyn std::error::Error>;

/// Run the case on the device. The record stands beside that of [`crate::couette::run`] in the same block and has its names where the quantity is the same.
/// A step that ends the run (speed guard, not finite) does not lose the run: the record is written up to there and says so in `film.stopped`.
pub fn run(gpu: &Gpu, case: &CouetteCase, film: &FilmCase, mem_free_at_start: usize) -> Result<serde_json::Value, DynErr> {
    let geo = case.geometry()?;
    let d = case.derive()?;
    let (rho0, dp, length, n) = (case.density_kg_m3, case.spacing_m, geo.length_z_m, geo.fluid.len());
    let flow = FilmFlow::of(case, film);
    let body = case.body();
    let maps = crate::wall_map::build_maps_with_sparse(&case.wall_shapes(), dp, d.h_m, case.wcsph.viscosity_form, case.wcsph.wall_map_sparse)?;
    let mut solver = Solver::from_particles_with_maps(gpu, &geo.fluid, &vec![rho0; n], &geo.walls, &geo.wall, geo.domain, length, &[body], rho0, d, case.wcsph.clone(), maps)?;
    solver.gravity = [0.0, -flow.gravity_m_s2, 0.0];
    solver.set_velocities(gpu, &geo.velocity)?;
    let mem_after_alloc = gpu.ctx.mem_get_info()?.0;
    let (reference, moment) = (flow.torque_per_length(rho0), flow.weight_moment_per_length(rho0));
    let start_moment = weight_moment(&geo.fluid, rho0, flow.gravity_m_s2, dp, length);
    eprintln!("couette: film of {n} fluid + 0 wall particles, {:.2} to {:.2} spacings thick, dt = {:.3e} s, {} steps to t = {} s", flow.thickness(PI) / dp, flow.thickness(0.0) / dp, d.dt_s, d.steps, case.wcsph.end_time_s);
    let (every_hist, avg_from_step) = ((d.steps / 200).max(1), (case.average_from_s / d.dt_s).ceil() as u64);
    let mut watch = Watch::new(case, film, length, n);
    let (mut torque, mut moments, mut samples) = (0.0f64, 0.0f64, 0u64);
    let (mut history, mut min_free, mut umax, mut stopped) = (Vec::new(), mem_after_alloc, 0.0, None);
    let wall = std::time::Instant::now();
    let axis = body.unit_axis();
    for k in 1..=d.steps {
        let sample = k >= avg_from_step && (k - avg_from_step) % case.sample_every_steps == 0;
        let hist = k % every_hist == 0 || k == d.steps;
        solver.record_loads = sample || hist;
        match solver.step(gpu) {
            Ok(u) => umax = u,
            Err(e) => { stopped = Some(format!("step {k}, t = {:.4} s: {e}", k as f64 * d.dt_s)); break; }
        }
        let t_io = std::time::Instant::now();
        if solver.record_loads {
            // The oil holds the wall back: its torque on the cylinder is negative, counted here as the positive torque that turns it.
            let t = -solver.wall_loads(gpu)?[1].torque_about(body.origin_m, axis) / length;
            let now = watch.look(solver.time_s, &solver.snapshot(gpu)?.pos, sample);
            if sample { torque += t; moments += now.weight_moment_n; samples += 1; }
            if hist {
                history.push(json!([solver.time_s, umax, t, now.weight_moment_n, now.thrown_off, now.lost]));
                min_free = min_free.min(gpu.ctx.mem_get_info()?.0);
            }
        }
        solver.timers.io_s += t_io.elapsed().as_secs_f64();
    }
    gpu.stream.synchronize()?;
    let wall_s = wall.elapsed().as_secs_f64();
    let snap = solver.snapshot(gpu)?;
    let last = watch.look(solver.time_s, &snap.pos, false);
    // Means exist only for a window that was run to its end.
    let whole = stopped.is_none() && samples > 0;
    let mean = |v: f64| whole.then(|| v / samples as f64);
    let (torque, moments) = (mean(torque), mean(moments));
    let error = torque.map(|t| (t - reference) / reference);
    let thick = watch.thickness().filter(|_| whole);
    let m = film.sectors as usize;
    let side = |k: usize| thick.as_ref().map(|h| h[k]);
    let ratio = side(0).zip(side(m / 2)).filter(|(_, down)| *down > 0.0).map(|(up, down)| up / down);
    let sectors: Vec<_> = (0..m).map(|k| json!({ "angle_deg": 360.0 * k as f64 / m as f64, "thickness_m": side(k),
        "surface_above_wall_m": side(k).map(|h| (flow.radius_m.powi(2) + 2.0 * flow.radius_m * h).sqrt() - flow.radius_m), "steady_film_m": watch.steady_thickness(k) })).collect();
    let layer: Vec<_> = snap.pos.iter().zip(&snap.vel).filter(|(x, _)| x[2] < dp && x.iter().all(|v| v.is_finite()))
        .map(|(x, v)| json!([x[0] as f32, x[1] as f32, v[0].hypot(v[1]) as f32])).collect();
    let torque_ok = error.is_some_and(|e| e.abs() <= case.torque_tolerance);
    let (thrown_off, lost) = (watch.ever_thrown_off(), watch.ever_lost());
    let block = json!({
        "equation": "U h - g h^3 cos(a) / (3 nu) = q; a counted from the rising side; h is oil volume per wall area",
        "flow": flow, "largest_flow_m2_s": FilmFlow::largest_flow(flow.wall_speed_m_s, flow.kinematic_viscosity_m2_s, flow.gravity_m_s2),
        "analytic": { "rising_m": flow.thickness(0.0), "top_m": flow.thickness(0.5 * PI), "falling_m": flow.thickness(PI), "rising_over_falling": flow.thickness(0.0) / flow.thickness(PI),
            "torque_per_length_n": reference, "weight_moment_on_the_round_wall_n": moment, "volume_per_length_m2": flow.volume_per_length() },
        "neglected": flow.neglected(),
        "start": { "volume_over_steady_film": n as f64 * dp.powi(3) / length / flow.volume_per_length(), "weight_moment_over_steady_film": start_moment / moment, "weight_moment_over_analytic_torque": start_moment / reference },
        "thickness": { "sector_deg": 360.0 / m as f64, "rising_m": side(0), "top_m": side(m / 4), "falling_m": side(m / 2), "rising_over_falling": ratio,
            "method": "particles in the sector x dp^3 over its wall area R x angle x length, mean over the window, without oil thrown off or lost; the surface lies sqrt(R^2 + 2 R h) - R above the wall" },
        "sectors": sectors,
        "thrown_off": { "definition": "centre more than off_film_spacings x spacing beyond the surface of the steady film at its angle, at any look (200 over the run and every sample)",
            "particles_ever": thrown_off, "at_the_end": last.thrown_off, "first_time_s": watch.first_off_s },
        "lost": { "definition": "outside the domain, more than half a spacing behind the wall, or not finite, at any look", "particles_ever": lost, "at_the_end": last.lost, "first_time_s": watch.first_lost_s,
            "first_time_outside_the_domain_s": watch.first_outside_s, "most_at_one_look": { "outside_the_domain": watch.most[0], "behind_the_wall": watch.most[1], "not_finite": watch.most[2] } },
        "stopped": stopped,
        "last_layer_columns": ["x_m", "y_m", "speed_m_s"],
        "last_layer": layer,
    });
    let mut rec = json!({
        "case_kind": "film_on_a_rotating_cylinder",
        "solver": "Riemann WCSPH (acoustic Riemann p*/u*, limiter per params), Wendland C2, linear EOS, Morris viscosity, symplectic Euler; gravity -y; periodic z",
        "body": body,
        "derived": d,
        "params": case.wcsph,
        "axial_layers": geo.nz,
        "length_z_m": length,
        "fluid_particles": solver.n_fluid,
        "wall_particles": solver.n_wall(),
        "steps": solver.steps_done,
        "simulated_time_s": solver.time_s,
        "averaging_window_s": [case.average_from_s, case.wcsph.end_time_s],
        "averaging_samples": samples,
        "wall_time_s": wall_s,
        "performance": solver.timers.report(solver.steps_done, solver.n_fluid as u64, solver.particles.count as u64, wall_s, case.wcsph.guard_interval_steps, &format!("{:?}", case.wcsph.precision).to_lowercase()),
        "device_memory": {
            "method": "cuMemGetInfo free at context start minus minimum free observed (after allocation and every history sample); includes CUDA module/context overhead",
            "peak_used_bytes": mem_free_at_start.saturating_sub(min_free),
            "after_allocation_bytes": mem_free_at_start.saturating_sub(mem_after_alloc),
        },
        "history_columns": ["t_s", "max_speed_m_s", "torque_per_length_n", "weight_moment_per_length_n", "thrown_off_now", "lost_now"],
        "history": history,
        "final_max_speed_m_s": umax,
        "torque": { "mean_per_length_n": torque, "analytic_n": reference, "relative_error": error, "weight_moment_mean_per_length_n": moments,
            "method": "time mean over the averaging window of the torque that turns the cylinder, from the forces of the wall map on the oil and of the guard; weight moment: rho g sum of x dp^3 over the same states, which equals the torque in a steady state" },
        "film": block,
        "acceptance": { "torque_relative_error": error, "torque_tolerance": case.torque_tolerance, "torque_ok": torque_ok, "thrown_off": thrown_off, "lost": lost, "pass": torque_ok && lost == 0 },
    });
    crate::wcsph::name_viscosity(&mut rec, &case.wcsph);
    if let Some(g) = solver.wall_map_guard_report(gpu)? { rec["wall_map_guard"] = g; }
    if let Some(m) = solver.wall_map_report() { rec["wall_model"] = m["model"].clone(); rec["wall_map"] = m; rec["wall_map"]["deepest_oil_in_a_wall_spacings"] = json!(watch.deepest / dp); }
    Ok(rec)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(text: &str) -> CouetteCase { serde_json::from_value(serde_json::from_str::<serde_json::Value>(text).unwrap()["couette"].clone()).unwrap() }
    fn roll() -> CouetteCase { read(include_str!("../../../cases/couette/film_roll.json")) }
    fn thin() -> CouetteCase { read(include_str!("../../../cases/couette/film_thin.json")) }
    fn flow(c: &CouetteCase) -> FilmFlow { FilmFlow::of(c, c.film.as_ref().unwrap()) }

    #[test]
    fn steady_film_solves_the_equation() {
        let f = flow(&roll());
        for k in 0..720 {
            let a = 2.0 * PI * k as f64 / 720.0;
            let h = f.thickness(a);
            assert!(f.residual(a, h).abs() < 1e-12 * f.flow_m2_s, "{a}: {}", f.residual(a, h));
            // The flow through the velocity profile is q, the surface is free of friction, the wall carries the weight beside it.
            let n = 2000;
            let q: f64 = (0..n).map(|i| f.speed(a, h * (i as f64 + 0.5) / n as f64) * h / n as f64).sum();
            assert!((q / f.flow_m2_s - 1.0).abs() < 1e-6);
            let e = 1e-7;
            assert!((f.speed(a, h) - f.speed(a, h - e)).abs() < 1e-7);
            let pull = -f.kinematic_viscosity_m2_s * (f.speed(a, e) - f.speed(a, 0.0)) / e;
            assert!((pull - f.gravity_m_s2 * h * a.cos()).abs() < 1e-5);
        }
        // CASES.md section 9, worked out apart from this program.
        for (got, want) in [(f.thickness(0.0), 2.7471e-3), (f.thickness(0.5 * PI), 2.4081e-3), (f.thickness(PI), 2.2274e-3)] { assert!((got - want).abs() < 1e-7, "{got}"); }
        assert!((f.torque_per_length(885.0) - 0.043798).abs() < 1e-6);
        assert!((f.weight_moment_per_length(885.0) / f.torque_per_length(885.0) - 1.0304).abs() < 1e-3);
    }

    #[test]
    fn the_largest_flow_is_the_largest() {
        let (u, nu, g) = (0.1, 0.002, 9.81);
        let q = FilmFlow::largest_flow(u, nu, g);
        // On the rising side U h - g h^3 / (3 nu) peaks at sqrt(U nu / g), and the peak is the largest flow.
        let peak = (1..100_000).map(|k| k as f64 * 1e-7).map(|h| u * h - g * h.powi(3) / (3.0 * nu)).fold(0.0, f64::max);
        assert!((peak / q - 1.0).abs() < 1e-6);
        let f = FilmFlow { radius_m: 0.08, wall_speed_m_s: u, kinematic_viscosity_m2_s: nu, gravity_m_s2: g, flow_m2_s: q };
        assert!((f.thickness(0.0) / (u * nu / g).sqrt() - 1.0).abs() < 1e-5);
    }

    #[test]
    fn both_start_states_carry_the_film() {
        for (name, c, within) in [("film_roll", roll(), 0.005), ("film_thin", thin(), 0.02)] {
            let (g, f, d) = (c.geometry().unwrap(), flow(&c), c.derive().unwrap());
            let volume = g.fluid.len() as f64 * c.spacing_m.powi(3) / g.length_z_m / f.volume_per_length();
            let moment = weight_moment(&g.fluid, c.density_kg_m3, f.gravity_m_s2, c.spacing_m, g.length_z_m);
            let map = crate::wall_map::map_size(&c.wall_shapes()[0].1, c.spacing_m, d.h_m).unwrap().1;
            println!("{name}: {} particles, {} steps, dt {:.4e} s, volume {:.5}, weight moment {:.5} of the film on the round wall, {:.5} of the analytic torque, map {map:?} nodes",
                g.fluid.len(), d.steps, d.dt_s, volume, moment / f.weight_moment_per_length(c.density_kg_m3), moment / f.torque_per_length(c.density_kg_m3));
            assert!((volume - 1.0).abs() < 0.01, "{name}: {volume}");
            assert!((moment / f.weight_moment_per_length(c.density_kg_m3) - 1.0).abs() < within, "{name}");
            assert!(g.walls.is_empty() && c.wall_shapes().len() == 1 && g.velocity.len() == g.fluid.len());
            assert!(map.iter().map(|v| *v as u64).product::<u64>() < 1_000_000);
            // In the film, at its speed, along the wall; no two particles nearer than half a spacing.
            for (x, v) in g.fluid.iter().zip(&g.velocity) {
                let (r, a) = (x[0].hypot(x[1]), x[1].atan2(x[0]));
                assert!(r > c.r_inner_m && r - c.r_inner_m < f.surface(a) + c.spacing_m && x[2] > 0.0 && x[2] < g.length_z_m);
                assert!((x[0] * v[0] + x[1] * v[1]).abs() < 1e-12 && v[2] == 0.0);
                assert!((v[1] * a.cos() - v[0] * a.sin() - f.speed(a, r - c.r_inner_m)).abs() < 1e-12);
            }
        }
    }

    /// The particles of the cut ring are spread evenly: along every layer no hole is longer than the fraction asks for, and no layer is fuller than another.
    #[test]
    fn the_cut_ring_is_spread_evenly() {
        let c = thin();
        let g = c.geometry().unwrap();
        let mut counts = Vec::new();
        for kz in 0..g.nz {
            let z = (kz as f64 + 0.5) * c.spacing_m;
            let mut a: Vec<f64> = g.fluid.iter().filter(|x| (x[2] - z).abs() < 1e-9).map(|x| x[1].atan2(x[0]).rem_euclid(2.0 * PI)).collect();
            a.sort_by(f64::total_cmp);
            counts.push(a.len());
            let step = 2.0 * PI / 129.0;
            let hole = (0..a.len()).map(|i| ((a[(i + 1) % a.len()] - a[i]).rem_euclid(2.0 * PI) / step).round() as u32).max().unwrap();
            assert!(hole <= 3, "layer {kz}: {hole} places");
        }
        assert!(counts.iter().max().unwrap() - counts.iter().min().unwrap() <= 1, "{counts:?}");
        for nz in 1..50 { let m = stride(nz); let mut s: Vec<u32> = (0..nz).map(|k| m * k % nz).collect(); s.sort(); assert!(s.iter().enumerate().all(|(i, v)| i as u32 == *v)); }
    }

    #[test]
    fn the_watch_sees_the_film_and_what_leaves_it() {
        for (c, within) in [(roll(), 0.01), (thin(), 0.06)] {
            let (g, film) = (c.geometry().unwrap(), c.film.clone().unwrap());
            let f = flow(&c);
            let mut w = Watch::new(&c, &film, g.length_z_m, g.fluid.len());
            assert!(w.thickness().is_none());
            let first = w.look(0.1, &g.fluid, true);
            assert_eq!((first.thrown_off, first.lost), (0, 0));
            let h = w.thickness().unwrap();
            for (k, h) in h.iter().enumerate() { assert!((h / w.steady_thickness(k) - 1.0).abs() < within, "sector {k}: {h} against {}", w.steady_thickness(k)); }
            assert!((h[0] / h[h.len() / 2] - 1.2333).abs() < 0.07);
            let at = |above: f64, a: f64| { let r = c.r_inner_m + above; [r * f64::cos(a), r * f64::sin(a), 0.5 * c.spacing_m] };
            let a = 1.5 * PI;
            for (k, x, off, lost) in [(0, at(f.surface(a) + 2.95 * c.spacing_m, a), 0, 0), (1, at(f.surface(a) + 3.05 * c.spacing_m, a), 1, 0), (2, at(-0.45 * c.spacing_m, 0.3), 0, 0), (3, at(-0.55 * c.spacing_m, 0.3), 0, 1),
                                      (4, at(film.room_m + 1e-4, a), 1, 1), (5, [f64::NAN, 0.0, 0.0], 0, 1)] {
                let mut pos = g.fluid.clone();
                pos[k] = x;
                let t = 0.2 + k as f64;
                let now = w.look(t, &pos, false);
                assert_eq!((now.thrown_off, now.lost), (off, lost), "particle {k}");
            }
            // Counted once each, also after they are back; the times are those of the first.
            assert_eq!((w.ever_thrown_off(), w.ever_lost(), w.most), (2, 3, [1, 1, 1]));
            assert_eq!((w.first_off_s, w.first_lost_s, w.first_outside_s), (Some(1.2), Some(3.2), Some(4.2)));
            assert!((w.deepest / c.spacing_m - 0.55).abs() < 1e-6);
            assert_eq!(w.thickness().unwrap(), h);
        }
    }

    #[test]
    fn refusals() {
        let refuse = |why: &str, change: &dyn Fn(&mut CouetteCase)| { let mut c = roll(); change(&mut c); let e = c.validate().unwrap_err(); assert!(e.contains(why), "{e}"); };
        roll().validate().unwrap();
        refuse("no steady film", &|c| c.film.as_mut().unwrap().flow_over_largest = 1.001);
        refuse("no outer cylinder", &|c| c.r_outer_m = 0.1);
        refuse("no outer cylinder", &|c| c.sample_radii_m = vec![0.081]);
        refuse("no outer cylinder", &|c| c.profile_tolerance = 0.1);
        refuse("along -y", &|c| c.wcsph.gravity_m_s2 = 0.0);
        refuse("rising side", &|c| c.omega_rad_s = -1.25);
        refuse("ramp_s", &|c| c.ramp_s = 0.1);
        refuse("exact_wall_map", &|c| { c.wcsph.exact_wall_map = false; });
        refuse("damping", &|c| c.wcsph.damping_time_s = 0.1);
        refuse("hydrostatic_init", &|c| c.wcsph.hydrostatic_init = true);
        refuse("multiple of 4", &|c| c.film.as_mut().unwrap().sectors = 18);
        refuse("off_film_spacings", &|c| c.film.as_mut().unwrap().off_film_spacings = 0.5);
        refuse("room_m", &|c| c.film.as_mut().unwrap().room_m = 0.004);
        let mut c = roll();
        c.sample_every_steps = 1;
        assert!(c.derive().unwrap_err().contains("raise sample_every_steps"));
        c = roll();
        c.max_particles = 1000;
        assert!(c.geometry().err().unwrap().contains("max_particles"));
        // The largest flow itself is allowed.
        c = roll();
        c.film.as_mut().unwrap().flow_over_largest = 1.0;
        c.geometry().unwrap();
    }
}
