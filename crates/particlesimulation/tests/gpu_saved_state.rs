//! M1-063: a scene run that is stopped and goes on from a saved state gives the record, the frames and the final state of the run
//! that was never stopped, bit for bit. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::case::CaseFile;
use particlesimulation::saved_state::{SavedState, Saver};
use particlesimulation::scene::{run_with, Continuation, SceneCase};
use particlesimulation::wcsph::Precision;
use particlesimulation::Gpu;
use serde_json::Value;
use std::path::{Path, PathBuf};

/// The small window case of gpu_scene.rs with a turning cylinder in front of the window: count and return, shifting, a moving body.
fn small() -> SceneCase {
    let case = r#"{"scene": {
        "housing": {"size_m": [0.12, 0.06, 0.04]},
        "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.02, 0.024, 0.02], "radius_m": 0.01, "length_m": 0.02}}, "omega_rad_s": 50.0, "ramp_s": 0.03},
                   {"label": "tank", "shape": {"box": {"centre_m": [0.06, 0.03, 0.02], "size_m": [0.03, 0.06, 0.024]}}}],
        "circulation": {
            "window": {"body": "tank", "centre_m": [0.045, 0.024, 0.02], "normal": [1, 0, 0], "axis_u": [0, 1, 0], "half_extents_m": [0.006, 0.006]},
            "return": {"centre_m": [0.1, 0.048, 0.02], "normal": [0, -1, 0], "axis_u": [1, 0, 0], "half_extents_m": [0.006, 0.01], "max_flow_m3_s": 2e-4, "averaging_s": 0.02},
            "gauges": [{"name": "near", "min_m": [0, 0, 0], "max_m": [0.04, 0.05, 0.04]}],
            "readback_interval_steps": 20},
        "fill_height_m": 0.036, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49,
        "max_particles": 100000, "sample_every_steps": 70,
        "wcsph": {"end_time_s": 0.06, "viscosity_pa_s": 0.02, "damping_time_s": 0.0, "max_neighbours": 256, "guard_interval_steps": 50,
            "riemann_dissipation_limiter": true, "density_diffusion_delta": 0.1, "particle_shifting": 2.0,
            "wall_pressure_non_negative": true, "tensile_pressure_floor_pa": 0.0}}}"#;
    let CaseFile::Scene(c) = CaseFile::parse(case).unwrap() else { panic!("scene") };
    c
}

fn dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("ps_gpu_saved_state_{}_{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

/// One part of a run; its record is the returned value, its states lie beside `dir/name.json`, its frames in `dir/name`.
fn part(gpu: &Gpu, c: &SceneCase, dir: &Path, name: &str, every_s: Option<f64>, resume: Option<&Path>) -> Value {
    let resume = resume.map(|p| { let s = SavedState::open(p).unwrap(); s.check(c, true).unwrap(); s });
    let save = every_s.map(|t| Saver::new(&dir.join(format!("{name}.json")), t, None).unwrap());
    let frames = c.circulation.is_some().then(|| dir.join(name));
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let (r, pass) = run_with(gpu, c, free, frames.as_deref(), Continuation { save, resume, ..Default::default() }).unwrap();
    assert!(pass, "{}", r["acceptance"]);
    r
}

fn states(dir: &Path, name: &str) -> Vec<PathBuf> {
    let mut v: Vec<_> = std::fs::read_dir(dir).unwrap().map(|e| e.unwrap().path())
        .filter(|p| p.file_name().unwrap().to_str().unwrap().starts_with(&format!("{name}.state_"))).collect();
    v.sort();
    v
}

/// The record without run times, device memory and the blocks about saving.
fn physics(r: &Value) -> Value {
    let mut r = r.clone();
    for k in ["saved_states", "resumes", "final_state_fnv1a64"] { r.as_object_mut().unwrap().remove(k); }
    for k in ["elapsed_s", "steps_per_s", "peak_device_memory_mib"] { r["performance"].as_object_mut().unwrap().remove(k).unwrap(); }
    if let Some(c) = r.get_mut("circulation") { c.as_object_mut().unwrap().remove("particle_steps_per_s").unwrap(); }
    r
}

#[test]
fn gpu_stopped_and_resumed_equals_uninterrupted() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F32, Precision::F64] {
        let mut c = small();
        c.wcsph.precision = precision;
        let d = dir(&format!("{precision:?}"));
        let plain = part(&gpu, &c, &d, "plain", None, None);
        assert!(plain.get("saved_states").is_none() && plain.get("resumes").is_none() && plain.get("final_state_fnv1a64").is_none());
        let l = &plain["circulation"]["ledger"];
        assert!(l["drained"].as_u64().unwrap() > 50 && l["emitted"].as_u64().unwrap() > 0, "the window must count and return: {l}");
        // Saving changes nothing.
        let whole = part(&gpu, &c, &d, "whole", Some(0.033), None);
        assert_eq!(physics(&whole), physics(&plain), "{precision:?}");
        // Saved between guard readbacks, samples and return updates, so their running values are in the state too.
        let files = states(&d, "whole");
        let first = SavedState::open(&files[0]).unwrap();
        let k = first.header.step;
        assert_eq!(files.len(), 2);
        assert!(k % 50 != 0 && k % 70 != 0 && k % 20 != 0, "step {k}");
        let rows = plain["circulation"]["series"].as_array().unwrap();
        assert!(rows.iter().any(|r| r[0].as_f64().unwrap() < first.header.time_s && r[4].as_f64().unwrap() > 0.0), "the return must run before the stop");
        let resumed = part(&gpu, &c, &d, "resumed", None, Some(&files[0]));
        assert_eq!(physics(&resumed), physics(&plain), "{precision:?}");
        assert_eq!(resumed["final_state_fnv1a64"], whole["final_state_fnv1a64"], "{precision:?}");
        assert_eq!((resumed["resumes"].as_array().unwrap().len(), &resumed["resumes"][0]["step"]), (1, &Value::from(k)));
        for f in ["frame_3.csv", "frame_4.csv"] { assert!(std::fs::read(d.join("resumed").join(f)).unwrap() == std::fs::read(d.join("plain").join(f)).unwrap(), "{f}"); }
        std::fs::remove_dir_all(d).unwrap();
    }
}

