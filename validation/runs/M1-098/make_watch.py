#!/usr/bin/env python3
"""Local diagnostic & ablation watch tool generator for M1-098 (unmodified library). LLM-built.

Usage: python3 make_watch.py OUT_DIR && (cd OUT_DIR && cargo build --release)
Subcommands of m1098-watch:
  check <cases_dir> <m1097_full_state.bin>                 # host-only premise check
  run <case.json> <out_dir> <rev> [end_s] [states=15]      # 4 mm splash ablation runner (M1-097 layout)
  replay2mm <case.json> <full_state.bin> <out_dir> [steps=735] [detail_steps=150]
  jetdiag <jet_case.json> <out_dir> [detail_from_s=0.040] [detail_every=5]"""
import pathlib, sys

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

MAIN_RS = r'''//! M1-098 (LLM-built): host premise check, 4 mm splash ablation runner, 2 mm replay crossing-budget tracer, and jet crossing-budget tracer.
//! Uses the unmodified library crate (zero changes under crates/, kernels/, Cargo.toml, Cargo.lock).
use particlesimulation::dam_break::{build_solver as build_jet, DamBreakCase};
use particlesimulation::saved_state::{SavedState, Saver};
use particlesimulation::scene::{build_solver, circulate, SceneCase};
use particlesimulation::wall_map::{map_size, WallMap, WallShape, FIELDS};
use particlesimulation::wcsph::{validate_run_controls, Solver};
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

fn check(cases_dir: &str, full_state_path: &str) -> R<()> {
    let dir = Path::new(cases_dir);
    let names = [
        "A1_tangent_shift",
        "A2_no_wall_suction",
        "A3_tangent_plus_no_suction",
        "A4_no_shifting",
        "A5_unlimited_riemann",
        "both_2mm",
    ];
    let mut cases_out = Vec::new();
    for name in names {
        let p = dir.join(format!("{name}.json"));
        let case = read_scene(p.to_str().unwrap())?;
        case.validate()?;
        validate_run_controls(&case.wcsph)?;
        let d = case.derive()?;
        let shapes = case.wall_shapes()?;
        let mut total_bytes: u64 = 0;
        for (_, s) in &shapes {
            let (_, dims, _) = map_size(s, case.spacing_m, d.h_m)?;
            total_bytes += dims.iter().map(|&v| v as u64).product::<u64>() * FIELDS as u64 * 4;
        }
        cases_out.push(json!({
            "name": name,
            "spacing_m": case.spacing_m,
            "dt_s": d.dt_s,
            "steps": d.steps,
            "end_time_s": case.wcsph.end_time_s,
            "map_mib": total_bytes as f64 / 1048576.0,
            "particle_shifting": case.wcsph.particle_shifting,
            "shift_tangent_at_walls": case.wcsph.shift_tangent_at_walls,
            "wall_pressure_non_negative": case.wcsph.wall_pressure_non_negative,
            "riemann_dissipation_limiter": case.wcsph.riemann_dissipation_limiter,
        }));
    }
    let case2 = read_scene(dir.join("both_2mm.json").to_str().unwrap())?;
    let ss = SavedState::open(Path::new(full_state_path))?;
    ss.check(&case2, true)?;
    let jet_j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(dir.join("jet_diag_160ms.json"))?)?;
    let jet_case: DamBreakCase = serde_json::from_value(jet_j["dam_break"].clone())?;
    validate_run_controls(&jet_case.wcsph)?;
    let out = json!({
        "cases": cases_out,
        "saved_state": {
            "path_name": Path::new(full_state_path).file_name().unwrap().to_str().unwrap(),
            "step": ss.header.step,
            "dt_s": ss.dt_s(),
            "time_s": ss.header.step as f64 * ss.dt_s(),
            "end_time_s": ss.end_time_s(),
            "check_ok": true,
        },
        "jet_diag_ok": true,
        "jet_end_time_s": jet_case.wcsph.end_time_s,
    });
    println!("{}", serde_json::to_string_pretty(&out)?);
    Ok(())
}

fn run_splash(a: &[String]) -> R<()> {
    if std::env::var("CUDA_VISIBLE_DEVICES").map(|v| v.is_empty()).unwrap_or(true) {
        return Err("refusing to run on GPU: CUDA_VISIBLE_DEVICES is unset".into());
    }
    let out = Path::new(&a[1]);
    std::fs::create_dir_all(out)?;
    let mut case = read_scene(&a[0])?;
    if let Some(e) = a.get(3) { case.wcsph.end_time_s = e.parse()?; }
    let states: u64 = a.get(4).map_or(Ok(15), |x| x.parse())?;
    case.validate()?;
    let c = case.circulation.clone().ok_or("no circulation block")?;
    let gpu = Gpu::new(0)?;
    let free0 = gpu.ctx.mem_get_info()?.0;
    let mut mem_min = free0;
    let (mut solver, _, d) = build_solver(&gpu, &case)?;
    mem_min = mem_min.min(gpu.ctx.mem_get_info()?.0);
    let mut saver = Saver::new(&out.join("full.json"), 0.15, None)?;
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

fn to_rest(p: [f64; 3], o: [f64; 3], r: [[f64; 3]; 3]) -> [f64; 3] {
    let a = [p[0] - o[0], p[1] - o[1], p[2] - o[2]];
    [
        o[0] + r[0][0] * a[0] + r[1][0] * a[1] + r[2][0] * a[2],
        o[1] + r[0][1] * a[0] + r[1][1] * a[1] + r[2][1] * a[2],
        o[2] + r[0][2] * a[0] + r[1][2] * a[1] + r[2][2] * a[2],
    ]
}

fn rot_vec(r: [[f64; 3]; 3], v: [f64; 3]) -> [f64; 3] {
    [
        r[0][0] * v[0] + r[0][1] * v[1] + r[0][2] * v[2],
        r[1][0] * v[0] + r[1][1] * v[1] + r[1][2] * v[2],
        r[2][0] * v[0] + r[2][1] * v[1] + r[2][2] * v[2],
    ]
}

fn classify_disk(p: [f64; 3], c: [f64; 3], rad: f64, half_len: f64, dp: f64) -> &'static str {
    let r = (p[0] - c[0]).hypot(p[1] - c[1]);
    let dz = (p[2] - c[2]).abs();
    let s_rim = (r - rad).abs();
    let s_face = (dz - half_len).abs();
    if s_rim <= dp && s_face <= dp {
        "edge"
    } else if r < 0.02 {
        "hub_other"
    } else if s_rim <= s_face {
        "rim"
    } else {
        "face"
    }
}

fn replay2mm(a: &[String]) -> R<()> {
    if std::env::var("CUDA_VISIBLE_DEVICES").map(|v| v.is_empty()).unwrap_or(true) {
        return Err("refusing to run on GPU: CUDA_VISIBLE_DEVICES is unset".into());
    }
    let case = read_scene(&a[0])?;
    let ss_path = Path::new(&a[1]);
    let out = Path::new(&a[2]);
    std::fs::create_dir_all(out)?;
    let n_steps: usize = a.get(3).map_or(Ok(735), |s| s.parse())?;
    let detail_steps: usize = a.get(4).map_or(Ok(150), |s| s.parse())?;

    let gpu = Gpu::new(0)?;
    let (mut solver, _, d) = build_solver(&gpu, &case)?;
    let ss = SavedState::open(ss_path)?;
    ss.check(&case, true)?;
    ss.restore(&gpu, &mut solver)?;

    let shapes = case.wall_shapes()?;
    let disk_shape = shapes.iter().find(|(g, _)| *g == 1).ok_or("no disk shape")?.1.clone();
    let (c_disk, rad, half_len) = match disk_shape {
        WallShape::Cylinder { centre, radius, half_length } => (centre, radius, half_length),
        _ => return Err("disk is not cylinder".into()),
    };
    let disk_map = WallMap::build(1, disk_shape.clone(), case.spacing_m, d.h_m)?;
    let motion = case.motions()[0].clone();
    let dp = case.spacing_m;
    let dt = d.dt_s;
    let ng = 1 + case.bodies.len();
    let touched_offset = 9 * ng;
    let nf = solver.n_fluid as usize;

    let mut f_detail = std::io::BufWriter::new(std::fs::File::create(out.join("crossings_detail.csv"))?);
    writeln!(f_detail, "step,t_s,idx,region,r_m,dz_m,theta_rad,p0_pa,d_exact0_dp,d_map0_dp,vn0_m_s,vn_kick_m_s,dv_in_dp,ds_in_dp,drot_in_dp,dmap_pred_dp,moved_dp")?;
    let mut f_all = std::io::BufWriter::new(std::fs::File::create(out.join("crossings_all.csv"))?);
    writeln!(f_all, "step,t_s,idx,region,r_m,dz_m,theta_rad,p0_pa,d_exact0_dp,d_map0_dp,vn0_m_s,moved_dp")?;

    let t_wall = std::time::Instant::now();
    let mut total_disk_events: u64 = 0;
    let mut total_other_events: u64 = 0;
    let mut detail_disk_events: u64 = 0;
    let gt_start = solver.guard_totals(&gpu)?.ok_or("no guard")?;

    for s_idx in 0..n_steps {
        let t0 = solver.time_s;
        let t1 = (solver.steps_done + 1) as f64 * dt;
        let r0 = motion.rotation_matrix(t0);
        let r1 = motion.rotation_matrix(t1);
        let o = motion.origin_m;
        let w0 = motion.angular_velocity(t0);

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
        let snap1 = solver.snapshot(&gpu)?;
        let gs1 = solver.guard_state(&gpu)?.ok_or("no guard")?;

        for i in 0..nf {
            let dtouch = (gs1[touched_offset + i] - gs0[touched_offset + i]).round() as i64;
            if dtouch <= 0 { continue; }
            let p0 = snap0.pos[i];
            let p1 = snap1.pos[i];
            let pr0 = to_rest(p0, o, r0);
            let d_ex0 = disk_shape.signed_distance(pr0);
            if d_ex0 > 2.0 * dp {
                total_other_events += dtouch as u64;
                continue;
            }
            total_disk_events += dtouch as u64;
            let (d_m0, sl0) = disk_map.distance(pr0);
            let sl_n = norm(sl0).max(1e-12);
            let n_out = rot_vec(r0, [sl0[0] / sl_n, sl0[1] / sl_n, sl0[2] / sl_n]);
            let n_in = [-n_out[0], -n_out[1], -n_out[2]];
            let rel_o = [p0[0] - o[0], p0[1] - o[1], p0[2] - o[2]];
            let vw = [w0[1] * rel_o[2] - w0[2] * rel_o[1], w0[2] * rel_o[0] - w0[0] * rel_o[2], w0[0] * rel_o[1] - w0[1] * rel_o[0]];
            let v0 = snap0.vel[i];
            let vn0 = dot([v0[0] - vw[0], v0[1] - vw[1], v0[2] - vw[2]], n_in);
            let press0 = solver.pressure(snap0.rho[i]);
            let region = classify_disk(p0, c_disk, rad, half_len, dp);
            let r_cyl = (p0[0] - c_disk[0]).hypot(p0[1] - c_disk[1]);
            let dz_cyl = (p0[2] - c_disk[2]).abs();
            let theta = (p0[1] - c_disk[1]).atan2(p0[0] - c_disk[0]);
            let moved = norm([p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]]) / dp;

            writeln!(f_all, "{},{:.7e},{},{},{:.6e},{:.6e},{:.4e},{:.3e},{:.5e},{:.5e},{:.5e},{:.5e}",
                solver.steps_done, t0, i, region, r_cyl, dz_cyl, theta, press0, d_ex0 / dp, d_m0, vn0, moved)?;

            if let (Some(acc), Some(sh)) = (&acc0, &shift0) {
                detail_disk_events += 1;
                let a_i = acc[i];
                let v_kick = [v0[0] + a_i[0] * dt, v0[1] + a_i[1] * dt, v0[2] + a_i[2] * dt];
                let vn_kick = dot([v_kick[0] - vw[0], v_kick[1] - vw[1], v_kick[2] - vw[2]], n_in);
                let dv_in = vn_kick * dt / dp;
                let sh_i = sh[i];
                let ds_in = dot(sh_i, n_in) / dp;
                let pr0_t1 = to_rest(p0, o, r1);
                let (d_m0_t1, _) = disk_map.distance(pr0_t1);
                let drot_in = d_m0 - d_m0_t1;
                let p_pred = [p0[0] + v_kick[0] * dt + sh_i[0], p0[1] + v_kick[1] * dt + sh_i[1], p0[2] + v_kick[2] * dt + sh_i[2]];
                let (d_pred, _) = disk_map.distance(to_rest(p_pred, o, r1));
                writeln!(f_detail, "{},{:.7e},{},{},{:.6e},{:.6e},{:.4e},{:.3e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e}",
                    solver.steps_done, t0, i, region, r_cyl, dz_cyl, theta, press0, d_ex0 / dp, d_m0, vn0, vn_kick, dv_in, ds_in, drot_in, d_pred, moved)?;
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
        "logged_disk_events": total_disk_events,
        "logged_other_events": total_other_events,
        "logged_detail_disk_events": detail_disk_events,
        "elapsed_s": t_wall.elapsed().as_secs_f64(),
        "device": gpu.device_name(),
    });
    Ok(std::fs::write(out.join("replay_record.json"), serde_json::to_string_pretty(&rec)? + "\n")?)
}

fn jetdiag(a: &[String]) -> R<()> {
    if std::env::var("CUDA_VISIBLE_DEVICES").map(|v| v.is_empty()).unwrap_or(true) {
        return Err("refusing to run on GPU: CUDA_VISIBLE_DEVICES is unset".into());
    }
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&a[0])?)?;
    let case: DamBreakCase = serde_json::from_value(j["dam_break"].clone())?;
    let out = Path::new(&a[1]);
    std::fs::create_dir_all(out)?;
    let detail_from_s: f64 = a.get(2).map_or(Ok(0.040), |s| s.parse())?;
    let detail_every: u64 = a.get(3).map_or(Ok(5), |s| s.parse())?;

    let gpu = Gpu::new(0)?;
    let (mut solver, _, d) = build_jet(&gpu, &case)?;
    let lx = case.tank_size_m[0];
    let y_mid = 0.5 * case.tank_size_m[1];
    let dp = case.spacing_m;
    let dt = d.dt_s;
    let nf = solver.n_fluid as usize;
    let touched_offset = 9; // 1 wall group (group 0 = stationary tank/plate)

    let mut f_detail = std::io::BufWriter::new(std::fs::File::create(out.join("jet_crossings_detail.csv"))?);
    writeln!(f_detail, "step,t_s,idx,y_rel_m,p0_pa,d0_dp,vx0_m_s,vx_kick_m_s,dv_in_dp,ds_in_dp,d_pred_dp")?;

    let t_wall = std::time::Instant::now();
    let mut logged = 0u64;
    let mut sampled_steps = 0u64;

    for k in 0..d.steps {
        let t0 = solver.time_s;
        let do_detail = t0 >= detail_from_s && (k % detail_every == 0);
        let (snap0, gs0, acc0, shift0) = if do_detail {
            sampled_steps += 1;
            let s0 = solver.snapshot(&gpu)?;
            let g0 = solver.guard_state(&gpu)?.ok_or("no guard")?;
            let a0 = solver.rates_preview(&gpu)?;
            let sh0 = solver.shift_preview(&gpu)?;
            (Some(s0), Some(g0), Some(a0), Some(sh0))
        } else {
            (None, None, None, None)
        };
        solver.step(&gpu)?;
        if let (Some(s0), Some(g0), Some(a0), Some(sh0)) = (snap0, gs0, acc0, shift0) {
            let g1 = solver.guard_state(&gpu)?.ok_or("no guard")?;
            for i in 0..nf {
                let dtouch = (g1[touched_offset + i] - g0[touched_offset + i]).round() as i64;
                if dtouch <= 0 { continue; }
                logged += 1;
                let p0 = s0.pos[i];
                let v0 = s0.vel[i];
                let d0 = (lx - p0[0]) / dp; // distance to plate at x = lx; inward normal is +x
                let vx_kick = v0[0] + a0[i][0] * dt;
                let dv_in = vx_kick * dt / dp;
                let ds_in = sh0[i][0] / dp;
                let d_pred = (lx - (p0[0] + vx_kick * dt + sh0[i][0])) / dp;
                let press0 = solver.pressure(s0.rho[i]);
                writeln!(f_detail, "{},{:.7e},{},{:.5e},{:.3e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e},{:.5e}",
                    solver.steps_done, t0, i, (p0[1] - y_mid).abs(), press0, d0, v0[0], vx_kick, dv_in, ds_in, d_pred)?;
            }
        }
    }
    f_detail.flush()?;
    let gr = solver.wall_map_guard_report(&gpu)?;
    let rec = json!({
        "steps": d.steps,
        "dt_s": dt,
        "end_time_s": solver.time_s,
        "detail_from_s": detail_from_s,
        "detail_every": detail_every,
        "sampled_steps": sampled_steps,
        "logged_events": logged,
        "wall_map_guard": gr,
        "elapsed_s": t_wall.elapsed().as_secs_f64(),
        "device": gpu.device_name(),
    });
    Ok(std::fs::write(out.join("jet_diag_record.json"), serde_json::to_string_pretty(&rec)? + "\n")?)
}

fn main() -> R<()> {
    let a: Vec<String> = std::env::args().collect();
    match a.get(1).map(String::as_str) {
        Some("check") if a.len() == 4 => check(&a[2], &a[3]),
        Some("run") if (5..=7).contains(&a.len()) => run_splash(&a[2..]),
        Some("replay2mm") if (5..=7).contains(&a.len()) => replay2mm(&a[2..]),
        Some("jetdiag") if (4..=6).contains(&a.len()) => jetdiag(&a[2..]),
        _ => Err("usage: m1098-watch check|run|replay2mm|jetdiag ...".into()),
    }
}
'''

(out / "main.rs").write_text(MAIN_RS)
(out / "Cargo.toml").write_text(f'''[package]
name = "m1098-watch"
version = "0.0.0"
edition = "2021"
publish = false

[[bin]]
name = "m1098-watch"
path = "main.rs"

[dependencies]
particlesimulation = {{ path = "{root}/crates/particlesimulation" }}
serde_json = "1"

[workspace]
''')
(out / "Cargo.lock").write_text((root / "validation/runs/M1-068/watch/Cargo.lock").read_text().replace("m1068-watch", "m1098-watch"))
