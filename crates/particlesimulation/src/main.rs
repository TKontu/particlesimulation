//! `particlesimulation run <case.json> [--out <record.json>] [--device <ordinal>] [--radius <m>] [--max-neighbours <n>]
//!  [--save-every <s>] [--resume <state>] (scene cases, M1-063: `crate::saved_state`)
//!  [--advance] [--end-time <s>] [--damping-time <s>] [--no-damping]`
//! A case file with a top-level `"couette"` block runs the rotating-cylinder Couette case (M1-002);
//! one with a `"gear_sump"` block runs the gear-in-sump case (M1-003; `--init-only`, `--fill-height`, `--frames`;
//! M1-004: `--csv` for a collector case's capture curve, `--fill-pair <a> <b> --out-dir <dir>` for the fill comparison);
//! one with a `"dam_break"` block runs the quasi-2-D dam break (M1-012; `--csv` probe history, `--frames`);
//! one with a `"tank_drain"` block runs the filling and draining tank (M1-011; `--frames <dir>` for CSV frames);
//! one with a `"scene"` block runs a data-driven N-body case (M1-013, `crate::scene`; `--init-only`; `--frames` with a `"circulation"` block, M1-050).
//! Every case file is parsed by `case::CaseFile::parse` (M1-013).
use particlesimulation::neighbours::{count_mismatches, oracle_neighbours, NeighbourSearch, ORACLE_MAX_PARTICLES, UPSTREAM};
use particlesimulation::*;
use particlesimulation::saved_state::{fnv1a64, SavedState, Saver};
use particlesimulation::wcsph::{sample_pressure, Solver, WcsphParams};
use serde_json::json;
use std::{path::PathBuf, process::ExitCode};

