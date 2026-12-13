//! M1-062 (LLM-built): a scene case with circulation through the unmodified library, in the same steps as `scene::run`, plus the density.
//! Usage: m1062-watch <case.json> <out_dir> <code revision> [end_time_s] [states = 60]
//! Writes frame_*.csv in the format of the product (for a byte comparison), record.json, and state_NNN.bin at regular times:
//! little-endian f64 header [n, t], then per active oil particle f32 x y z u v w p (p = pressure from the density, unclipped, 0 = air).
use particlesimulation::scene::{build_solver, circulate, SceneCase};
use particlesimulation::wcsph::Solver;
use particlesimulation::Gpu;
use serde_json::json;
use std::io::Write;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;

fn frame(gpu: &Gpu, s: &Solver, out: &Path, name: &str) -> R<()> {
    let (snap, (ids, off)) = (s.snapshot(gpu)?, s.pool_ids(gpu)?.ok_or("no pool")?);
    let mut f = std::io::BufWriter::new(std::fs::File::create(out.join(format!("{name}.csv")))?);
    writeln!(f, "# t_s={}\nid,x,y,z,speed", s.time_s)?;
    for i in (0..ids.len()).filter(|i| off[*i] == 0) {
        let (p, v) = (snap.pos[i], snap.vel[i]);
        writeln!(f, "{},{:.6e},{:.6e},{:.6e},{:.4e}", ids[i], p[0], p[1], p[2], (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt())?;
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

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    if a.len() < 4 { return Err("usage: m1062-watch <case.json> <out_dir> <code revision> [end_time_s] [states]".into()); }
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let out = Path::new(&a[2]);
    std::fs::create_dir_all(out)?;
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&a[1])?)?;
    let mut case: SceneCase = serde_json::from_value(j["scene"].clone())?;
    if let Some(e) = a.get(4) { case.wcsph.end_time_s = e.parse()?; }
    let states: u64 = a.get(5).map_or(Ok(60), |x| x.parse())?;
    case.validate()?;
    let c = case.circulation.clone().ok_or("no circulation block")?;
    let gpu = Gpu::new(0)?;
    let (mut solver, _, d) = build_solver(&gpu, &case)?;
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
    }
    if stopped.is_some() { state(&gpu, &solver, out, 999)?; }
    frame(&gpu, &solver, out, if stopped.is_some() { "frame_stopped" } else { "frame_4" })?;
    let l = solver.ledger(&gpu)?;
    let rec = json!({"code_revision": a[3], "device": gpu.device_name(), "case": case, "steps": d.steps, "steps_done": solver.steps_done, "dt_s": d.dt_s, "end_time_s": solver.time_s,
        "stopped": stopped, "ledger_closes_every_step": l.max_abs_residual == 0 && l.steps_checked == solver.steps_done, "ledger": l, "particles": solver.particles.count,
        "umax_columns": ["t_s", "m_s"], "umax": umax, "disk_columns": ["t_s", "force_n", "torque_about_axis_nm"], "disk": disk, "flow_columns": ["t_s", "counted", "returned", "active", "return_flow_m3_s", "gauges"], "flow": flow,
        "elapsed_s": t0.elapsed().as_secs_f64()});
    Ok(std::fs::write(out.join("record.json"), serde_json::to_string(&rec)? + "\n")?)
}
