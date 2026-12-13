//! M1-068 (LLM-built), two modes, both through the unmodified library and in the same steps as `scene::run`:
//!
//! m1068-watch run <case.json> <out_dir> <code revision> [end_time_s] [states = 60]
//!   Writes what the runner of M1-062 writes (validation/runs/M1-062/watch): frame_*.csv as the product, record.json, and state_NNN.bin:
//!   f64 header [n, t], then per active oil particle f32 x y z u v w p (p from the density, unclipped, 0 = air). In addition the full state
//!   every 5 ms, the last two kept (`saved_state::Saver`), for the replay.
//! m1068-watch replay <case.json> <saved state> <out.csv> <last step> <particle id> ...
//!   Goes on from a saved state and, for each named particle and step, splits the acceleration of that step by term, on the host in f64.
//!   dv_dt_*: the change of velocity the device made, over the step; it must be the sum of the terms.
use particlesimulation::saved_state::{SavedState, Saver};
use particlesimulation::scene::{build_solver, circulate, SceneCase};
use particlesimulation::wcsph::{eos_pressure, kernel_sum_over_rest, pair_wall_pressure, tensile_cutoff, viscous_pair_acceleration, wall_approach_speed, wendland_dw, Snapshot, Solver, ViscosityForm, WallPressure, WallVelocity};
use particlesimulation::Gpu;
use serde_json::json;
use std::io::Write;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;
type V = [f64; 3];

fn sub(a: V, b: V) -> V { std::array::from_fn(|k| a[k] - b[k]) }
fn dot(a: V, b: V) -> f64 { a[0] * b[0] + a[1] * b[1] + a[2] * b[2] }
fn norm(a: V) -> f64 { dot(a, a).sqrt() }

fn frame(gpu: &Gpu, s: &Solver, out: &Path, name: &str) -> R<()> {
    let (snap, (ids, off)) = (s.snapshot(gpu)?, s.pool_ids(gpu)?.ok_or("no pool")?);
    let mut f = std::io::BufWriter::new(std::fs::File::create(out.join(format!("{name}.csv")))?);
    writeln!(f, "# t_s={}\nid,x,y,z,speed", s.time_s)?;
    for i in (0..ids.len()).filter(|i| off[*i] == 0) {
        let (p, v) = (snap.pos[i], snap.vel[i]);
        writeln!(f, "{},{:.6e},{:.6e},{:.6e},{:.4e}", ids[i], p[0], p[1], p[2], norm(v))?;
    }
    Ok(f.flush()?)
}

fn state(gpu: &Gpu, s: &Solver, out: &Path, n: usize) -> R<()> {
    let (snap, (ids, off)) = (s.snapshot(gpu)?, s.pool_ids(gpu)?.ok_or("no pool")?);
    let on: Vec<usize> = (0..ids.len()).filter(|i| off[*i] == 0).collect();
    let mut b = Vec::with_capacity(16 + 28 * on.len());
    for h in [on.len() as f64, s.time_s] { b.extend(h.to_le_bytes()); }
    for i in on { for c in snap.pos[i].iter().chain(&snap.vel[i]).chain([&s.pressure(snap.rho[i])]) { b.extend((*c as f32).to_le_bytes()); } }
    Ok(std::fs::write(out.join(format!("state_{n:03}.bin")), b)?)
}

fn read_case(path: &str) -> R<SceneCase> {
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path)?)?;
    Ok(serde_json::from_value(j["scene"].clone())?)
}

