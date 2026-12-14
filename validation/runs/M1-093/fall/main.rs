//! m1093-fall CASE.json OUT_DIR REVISION [last step]: the loop and the wall set-up of `dam_break` (closed box, endless along z), with a bath and a field of
//! small falling cubes of oil at the start instead of one column, every particle moved off its lattice place by a small fixed random step, unit normals at the walls (needed by wall_velocity = extrapolated) and the stored states of M1-068. The library is not changed. LLM-built.
//! state_NNN.bin: f64 number of particles, f64 time, then f32 x y z u v w p per particle. Particle number = place in the file in every state (no particle is ever removed or re-sorted).
use particlesimulation::neighbours::Domain;
use particlesimulation::wcsph::{box_wall_geometry, Derived, Solver, WallGeometry, WcsphParams};
use particlesimulation::Gpu;
use serde_json::{json, Value};
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;

fn pair(v: &Value) -> R<[f64; 2]> { Ok(serde_json::from_value(v.clone())?) }

fn state(gpu: &Gpu, s: &Solver, out: &Path, n: usize) -> R<()> {
    let snap = s.snapshot(gpu)?;
    let mut b = Vec::with_capacity(16 + 28 * snap.pos.len());
    b.extend((snap.pos.len() as f64).to_le_bytes());
    b.extend(s.time_s.to_le_bytes());
    for i in 0..snap.pos.len() {
        for v in snap.pos[i].iter().chain(&snap.vel[i]) { b.extend((*v as f32).to_le_bytes()); }
        b.extend((s.pressure(snap.rho[i]) as f32).to_le_bytes());
    }
    Ok(std::fs::write(out.join(format!("state_{n:04}.bin")), b)?)
}

