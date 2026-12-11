//! `particlesimulation run <case.json> [--out <record.json>] [--device <ordinal>] [--radius <m>] [--max-neighbours <n>]
//!  [--advance] [--end-time <s>] [--damping-time <s>] [--no-damping]`
//! A case file with a top-level `"couette"` block runs the rotating-cylinder Couette case (M1-002).
use particlesimulation::neighbours::{count_mismatches, oracle_neighbours, NeighbourSearch, ORACLE_MAX_PARTICLES, UPSTREAM};
use particlesimulation::*;
use particlesimulation::wcsph::{sample_pressure, Solver, WcsphParams};
use serde_json::json;
use std::{path::PathBuf, process::ExitCode};

const USAGE: &str = "usage: particlesimulation run <case.json> [--out <record.json>] [--device <ordinal>] [--radius <m>] [--max-neighbours <n>]\n  --radius defaults to 2 * spacing_m; --max-neighbours defaults to 128 (overflow is an error)
  WCSPH (M1-001): the run advances the liquid when the case has a \"wcsph\" block or --advance is given;
  --end-time overrides wcsph.end_time_s, --damping-time wcsph.damping_time_s, --no-damping switches relaxation off
  Couette (M1-002): a case with a \"couette\" block runs the rotating-cylinder case; --end-time and
  --average-from override wcsph.end_time_s and couette.average_from_s, --spacing overrides spacing_m";

