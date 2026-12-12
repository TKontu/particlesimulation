//! M1-041 (LLM-built): one dam_break case through the unmodified library (same start, step and gauges as `dam_break::run`), plus
//! the full 3-D state that its frames leave out. Usage: m1041-dump <case.json> <out_dir> <state_from_s> [end_time_s]
//! Writes p.csv and frames/ in the format of the CLI, r.json, and for each frame time >= state_from_s state_t*.bin:
//! little-endian f64 header [n, t, dt], then x y z u v w rho per fluid particle, then u v w after the following step.
use particlesimulation::dam_break::{build_solver, DamBreakCase, DeviceAreaProbes, DeviceProbes, Reading};
use particlesimulation::Gpu;
use std::io::Write;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;

fn row(f: &mut impl Write, t: f64, r: &Reading, a: &[Option<f64>], case: &DamBreakCase) -> R<()> {
    let s = |v: Option<f64>| v.map(|x| format!("{x:.6e}")).unwrap_or_default();
    write!(f, "{t:.7e},{}", s(r.front_x_m))?;
    for p in &r.pressure_pa { write!(f, ",{}", s(*p))?; }
    for (v, p) in a.iter().zip(&case.probes) { if p.sensor_diameter_m.is_some() { write!(f, ",{}", s(*v))?; } }
    Ok(writeln!(f)?)
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    if a.len() < 4 { return Err("usage: m1041-dump <case.json> <out_dir> <state_from_s> [end_time_s]".into()); }
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let (out, from) = (Path::new(&a[2]), a[3].parse::<f64>()?);
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&a[1])?)?;
    let mut case: DamBreakCase = serde_json::from_value(j["dam_break"].clone())?;
    if let Some(e) = a.get(4) { case.wcsph.end_time_s = e.parse()?; }
    std::fs::create_dir_all(out.join("frames"))?;
    let gpu = Gpu::new(0)?;
    let free0 = gpu.ctx.mem_get_info()?.0;
    let (mut solver, st, d) = build_solver(&gpu, &case)?;
    let rho0 = case.density_kg_m3;
    let mut line = DeviceProbes::new(&gpu, &case.probes)?;
    let mut area = DeviceAreaProbes::new(&gpu, &case.probes, st.period_z_m)?;
    let mut csv = std::io::BufWriter::new(std::fs::File::create(out.join("p.csv"))?);
    write!(csv, "t_s,front_x_m")?;
    for p in &case.probes { write!(csv, ",p_{}_pa", p.name)?; }
    for p in case.probes.iter().filter(|p| p.sensor_diameter_m.is_some()) { write!(csv, ",pa_{}_pa", p.name)?; }
    writeln!(csv)?;
    let r = line.read(&gpu, &solver, rho0, case.front_band_m)?;
    row(&mut csv, 0.0, &r, &area.read(&gpu, &solver, rho0)?, &case)?;
    let mut times = case.frame_times_s.clone();
    times.sort_by(f64::total_cmp);
    let (mut next, mut pending): (usize, Option<(std::path::PathBuf, Vec<u8>)>) = (0, None);
    let (mut umax, mut min_free, wall) = (0f64, gpu.ctx.mem_get_info()?.0, std::time::Instant::now());
    for k in 0..=d.steps {
        if k > 0 {
            umax = umax.max(solver.step(&gpu).inspect_err(|_| { let _ = csv.flush(); })?);
            let r = line.read(&gpu, &solver, rho0, case.front_band_m)?;
            row(&mut csv, solver.time_s, &r, &area.read(&gpu, &solver, rho0)?, &case)?;
        }
        if let Some((path, mut buf)) = pending.take() {
            for v in solver.snapshot(&gpu)?.vel { for c in v { buf.extend(c.to_le_bytes()); } }
            std::fs::write(path, buf)?;
        }
        while next < times.len() && solver.time_s >= times[next] - 0.5 * d.dt_s {
            let (t, s) = (times[next], solver.snapshot(&gpu)?);
            next += 1;
            let mut f = std::io::BufWriter::new(std::fs::File::create(out.join(format!("frames/frame_t{t:.3}.csv")))?);
            writeln!(f, "# t_s={t}; fluid of the first z layer (z < spacing)\nx,y,speed,p")?;
            for (i, (p, v)) in s.pos.iter().zip(&s.vel).enumerate() {
                if p[2] >= case.spacing_m { continue; }
                writeln!(f, "{:.5e},{:.5e},{:.4e},{:.4e}", p[0], p[1], (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt(), solver.pressure(s.rho[i]))?;
            }
            if t >= from - 1e-9 && k < d.steps {
                let mut b = Vec::with_capacity(8 * (3 + 10 * s.pos.len()));
                for h in [s.pos.len() as f64, solver.time_s, d.dt_s] { b.extend(h.to_le_bytes()); }
                for i in 0..s.pos.len() { for c in s.pos[i].iter().chain(&s.vel[i]).chain([&s.rho[i]]) { b.extend(c.to_le_bytes()); } }
                pending = Some((out.join(format!("state_t{t:.3}.bin")), b));
            }
            min_free = min_free.min(gpu.ctx.mem_get_info()?.0);
        }
    }
    csv.flush()?;
    let rec = serde_json::json!({ "fluid": st.fluid.len(), "wall": st.walls.len(), "steps": solver.steps_done, "dt_s": d.dt_s, "max_speed_m_s": umax,
        "wall_time_s": wall.elapsed().as_secs_f64().round(), "peak_device_bytes": free0.saturating_sub(min_free), "device": gpu.device_name(), "params": case.wcsph });
    Ok(std::fs::write(out.join("r.json"), serde_json::to_string_pretty(&rec)? + "\n")?)
}