/// M1-083: the density that follows the shift keeps nothing between steps, so a saved state needs nothing more; a state of another form is refused.
#[test]
fn gpu_resume_with_the_density_following_the_shift() {
    use particlesimulation::wcsph::DensityFollowsShift;
    let gpu = Gpu::new(0).unwrap();
    let mut last = vec![];
    for form in [DensityFollowsShift::FirstTerm, DensityFollowsShift::BothTerms] {
        let mut c = small();
        (c.wcsph.end_time_s, c.wcsph.density_follows_shift) = (0.03, form);
        c.wcsph.precision = Precision::F32;
        let d = dir(&format!("{form:?}"));
        let whole = part(&gpu, &c, &d, "whole", Some(0.017), None);
        let file = states(&d, "whole").remove(0);
        let resumed = part(&gpu, &c, &d, "resumed", None, Some(&file));
        assert_eq!(physics(&resumed), physics(&whole), "{form:?}");
        assert_eq!(resumed["final_state_fnv1a64"], whole["final_state_fnv1a64"], "{form:?}");
        c.wcsph.density_follows_shift = DensityFollowsShift::None;
        assert!(SavedState::open(&file).unwrap().check(&c, false).is_err(), "{form:?}: another case");
        last.push(whole["final_state_fnv1a64"].clone());
        std::fs::remove_dir_all(d).unwrap();
    }
    assert_ne!(last[0], last[1], "the forms differ");
}

/// A finished run goes on to a later end: its last step, with the extra readbacks of an end, is done again as an ordinary one.
#[test]
fn gpu_finished_run_continues_to_a_later_end() {
    let gpu = Gpu::new(0).unwrap();
    let (mut short, mut long) = (small(), small());
    (short.wcsph.end_time_s, long.wcsph.end_time_s) = (0.04, 0.06);
    // The step size follows from the end time; take a cfl that gives both ends the same one, and a last step off every interval.
    let cfl = (0..10_000).map(|k| 0.25 - 1e-5 * k as f64).find(|&cfl| {
        (short.wcsph.cfl, long.wcsph.cfl) = (cfl, cfl);
        let (a, b) = (short.derive().unwrap(), long.derive().unwrap());
        a.dt_s == b.dt_s && a.steps % 10 != 0
    });
    println!("cfl {cfl:?}");
    assert!(cfl.is_some());
    let d = dir("later");
    let whole = part(&gpu, &long, &d, "whole", Some(1.0), None);
    let first = part(&gpu, &short, &d, "first", Some(1.0), None);
    let files = states(&d, "first");
    assert_eq!(files.len(), 1);
    let on = part(&gpu, &long, &d, "on", Some(1.0), Some(&files[0]));
    assert_eq!(physics(&on), physics(&whole));
    assert_eq!(on["final_state_fnv1a64"], whole["final_state_fnv1a64"]);
    assert_ne!(on["final_state_fnv1a64"], first["final_state_fnv1a64"]);
    // Stopped once more: the record names both resumes.
    let again = part(&gpu, &long, &d, "again", None, Some(&states(&d, "on")[0]));
    assert_eq!(again["final_state_fnv1a64"], whole["final_state_fnv1a64"]);
    assert_eq!(again["resumes"].as_array().unwrap().len(), 2);
    std::fs::remove_dir_all(d).unwrap();
}

/// A scene without a window has no particle pool; two moving bodies.
#[test]
fn gpu_scene_without_a_pool_resumes() {
    let CaseFile::Scene(mut c) = CaseFile::parse(include_str!("../../../cases/two_body/two_gears.json")).unwrap() else { panic!("scene") };
    (c.spacing_m, c.wcsph.end_time_s, c.sample_every_steps) = (0.0015, 0.004, 20);
    for b in &mut c.bodies { b.ramp_s = 0.0; }
    let gpu = Gpu::new(0).unwrap();
    let d = dir("gears");
    let whole = part(&gpu, &c, &d, "whole", Some(0.0021), None);
    let resumed = part(&gpu, &c, &d, "resumed", None, Some(&states(&d, "whole")[0]));
    assert_eq!(physics(&resumed), physics(&whole));
    assert_eq!(resumed["final_state_fnv1a64"], whole["final_state_fnv1a64"]);
    std::fs::remove_dir_all(d).unwrap();
}