const USAGE: &str = "usage: particlesimulation run <case.json> [--out <record.json>] [--device <ordinal>] [--radius <m>] [--max-neighbours <n>]\n  --radius defaults to 2 * spacing_m; --max-neighbours defaults to 128 (overflow is an error)
  WCSPH (M1-001): the run advances the liquid when the case has a \"wcsph\" block or --advance is given;
  --end-time overrides wcsph.end_time_s, --damping-time wcsph.damping_time_s, --no-damping switches relaxation off
  Couette (M1-002): a case with a \"couette\" block runs the rotating-cylinder case; --end-time and
  --average-from override wcsph.end_time_s and couette.average_from_s, --spacing overrides spacing_m
  Gear sump (M1-003): a case with a \"gear_sump\" block; --init-only builds the initial state for every
  report_fill_heights_m (or --fill-height) and writes masses and the geometry check without a device;
  --fill-height <m> overrides fill_height_m, --end-time wcsph.end_time_s, --frames <dir> writes start/mid/end CSV frames
  Collector (M1-004): a gear_sump case with a \"collector\" block writes the cumulative capture curve to --csv <path>
  (default: the --out path with extension .csv); --fill-pair <a_m> <b_m> --out-dir <dir> runs the case at both fill
  heights (only the fill changed) and writes run_record_fill<mm>.json, collected_fill<mm>.csv and comparison.json
  Dam break (M1-012): a case with a \"dam_break\" block (quasi-2-D slab, wall pressure probes, front tracker);
  --csv <path> for the probe history, --frames <dir> for frame CSVs, --end-time
  Tank drain (M1-011): a case with a \"tank_drain\" block (emitters, outlets, gauges, ledger); --end-time, --frames <dir>
  Scene (M1-063): --save-every <s> saves the state every <s> simulated seconds beside the --out record (the last two are kept);
  --resume <state file> goes on from one: same case and code revision, --end-time may be later; --allow-other-revision; --allow-other-cfl
  --reorder-every <N> sets wcsph.reorder_every (M1-115, with circulation): every N steps, first in the first step, particles whose order
  in memory is lost are put in cell order; 0 = off (default); a resumed run may have another N than the run before
  Performance (M1-007, every solver case): --precision f64|f32 overrides wcsph.precision, --guard-interval <N>
  wcsph.guard_interval_steps (guard readback every N steps); records carry a \"performance\" block
  --neighbour-pool <K> sets wcsph.neighbour_pool_entries: K pool entries per particle, 0 for the stored list
  (default: pooled, K from h_ratio, up to 256 max_neighbours; stored above that)";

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
    let (mut init_only, mut fill_height, mut frames) = (false, None, None);
    let (mut csv, mut fill_pair, mut out_dir) = (None, None, None);
    let (mut precision, mut guard_interval) = (None, None);
    let (mut nb_pool, mut reorder_every) = (None, None);
    let (mut save_every, mut resume, mut other_revision, mut other_cfl) = (None, None, false, false);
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
            "--init-only" => init_only = true,
            "--fill-height" => fill_height = Some(it.next().ok_or(USAGE)?.parse::<f64>()?),
            "--frames" => frames = Some(PathBuf::from(it.next().ok_or(USAGE)?)),
            "--csv" => csv = Some(PathBuf::from(it.next().ok_or(USAGE)?)),
            "--fill-pair" => {
                let a = it.next().ok_or(USAGE)?.parse::<f64>()?;
                fill_pair = Some((a, it.next().ok_or(USAGE)?.parse::<f64>()?));
            }
            "--precision" => precision = Some(serde_json::from_value::<wcsph::Precision>(json!(it.next().ok_or(USAGE)?))
                .map_err(|_| "--precision takes f64 or f32")?),
            "--guard-interval" => guard_interval = Some(it.next().ok_or(USAGE)?.parse::<u32>()?),
            "--neighbour-pool" => nb_pool = Some(it.next().ok_or(USAGE)?.parse::<u32>()?),
            "--reorder-every" => reorder_every = Some(it.next().ok_or(USAGE)?.parse::<u32>()?),
            "--save-every" => save_every = Some(it.next().ok_or(USAGE)?.parse::<f64>()?),
            "--resume" => resume = Some(PathBuf::from(it.next().ok_or(USAGE)?)),
            "--allow-other-revision" => other_revision = true,
            "--allow-other-cfl" => other_cfl = true,
            "--out-dir" => out_dir = Some(PathBuf::from(it.next().ok_or(USAGE)?)),
            _ => return Err(format!("unknown argument {a}\n{USAGE}").into()),
        }
    }
    let text = std::fs::read_to_string(&case_path).map_err(|e| format!("cannot read {}: {e}", case_path.display()))?;
    // M1-013: one loader for every case block (crate::case::CaseFile).
    let parsed = case::CaseFile::parse(&text).map_err(|e| format!("{}: {e}", case_path.display()))?;
    if !matches!(parsed, case::CaseFile::Scene(_)) && (save_every.is_some() || resume.is_some() || other_revision || other_cfl || reorder_every.is_some()) {
        return Err("--save-every, --resume, --allow-other-revision, --allow-other-cfl and --reorder-every apply to scene cases".into());
    }
    if let case::CaseFile::Scene(mut case) = parsed.clone() {
        if let Some(t) = end_time { case.wcsph.end_time_s = t; }
        if let Some(p) = precision { case.wcsph.precision = p; }
        if let Some(g) = guard_interval { case.wcsph.guard_interval_steps = g; }
        if nb_pool.is_some() { case.wcsph.neighbour_pool_entries = nb_pool; }
        if let Some(n) = reorder_every { case.wcsph.reorder_every = n; }
        if frames.is_some() && case.circulation.is_none() { return Err("--frames needs a scene case with a \"circulation\" block".into()); }
        if fill_height.is_some() || csv.is_some() || fill_pair.is_some() || out_dir.is_some() || spacing.is_some() {
            return Err("scene cases take --out, --device, --end-time, --init-only, --frames (with circulation), --precision, --guard-interval, --neighbour-pool, --reorder-every (with circulation), --save-every and --resume".into());
        }
        if init_only && (save_every.is_some() || resume.is_some()) { return Err("--init-only runs no step: it takes no --save-every or --resume".into()); }
        if other_revision && resume.is_none() { return Err("--allow-other-revision needs --resume".into()); }
        if other_cfl && resume.is_none() { return Err("--allow-other-cfl needs --resume".into()); }
        // All refusals come before any device work.
        case.validate()?;
        let resume = resume.map(|p| SavedState::open(&p).and_then(|s| s.check_with_options(&case, other_revision, other_cfl).map(|()| s))).transpose()?;
        let save = match save_every {
            Some(s) => Some(Saver::new(out.as_deref().ok_or("--save-every needs --out: the states lie beside the record")?, s, resume.as_ref().map(|r| r.path.as_path()))?),
            None => None,
        };
        return run_scene(&case_path, &text, case, out, device, init_only, frames, scene::Continuation { save, resume, allow_other_cfl: other_cfl });
    }
    if let case::CaseFile::Couette(parsed_case) = parsed.clone() {
        let mut case: couette::CouetteCase = parsed_case;
        if let Some(t) = end_time { case.wcsph.end_time_s = t; }
        if let Some(p) = precision { case.wcsph.precision = p; }
        if let Some(g) = guard_interval { case.wcsph.guard_interval_steps = g; }
        if nb_pool.is_some() { case.wcsph.neighbour_pool_entries = nb_pool; }
        if let Some(t) = average_from { case.average_from_s = t; }
        if let Some(dp) = spacing { case.spacing_m = dp; }
        return run_couette(&case_path, case, out, device);
    }
    if let case::CaseFile::DamBreak(parsed_case) = parsed.clone() {
        let mut case: dam_break::DamBreakCase = parsed_case;
        if let Some(t) = end_time { case.wcsph.end_time_s = t; }
        if let Some(p) = precision { case.wcsph.precision = p; }
        if let Some(g) = guard_interval { case.wcsph.guard_interval_steps = g; }
        if nb_pool.is_some() { case.wcsph.neighbour_pool_entries = nb_pool; }
        if init_only || fill_height.is_some() || fill_pair.is_some() || out_dir.is_some() || spacing.is_some() {
            return Err("dam_break cases take --out, --device, --end-time, --csv, --frames, --precision, --guard-interval and --neighbour-pool".into());
        }
        return run_dam_break(&case_path, &text, case, out, device, csv, frames);
    }
    if let case::CaseFile::TankDrain(parsed_case) = parsed.clone() {
        let mut case: tank_drain::TankDrainCase = parsed_case;
        if let Some(t) = end_time { case.wcsph.end_time_s = t; }
        if let Some(p) = precision { case.wcsph.precision = p; }
        if let Some(g) = guard_interval { case.wcsph.guard_interval_steps = g; }
        if nb_pool.is_some() { case.wcsph.neighbour_pool_entries = nb_pool; }
        if init_only || fill_height.is_some() || csv.is_some() || fill_pair.is_some() || out_dir.is_some() {
            return Err("tank_drain cases take --out, --device, --end-time, --frames, --precision, --guard-interval and --neighbour-pool".into());
        }
        return run_tank_drain(&case_path, &text, case, out, device, frames);
    }
    if let case::CaseFile::GearSump(parsed_case) = parsed.clone() {
        let mut case: gear_sump::GearSumpCase = parsed_case;
        if let Some(t) = end_time { case.wcsph.end_time_s = t; }
        if let Some(p) = precision { case.wcsph.precision = p; }
        if let Some(g) = guard_interval { case.wcsph.guard_interval_steps = g; }
        if nb_pool.is_some() { case.wcsph.neighbour_pool_entries = nb_pool; }
        if let Some(f) = fill_height { case.fill_height_m = f; case.report_fill_heights_m = vec![f]; }
        if let Some((a, b)) = fill_pair {
            if init_only || fill_height.is_some() || out.is_some() || csv.is_some() { return Err("--fill-pair takes --out-dir (not --init-only, --fill-height, --out or --csv)".into()); }
            let dir = out_dir.ok_or("--fill-pair needs --out-dir <dir>")?;
            return run_fill_pair(&case_path, &text, case, (a, b), &dir, device, frames);
        }
        if out_dir.is_some() { return Err("--out-dir applies to --fill-pair".into()); }
        let csv = csv.or_else(|| case.collector.as_ref().and(out.as_ref()).map(|o| o.with_extension("csv")));
        return run_gear_sump(&case_path, &text, case, out, device, init_only, frames, csv);
    }
    if init_only || fill_height.is_some() || frames.is_some() || csv.is_some() || fill_pair.is_some() || out_dir.is_some() {
        return Err("--init-only, --fill-height, --frames, --csv, --fill-pair and --out-dir apply to gear_sump cases".into());
    }
    let case::CaseFile::Tank(case) = parsed else { unreachable!("all other case blocks returned above") };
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
        if let Some(p) = precision { prm.precision = p; }
        if let Some(g) = guard_interval { prm.guard_interval_steps = g; }
        if nb_pool.is_some() { prm.neighbour_pool_entries = nb_pool; }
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
            "lists": search.layout_report(),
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

