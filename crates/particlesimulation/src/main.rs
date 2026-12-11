//! `particlesimulation run <case.json> [--out <record.json>] [--device <ordinal>] [--radius <m>] [--max-neighbours <n>]`
use particlesimulation::neighbours::{count_mismatches, oracle_neighbours, NeighbourSearch, ORACLE_MAX_PARTICLES, UPSTREAM};
use particlesimulation::*;
use serde_json::json;
use std::{path::PathBuf, process::ExitCode};

const USAGE: &str = "usage: particlesimulation run <case.json> [--out <record.json>] [--device <ordinal>] [--radius <m>] [--max-neighbours <n>]\n  --radius defaults to 2 * spacing_m; --max-neighbours defaults to 128 (overflow is an error)";

fn run(args: &[String]) -> Result<(), Box<dyn std::error::Error>> {
    let mut it = args.iter();
    match it.next().map(String::as_str) {
        Some("run") => {}
        _ => return Err(USAGE.into()),
    }
    let case_path = PathBuf::from(it.next().ok_or(USAGE)?);
    let (mut out, mut device, mut radius, mut max_nb) = (None, 0usize, None, 128u32);
    while let Some(a) = it.next() {
        match a.as_str() {
            "--out" => out = Some(PathBuf::from(it.next().ok_or(USAGE)?)),
            "--device" => device = it.next().ok_or(USAGE)?.parse()?,
            "--radius" => radius = Some(it.next().ok_or(USAGE)?.parse::<f64>()?),
            "--max-neighbours" => max_nb = it.next().ok_or(USAGE)?.parse()?,
            _ => return Err(format!("unknown argument {a}\n{USAGE}").into()),
        }
    }
    let text = std::fs::read_to_string(&case_path).map_err(|e| format!("cannot read {}: {e}", case_path.display()))?;
    let case: TankCase = serde_json::from_str(&text).map_err(|e| format!("invalid case {}: {e}", case_path.display()))?;
    let plan = case.plan()?; // validation + allocation limit before any device work
    let gpu = Gpu::new(device)?;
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
    let record = json!({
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
    let text = serde_json::to_string_pretty(&record)? + "\n";
    let failed = record["neighbours"]["oracle"]["mismatches"].as_u64().is_some_and(|m| m > 0);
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
    Ok(())
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => { eprintln!("error: {e}"); ExitCode::FAILURE }
    }
}