fn run(args: &[String]) -> Result<(), Box<dyn std::error::Error>> {
    let mut it = args.iter();
    match it.next().map(String::as_str) {
        Some("run") => {}
        _ => return Err(USAGE.into()),
    }
    let case_path = PathBuf::from(it.next().ok_or(USAGE)?);
    let (mut out, mut device, mut radius, mut max_nb) = (None, 0usize, None, 128u32);
    let (mut advance, mut end_time, mut damping_time, mut no_damping) = (false, None, None, false);
    let (mut average_from, mut spacing) = (None, None);
    while let Some(a) = it.next() {
        match a.as_str() {
            "--out" => out = Some(PathBuf::from(it.next().ok_or(USAGE)?)),
            "--device" => device = it.next().ok_or(USAGE)?.parse()?,
            "--radius" => radius = Some(it.next().ok_or(USAGE)?.parse::<f64>()?),
            "--max-neighbours" => max_nb = it.next().ok_or(USAGE)?.parse()?,
            "--advance" => advance = true,
            "--end-time" => end_time = Some(it.next().ok_or(USAGE)?.parse::<f64>()?),
            "--damping-time" => damping_time = Some(it.next().ok_or(USAGE)?.parse::<f64>()?),
            "--no-damping" => no_damping = true,
            "--average-from" => average_from = Some(it.next().ok_or(USAGE)?.parse::<f64>()?),
            "--spacing" => spacing = Some(it.next().ok_or(USAGE)?.parse::<f64>()?),
            _ => return Err(format!("unknown argument {a}\n{USAGE}").into()),
        }
    }
    let text = std::fs::read_to_string(&case_path).map_err(|e| format!("cannot read {}: {e}", case_path.display()))?;
    let value: serde_json::Value = serde_json::from_str(&text).map_err(|e| format!("invalid case {}: {e}", case_path.display()))?;
    if let Some(c) = value.get("couette") {
        let mut case: couette::CouetteCase = serde_json::from_value(c.clone()).map_err(|e| format!("invalid couette case {}: {e}", case_path.display()))?;
        if let Some(t) = end_time { case.wcsph.end_time_s = t; }
        if let Some(t) = average_from { case.average_from_s = t; }
        if let Some(dp) = spacing { case.spacing_m = dp; }
        return run_couette(&case_path, case, out, device);
    }
    let case: TankCase = serde_json::from_str(&text).map_err(|e| format!("invalid case {}: {e}", case_path.display()))?;
    let plan = case.plan()?; // validation + allocation limit before any device work
    let gpu = Gpu::new(device)?;
    let mem_free_at_start = gpu.ctx.mem_get_info()?.0;
    let started = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_secs();
    let particles = gpu.fill(&plan, case.spacing_m)?;
    let positions = gpu.read_back(&particles)?;
    // Fixed-radius neighbour search on the same device-resident positions.
    let h = radius.unwrap_or(2.0 * case.spacing_m);
    let mut search = NeighbourSearch::new(&gpu, case.domain(), h, max_nb, plan.count)?;
    search.update(&gpu, &particles)?;
    // Lists are copied to the host only for bounded verification cases.
    let oracle = if positions.len() <= ORACLE_MAX_PARTICLES {
        let lists = search.read_lists(&gpu)?;
        json!({
            "method": "exhaustive host search, same f64 expression",
            "compared_particles": positions.len(),
            "mismatches": count_mismatches(&lists, &oracle_neighbours(&positions, h)),
            "total_pairs_directed": lists.iter().map(Vec::len).sum::<usize>(),
            "min_neighbours": lists.iter().map(Vec::len).min(),
            "max_neighbours_found": lists.iter().map(Vec::len).max(),
        })
    } else {
        json!({ "method": "skipped: above ORACLE_MAX_PARTICLES", "limit": ORACLE_MAX_PARTICLES, "mismatches": null })
    };
    let wcsph = if advance || case.wcsph.is_some() {
        let mut prm = case.wcsph.clone().unwrap_or_default();
        if let Some(t) = end_time { prm.end_time_s = t; }
        if let Some(t) = damping_time { prm.damping_time_s = t; }
        if no_damping { prm.damping_time_s = 0.0; }
        Some(advance_wcsph(&gpu, &case, &plan, prm, mem_free_at_start)?)
    } else {
        None
    };
    let mut record = json!({
        "schema": "particlesimulation.run_record.v1",
        "stage": "tank_fill+neighbours",
        "case_path": case_path.display().to_string(),
        "case": case,
        "lattice": plan,
        "particle_count": plan.count,
        "initial_mass_kg": case.mass_kg(&plan),
        "device": {
            "backend": "cuda", "ordinal": device, "name": gpu.device_name(), "pci_bus_id": gpu.pci_bus_id(),
            "cuda_visible_devices": std::env::var("CUDA_VISIBLE_DEVICES").ok(),
            "cuda_device_order": std::env::var("CUDA_DEVICE_ORDER").ok(),
        },
        "neighbours": {
            "upstream": UPSTREAM,
            "support_radius_m": h,
            "cutoff_convention": "j != i && ((dx*dx + dy*dy) + dz*dz) <= h*h in f64, no FMA (r <= h)",
            "identity": "index into the fill order; positions not reordered",
            "max_neighbours": max_nb,
            "grid_dims": search.grid_dims(),
            "oracle": oracle,
        },
        "code_revision": CODE_REVISION,
        "unix_time_s": started,
        "first_position_m": positions.first(),
        "last_position_m": positions.last(),
    });
    let failed = record["neighbours"]["oracle"]["mismatches"].as_u64().is_some_and(|m| m > 0);
    let mut wcsph_failed = None;
    if let Some(w) = wcsph {
        if !w["acceptance"]["pass"].as_bool().unwrap_or(false) { wcsph_failed = Some(w["acceptance"].to_string()); }
        record["schema"] = json!("particlesimulation.run_record.v2");
        record["stage"] = json!("tank_fill+neighbours+wcsph");
        record["wcsph"] = w;
    }
    let text = serde_json::to_string_pretty(&record)? + "\n";
    match out {
        Some(p) => {
            if let Some(d) = p.parent() { std::fs::create_dir_all(d)?; }
            std::fs::write(&p, &text)?;
            eprintln!("wrote run record {}", p.display());
        }
        None => print!("{text}"),
    }
    if failed {
        return Err("GPU neighbour sets differ from the host oracle (see run record)".into());
    }
    if let Some(a) = wcsph_failed {
        return Err(format!("WCSPH acceptance not met (record written): {a}").into());
    }
    Ok(())
}