fn main() -> R<()> {
    if std::env::var("CUDA_VISIBLE_DEVICES").map_or(true, |v| v.is_empty()) { return Err("no lease: CUDA_VISIBLE_DEVICES is unset".into()); }
    let a: Vec<String> = std::env::args().skip(1).collect();
    let case: Value = serde_json::from_str(&std::fs::read_to_string(&a[0])?)?;
    let out = Path::new(&a[1]);
    std::fs::create_dir_all(out)?;
    let prm: WcsphParams = serde_json::from_value(case["wcsph"].clone())?;
    let num = |k: &str| case[k].as_f64().ok_or(format!("{k} is missing"));
    let (dp, rho0, c0) = (num("spacing_m")?, num("density_kg_m3")?, num("sound_speed_m_s")?);
    let (tank, bath) = (pair(&case["tank_size_m"])?, num("bath_depth_m")?);
    let c = &case["cubes"];
    let (from, speed): ([f64; 2], [f64; 2]) = (pair(&c["origin_m"])?, pair(&c["velocity_m_s"])?);
    let count: [i64; 3] = serde_json::from_value(c["count"].clone())?;
    let (edge, gap) = (c["edge_spacings"].as_i64().ok_or("edge_spacings")?, c["gap_spacings"].as_i64().ok_or("gap_spacings")?);
    let off = num("start_jitter_spacings")? * dp;
    // SplitMix64, fixed seed: the same start for every run of a case.
    let mut seed = 93u64;
    let mut random = || { seed = seed.wrapping_add(0x9E3779B97F4A7C15); let mut z = seed; z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9); z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
        ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64 * 2.0 - 1.0 };
    let (nz, states) = (case["slab_layers"].as_i64().ok_or("slab_layers")?, case["states"].as_u64().ok_or("states")?);
    let n = |e: f64| (e / dp).round() as i64;
    let l = prm.wall_layers as i64;
    let (mut fluid, mut walls, mut vel) = (vec![], vec![], vec![]);
    for k in 0..nz { for j in -l..n(tank[1]) + l { for i in -l..n(tank[0]) + l {
        let p = [i, j, k].map(|q| (q as f64 + 0.5) * dp);
        let cell = [i - n(from[0]), j - n(from[1]), k];
        let in_cube = (0..3).all(|q| cell[q] >= 0 && cell[q] / (edge + gap) < count[q] && cell[q] % (edge + gap) < edge);
        if !(0..n(tank[0])).contains(&i) || !(0..n(tank[1])).contains(&j) { walls.push(p); }
        else if p[1] < bath || in_cube {
            let mut q = p.map(|v| v + off * random());
            q[2] = q[2].rem_euclid(nz as f64 * dp);
            fluid.push(q);
            vel.push(if p[1] < bath { [0.0; 3] } else { [speed[0], speed[1], 0.0] });
        }
    } } }
    // Step size as in scene and dam_break.
    let (h, g) = (prm.h_ratio * dp, prm.gravity_m_s2);
    let (acoustic, viscous, body) = (prm.cfl * h / (c0 * (1.0 + prm.speed_guard_fraction)), prm.viscous_cfl * h * h * rho0 / prm.viscosity_pa_s, 0.25 * (h / g).sqrt());
    let steps = (prm.end_time_s / acoustic.min(viscous).min(body)).ceil() as u64;
    let d = Derived { h_m: h, support_m: 2.0 * h, c0_m_s: c0, particle_mass_kg: rho0 * dp.powi(3), wall_volume_m3: dp.powi(3), dt_s: prm.end_time_s / steps as f64,
        dt_acoustic_s: acoustic, dt_viscous_s: viscous, dt_body_force_s: body, steps, depth_m: bath, pressure_scale_pa: rho0 * g * bath, residual_velocity_threshold_m_s: 0.0 };
    let (normals, depths) = box_wall_geometry(&walls, [tank[0], tank[1], f64::INFINITY]);
    let wg = WallGeometry { groups: vec![0; walls.len()], normals, depths };
    let (pad, period) = (l as f64 * dp, nz as f64 * dp);
    let gpu = Gpu::new(0)?;
    let domain = Domain { min: [-pad, -pad, 0.0], max: [tank[0] + pad, tank[1] + pad, period] };
    let mut solver = Solver::from_particles(&gpu, &fluid, &vec![rho0; fluid.len()], &walls, &wg, domain, period, &[], rho0, d, prm.clone())?;
    solver.gravity = [0.0, -g, 0.0];
    solver.set_velocities(&gpu, &vel)?;
    std::fs::write(out.join("walls.bin"), walls.iter().flatten().flat_map(|v| v.to_le_bytes()).collect::<Vec<u8>>())?;
    let last: u64 = a.get(3).map_or(Ok(steps), |s| s.parse())?;
    eprintln!("{} oil and {} wall particles, dt {:e} s, {steps} steps", fluid.len(), walls.len(), solver.d.dt_s);
    state(&gpu, &solver, out, 0)?;
    let (t0, mut umax, mut stopped, mut nth) = (std::time::Instant::now(), vec![], None::<String>, 0u64);
    while solver.steps_done < last {
        let u = match solver.step(&gpu) { Ok(u) => u, Err(e) => { stopped = Some(e.to_string()); break; } };
        let k = solver.steps_done;
        if k % prm.guard_interval_steps as u64 == 0 { umax.push((solver.time_s, u)); }
        if k * states / steps > nth {
            nth = k * states / steps;
            state(&gpu, &solver, out, nth as usize)?;
            if nth % 20 == 0 { eprintln!("state {nth}, step {k}, t {:.4} s, fastest {u:.2} m/s, {:.0} s", solver.time_s, t0.elapsed().as_secs_f64()); }
        }
    }
    if stopped.is_some() { state(&gpu, &solver, out, 9999)?; }
    let rec = json!({"case": case, "settings_in_full": prm, "code": a[2], "oil": fluid.len(), "walls": walls.len(), "dt_s": solver.d.dt_s, "steps": steps, "steps_done": solver.steps_done,
        "end_time_s": solver.time_s, "stopped": stopped, "elapsed_s": t0.elapsed().as_secs_f64(), "umax": umax});
    std::fs::write(out.join("record.json"), serde_json::to_string(&rec)? + "\n")?;
    match stopped { Some(e) => Err(e.into()), None => Ok(()) }
}