#[allow(clippy::too_many_arguments)]
fn run_scene(case_path: &std::path::Path, text: &str, case: scene::SceneCase, out: Option<PathBuf>, device: usize, init_only: bool, frames: Option<PathBuf>,
             cont: scene::Continuation)
    -> Result<(), Box<dyn std::error::Error>> {
    case.validate()?; // before any device work
    let started = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_secs();
    let mut record = json!({
        "schema": "particlesimulation.run_record.v4",
        "case_path": case_path.display().to_string(),
        "case_fnv1a64": fnv1a64(text.as_bytes()),
        "case": case,
        "code_revision": CODE_REVISION,
        "unix_time_s": started,
    });
    if init_only {
        let st = case.initial_state()?;
        let r = case.init_report(&st);
        let ok = r["fluid_inside_bodies"].as_u64() == Some(0);
        record["stage"] = json!("scene_init_only");
        record["scene"] = r;
        record["pass"] = json!(ok);
        write_record(&record, out)?;
        if !ok { return Err("scene init: fluid inside a body (record written)".into()); }
        return Ok(());
    }
    let gpu = Gpu::new(device)?;
    let mem_free_at_start = gpu.ctx.mem_get_info()?.0;
    let (mut result, pass, times) = scene::run_timed(&gpu, &case, mem_free_at_start, frames.as_deref(), cont)?;
    result["performance"].as_object_mut().ok_or("scene record without a performance block")?.extend(times);
    record["stage"] = json!("scene");
    record["particle_count"] = json!(result["initial_state"]["fluid_particles"].as_u64().unwrap_or(0) + result["initial_state"]["wall_particles"].as_u64().unwrap_or(0));
    record["device"] = json!({
        "backend": "cuda", "ordinal": device, "name": gpu.device_name(), "pci_bus_id": gpu.pci_bus_id(),
        "cuda_visible_devices": std::env::var("CUDA_VISIBLE_DEVICES").ok(),
        "cuda_device_order": std::env::var("CUDA_DEVICE_ORDER").ok(),
    });
    let acc = result["acceptance"].to_string();
    record["scene"] = result;
    write_record(&record, out)?;
    eprintln!("scene acceptance: {acc}");
    if !pass { return Err(format!("scene checks not met (record written): {acc}").into()); }
    Ok(())
}

