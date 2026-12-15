#!/usr/bin/env python3
"""Local diagnostic & ablation watch tool generator for M1-102 (unmodified library). LLM-built (R26/A32).

Usage: python3 make_watch.py OUT_DIR && (cd OUT_DIR && cargo build --release)
Subcommands of m1102-watch:
  check <cases_dir> <low_full_state.bin> <high_full_state.bin>
  audit_reset <case.json> <out_dir> [steps_csv=0,20,40,60]
  run <case.json> <out_dir> <rev> [end_s] [states=30]
  replay_tank <case.json> <full_state.bin> <out_dir> [steps=1470] [detail_steps=200]"""
import pathlib
import sys

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

MAIN_RS = r'''//! M1-102 (LLM-built): Track A density_reset audit + 4 mm ablations, and Track B collector_tank 2 mm replay tracer.
//! Uses the unmodified library crate (zero changes under crates/, kernels/, Cargo.toml, Cargo.lock).
use particlesimulation::saved_state::{SavedState, Saver};
use particlesimulation::scene::{build_solver, circulate, SceneCase};
use particlesimulation::wall_map::{map_size, WallMap, WallShape, FIELDS};
use particlesimulation::wcsph::{lattice_number_density, validate_run_controls, wendland, Solver};
use particlesimulation::Gpu;
use serde_json::json;
use std::io::Write;
use std::path::Path;

type R<T> = Result<T, Box<dyn std::error::Error>>;

fn norm(a: [f64; 3]) -> f64 { (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt() }
fn dot(a: [f64; 3], b: [f64; 3]) -> f64 { a[0] * b[0] + a[1] * b[1] + a[2] * b[2] }

fn read_scene(path: &str) -> R<SceneCase> {
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path)?)?;
    Ok(serde_json::from_value(j["scene"].clone())?)
}

fn to_rest(p: [f64; 3], o: [f64; 3], r: [[f64; 3]; 3]) -> [f64; 3] {
    let a = [p[0] - o[0], p[1] - o[1], p[2] - o[2]];
    [
        o[0] + r[0][0] * a[0] + r[1][0] * a[1] + r[2][0] * a[2],
        o[1] + r[0][1] * a[0] + r[1][1] * a[1] + r[2][1] * a[2],
        o[2] + r[0][2] * a[0] + r[1][2] * a[1] + r[2][2] * a[2],
    ]
}

fn frame(gpu: &Gpu, s: &Solver, out: &Path, name: &str) -> R<()> {
    let snap = s.snapshot(gpu)?;
    let pool_opt = if s.pool.is_some() { s.pool_ids(gpu)? } else { None };
    let mut f = std::io::BufWriter::new(std::fs::File::create(out.join(format!("{name}.csv")))?);
    writeln!(f, "# t_s={}\nid,x,y,z,speed", s.time_s)?;
    if let Some((ids, off)) = pool_opt {
        for i in (0..ids.len()).filter(|i| off[*i] == 0) {
            let (p, v) = (snap.pos[i], snap.vel[i]);
            writeln!(f, "{},{:.6e},{:.6e},{:.6e},{:.4e}", ids[i], p[0], p[1], p[2], norm(v))?;
        }
    } else {
        for i in 0..s.n_fluid as usize {
            let (p, v) = (snap.pos[i], snap.vel[i]);
            writeln!(f, "{},{:.6e},{:.6e},{:.6e},{:.4e}", i, p[0], p[1], p[2], norm(v))?;
        }
    }
    Ok(f.flush()?)
}

fn state(gpu: &Gpu, s: &Solver, out: &Path, n: usize) -> R<()> {
    let snap = s.snapshot(gpu)?;
    let on: Vec<usize> = if s.pool.is_some() {
        if let Some((ids, off)) = s.pool_ids(gpu)? {
            (0..ids.len()).filter(|i| off[*i] == 0).collect()
        } else {
            (0..s.n_fluid as usize).collect()
        }
    } else {
        (0..s.n_fluid as usize).collect()
    };
    let mut b = Vec::with_capacity(16 + 28 * on.len());
    for h in [on.len() as f64, s.time_s] { b.extend(h.to_le_bytes()); }
    for i in on {
        for c in snap.pos[i].iter().chain(&snap.vel[i]).chain([&s.pressure(snap.rho[i])]) {
            b.extend((*c as f32).to_le_bytes());
        }
    }
    Ok(std::fs::write(out.join(format!("state_{n:03}.bin")), b)?)
}

fn check(cases_dir: &str, low_state_path: &str, high_state_path: &str) -> R<()> {
    let dir = Path::new(cases_dir);
    let names = [
        "audit_4mm_map_two_sided_20",
        "reset_4mm_one_sided_20",
        "reset_4mm_two_sided_100",
        "reset_4mm_wall_particles_two_sided_20",
        "still_4mm_map_two_sided_20",
        "splash_2mm_sym_1s",
    ];
    let mut cases_out = Vec::new();
    for name in names {
        let p = dir.join(format!("{name}.json"));
        let case = read_scene(p.to_str().unwrap())?;
        case.validate()?;
        validate_run_controls(&case.wcsph)?;
        let d = case.derive()?;
        let map_mib = if case.wcsph.exact_wall_map {
            let shapes = case.wall_shapes()?;
            let mut total_bytes: u64 = 0;
            for (_, s) in &shapes {
                let (_, dims, _) = map_size(s, case.spacing_m, d.h_m)?;
                total_bytes += dims.iter().map(|&v| v as u64).product::<u64>() * FIELDS as u64 * 4;
            }
            total_bytes as f64 / 1048576.0
        } else {
            0.0
        };
        cases_out.push(json!({
            "name": name,
            "spacing_m": case.spacing_m,
            "dt_s": d.dt_s,
            "steps": d.steps,
            "end_time_s": case.wcsph.end_time_s,
            "exact_wall_map": case.wcsph.exact_wall_map,
            "density_reset_two_sided": case.wcsph.density_reset_two_sided,
            "density_reset_interval_steps": case.wcsph.density_reset_interval_steps,
            "map_mib": map_mib,
        }));
    }
    let case2 = read_scene(dir.join("splash_2mm_sym_1s.json").to_str().unwrap())?;
    let mut ckpts = Vec::new();
    for (label, sp) in [("low_025s", low_state_path), ("high_095s", high_state_path)] {
        let ss = SavedState::open(Path::new(sp))?;
        ss.check(&case2, true)?;
        ckpts.push(json!({
            "label": label,
            "path_name": Path::new(sp).file_name().unwrap().to_str().unwrap(),
            "step": ss.header.step,
            "dt_s": ss.dt_s(),
            "time_s": ss.header.step as f64 * ss.dt_s(),
            "check_ok": true,
        }));
    }
    println!("{}", serde_json::to_string_pretty(&json!({"cases": cases_out, "checkpoints": ckpts}))?);
    Ok(())
}

fn fluid_ksum_host(pos: &[[f64; 3]], nf: usize, h: f64, sigma0: f64, wall_weight: f64) -> (Vec<f64>, Vec<f64>) {
    use std::collections::HashMap;
    let inv_cell = 1.0 / (2.0 * h);
    let mut grid: HashMap<(i32, i32, i32), Vec<usize>> = HashMap::new();
    for (idx, p) in pos.iter().enumerate() {
        let key = ((p[0] * inv_cell).floor() as i32, (p[1] * inv_cell).floor() as i32, (p[2] * inv_cell).floor() as i32);
        grid.entry(key).or_default().push(idx);
    }
    let r2_max = 4.0 * h * h;
    let w0 = wendland(0.0, h);
    let mut sf = vec![0.0f64; nf];
    let mut sw = vec![0.0f64; nf];
    for i in 0..nf {
        let pi = pos[i];
        let cx = (pi[0] * inv_cell).floor() as i32;
        let cy = (pi[1] * inv_cell).floor() as i32;
        let cz = (pi[2] * inv_cell).floor() as i32;
        let mut fsum = w0;
        let mut wsum = 0.0;
        for dx in -1..=1 {
            for dy in -1..=1 {
                for dz in -1..=1 {
                    if let Some(cell) = grid.get(&(cx + dx, cy + dy, cz + dz)) {
                        for &j in cell {
                            if j == i { continue; }
                            let pj = pos[j];
                            let d2 = (pj[0] - pi[0]).powi(2) + (pj[1] - pi[1]).powi(2) + (pj[2] - pi[2]).powi(2);
                            if d2 < r2_max {
                                let w = wendland(d2.sqrt(), h);
                                if j < nf { fsum += w; } else { wsum += w; }
                            }
                        }
                    }
                }
            }
        }
        sf[i] = fsum / sigma0;
        sw[i] = wall_weight * wsum / sigma0;
    }
    (sf, sw)
}

fn audit_reset(a: &[String]) -> R<()> {
    if std::env::var("CUDA_VISIBLE_DEVICES").map(|v| v.is_empty()).unwrap_or(true) {
        return Err("refusing to run on GPU: CUDA_VISIBLE_DEVICES is unset".into());
    }
    let out = Path::new(&a[1]);
    std::fs::create_dir_all(out)?;
    let case = read_scene(&a[0])?;
    let steps_str = a.get(2).map(String::as_str).unwrap_or("0,20,40,60");
    let target_steps: Vec<u64> = steps_str.split(',').map(|s| s.parse::<u64>()).collect::<Result<_, _>>()?;
    let max_step = *target_steps.iter().max().unwrap_or(&0);
    case.validate()?;

    let gpu = Gpu::new(0)?;
    let (mut solver, _, d) = build_solver(&gpu, &case)?;
    let shapes = case.wall_shapes()?;
    let maps: Vec<(u32, WallShape, WallMap)> = shapes
        .into_iter()
        .map(|(g, s)| {
            let m = WallMap::build(g, s.clone(), case.spacing_m, d.h_m).map_err(|e| -> Box<dyn std::error::Error> { e.into() })?;
            Ok((g, s, m))
        })
        .collect::<R<Vec<_>>>()?;
    let motions = case.motions();
    let dp = case.spacing_m;
    let rho0 = case.density_kg_m3;
    let mass = d.particle_mass_kg;
    let sigma0 = lattice_number_density((mass / rho0).cbrt(), d.h_m);
    let wall_weight = d.wall_volume_m3 * rho0 / mass;
    let wall_ksum_weight = rho0 / mass / sigma0;
    let nf = solver.n_fluid as usize;
    let use_map = case.wcsph.exact_wall_map;

    let mut step_summaries = Vec::new();
    loop {
        let cur = solver.steps_done;
        if target_steps.contains(&cur) {
            let snap_before = solver.snapshot(&gpu)?;
            let rho_reset = solver.density_reset_preview(&gpu)?;
            let (s_fluid_vec, s_wp_vec) = fluid_ksum_host(&snap_before.pos, nf, d.h_m, sigma0, wall_weight);
            let t_s = solver.time_s;
            let mut f = std::io::BufWriter::new(std::fs::File::create(out.join(format!("audit_step_{cur:03}.csv")))?);
            writeln!(f, "id,x,y,z,ksum,rho_before,rho_reset,p_before_pa,p_reset_pa,in_band,d_housing_dp,d_disk_dp,d_tank_dp,s_housing,s_disk,s_tank,s_fluid")?;
            let mut n_below_1 = 0u64;
            let mut n_in_band_below_1 = 0u64;
            let mut n_unclamped_neg = 0u64;
            let mut n_pos_gt_100pa = 0u64;
            let mut n_neg_lt_m100pa = 0u64;
            let mut min_p_reset = f64::INFINITY;
            let mut max_p_reset = f64::NEG_INFINITY;
            let mut min_ksum = f64::INFINITY;
            let mut max_ksum = f64::NEG_INFINITY;
            let mut n_overlap = 0u64;

            for i in 0..nf {
                let p = snap_before.pos[i];
                let mut d_g = [999.0f64; 3];
                let mut s_g = [0.0f64; 3];
                for (g, sh, mp) in &maps {
                    let gi = (*g as usize).min(2);
                    let pr_rest = if *g >= 1 && (*g as usize - 1) < motions.len() {
                        let m = &motions[*g as usize - 1];
                        to_rest(p, m.origin_m, m.rotation_matrix(t_s))
                    } else {
                        p
                    };
                    d_g[gi] = sh.signed_distance(pr_rest) / dp;
                    if use_map {
                        s_g[gi] = mp.read(pr_rest).s * wall_ksum_weight;
                    }
                }
                let s_fluid = s_fluid_vec[i];
                let ks = if use_map {
                    s_fluid + s_g[0] + s_g[1] + s_g[2]
                } else {
                    s_fluid + s_wp_vec[i]
                };
                let rb = snap_before.rho[i];
                let rr = rho_reset[i];
                let pb = solver.pressure(rb);
                let pr = solver.pressure(rr);
                let in_band: i32 = if ks < 1.0 - 1e-6 {
                    n_below_1 += 1;
                    if (rr - rho0).abs() < 1e-6 { n_in_band_below_1 += 1; 1 } else { n_unclamped_neg += 1; 0 }
                } else {
                    -1
                };
                if pr > 100.0 { n_pos_gt_100pa += 1; }
                if pr < -100.0 { n_neg_lt_m100pa += 1; }
                if pr < min_p_reset { min_p_reset = pr; }
                if pr > max_p_reset { max_p_reset = pr; }
                if ks < min_ksum { min_ksum = ks; }
                if ks > max_ksum { max_ksum = ks; }

                let n_near_maps = s_g.iter().filter(|&&v| v > 1e-9).count();
                if n_near_maps >= 2 { n_overlap += 1; }
                writeln!(f, "{},{:.6e},{:.6e},{:.6e},{:.9e},{:.9e},{:.9e},{:.3e},{:.3e},{},{:.5e},{:.5e},{:.5e},{:.9e},{:.9e},{:.9e},{:.9e}",
                    i, p[0], p[1], p[2], ks, rb, rr, pb, pr, in_band, d_g[0], d_g[1], d_g[2], s_g[0], s_g[1], s_g[2], s_fluid)?;
            }
            f.flush()?;
            step_summaries.push(json!({
                "step": cur,
                "t_s": t_s,
                "n_fluid": nf,
                "ksum_min": min_ksum,
                "ksum_max": max_ksum,
                "p_reset_min_pa": min_p_reset,
                "p_reset_max_pa": max_p_reset,
                "n_ksum_below_1": n_below_1,
                "n_in_band_below_1": n_in_band_below_1,
                "n_unclamped_neg": n_unclamped_neg,
                "n_p_reset_gt_100pa": n_pos_gt_100pa,
                "n_p_reset_lt_m100pa": n_neg_lt_m100pa,
                "n_near_2plus_maps": n_overlap,
            }));
        }
        if cur >= max_step { break; }
        solver.step(&gpu)?;
    }
    let rec = json!({
        "case_path": a[0],
        "device": gpu.device_name(),
        "rho0": rho0,
        "c0_m_s": case.sound_speed_m_s,
        "dp_m": dp,
        "h_m": d.h_m,
        "sigma0": sigma0,
        "dp3_times_sigma0": dp.powi(3) * sigma0,
        "wall_ksum_weight": wall_ksum_weight,
        "exact_wall_map": case.wcsph.exact_wall_map,
        "steps": step_summaries,
    });
    Ok(std::fs::write(out.join("audit_summary.json"), serde_json::to_string_pretty(&rec)? + "\n")?)
}

fn run_splash(a: &[String]) -> R<()> {
    if std::env::var("CUDA_VISIBLE_DEVICES").map(|v| v.is_empty()).unwrap_or(true) {
        return Err("refusing to run on GPU: CUDA_VISIBLE_DEVICES is unset".into());
    }
    let out = Path::new(&a[1]);
    std::fs::create_dir_all(out)?;
    let mut case = read_scene(&a[0])?;
    if let Some(e) = a.get(3) { case.wcsph.end_time_s = e.parse()?; }
    let states: u64 = a.get(4).map_or(Ok(30), |x| x.parse())?;
    case.validate()?;
    let circ_opt = case.circulation.clone();
    let gpu = Gpu::new(0)?;
    let free0 = gpu.ctx.mem_get_info()?.0;
    let mut mem_min = free0;
    let (mut solver, _, d) = build_solver(&gpu, &case)?;
    mem_min = mem_min.min(gpu.ctx.mem_get_info()?.0);
    let mut saver = Saver::new(&out.join("full.json"), 0.15, None)?;
    let t0 = std::time::Instant::now();
    frame(&gpu, &solver, out, "frame_0")?;
    state(&gpu, &solver, out, 0)?;
    let mut flow = Vec::new();
    if let Some(c) = &circ_opt { flow.push(circulate(&gpu, c, &mut solver)?); }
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
        if let Some(c) = &circ_opt {
            if k % c.readback_interval_steps as u64 == 0 || k == d.steps {
                flow.push(circulate(&gpu, c, &mut solver)?);
            }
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
    let l = if solver.pool.is_some() { Some(solver.ledger(&gpu)?) } else { None };
    let ledger_ok = l.as_ref().map_or(true, |x| x.max_abs_residual == 0 && x.steps_checked == solver.steps_done);
    let excluded = match solver.pool.as_ref() {
        Some(pool) => pool.excluded_rows(&gpu)?,
        None => vec![],
    };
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
        "ledger_closes_every_step": ledger_ok,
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
    Ok(std::fs::write(out.join("record.json"), serde_json::to_string_pretty(&rec)? + "\n")?)
}

fn classify_tank(p: [f64; 3], dp: f64) -> &'static str {
    // collector_tank box: x in [0.264, 0.344], y in [0.000, 0.266], z in [0.020, 0.084]
    // window on x = 0.264 face: y in [0.1584, 0.2534], z in [0.032, 0.072]
    let (x, y, z) = (p[0], p[1], p[2]);
    let (x0, x1) = (0.264, 0.344);
    let (z0, z1) = (0.020, 0.084);
    let (wy0, wy1) = (0.1584, 0.2534);
    let (wz0, wz1) = (0.032, 0.072);
    let band = 2.0 * dp;
    let dx0 = (x - x0).abs();
    let dx1 = (x - x1).abs();
    let dz0 = (z - z0).abs();
    let dz1 = (z - z1).abs();

    // Check window opening & lip on x = 0.264 face first
    if dx0 <= band && y >= wy0 - band && y <= wy1 + band && z >= wz0 - band && z <= wz1 + band {
        let in_y = y >= wy0 + 0.5 * dp && y <= wy1 - 0.5 * dp;
        let in_z = z >= wz0 + 0.5 * dp && z <= wz1 - 0.5 * dp;
        if in_y && in_z { return "window_mouth"; }
        return "window_lip";
    }
    // Check strictly inside tank box
    if x > x0 + band && x < x1 - band && z > z0 + band && z < z1 - band {
        return "tank_interior";
    }
    // Check vertical box edges (corner between x-face and z-face)
    let near_x = dx0 <= 1.5 * dp || dx1 <= 1.5 * dp;
    let near_z = dz0 <= 1.5 * dp || dz1 <= 1.5 * dp;
    if near_x && near_z {
        return "edge_corner";
    }
    if y <= 1.5 * dp && (near_x || near_z) {
        return "floor_junction";
    }
    if dx0 <= dx1 && dx0 <= dz0 && dx0 <= dz1 {
        "front_jet_face"
    } else if dx1 <= dx0 && dx1 <= dz0 && dx1 <= dz1 {
        "back_return_face"
    } else if dz0 <= dz1 {
        "side_z_lo"
    } else {
        "side_z_hi"
    }
}

fn replay_tank(a: &[String]) -> R<()> {
    if std::env::var("CUDA_VISIBLE_DEVICES").map(|v| v.is_empty()).unwrap_or(true) {
        return Err("refusing to run on GPU: CUDA_VISIBLE_DEVICES is unset".into());
    }
    let case = read_scene(&a[0])?;
    let ss_path = Path::new(&a[1]);
    let out = Path::new(&a[2]);
    std::fs::create_dir_all(out)?;
    let n_steps: usize = a.get(3).map_or(Ok(1470), |s| s.parse())?;
    let detail_steps: usize = a.get(4).map_or(Ok(200), |s| s.parse())?;
    let circ = case.circulation.clone().ok_or("no circulation block")?;

    let gpu = Gpu::new(0)?;
    let (mut solver, _, d) = build_solver(&gpu, &case)?;
    let ss = SavedState::open(ss_path)?;
    ss.check(&case, true)?;
    ss.restore(&gpu, &mut solver)?;

    let shapes = case.wall_shapes()?;
    let housing_shape = shapes.iter().find(|(g, _)| *g == 0).ok_or("no housing")?.1.clone();
    let disk_shape = shapes.iter().find(|(g, _)| *g == 1).ok_or("no disk")?.1.clone();
    let tank_shape = shapes.iter().find(|(g, _)| *g == 2).ok_or("no collector_tank")?.1.clone();
    let tank_map = WallMap::build(2, tank_shape.clone(), case.spacing_m, d.h_m)?;
    let motion = case.motions()[0].clone();
    let dp = case.spacing_m;
    let dt = d.dt_s;
    let ng = 1 + case.bodies.len();
    let touched_offset = 9 * ng;
    let nf = solver.n_fluid as usize;

    let mut f_detail = std::io::BufWriter::new(std::fs::File::create(out.join("tank_crossings_detail.csv"))?);
    writeln!(f_detail, "step,t_s,idx,region,x,y,z,p0_pa,d_exact0_dp,d_map0_dp,vn0_m_s,vn_kick_m_s,dv_in_dp,ds_in_dp,dmap_pred_dp,moved_dp,nx_out,ny_out,nz_out")?;
    let mut f_all = std::io::BufWriter::new(std::fs::File::create(out.join("tank_crossings_all.csv"))?);
    writeln!(f_all, "step,t_s,idx,region,x,y,z,p0_pa,d_exact0_dp,d_map0_dp,vn0_m_s,moved_dp,nx_out,ny_out,nz_out")?;

    let t_wall = std::time::Instant::now();
    let mut total_tank_events: u64 = 0;
    let mut total_disk_events: u64 = 0;
    let mut total_housing_events: u64 = 0;
    let mut detail_tank_events: u64 = 0;
    let gt_start = solver.guard_totals(&gpu)?.ok_or("no guard")?;

    for s_idx in 0..n_steps {
        let t0 = solver.time_s;
        let r0 = motion.rotation_matrix(t0);
        let o = motion.origin_m;

        let snap0 = solver.snapshot(&gpu)?;
        let gs0 = solver.guard_state(&gpu)?.ok_or("no guard")?;
        let (acc0, shift0) = if s_idx < detail_steps {
            let acc = solver.rates_preview(&gpu)?;
            let sh = solver.shift_preview(&gpu)?;
            (Some(acc), Some(sh))
        } else {
            (None, None)
        };

        solver.step(&gpu)?;
        if solver.steps_done % circ.readback_interval_steps as u64 == 0 {
            let _ = circulate(&gpu, &circ, &mut solver)?;
        }
        let snap1 = solver.snapshot(&gpu)?;
        let gs1 = solver.guard_state(&gpu)?.ok_or("no guard")?;

        for i in 0..nf {
            let dtouch = (gs1[touched_offset + i] - gs0[touched_offset + i]).round() as i64;
            if dtouch <= 0 { continue; }
            let p0 = snap0.pos[i];
            let p1 = snap1.pos[i];
            let d_h = housing_shape.signed_distance(p0);
            let d_d = disk_shape.signed_distance(to_rest(p0, o, r0));
            let d_t = tank_shape.signed_distance(p0);
            // Attribute to nearest body
            if d_t <= d_d && d_t <= d_h && d_t <= 2.5 * dp {
                total_tank_events += dtouch as u64;
                let (d_m0, sl0) = tank_map.distance(p0);
                let sl_n = norm(sl0).max(1e-12);
                let n_out = [sl0[0] / sl_n, sl0[1] / sl_n, sl0[2] / sl_n];
                let n_in = [-n_out[0], -n_out[1], -n_out[2]];
                let v0 = snap0.vel[i];
                let vn0 = dot(v0, n_in);
                let press0 = solver.pressure(snap0.rho[i]);
                let region = classify_tank(p0, dp);
                let moved = norm([p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]]) / dp;
                writeln!(f_all, "{},{:.7e},{},{},{:.6e},{:.6e},{:.6e},{:.3e},{:.5e},{:.5e},{:.5e},{:.5e},{:.4e},{:.4e},{:.4e}",
                    solver.steps_done, t0, i, region, p0[0], p0[1], p0[2], press0, d_t / dp, d_m0, vn0, moved, n_out[0], n_out[1], n_out[2])?;

                if let (Some(acc), Some(sh)) = (&acc0, &shift0) {
                    detail_tank_events += 1;
                    let a_i = acc[i];
                    let v_kick = [v0[0] + a_i[0] * dt, v0[1] + a_i[1] * dt, v0[2] + a_i[2] * dt];
                    let vn_kick = dot(v_kick, n_in);
                    let dv_in = vn_kick * dt / dp;
                    let sh_i = sh[i];
                    let ds_in = dot(sh_i, n_in) / dp;
                    let p_pred = [p0[0] + v_kick[0] * dt + sh_i[0], p0[1] + v_kick[1] * dt + sh_i[1], p0[2] + v_kick[2] * dt + sh_i[2]];
                    let (d_pred, _) = tank_map.distance(p_pred);
                    writeln!(f_detail, "{},{:.7e},{},{},{:.6e},{:.6e},{:.6e},{:.3e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.4e},{:.4e},{:.4e}",
                        solver.steps_done, t0, i, region, p0[0], p0[1], p0[2], press0, d_t / dp, d_m0, vn0, vn_kick, dv_in, ds_in, d_pred, moved, n_out[0], n_out[1], n_out[2])?;
                }
            } else if d_d <= d_h {
                total_disk_events += dtouch as u64;
            } else {
                total_housing_events += dtouch as u64;
            }
        }
    }
    f_detail.flush()?;
    f_all.flush()?;
    let gt_end = solver.guard_totals(&gpu)?.ok_or("no guard")?;
    let du_by_group: Vec<u64> = gt_end.iter().zip(&gt_start).map(|(e, s)| e.uses - s.uses).collect();
    let rec = json!({
        "start_step": ss.header.step,
        "steps_run": n_steps,
        "detail_steps": detail_steps,
        "dt_s": dt,
        "start_time_s": ss.header.step as f64 * dt,
        "end_time_s": solver.time_s,
        "guard_uses_delta_by_group": du_by_group,
        "logged_tank_events": total_tank_events,
        "logged_disk_events": total_disk_events,
        "logged_housing_events": total_housing_events,
        "logged_detail_tank_events": detail_tank_events,
        "elapsed_s": t_wall.elapsed().as_secs_f64(),
        "device": gpu.device_name(),
    });
    Ok(std::fs::write(out.join("replay_record.json"), serde_json::to_string_pretty(&rec)? + "\n")?)
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    match a.get(1).map(String::as_str) {
        Some("check") if a.len() == 5 => check(&a[2], &a[3], &a[4]),
        Some("audit_reset") if (4..=5).contains(&a.len()) => audit_reset(&a[2..]),
        Some("run") if (5..=7).contains(&a.len()) => run_splash(&a[2..]),
        Some("replay_tank") if (5..=7).contains(&a.len()) => replay_tank(&a[2..]),
        _ => Err("usage: m1102-watch check|audit_reset|run|replay_tank ...".into()),
    }
}
'''

(out / "main.rs").write_text(MAIN_RS)
(out / "Cargo.toml").write_text(f'''[package]
name = "m1102-watch"
version = "0.0.0"
edition = "2021"
publish = false

[[bin]]
name = "m1102-watch"
path = "main.rs"

[dependencies]
particlesimulation = {{ path = "{root}/crates/particlesimulation" }}
serde_json = "1"

[workspace]
''')
(out / "Cargo.lock").write_text((root / "validation/runs/M1-068/watch/Cargo.lock").read_text().replace("m1068-watch", "m1102-watch"))