fn run(a: &[String]) -> R<()> {
    let out = Path::new(&a[1]);
    std::fs::create_dir_all(out)?;
    let mut case = read_case(&a[0])?;
    if let Some(e) = a.get(3) { case.wcsph.end_time_s = e.parse()?; }
    let states: u64 = a.get(4).map_or(Ok(60), |x| x.parse())?;
    case.validate()?;
    let c = case.circulation.clone().ok_or("no circulation block")?;
    let gpu = Gpu::new(0)?;
    let free = gpu.ctx.mem_get_info()?.0;
    let (mut solver, _, d) = build_solver(&gpu, &case)?;
    let mut saver = Saver::new(&out.join("full.json"), 0.005, None)?;
    let t0 = std::time::Instant::now();
    frame(&gpu, &solver, out, "frame_0")?;
    state(&gpu, &solver, out, 0)?;
    let mut flow = vec![circulate(&gpu, &c, &mut solver)?];
    let (mut disk, mut umax, mut stopped, mut n) = (vec![], vec![], None::<String>, 0u64);
    while solver.steps_done < d.steps {
        let k = solver.steps_done + 1;
        let sample = k % case.sample_every_steps == 0 || k == d.steps;
        solver.record_loads = sample;
        let t = solver.time_s;
        let u = match solver.step(&gpu) { Ok(u) => u, Err(e) => { stopped = Some(e.to_string()); break; } };
        if sample {
            let l = solver.wall_loads_by_body(&gpu)?;
            let m = &case.motions()[0];
            umax.push(json!([t, u]));
            disk.push(json!([t, l.bodies[0].force_n, l.bodies[0].torque_about(m.origin_m, m.unit_axis())]));
        }
        if k % c.readback_interval_steps as u64 == 0 || k == d.steps { flow.push(circulate(&gpu, &c, &mut solver)?); }
        if let Some(q) = (1..4).find(|q| k == q * d.steps / 4) { frame(&gpu, &solver, out, &format!("frame_{q}"))?; }
        if k * states / d.steps > n { n = k * states / d.steps; state(&gpu, &solver, out, n as usize)?; }
        if saver.due(k, d.steps, d.dt_s) { saver.save(&gpu, &case, &mut solver, &[], &[]); }
    }
    if stopped.is_some() { state(&gpu, &solver, out, 999)?; }
    let elapsed = t0.elapsed().as_secs_f64();
    let used = free.saturating_sub(gpu.ctx.mem_get_info()?.0) as f64 / 1048576.0;
    frame(&gpu, &solver, out, if stopped.is_some() { "frame_stopped" } else { "frame_4" })?;
    let l = solver.ledger(&gpu)?;
    let rec = json!({"code_revision": a[2], "device": gpu.device_name(), "case": case, "steps": d.steps, "steps_done": solver.steps_done, "dt_s": d.dt_s, "end_time_s": solver.time_s,
        "stopped": stopped, "first_exceed_slot_and_step": solver.first_exceed, "ledger_closes_every_step": l.max_abs_residual == 0 && l.steps_checked == solver.steps_done, "ledger": l, "particles": solver.particles.count,
        "umax_columns": ["t_s", "m_s"], "umax": umax, "disk_columns": ["t_s", "force_n", "torque_about_axis_nm"], "disk": disk, "flow_columns": ["t_s", "counted", "returned", "active", "return_flow_m3_s", "gauges"], "flow": flow,
        "saved_states": saver.report(d.dt_s, solver.n_fluid as u64), "device_memory_mib": used, "elapsed_s": elapsed});
    Ok(std::fs::write(out.join("record.json"), serde_json::to_string(&rec)? + "\n")?)
}

/// The walls at the start of the step, where the bodies have turned them.
struct Walls { rest: Vec<V>, normal: Vec<V>, group: Vec<u32>, now: Vec<(V, V, V)> }

impl Walls {
    fn turn(&mut self, case: &SceneCase, t: f64) {
        let m = case.motions();
        self.now = (0..self.rest.len()).map(|k| {
            let (x, n) = (self.rest[k], self.normal[k]);
            if self.group[k] == 0 { return (x, [0.0; 3], n); }
            let b = &m[self.group[k] as usize - 1];
            let (p, r) = (b.position(x, t), b.rotation_matrix(t));
            (p, b.point_velocity(p, t), std::array::from_fn(|q| dot(r[q], n)))
        }).collect();
    }
}

const TERMS: [&str; 8] = ["push_oil", "suction_oil", "push_wall", "suction_wall", "dissipation_oil", "dissipation_wall", "viscosity_oil", "viscosity_wall"];