fn write_record(record: &serde_json::Value, out: Option<PathBuf>) -> Result<(), Box<dyn std::error::Error>> {
    let text = serde_json::to_string_pretty(record)? + "\n";
    match out {
        Some(p) => {
            if let Some(d) = p.parent() { std::fs::create_dir_all(d)?; }
            std::fs::write(&p, &text)?;
            eprintln!("wrote run record {}", p.display());
        }
        None => print!("{text}"),
    }
    Ok(())
}


fn gear_sump_base(case_path: &std::path::Path, text: &str, case: &gear_sump::GearSumpCase) -> Result<serde_json::Value, Box<dyn std::error::Error>> {
    let started = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_secs();
    Ok(json!({
        "case_path": case_path.display().to_string(),
        "case_fnv1a64": fnv1a64(text.as_bytes()),
        "case": case,
        "code_revision": CODE_REVISION,
        "unix_time_s": started,
        "wall_acceleration_ratio_omega2_rtip_over_g": case.wall_acceleration_ratio(),
    }))
}

/// One GPU run of a gear_sump case at `fill`: the run record and whether its end checks passed.
fn gear_sump_device_run(gpu: &Gpu, device: usize, case_path: &std::path::Path, text: &str, case: &gear_sump::GearSumpCase, fill: f64,
                        frames: Option<&std::path::Path>, csv: Option<&std::path::Path>) -> Result<(serde_json::Value, bool), Box<dyn std::error::Error>> {
    let mut case = case.clone();
    if fill != case.fill_height_m { case.fill_height_m = fill; case.report_fill_heights_m = vec![fill]; }
    // Buffers of an earlier run on this context are freed in stream order; the driver returns them only at a
    // synchronise. Without it the baseline of the second fill of a pair is too low (M1-025).
    gpu.stream.synchronize()?;
    let mem_free_at_start = gpu.ctx.mem_get_info()?.0;
    let t0 = std::time::Instant::now();
    let result = gear_sump::run(gpu, &case, fill, mem_free_at_start, frames, csv)?;
    let pass = result["acceptance"]["pass"].as_bool().unwrap_or(false);
    let mut record = gear_sump_base(case_path, text, &case)?;
    record["schema"] = json!("particlesimulation.run_record.v4");
    record["stage"] = json!(if case.collector.is_some() { "gear_sump_collector" } else { "gear_sump" });
    record["particle_count"] = json!(result["fluid_particles"].as_u64().unwrap_or(0) + result["wall_particles"].as_u64().unwrap_or(0));
    record["elapsed_wall_time_s"] = json!(t0.elapsed().as_secs_f64());
    record["device"] = json!({
        "backend": "cuda", "ordinal": device, "name": gpu.device_name(), "pci_bus_id": gpu.pci_bus_id(),
        "cuda_visible_devices": std::env::var("CUDA_VISIBLE_DEVICES").ok(),
        "cuda_device_order": std::env::var("CUDA_DEVICE_ORDER").ok(),
    });
    record["gear_sump"] = result;
    Ok((record, pass))
}

