//! M1-074 (LLM-built): the program of M1-059 with the depth of every wall particle and with `scheme_profile` read as in a case file. `m1074-ours JOBS.json OUT.json`.
//! steps = 0: accelerations, density rates and wall loads of the given state. steps > 0: a run with samples.
use particlesimulation::{kinematics::RotatingBody, neighbours::Domain, wcsph::*, Gpu};
use serde::Deserialize;
use serde_json::{json, Value};

#[derive(Deserialize)]
struct Job {
    name: String,
    fluid: Vec<[f64; 3]>,
    vel: Vec<[f64; 3]>,
    rho: Vec<f64>,
    walls: Vec<[f64; 3]>,
    normals: Vec<[f64; 3]>,
    depths: Vec<f64>,
    dp: f64,
    c0: f64,
    rho0: f64,
    gravity: [f64; 3],
    min: [f64; 3],
    max: [f64; 3],
    /// Period along z, 0 = none.
    #[serde(default)]
    period_z: f64,
    /// All walls turn about (origin, axis) at this speed; absent: at rest.
    #[serde(default)]
    body: Option<([f64; 3], [f64; 3], f64)>,
    /// Fields of the product's "wcsph" block.
    options: Value,
    #[serde(default)]
    steps: u64,
    #[serde(default)]
    every: u64,
    /// Fluid ids written at every sample.
    #[serde(default)]
    track: Vec<usize>,
}

type E = Box<dyn std::error::Error>;

fn run(gpu: &Gpu, j: &Job) -> Result<Value, E> {
    let mut o = j.options.clone();
    expand_profile(&mut o)?;
    let p: WcsphParams = serde_json::from_value(o)?;
    let h = p.h_ratio * j.dp;
    // The time step of `derive`: acoustic limit (the others are larger in every case here).
    let dt = if j.steps == 0 { 1e-9 } else { p.cfl * h / (1.1 * j.c0) };
    let d = Derived { h_m: h, support_m: 2.0 * h, c0_m_s: j.c0, particle_mass_kg: j.rho0 * j.dp.powi(3), wall_volume_m3: j.dp.powi(3), dt_s: dt, dt_acoustic_s: dt,
        dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0, steps: j.steps.max(1), depth_m: 1.0, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
    let g = j.body.is_some() as u32;
    let wg = WallGeometry { groups: vec![g; j.walls.len()], normals: j.normals.clone(), depths: j.depths.clone() };
    let bodies: Vec<_> = j.body.iter().map(|b| RotatingBody { origin_m: b.0, axis: b.1, omega_rad_s: b.2, ramp_s: 0.0 }).collect();
    let mut s = Solver::from_particles(gpu, &j.fluid, &j.rho, &j.walls, &wg, Domain { min: j.min, max: j.max }, j.period_z, &bodies, j.rho0, d, p)?;
    s.gravity = j.gravity;
    s.set_velocities(gpu, &j.vel)?;
    if j.steps == 0 {
        if g == 1 { // two steps of 1 ns give the walls their speed: at t = 0 a body still has none (RotatingBody::omega)
            s.step(gpu)?;
            s.step(gpu)?;
            s.set_velocities(gpu, &j.vel)?;
        }
        s.record_loads = true;
        let a = s.rates_preview(gpu)?;
        let w = s.wall_loads(gpu)?;
        return Ok(json!({"acc": a, "drho": s.density_rates(gpu)?, "wall_force": w[g as usize].force_n}));
    }
    let (mut t, mut z, mut v, mut r, mut f, mut stop) = (vec![], vec![], vec![], vec![], vec![], Value::Null);
    for k in 0..=j.steps {
        if k % j.every == 0 {
            let q = s.snapshot(gpu)?;
            t.push(k as f64 * dt);
            z.push(j.track.iter().map(|&i| q.pos[i]).collect::<Vec<_>>());
            v.push(j.track.iter().map(|&i| q.vel[i]).collect::<Vec<_>>());
            r.push(j.track.iter().map(|&i| q.rho[i]).collect::<Vec<_>>());
            f.push(if k == 0 { [0.0; 3] } else { s.wall_loads(gpu)?[0].force_n });
        }
        if k == j.steps { break; }
        s.record_loads = (k + 1) % j.every == 0;
        if let Err(e) = s.step(gpu) { stop = json!({"step": k + 1, "why": e.to_string()}); break; }
    }
    let q = s.snapshot(gpu)?;
    Ok(json!({"t": t, "pos": z, "vel": v, "rho": r, "wall_force": f, "stop": stop, "end_pos": q.pos, "end_vel": q.vel, "end_rho": q.rho}))
}

fn main() -> Result<(), E> {
    let a: Vec<String> = std::env::args().collect();
    if std::env::var("CUDA_VISIBLE_DEVICES").unwrap_or_default().is_empty() { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let jobs: Vec<Job> = serde_json::from_reader(std::io::BufReader::new(std::fs::File::open(&a[1])?))?;
    let gpu = Gpu::new(0)?;
    let mut out = serde_json::Map::new();
    for j in &jobs {
        let v = run(&gpu, j)?;
        eprintln!("{} {}", j.name, v.get("stop").map(|s| s.to_string()).unwrap_or_default());
        out.insert(j.name.clone(), v);
    }
    serde_json::to_writer(std::io::BufWriter::new(std::fs::File::create(&a[2])?), &out)?;
    Ok(())
}