/// Acceleration of particle i split by [`TERMS`] (gravity apart), its kernel sum over rest, and its oil and wall neighbours within 2 h.
/// push, suction: pairs whose mean pressure in the force is above or below that of the air.
fn split(s: &Solver, case: &SceneCase, q: &Snapshot, on: &[bool], w: &Walls, i: usize) -> ([V; 8], f64, usize, usize) {
    let (h, c0, rho0, m, vw, mu, below) = (s.d.h_m, s.d.c0_m_s, case.density_kg_m3, s.d.particle_mass_kg, s.d.wall_volume_m3, case.wcsph.viscosity_pa_s, case.wcsph.no_suction_below_kernel_sum);
    // Everything that particle i or a neighbour of it can see, then the 2 h around one of them.
    let around = |p: V| (0..3).all(|k| (p[k] - q.pos[i][k]).abs() < 4.0 * h);
    let pool: (Vec<usize>, Vec<usize>) = ((0..q.pos.len()).filter(|&j| on[j] && around(q.pos[j])).collect(), (0..w.now.len()).filter(|&k| around(w.now[k].0)).collect());
    let close = |x: V| -> (Vec<usize>, Vec<usize>) {
        let near = |p: V| norm(sub(p, x)) < 2.0 * h;
        (pool.0.iter().copied().filter(|&j| near(q.pos[j])).collect(), pool.1.iter().copied().filter(|&k| near(w.now[k].0)).collect())
    };
    let sum = |k: usize| {
        let (f, g) = close(q.pos[k]);
        let d = |p: V| norm(sub(p, q.pos[k]));
        let (f, g): (Vec<f64>, Vec<f64>) = (f.iter().filter(|&&j| j != k).map(|&j| d(q.pos[j])).collect(), g.iter().map(|&j| d(w.now[j].0)).collect());
        kernel_sum_over_rest(&f, &g, m, vw, h, rho0)
    };
    let eos = |r: f64| eos_pressure(r, rho0, c0);
    let (xi, ui, ri, si) = (q.pos[i], q.vel[i], q.rho[i], sum(i));
    let floor = |p: f64, s: f64| tensile_cutoff(p, (s < below).then_some(0.0));
    let (oil, wall) = close(xi);
    let mut a = [[0.0; 3]; 8];
    let mut pair = |x: V, uj: V, rj: f64, pj: f64, v: f64, n: Option<V>| {
        let (d, side) = (sub(x, xi), n.is_some() as usize);
        let r = norm(d);
        let (e, dw) = (d.map(|c| c / r), wendland_dw(r, h));
        let du = wall_approach_speed(n, ui, uj, e);
        let mean = (rj * floor(eos(ri), si) + ri * pj) / (ri + rj);
        let spread = 0.5 * (3.0 * du.max(0.0) / c0).min(1.0) * 0.5 * (ri + rj) * c0 * du;
        let f = 2.0 * v * dw / ri;
        let t = viscous_pair_acceleration(ViscosityForm::Morris, mu, v, ri, dw, r, sub(ui, uj), e);
        for k in 0..3 {
            a[2 * side + (mean < 0.0) as usize][k] += f * mean * e[k];
            a[4 + side][k] += f * spread * e[k];
            a[6 + side][k] += t[k];
        }
    };
    for &j in oil.iter().filter(|&&j| j != i) { pair(q.pos[j], q.vel[j], q.rho[j], if below > 0.0 { floor(eos(q.rho[j]), sum(j)) } else { eos(q.rho[j]) }, m / q.rho[j], None); }
    for &k in &wall {
        let (x, v, n) = w.now[k];
        pair(x, std::array::from_fn(|q| 2.0 * v[q] - ui[q]), ri, floor(pair_wall_pressure(eos(ri), ri, s.gravity, sub(x, xi), false), si), vw, Some(n));
    }
    (a, si, oil.len() - 1, wall.len())
}

