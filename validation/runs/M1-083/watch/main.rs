//! M1-083 (LLM-built): a tank, ring or closed scene case, same solver and steps as the command line. Usage: m1083-watch <case.json> <out_dir> <states>
//! state_NNN.bin, f64: oil, walls, t, then x y z u v w rho per oil particle, then x y z per wall particle. NNN = 000 is the start.
//! log.csv at the same times: t, fastest since the last guard readback [m/s]. run.json: steps, time step, milliseconds per step without the writing, reason of a stop.
use particlesimulation::{case::CaseFile, scene, wall_map, wcsph::Solver, Gpu};
use serde_json::json;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;

fn state(gpu: &Gpu, s: &Solver, f: &Path) -> R<()> {
    let (q, all) = (s.snapshot(gpu)?, gpu.read_back(&s.particles)?);
    let walls = &all[s.n_fluid as usize..];
    let mut b: Vec<u8> = Vec::with_capacity(24 + 56 * q.pos.len() + 24 * walls.len());
    for v in [q.pos.len() as f64, walls.len() as f64, s.time_s] { b.extend(v.to_le_bytes()); }
    for i in 0..q.pos.len() { for v in q.pos[i].iter().chain(&q.vel[i]).chain([&q.rho[i]]) { b.extend(v.to_le_bytes()); } }
    for v in walls.iter().flatten() { b.extend(v.to_le_bytes()); }
    Ok(std::fs::write(f, b)?)
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    if std::env::var_os("CUDA_VISIBLE_DEVICES").is_none_or(|v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let (out, states, gpu) = (Path::new(&a[2]), a[3].parse::<u64>()?, Gpu::new(0)?);
    std::fs::create_dir_all(out)?;
    let mut s = match CaseFile::parse(&std::fs::read_to_string(&a[1])?)? {
        CaseFile::Tank(c) => Solver::new(&gpu, &c, &c.plan()?, c.wcsph.clone().ok_or("no wcsph block")?)?,
        CaseFile::Scene(c) => scene::build_solver(&gpu, &c)?.0,
        CaseFile::Couette(c) => {
            let (g, d) = (c.geometry()?, c.derive()?);
            let maps = if c.wcsph.exact_wall_map { wall_map::build_maps(&c.wall_shapes(), c.spacing_m, d.h_m)? } else { vec![] };
            Solver::from_particles_with_maps(&gpu, &g.fluid, &vec![c.density_kg_m3; g.fluid.len()], &g.walls, &g.wall, g.domain, g.length_z_m, &[c.body()], c.density_kg_m3, d, c.wcsph.clone(), maps)?
        }
        _ => return Err("tank, couette or scene only".into()),
    };
    let (n, mut csv, mut next, mut stopped) = (s.d.steps, String::from("t_s,fastest_m_s\n"), 1, None);
    state(&gpu, &s, &out.join("state_000.bin"))?;
    let (start, mut writing) = (std::time::Instant::now(), 0.0);
    for k in 1..=n {
        let fastest = match s.step(&gpu) { Ok(u) => u, Err(e) => { stopped = Some(e.to_string()); break; } };
        if k < (n * next).div_ceil(states) { continue; }
        gpu.stream.synchronize()?;
        let t = std::time::Instant::now();
        csv += &format!("{:.9e},{fastest:.6e}\n", s.time_s);
        state(&gpu, &s, &out.join(format!("state_{next:03}.bin")))?;
        (next, writing) = (next + 1, writing + t.elapsed().as_secs_f64());
    }
    gpu.stream.synchronize()?;
    let ms = 1e3 * (start.elapsed().as_secs_f64() - writing) / s.steps_done.max(1) as f64;
    std::fs::write(out.join("log.csv"), csv)?;
    let r = json!({"revision": particlesimulation::CODE_REVISION, "device": gpu.device_name(), "oil": s.n_fluid, "walls": s.n_wall(), "dt_s": s.d.dt_s, "steps": s.steps_done, "steps_planned": n,
        "ms_per_step": ms, "spacing_m": s.d.wall_volume_m3.cbrt(), "h_m": s.d.h_m, "mass_kg": s.d.particle_mass_kg, "c0_m_s": s.d.c0_m_s, "period_z_m": s.period_z, "stopped": stopped, "params": s.prm});
    Ok(std::fs::write(out.join("run.json"), serde_json::to_string_pretty(&r)?)?)
}
