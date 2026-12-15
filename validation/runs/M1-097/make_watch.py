#!/usr/bin/env python3
"""Local watch tool generator for M1-097: builds a host-check + GPU-run binary using the unmodified library. LLM-built.

Usage: python3 make_watch.py OUT_DIR && (cd OUT_DIR && cargo build --release)
Subcommands of m1097-watch:
  check <case.json>                                        # host-only premise check: validate + map_size + build_maps
  run <case.json> <out_dir> <code_revision> [end_s] [N=60] # M1-081 runner + wall_map, wall_map_guard, guard_series, loads_by_group"""
import pathlib, sys

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

MAIN_RS = r'''//! M1-097 (LLM-built): host premise check and splash runner with exact_wall_map + wall_map_guard telemetry.
//! Uses the unmodified library crate and matches M1-081's stepping, frame/state layout, and excluded-oil logging.
use particlesimulation::saved_state::Saver;
use particlesimulation::scene::{build_solver, circulate, SceneCase};
use particlesimulation::wall_map::{build_maps, map_size, FIELDS};
use particlesimulation::wcsph::{validate_run_controls, Solver};
use particlesimulation::Gpu;
use serde_json::json;
use std::io::Write;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;

fn norm(a: [f64; 3]) -> f64 { (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt() }

fn read_case(path: &str) -> R<SceneCase> {
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path)?)?;
    Ok(serde_json::from_value(j["scene"].clone())?)
}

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
    for i in on {
        for c in snap.pos[i].iter().chain(&snap.vel[i]).chain([&s.pressure(snap.rho[i])]) {
            b.extend((*c as f32).to_le_bytes());
        }
    }
    Ok(std::fs::write(out.join(format!("state_{n:03}.bin")), b)?)
}

fn check(path: &str) -> R<()> {
    let case = read_case(path)?;
    case.validate()?;
    validate_run_controls(&case.wcsph)?;
    let d = case.derive()?;
    let shapes = case.wall_shapes()?;
    let labels: Vec<String> = std::iter::once("housing".to_string())
        .chain(case.bodies.iter().map(|b| b.label.clone()))
        .collect();
    let mut sizes = Vec::new();
    let mut total_bytes: u64 = 0;
    for (g, s) in &shapes {
        let (origin, dims, step) = map_size(s, case.spacing_m, d.h_m)?;
        let nodes: u64 = dims.iter().map(|&v| v as u64).product();
        let bytes = nodes * FIELDS as u64 * 4;
        total_bytes += bytes;
        sizes.push(json!({
            "group": g,
            "label": labels.get(*g as usize).cloned().unwrap_or_default(),
            "dims": dims,
            "nodes": nodes,
            "step_m": step,
            "origin_m": origin,
            "bytes": bytes,
            "mib": bytes as f64 / 1048576.0,
        }));
    }
    let t0 = std::time::Instant::now();
    let maps = build_maps(&shapes, case.spacing_m, d.h_m)?;
    let build_s = t0.elapsed().as_secs_f64();
    let built_bytes: u64 = maps.iter().map(|m| m.bytes()).sum();
    let st = case.initial_state()?;
    let out = json!({
        "case_path": path,
        "spacing_m": case.spacing_m,
        "h_m": d.h_m,
        "dt_s": d.dt_s,
        "steps": d.steps,
        "end_time_s": case.wcsph.end_time_s,
        "initial_fluid": st.fluid.len(),
        "wall_particles_skipped": st.walls.len(),
        "exact_wall_map": case.wcsph.exact_wall_map,
        "wall_map_guard": case.wcsph.wall_map_guard,
        "maps": sizes,
        "total_map_bytes": total_bytes,
        "built_map_bytes": built_bytes,
        "total_map_mib": total_bytes as f64 / 1048576.0,
        "build_s": build_s,
    });
    println!("{}", serde_json::to_string_pretty(&out)?);
    Ok(())
}

fn run(a: &[String]) -> R<()> {
    if std::env::var("CUDA_VISIBLE_DEVICES").map(|v| v.is_empty()).unwrap_or(true) {
        return Err("refusing to run on GPU: CUDA_VISIBLE_DEVICES is unset".into());
    }
    let out = Path::new(&a[1]);
    std::fs::create_dir_all(out)?;
    let mut case = read_case(&a[0])?;
    if let Some(e) = a.get(3) { case.wcsph.end_time_s = e.parse()?; }
    let states: u64 = a.get(4).map_or(Ok(60), |x| x.parse())?;
    case.validate()?;
    let c = case.circulation.clone().ok_or("no circulation block")?;
    let gpu = Gpu::new(0)?;
    let free0 = gpu.ctx.mem_get_info()?.0;
    let mut mem_min = free0;
    let (mut solver, _, d) = build_solver(&gpu, &case)?;
    mem_min = mem_min.min(gpu.ctx.mem_get_info()?.0);
    let mut saver = Saver::new(&out.join("full.json"), 0.05, None)?;
    let t0 = std::time::Instant::now();
    frame(&gpu, &solver, out, "frame_0")?;
    state(&gpu, &solver, out, 0)?;
    let mut flow = vec![circulate(&gpu, &c, &mut solver)?];
    let (mut disk, mut loads_by_group, mut guard_series, mut umax) = (vec![], vec![], vec![], vec![]);
    let (mut stopped, mut n) = (None::<String>, 0u64);
    let wall_groups: Vec<String> = std::iter::once("housing".to_string())
        .chain(case.bodies.iter().map(|b| b.label.clone()))
        .collect();

    while solver.steps_done < d.steps {
        let k = solver.steps_done + 1;
        let sample = k % case.sample_every_steps == 0 || k == d.steps;
        solver.record_loads = sample;
        let t = solver.time_s;
        let u = match solver.step(&gpu) {
            Ok(u) => u,
            Err(e) => { stopped = Some(e.to_string()); break; }
        };
        if sample {
            mem_min = mem_min.min(gpu.ctx.mem_get_info()?.0);
            let l = solver.wall_loads_by_body(&gpu)?;
            let m = &case.motions()[0];
            umax.push(json!([t, u]));
            disk.push(json!([t, l.bodies[0].force_n, l.bodies[0].torque_about(m.origin_m, m.unit_axis())]));
            let mut gforces = vec![json!(l.stationary.force_n)];
            for b in &l.bodies { gforces.push(json!(b.force_n)); }
            loads_by_group.push(json!([t, gforces]));
            if let Some(gt) = solver.guard_totals(&gpu)? {
                guard_series.push(json!([
                    solver.time_s,
                    solver.steps_done,
                    gt.iter().map(|x| x.uses).collect::<Vec<_>>(),
                    gt.iter().map(|x| x.impulse_n_s).collect::<Vec<_>>(),
                    gt.iter().map(|x| x.moved_m).collect::<Vec<_>>(),
                    gt.iter().map(|x| x.energy_j).collect::<Vec<_>>(),
                ]));
            }
        }
        if k % c.readback_interval_steps as u64 == 0 || k == d.steps {
            flow.push(circulate(&gpu, &c, &mut solver)?);
        }
        if let Some(q) = (1..4).find(|q| k == q * d.steps / 4) {
            frame(&gpu, &solver, out, &format!("frame_{q}"))?;
        }
        if k * states / d.steps > n {
            n = k * states / d.steps;
            state(&gpu, &solver, out, n as usize)?;
        }
        if saver.due(k, d.steps, d.dt_s) {
            saver.save(&gpu, &case, &mut solver, &[], &[]);
        }
    }
    if stopped.is_some() { state(&gpu, &solver, out, 999)?; }
    let elapsed = t0.elapsed().as_secs_f64();
    mem_min = mem_min.min(gpu.ctx.mem_get_info()?.0);
    let used = free0.saturating_sub(mem_min) as f64 / 1048576.0;
    frame(&gpu, &solver, out, if stopped.is_some() { "frame_stopped" } else { "frame_4" })?;
    let l = solver.ledger(&gpu)?;
    let excluded = solver.pool.as_ref().ok_or("no pool")?.excluded_rows(&gpu)?;
    let rec = json!({
        "code_revision": a[2],
        "device": gpu.device_name(),
        "case": case,
        "steps": d.steps,
        "steps_done": solver.steps_done,
        "dt_s": d.dt_s,
        "end_time_s": solver.time_s,
        "stopped": stopped,
        "first_exceed_slot_and_step": solver.first_exceed,
        "ledger_closes_every_step": l.max_abs_residual == 0 && l.steps_checked == solver.steps_done,
        "ledger": l,
        "particles": solver.particles.count,
        "initial_particles": solver.n_fluid,
        "excluded_columns": ["step", "id", "x", "y", "z", "u", "v", "w"],
        "excluded": excluded,
        "wall_groups": wall_groups,
        "wall_map": solver.wall_map_report(),
        "wall_map_guard": solver.wall_map_guard_report(&gpu)?,
        "guard_series_columns": ["t_s", "steps_done", "uses_by_group", "impulse_n_s_by_group", "moved_m_by_group", "energy_j_by_group"],
        "guard_series": guard_series,
        "loads_by_group_columns": ["t_s", "force_n_by_group"],
        "loads_by_group": loads_by_group,
        "umax_columns": ["t_s", "m_s"],
        "umax": umax,
        "disk_columns": ["t_s", "force_n", "torque_about_axis_nm"],
        "disk": disk,
        "flow_columns": ["t_s", "counted", "returned", "active", "return_flow_m3_s", "gauges"],
        "flow": flow,
        "saved_states": saver.report(d.dt_s, solver.n_fluid as u64),
        "device_memory_mib": used,
        "elapsed_s": elapsed,
    });
    Ok(std::fs::write(out.join("record.json"), serde_json::to_string(&rec)? + "\n")?)
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    match a.get(1).map(String::as_str) {
        Some("check") if a.len() == 3 => check(&a[2]),
        Some("run") if (5..=7).contains(&a.len()) => run(&a[2..]),
        _ => Err("usage: m1097-watch check <case.json> | run <case.json> <out_dir> <rev> [end_s] [states]".into()),
    }
}
'''

(out / "main.rs").write_text(MAIN_RS)
(out / "Cargo.toml").write_text(f'''[package]
name = "m1097-watch"
version = "0.0.0"
edition = "2021"
publish = false

[[bin]]
name = "m1097-watch"
path = "main.rs"

[dependencies]
particlesimulation = {{ path = "{root}/crates/particlesimulation" }}
serde_json = "1"

[workspace]
''')
(out / "Cargo.lock").write_text((root / "validation/runs/M1-068/watch/Cargo.lock").read_text().replace("m1068-watch", "m1097-watch"))