fn run_couette(case_path: &std::path::Path, case: couette::CouetteCase, out: Option<PathBuf>, device: usize)
    -> Result<(), Box<dyn std::error::Error>> {
    case.validate()?; // before any device work
    let gpu = Gpu::new(device)?;
    let mem_free_at_start = gpu.ctx.mem_get_info()?.0;
    let started = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_secs();
    let result = couette::run(&gpu, &case, mem_free_at_start)?;
    let pass = result["acceptance"]["pass"].as_bool().unwrap_or(false);
    let acc = result["acceptance"].to_string();
    let record = json!({
        "schema": "particlesimulation.run_record.v3",
        "stage": "couette",
        "case_path": case_path.display().to_string(),
        "case": case,
        "particle_count": result["fluid_particles"].as_u64().unwrap_or(0) + result["wall_particles"].as_u64().unwrap_or(0),
        "device": {
            "backend": "cuda", "ordinal": device, "name": gpu.device_name(), "pci_bus_id": gpu.pci_bus_id(),
            "cuda_visible_devices": std::env::var("CUDA_VISIBLE_DEVICES").ok(),
            "cuda_device_order": std::env::var("CUDA_DEVICE_ORDER").ok(),
        },
        "code_revision": CODE_REVISION,
        "unix_time_s": started,
        "couette": result,
    });
    let text = serde_json::to_string_pretty(&record)? + "\n";
    match out {
        Some(p) => {
            if let Some(d) = p.parent() { std::fs::create_dir_all(d)?; }
            std::fs::write(&p, &text)?;
            eprintln!("wrote run record {}", p.display());
        }
        None => print!("{text}"),
    }
    eprintln!("couette acceptance: {acc}");
    if !pass { return Err(format!("Couette acceptance not met (record written): {acc}").into()); }
    Ok(())
}

