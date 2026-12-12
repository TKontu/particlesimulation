//! M1-025: in a `--fill-pair` run the second fill reports the peak device memory that the same fill
//! reports alone, with the larger fill second and with the smaller fill second. Runs the built command,
//! because the pair path is in `main.rs`. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use std::path::{Path, PathBuf};
use std::process::Command;

/// Declared in validation/runs/M1-025/NOTES.md before the fix.
const TOLERANCE_BYTES: u64 = 2 * 1024 * 1024;
/// The device is shared, so another process can move free memory: a miss is measured again.
const ATTEMPTS: usize = 3;

fn run(args: &[&str]) {
    let out = Command::new(env!("CARGO_BIN_EXE_particlesimulation")).arg("run").args(args).output().unwrap();
    assert!(out.status.success(), "run {args:?} failed: {}", String::from_utf8_lossy(&out.stderr));
}

fn peak(record: &Path) -> u64 {
    let r: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(record).unwrap()).unwrap();
    r["gear_sump"]["device_memory"]["peak_used_bytes"].as_u64().unwrap()
}

#[test]
fn second_fill_of_a_pair_reports_the_peak_it_has_alone() {
    let dir = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("fill_pair_memory");
    std::fs::create_dir_all(&dir).unwrap();
    // The committed case with a window of a few milliseconds: the buffers are allocated before the first step.
    let src = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../cases/gear_sump/gear_sump_collector.json");
    let mut case: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(src).unwrap()).unwrap();
    case["gear_sump"]["wcsph"]["end_time_s"] = 0.004.into();
    case["gear_sump"]["collector"]["observation_start_s"] = 0.002.into();
    case["gear_sump"]["collector"]["csv_interval_s"] = 0.001.into();
    let case_path = dir.join("case.json");
    std::fs::write(&case_path, case.to_string()).unwrap();
    let case_path = case_path.to_str().unwrap();

    for (first, second, name) in [("0.019", "0.027", "fill27"), ("0.027", "0.019", "fill19")] {
        let ok = (1..=ATTEMPTS).any(|attempt| {
            let alone = dir.join(format!("alone_{name}.json"));
            run(&[case_path, "--fill-height", second, "--out", alone.to_str().unwrap()]);
            let pair = dir.join(format!("pair_{name}_second"));
            run(&[case_path, "--fill-pair", first, second, "--out-dir", pair.to_str().unwrap()]);
            let (a, p) = (peak(&alone), peak(&pair.join(format!("run_record_{name}.json"))));
            eprintln!("{first} then {second}, attempt {attempt}: second fill {p} B, alone {a} B");
            a > 0 && a.abs_diff(p) <= TOLERANCE_BYTES
        });
        assert!(ok, "{first} then {second}: the second fill's peak differs from the same fill alone by more than {TOLERANCE_BYTES} B in {ATTEMPTS} attempts");
    }
}