/// Filling and draining tank (M1-011): one device run, record written before the integrity verdict is enforced.
fn run_tank_drain(case_path: &std::path::Path, text: &str, case: tank_drain::TankDrainCase, out: Option<PathBuf>, device: usize,
                  frames: Option<PathBuf>) -> Result<(), Box<dyn std::error::Error>> {
    case.derive()?; // validation + allocation limit before any device work
    case.initial_state()?;
    let gpu = Gpu::new(device)?;
    let mem_free_at_start = gpu.ctx.mem_get_info()?.0;
    let started = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_secs();
    let t0 = std::time::Instant::now();
    let result = tank_drain::run(&gpu, &case, mem_free_at_start, frames.as_deref())?;
    let pass = result["acceptance"]["pass"].as_bool().unwrap_or(false);
    let verdict = result["verdict"].clone();
    let record = json!({
        "schema": "particlesimulation.run_record.v4",
        "stage": "tank_drain",
        "case_path": case_path.display().to_string(),
        "case_fnv1a64": fnv1a64(text.as_bytes()),
        "case": case,
        "code_revision": CODE_REVISION,
        "unix_time_s": started,
        "elapsed_wall_time_s": t0.elapsed().as_secs_f64(),
        "device": {
            "backend": "cuda", "ordinal": device, "name": gpu.device_name(), "pci_bus_id": gpu.pci_bus_id(),
            "cuda_visible_devices": std::env::var("CUDA_VISIBLE_DEVICES").ok(),
            "cuda_device_order": std::env::var("CUDA_DEVICE_ORDER").ok(),
        },
        "tank_drain": result,
    });
    write_record(&record, out)?;
    eprintln!("tank_drain verdict {verdict}, integrity {}", record["tank_drain"]["acceptance"]);
    if !pass { return Err("tank_drain integrity checks not met (record written)".into()); }
    Ok(())
}