fn replay(a: &[String]) -> R<()> {
    let case = read_case(&a[0])?;
    let w = &case.wcsph;
    if w.wall_pressure != WallPressure::Pair || w.wall_velocity != WallVelocity::Mirror || w.viscosity_form != ViscosityForm::Morris || w.wall_acceleration_pressure || !w.wall_dissipation_normal_only
        || !w.riemann_dissipation_limiter || w.damping_time_s != 0.0 || w.density_reset_interval_steps != 0 { return Err("the split is written for the settings of the M1-068 cases only".into()); }
    let last: u64 = a[3].parse()?;
    let want: Vec<u64> = a[4..].iter().map(|x| x.parse()).collect::<Result<_, _>>()?;
    let c = case.circulation.clone().ok_or("no circulation block")?;
    let gpu = Gpu::new(0)?;
    let (mut solver, st, d) = build_solver(&gpu, &case)?;
    let saved = SavedState::open(Path::new(&a[1]))?;
    if saved.dt_s() != d.dt_s || saved.header.steps != d.steps { return Err("the saved state belongs to another end time".into()); }
    saved.restore(&gpu, &mut solver)?;
    let mut walls = Walls { normal: case.wall_normals(&st)?.0, rest: st.walls, group: st.groups, now: vec![] };
    let mut f = std::io::BufWriter::new(std::fs::File::create(&a[2])?);
    write!(f, "id,step,t_s,x,y,z,u,v,w,p_pa,kernel_sum_over_rest,oil_neighbours,wall_neighbours")?;
    for t in TERMS { for k in ["x", "y", "z"] { write!(f, ",{t}_{k}")?; } }
    writeln!(f, ",gravity_y,dv_dt_x,dv_dt_y,dv_dt_z")?;
    let mut q = solver.snapshot(&gpu)?;
    while solver.steps_done < last {
        let (ids, off) = solver.pool_ids(&gpu)?.ok_or("no pool")?;
        let on: Vec<bool> = off.iter().map(|o| *o == 0).collect();
        let t = solver.time_s;
        walls.turn(&case, t);
        let rows: Vec<_> = want.iter().filter_map(|id| (0..ids.len()).find(|&i| on[i] && ids[i] == *id).map(|i| (*id, i, split(&solver, &case, &q, &on, &walls, i)))).collect();
        let k = solver.steps_done + 1;
        solver.record_loads = k % case.sample_every_steps == 0 || k == d.steps;
        let end = solver.step(&gpu).err();
        let next = solver.snapshot(&gpu)?;
        for (id, i, (terms, sum, oil, wall)) in rows {
            write!(f, "{id},{k},{t:.9e}")?;
            for v in q.pos[i].iter().chain(&q.vel[i]).chain([&solver.pressure(q.rho[i]), &sum]) { write!(f, ",{v:.9e}")?; }
            write!(f, ",{oil},{wall}")?;
            for v in terms.iter().flatten().chain([&solver.gravity[1]]) { write!(f, ",{v:.6e}")?; }
            for v in sub(next.vel[i], q.vel[i]) { write!(f, ",{:.6e}", v / d.dt_s)?; }
            writeln!(f)?;
        }
        q = next;
        if let Some(e) = end { eprintln!("{e}"); break; }
        if k % c.readback_interval_steps as u64 == 0 || k == d.steps { circulate(&gpu, &c, &mut solver)?; }
    }
    Ok(f.flush()?)
}

/// Rest positions of the wall particles with their group, f64 x y z group (the format of validation/runs/M1-064/walls). No device.
fn walls(a: &[String]) -> R<()> {
    let st = read_case(&a[0])?.initial_state()?;
    let b: Vec<u8> = st.walls.iter().zip(&st.groups).flat_map(|(w, g)| [w[0], w[1], w[2], *g as f64]).flat_map(f64::to_le_bytes).collect();
    Ok(std::fs::write(&a[1], b)?)
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let n = a.len();
    if n == 3 && a[0] == "walls" { return walls(&a[1..]); }
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    match a.first().map(String::as_str) {
        Some("run") if n >= 4 => run(&a[1..]),
        Some("replay") if n >= 6 => replay(&a[1..]),
        _ => Err("usage: m1068-watch run <case.json> <out_dir> <code revision> [end_time_s] [states] | replay <case.json> <saved state> <out.csv> <last step> <id> .. | walls <case.json> <out.bin>".into()),
    }
}