/// Advance the liquid to the settled time and measure the hydrostatic acceptance quantities.
fn advance_wcsph(gpu: &Gpu, case: &TankCase, plan: &FillPlan, prm: WcsphParams, mem_free_at_start: usize)
    -> Result<serde_json::Value, Box<dyn std::error::Error>> {
    let mut solver = Solver::new(gpu, case, plan, prm.clone())?;
    let d = solver.d;
    let mem_free_after_alloc = gpu.ctx.mem_get_info()?.0;
    let initial_count = solver.n_fluid;
    let initial_mass = initial_count as f64 * d.particle_mass_kg;
    eprintln!("wcsph: {} fluid + {} wall particles, dt = {:.3e} s, {} steps to t = {} s; threshold max|u| <= {:.4e} m/s",
        solver.n_fluid, solver.particles.count - solver.n_fluid, d.dt_s, d.steps, prm.end_time_s, d.residual_velocity_threshold_m_s);
    let every = (d.steps / 200).max(1);
    let mut history = Vec::new();
    let mut min_free = mem_free_after_alloc;
    let wall = std::time::Instant::now();
    let mut umax = 0.0;
    for k in 1..=d.steps {
        umax = solver.step(gpu)?;
        if k % every == 0 || k == d.steps {
            history.push(json!([solver.time_s, umax]));
            min_free = min_free.min(gpu.ctx.mem_get_info()?.0);
        }
    }
    gpu.stream.synchronize()?;
    let wall_s = wall.elapsed().as_secs_f64();
    let snap = solver.snapshot(gpu)?;
    let p: Vec<f64> = snap.rho.iter().map(|&r| solver.pressure(r)).collect();
    let rho0 = case.density_kg_m3;
    let g = prm.gravity_m_s2;
    let (cx, cy) = (case.tank_length_x_m / 2.0, case.tank_width_y_m / 2.0);
    let inside = snap.pos.iter().filter(|x| x.iter().all(|v| v.is_finite())
        && x[0] >= 0.0 && x[0] <= case.tank_length_x_m && x[1] >= 0.0 && x[1] <= case.tank_width_y_m && x[2] >= 0.0).count();
    let final_count = snap.pos.iter().filter(|x| x.iter().all(|v| v.is_finite())).count();
    let final_mass = final_count as f64 * d.particle_mass_kg;
    let mut samples = Vec::new();
    let mut pressure_ok = true;
    for &f in &prm.sample_depth_fractions {
        let depth = f * d.depth_m;
        let want = rho0 * g * depth;
        let got = sample_pressure([cx, cy, d.depth_m - depth], &snap.pos, &p, &snap.rho, d.particle_mass_kg, d.h_m);
        let rel = got.map(|v| (v - want) / want);
        let ok = rel.is_some_and(|r| r.abs() <= prm.pressure_tolerance);
        pressure_ok &= ok;
        samples.push(json!({ "depth_fraction": f, "depth_m": depth, "point_m": [cx, cy, d.depth_m - depth],
            "expected_pa": want, "measured_pa": got, "relative_error": rel,
            "error_over_pressure_scale": got.map(|v| (v - want) / d.pressure_scale_pa), "pass": ok }));
    }
    // Vertical centre-column profile every spacing (diagnostic).
    let nz = (d.depth_m / case.spacing_m).round() as usize;
    let profile: Vec<_> = (0..=nz).map(|k| {
        let depth = k as f64 * case.spacing_m;
        let got = sample_pressure([cx, cy, d.depth_m - depth], &snap.pos, &p, &snap.rho, d.particle_mass_kg, d.h_m);
        json!([depth, rho0 * g * depth, got])
    }).collect();
    let vmax_final = snap.vel.iter().map(|v| (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()).fold(0.0, f64::max);
    let velocity_ok = vmax_final <= d.residual_velocity_threshold_m_s;
    let mass_ok = final_count as u32 == initial_count && inside == final_count;
    let ztop = snap.pos.iter().map(|x| x[2]).fold(f64::MIN, f64::max);
    let peak_bytes = mem_free_at_start.saturating_sub(min_free);
    Ok(json!({
        "solver": "Riemann WCSPH (acoustic Riemann p* and u*, hydrostatic-corrected density dissipation; limiter per params), Wendland C2, linear EOS, Morris viscosity, symplectic Euler",
        "params": prm,
        "derived": d,
        "wall_model": "dummy particles: wall_layers lattice layers below floor and outside 4 side walls; p_w = p_i + rho_i g.(r_w - r_i), rho_w = rho_i, u_w = -u_i",
        "damping": if prm.damping_time_s > 0.0 { json!({ "kind": "velocity relaxation u *= exp(-dt/tau)", "tau_s": prm.damping_time_s, "until_s": prm.damping_end_s, "undamped_tail_s": prm.end_time_s - prm.damping_end_s }) } else { json!("off") },
        "fluid_particles": solver.n_fluid,
        "wall_particles": solver.particles.count - solver.n_fluid,
        "neighbour_rebuilds": solver.steps_done + 1,
        "steps": solver.steps_done,
        "simulated_time_s": solver.time_s,
        "wall_time_s": wall_s,
        "device_memory": {
            "method": "cuMemGetInfo free at context start minus minimum free observed (sampled after allocation and every history sample); includes the CUDA module/context overhead after context creation",
            "peak_used_bytes": peak_bytes,
            "after_allocation_bytes": mem_free_at_start.saturating_sub(mem_free_after_alloc),
        },
        "max_speed_history_m_s": history,
        "final_max_speed_from_step_m_s": umax,
        "highest_fluid_z_m": ztop,
        "pressure_scale_pa": d.pressure_scale_pa,
        "pressure_samples": samples,
        "pressure_profile_centre_column": { "columns": ["depth_m", "rho0_g_depth_pa", "measured_pa"], "rows": profile },
        "acceptance": {
            "pressure_within_tolerance": pressure_ok,
            "residual_velocity_m_s": vmax_final,
            "residual_velocity_threshold_m_s": d.residual_velocity_threshold_m_s,
            "residual_velocity_ok": velocity_ok,
            "initial_count": initial_count, "final_count": final_count, "final_count_inside_tank": inside,
            "initial_mass_kg": initial_mass, "final_mass_kg": final_mass, "mass_conserved": mass_ok,
            "pass": pressure_ok && velocity_ok && mass_ok,
        },
    }))
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => { eprintln!("error: {e}"); ExitCode::FAILURE }
    }
}