/// Dam break (M1-012): one device run; the probe history goes to `--csv` (default: the record path with
/// `_probes.csv`, or `dam_break_probes.csv`).
fn run_dam_break(case_path: &std::path::Path, text: &str, case: dam_break::DamBreakCase, out: Option<PathBuf>, device: usize,
                 csv: Option<PathBuf>, frames: Option<PathBuf>) -> Result<(), Box<dyn std::error::Error>> {
    case.derive()?; // validation + allocation limit before any device work
    case.initial_state()?;
    let csv = csv.unwrap_or_else(|| match &out {
        Some(o) => o.with_file_name(format!("{}_probes.csv", o.file_stem().and_then(|s| s.to_str()).unwrap_or("dam_break"))),
        None => PathBuf::from("dam_break_probes.csv"),
    });
    let gpu = Gpu::new(device)?;
    let mem_free_at_start = gpu.ctx.mem_get_info()?.0;
    let started = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_secs();
    let t0 = std::time::Instant::now();
    let result = dam_break::run(&gpu, &case, mem_free_at_start, &csv, frames.as_deref())?;
    let record = json!({
        "schema": "particlesimulation.run_record.v4",
        "stage": "dam_break",
        "case_path": case_path.display().to_string(),
        "case_fnv1a64": fnv1a64(text.as_bytes()),
        "case": case,
        "code_revision": CODE_REVISION,
        "unix_time_s": started,
        "elapsed_wall_time_s": t0.elapsed().as_secs_f64(),
        "device": {
            "backend": "cuda", "ordinal": device, "name": gpu.device_name(), "pci_bus_id": gpu.pci_bus_id(),
            "cuda_visible_devices": std::env::var("CUDA_VISIBLE_DEVICES").ok(),
            "cuda_device_order": std::env::var("CUDA_DEVICE_ORDER").ok(),
        },
        "dam_break": result,
    });
    write_record(&record, out)
}

