//! `particlesimulation run <case.json> [--out <record.json>] [--device <ordinal>]`
use particlesimulation::*;
use serde_json::json;
use std::{path::PathBuf, process::ExitCode};

const USAGE: &str = "usage: particlesimulation run <case.json> [--out <record.json>] [--device <ordinal>]";

fn run(args: &[String]) -> Result<(), Box<dyn std::error::Error>> {
    let mut it = args.iter();
    match it.next().map(String::as_str) {
        Some("run") => {}
        _ => return Err(USAGE.into()),
    }
    let case_path = PathBuf::from(it.next().ok_or(USAGE)?);
    let (mut out, mut device) = (None, 0usize);
    while let Some(a) = it.next() {
        match a.as_str() {
            "--out" => out = Some(PathBuf::from(it.next().ok_or(USAGE)?)),
            "--device" => device = it.next().ok_or(USAGE)?.parse()?,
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
    let record = json!({
        "schema": "particlesimulation.run_record.v1",
        "stage": "tank_fill",
        "case_path": case_path.display().to_string(),
        "case": case,
        "lattice": plan,
        "particle_count": plan.count,
        "initial_mass_kg": case.mass_kg(&plan),
        "device": { "backend": "cuda", "ordinal": device, "name": gpu.device_name() },
        "code_revision": CODE_REVISION,
        "unix_time_s": started,
        "first_position_m": positions.first(),
        "last_position_m": positions.last(),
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
    Ok(())
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => { eprintln!("error: {e}"); ExitCode::FAILURE }
    }
}
