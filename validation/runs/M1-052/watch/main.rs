//! M1-052 (LLM-built): one dam_break case through the unmodified library (same start, step and gauges as ../../M1-041/dump), with the liquid beyond the
//! wall planes. Usage: m1052-watch <case.json> <out_dir> [end_time_s|full]
//! p.csv: gauges, as M1-041. count.csv: after every step, fluid beyond any wall plane, beyond the plate (x = Lx), and the farthest one.
//! beyond.csv: every 1 ms, one row per fluid particle beyond a wall plane, with its id. state_t*.bin: every 10 ms, f32: n, t, then x y z u v w rho per fluid particle.
use particlesimulation::dam_break::{build_solver, DamBreakCase, DeviceAreaProbes, DeviceProbes, Reading};
use particlesimulation::wcsph::Snapshot;
use particlesimulation::Gpu;
use std::io::Write;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;
type Csv = std::io::BufWriter<std::fs::File>;

fn csv(p: &Path, head: &str) -> R<Csv> {
    let mut f = std::io::BufWriter::new(std::fs::File::create(p)?);
    writeln!(f, "{head}")?;
    Ok(f)
}

fn row(f: &mut impl Write, t: f64, r: &Reading, a: &[Option<f64>], case: &DamBreakCase) -> R<()> {
    let s = |v: Option<f64>| v.map(|x| format!("{x:.6e}")).unwrap_or_default();
    write!(f, "{t:.7e},{}", s(r.front_x_m))?;
    for p in &r.pressure_pa { write!(f, ",{}", s(*p))?; }
    for (v, p) in a.iter().zip(&case.probes) { if p.sensor_diameter_m.is_some() { write!(f, ",{}", s(*v))?; } }
    Ok(writeln!(f)?)
}

fn state(out: &Path, ms: u32, s: &Snapshot, t: f64) -> R<()> {
    let mut b: Vec<u8> = Vec::with_capacity(4 * (2 + 7 * s.pos.len()));
    for v in [s.pos.len() as f64, t] { b.extend((v as f32).to_le_bytes()); }
    for i in 0..s.pos.len() { for v in s.pos[i].iter().chain(&s.vel[i]).chain([&s.rho[i]]) { b.extend((*v as f32).to_le_bytes()); } }
    Ok(std::fs::write(out.join(format!("state_t{:.3}.bin", ms as f64 * 1e-3)), b)?)
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    if a.len() < 3 { return Err("usage: m1052-watch <case.json> <out_dir> [end_time_s|full]".into()); }
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let out = Path::new(&a[2]);
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&a[1])?)?;
    let mut case: DamBreakCase = serde_json::from_value(j["dam_break"].clone())?;
    if let Some(e) = a.get(3).filter(|e| *e != "full") { case.wcsph.end_time_s = e.parse()?; }
    std::fs::create_dir_all(out)?;
    let gpu = Gpu::new(0)?;
    let free0 = gpu.ctx.mem_get_info()?.0;
    let (mut solver, st, d) = build_solver(&gpu, &case)?;
    let (rho0, [lx, ly]) = (case.density_kg_m3, case.tank_size_m);
    let mut line = DeviceProbes::new(&gpu, &case.probes)?;
    let mut area = DeviceAreaProbes::new(&gpu, &case.probes, st.period_z_m)?;
    let names: String = case.probes.iter().map(|p| format!(",p_{}_pa", p.name)).chain(case.probes.iter().filter(|p| p.sensor_diameter_m.is_some()).map(|p| format!(",pa_{}_pa", p.name))).collect();
    let mut p = csv(&out.join("p.csv"), &format!("t_s,front_x_m{names}"))?;
    let mut c = csv(&out.join("count.csv"), "t_s,beyond_any_wall,beyond_plate,farthest_m")?;
    let mut b = csv(&out.join("beyond.csv"), "t_ms,id,x_m,y_m,z_m,u_m_s,v_m_s,w_m_s,rho_kg_m3")?;
    let r = line.read(&gpu, &solver, rho0, case.front_band_m)?;
    row(&mut p, 0.0, &r, &area.read(&gpu, &solver, rho0)?, &case)?;
    let depth = |x: &[f64; 3]| (-x[0]).max(x[0] - lx).max(-x[1]).max(x[1] - ly);
    let (mut ms, mut umax, mut most, min_free, start) = (1u32, 0f64, 0usize, gpu.ctx.mem_get_info()?.0, std::time::Instant::now());
    state(out, 0, &solver.snapshot(&gpu)?, 0.0)?;
    for _ in 0..d.steps {
        umax = umax.max(solver.step(&gpu).inspect_err(|_| { let _ = (p.flush(), c.flush(), b.flush()); })?);
        let r = line.read(&gpu, &solver, rho0, case.front_band_m)?;
        row(&mut p, solver.time_s, &r, &area.read(&gpu, &solver, rho0)?, &case)?;
        let s = solver.snapshot(&gpu)?;
        let n = s.pos.iter().filter(|x| depth(x) > 0.0).count();
        most = most.max(n);
        writeln!(c, "{:.7e},{n},{},{:.6e}", solver.time_s, s.pos.iter().filter(|x| x[0] > lx).count(), s.pos.iter().map(depth).fold(f64::MIN, f64::max))?;
        if solver.time_s >= ms as f64 * 1e-3 - 0.5 * d.dt_s {
            for (i, x) in s.pos.iter().enumerate().filter(|(_, x)| depth(x) > 0.0) {
                let v = s.vel[i];
                writeln!(b, "{ms},{i},{:.7e},{:.7e},{:.7e},{:.5e},{:.5e},{:.5e},{:.8e}", x[0], x[1], x[2], v[0], v[1], v[2], s.rho[i])?;
            }
            if ms % 10 == 0 { state(out, ms, &s, solver.time_s)?; }
            ms += 1;
        }
    }
    for f in [&mut p, &mut c, &mut b] { f.flush()?; }
    let rec = serde_json::json!({ "fluid": st.fluid.len(), "wall": st.walls.len(), "steps": solver.steps_done, "dt_s": d.dt_s, "max_speed_m_s": umax, "fluid_beyond_a_wall_most_any_step": most,
        "wall_time_s": start.elapsed().as_secs_f64().round(), "peak_device_bytes": free0.saturating_sub(min_free), "device": gpu.device_name(), "params": case.wcsph });
    Ok(std::fs::write(out.join("r.json"), serde_json::to_string_pretty(&rec)? + "\n")?)
}