/// Fill-height pair (M1-004): the same case at fills a and b, only the fill changed; per-fill records and
/// curves plus comparison.json with the endpoint difference (b − a) in kg and particles.
fn run_fill_pair(case_path: &std::path::Path, text: &str, case: gear_sump::GearSumpCase, fills: (f64, f64), dir: &std::path::Path,
                 device: usize, frames: Option<PathBuf>) -> Result<(), Box<dyn std::error::Error>> {
    case.validate()?;
    if case.collector.is_none() { return Err("--fill-pair needs a case with a collector block".into()); }
    let gpu = Gpu::new(device)?;
    std::fs::create_dir_all(dir)?;
    let mut runs = Vec::new();
    let mut all_pass = true;
    for f in [fills.0, fills.1] {
        let mm = format!("{:.0}", f * 1e3);
        let rec_path = dir.join(format!("run_record_fill{mm}.json"));
        let csv_path = dir.join(format!("collected_fill{mm}.csv"));
        let fr = frames.as_ref().map(|d| d.join(format!("fill{mm}")));
        let (record, pass) = gear_sump_device_run(&gpu, device, case_path, text, &case, f, fr.as_deref(), Some(&csv_path))?;
        write_record(&record, Some(rec_path.clone()))?;
        eprintln!("gear_sump fill {f} m: captured {} particles ({} kg), pass {pass}",
            record["gear_sump"]["collector"]["captured_count"], record["gear_sump"]["collector"]["captured_mass_kg"]);
        all_pass &= pass;
        runs.push((f, rec_path, csv_path, record));
    }
    let end = |r: &serde_json::Value| (r["gear_sump"]["collector"]["captured_count"].as_u64().unwrap_or(0), r["gear_sump"]["collector"]["captured_mass_kg"].as_f64().unwrap_or(0.0));
    let ((na, ka), (nb, kb)) = (end(&runs[0].3), end(&runs[1].3));
    let dn = nb as i64 - na as i64;
    let dk = kb - ka;
    let direction = if dn > 0 { "more captured at the second fill" } else if dn < 0 { "less captured at the second fill" } else { "no difference" };
    let input = |r: &(f64, PathBuf, PathBuf, serde_json::Value)| json!({
        "fill_height_m": r.0, "run_record": r.1.display().to_string(), "curve_csv": r.2.display().to_string(),
        "captured_count": r.3["gear_sump"]["collector"]["captured_count"], "captured_mass_kg": r.3["gear_sump"]["collector"]["captured_mass_kg"],
        "initial_mass_kg": r.3["gear_sump"]["collector"]["initial_mass_kg"], "initial_fluid_particles": r.3["gear_sump"]["fluid_particles"],
        "captured_fraction_of_initial_mass": r.3["gear_sump"]["collector"]["captured_mass_kg"].as_f64().unwrap_or(0.0) / r.3["gear_sump"]["collector"]["initial_mass_kg"].as_f64().unwrap_or(f64::NAN),
        "mass_balance_pass": r.3["gear_sump"]["collector"]["mass_balance"]["pass"], "run_pass": r.3["gear_sump"]["acceptance"]["pass"],
        "elapsed_wall_time_s": r.3["elapsed_wall_time_s"],
    });
    let cmp = json!({
        "schema": "particlesimulation.fill_comparison.v1",
        "case_path": case_path.display().to_string(),
        "case_fnv1a64": fnv1a64(text.as_bytes()),
        "code_revision": CODE_REVISION,
        "only_change": "fill_height_m (and report_fill_heights_m); every other case field identical",
        "mass_per_particle_kg": case.particle_mass_kg(),
        "observation_window_s": case.observation_window(),
        "a": input(&runs[0]),
        "b": input(&runs[1]),
        "endpoint_difference_b_minus_a": { "captured_count": dn, "captured_mass_kg": dk,
            "relative_to_a": if na > 0 { Some(dn as f64 / na as f64) } else { None } },
        "direction": direction,
        "basis": "simulation baseline at one resolution (LLM-built code and runs, no expert review); not an engineering margin (decision 0002)",
    });
    write_record(&cmp, Some(dir.join("comparison.json")))?;
    eprintln!("fill pair: {} -> {} m: captured {na} -> {nb} particles ({dn:+}), {ka:.6e} -> {kb:.6e} kg ({dk:+.6e} kg): {direction}", fills.0, fills.1);
    if !all_pass { return Err("a fill-pair run did not pass its end checks (records written)".into()); }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn run_gear_sump(case_path: &std::path::Path, text: &str, case: gear_sump::GearSumpCase, out: Option<PathBuf>, device: usize,
                 init_only: bool, frames: Option<PathBuf>, csv: Option<PathBuf>) -> Result<(), Box<dyn std::error::Error>> {
    case.validate()?; // before any device work
    let base = gear_sump_base(case_path, text, &case)?;
    if init_only {
        let cell = 3.0 * case.spacing_m;
        let mut fills = Vec::new();
        let mut ok = true;
        let t0 = std::time::Instant::now();
        for &f in &case.report_fill_heights_m {
            let st = case.initial_state(f)?;
            let chk = gear_sump::check_geometry(&st.fluid, &st.walls, &case.housing, &case.gear, case.start_angle_rad, cell);
            ok &= chk.pass;
            let mut r = case.mass_report(f, &st);
            r["wall_particles"] = json!(st.walls.len());
            r["housing_wall_particles"] = json!(st.housing_walls);
            r["gear_wall_particles"] = json!(st.gear_walls);
            r["geometry_check"] = serde_json::to_value(&chk)?;
            eprintln!("gear_sump init: fill {f} m: {} fluid, realised {:.6} kg, nominal {:.6} kg ({:+.3} %), inside solids {}, min fluid-wall distance {:?} m",
                st.fluid.len(), r["realised_mass_kg"].as_f64().unwrap_or(0.0), r["nominal_mass_kg"].as_f64().unwrap_or(0.0),
                r["difference_percent"].as_f64().unwrap_or(0.0), chk.inside_gear + chk.inside_housing_solid, chk.min_fluid_wall_particle_distance_m);
            fills.push(r);
        }
        let mut record = base;
        record["schema"] = json!("particlesimulation.run_record.v4");
        record["stage"] = json!("gear_sump_init_only");
        record["host_time_s"] = json!(t0.elapsed().as_secs_f64());
        record["geometry_check_method"] = json!("per fluid particle: gear point-in-solid predicate and housing box predicate; minimum distance to wall particles via a uniform cell grid (edge 3 dp, 27 cells); minimum distance to the true gear surface via the boundary polygon (8192 + corner vertices)");
        record["fills"] = json!(fills);
        record["pass"] = json!(ok);
        write_record(&record, out)?;
        if !ok { return Err("geometry check failed: a fluid particle is inside a solid (record written)".into()); }
        return Ok(());
    }
    let gpu = Gpu::new(device)?;
    let (record, pass) = gear_sump_device_run(&gpu, device, case_path, text, &case, case.fill_height_m, frames.as_deref(), csv.as_deref())?;
    let acc = record["gear_sump"]["acceptance"].to_string();
    if let Some(c) = record["gear_sump"]["collector"].as_object() {
        eprintln!("collector: captured {} particles = {} kg; mass balance {}", c["captured_count"], c["captured_mass_kg"], c["mass_balance"]);
    }
    write_record(&record, out)?;
    eprintln!("gear_sump acceptance: {acc}");
    if !pass { return Err(format!("gear_sump end-state check not met (record written): {acc}").into()); }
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
        let hist = k % every == 0 || k == d.steps;
        solver.force_guard = hist;
        umax = solver.step(gpu)?;
        if hist {
            let t_io = std::time::Instant::now();
            history.push(json!([solver.time_s, umax]));
            min_free = min_free.min(gpu.ctx.mem_get_info()?.0);
            solver.timers.io_s += t_io.elapsed().as_secs_f64();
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
    let mut rec = json!({
        "solver": "Riemann WCSPH (acoustic Riemann p* and u*, hydrostatic-corrected density dissipation; limiter per params), Wendland C2, linear EOS, Morris viscosity, symplectic Euler",
        "params": prm,
        "derived": d,
        "wall_model": (["dummy particles: wall_layers lattice layers below floor and outside 4 side walls; p_w = p_i + rho_i g.(r_w - r_i), rho_w = rho_i, u_w = -u_i", particlesimulation::wcsph::wall_density_note(&prm), particlesimulation::wcsph::no_penetration_note(&prm)].concat()),
        "damping": if prm.damping_time_s > 0.0 { json!({ "kind": "velocity relaxation u *= exp(-dt/tau)", "tau_s": prm.damping_time_s, "until_s": prm.damping_end_s, "undamped_tail_s": prm.end_time_s - prm.damping_end_s }) } else { json!("off") },
        "fluid_particles": solver.n_fluid,
        "wall_particles": solver.particles.count - solver.n_fluid,
        "neighbour_rebuilds": solver.steps_done + 1,
        "steps": solver.steps_done,
        "simulated_time_s": solver.time_s,
        "wall_time_s": wall_s,
        "performance": solver.timers.report(solver.steps_done, solver.n_fluid as u64, solver.particles.count as u64, wall_s, prm.guard_interval_steps, &format!("{:?}", prm.precision).to_lowercase()),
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
    });
    particlesimulation::wcsph::name_viscosity(&mut rec, &prm);
    if let Some(t) = solver.no_penetration_totals(gpu)? { rec["no_penetration"] = json!(t); }
    if let Some(g) = solver.wall_map_guard_report(gpu)? { rec["wall_map_guard"] = g; }
    if let Some(m) = solver.wall_map_report() { rec["wall_model"] = m["model"].clone(); rec["wall_map"] = m; }
    if let Some(t) = solver.tension_totals(gpu)? { rec["tension_control_last_load_step"] = json!(t); }
    Ok(rec)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => { eprintln!("error: {e}"); ExitCode::FAILURE }
    }
}
