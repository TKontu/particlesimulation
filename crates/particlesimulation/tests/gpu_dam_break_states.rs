//! Saved states and falling cubes of the dam-break driver (M1-118). The tests named gpu_* need a CUDA device and are built only with `--features gpu`;
//! the one on the host checks that the program accepts their case, which compiling them does not show.
use particlesimulation::dam_break::*;
#[cfg(feature = "gpu")]
use particlesimulation::*;

/// A small bath with two cubes above it, 60 steps or so.
fn small_fall(state_times_s: Vec<f64>) -> DamBreakCase {
    serde_json::from_value(serde_json::json!({
        "tank_size_m": [0.1, 0.1], "column_m": [0.1, 0.02], "spacing_m": 0.004, "slab_layers": 10, "density_kg_m3": 885.0, "sound_speed_m_s": 50.0,
        "falling_cubes": {"origin_m": [0.02, 0.032], "count": [2, 1, 1], "edge_spacings": 4, "gap_spacings": 2, "velocity_m_s": [0.5, -1.0], "start_jitter_spacings": 0.02},
        "probes": [{"name": "floor", "x_m": 0.05, "y_m": 0.0}], "front_band_m": 0.01, "probe_interval_steps": 10, "state_times_s": state_times_s, "max_particles": 10000,
        "wcsph": {"end_time_s": 0.0016, "cfl": 0.25, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "hydrostatic_init": false, "exact_wall_map": true, "wall_velocity": "mirror"}})).unwrap()
}

#[test]
fn case_of_the_gpu_tests_is_accepted() {
    for times in [vec![], vec![0.0], TIMES.to_vec()] {
        let case = small_fall(times);
        let (d, st) = (case.derive().unwrap(), case.initial_state().unwrap());
        assert_eq!((st.fluid.len(), st.velocities.len(), st.walls.len()), (25 * 5 * 10 + 2 * 64, 25 * 5 * 10 + 2 * 64, 0));
        assert!(d.steps > 40 && d.steps < 100, "{} steps", d.steps);
    }
}

/// The last one lies after the end of the run.
const TIMES: [f64; 5] = [0.0, 0.0005, 0.00101, 0.0016, 0.5];

#[cfg(feature = "gpu")]
fn run_in(gpu: &Gpu, case: &DamBreakCase, name: &str) -> (serde_json::Value, std::path::PathBuf) {
    let dir = std::env::temp_dir().join(format!("particlesimulation_states_{}_{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let free = gpu.ctx.mem_get_info().unwrap().0;
    (run(gpu, case, free, &dir.join("record_probes.csv"), None).unwrap(), dir)
}

/// The start on the device is the start of the case, and the states change nothing else of the run: same probe history, same record apart from times and memory.
#[cfg(feature = "gpu")]
#[test]
fn gpu_states_are_written_and_change_nothing_else() {
    let gpu = Gpu::new(0).unwrap();
    let (times, case) = (TIMES, small_fall(TIMES.to_vec()));
    let (d, st) = (case.derive().unwrap(), case.initial_state().unwrap());
    let (with, a) = run_in(&gpu, &case, "with");
    let (without, b) = run_in(&gpu, &small_fall(vec![]), "without");

    assert_eq!((&with["saved_states"]["asked"], &with["saved_states"]["written"]), (&serde_json::json!(5), &serde_json::json!(4)), "the time after the end is not written");
    for (k, want) in times.iter().enumerate().take(4) {
        let f = std::fs::read(a.join(format!("record_states/state_{k:04}.bin"))).unwrap();
        assert_eq!(f.len() as u64, state_bytes(st.fluid.len() as u64));
        let t = f64::from_le_bytes(f[8..16].try_into().unwrap());
        assert!(t >= want - 1e-6 * d.dt_s && t < want + d.dt_s, "state {k} at {t} s, asked for {want} s");
        let v: Vec<f32> = f[16..].chunks(4).map(|q| f32::from_le_bytes(q.try_into().unwrap())).collect();
        assert!(v.iter().all(|x| x.is_finite()));
        if k == 0 {
            for (row, (x, u)) in v.chunks(7).zip(st.fluid.iter().zip(&st.velocities)) {
                for c in 0..3 { assert!((row[c] as f64 - x[c]).abs() < 1e-6 && (row[3 + c] as f64 - u[c]).abs() < 1e-6, "{row:?} {x:?} {u:?}"); }
                assert!(row[6].abs() < 1.0, "the start has no pressure, got {}", row[6]);
            }
        }
    }
    assert!(!a.join("record_states/state_0004.bin").exists());

    // The card adds the pressure at a probe with atomicAdd in no fixed order (kernels/probes.cu), so its last digits may differ between two runs of one
    // case: 1e-12 relative, as for the other such sums (parity.sums_in_any_order of the small set). Seen on 2026-12-20: 1e-15.
    let near = |p: f64, q: f64| p == q || (p - q).abs() <= 1e-12 * p.abs().max(q.abs());
    let csv = |dir: &std::path::Path| std::fs::read_to_string(dir.join("record_probes.csv")).unwrap();
    let (p, q) = (csv(&a), csv(&b));
    assert_eq!(p.lines().count(), q.lines().count());
    for (l, m) in p.lines().zip(q.lines()) {
        let (l, m): (Vec<&str>, Vec<&str>) = (l.split(',').collect(), m.split(',').collect());
        assert!(l.len() == m.len() && l.iter().zip(&m).all(|(x, y)| x == y || matches!((x.parse(), y.parse()), (Ok(x), Ok(y)) if near(x, y))), "{l:?} {m:?}");
    }
    let peaks = |r: &serde_json::Value| r["max_probe_pressure_pa"].as_array().unwrap().iter().map(|p| (p["name"].clone(), p["max_pa"].as_f64().unwrap())).collect::<Vec<_>>();
    let (p, q) = (peaks(&with), peaks(&without));
    assert!(p.len() == q.len() && p.iter().zip(&q).all(|(x, y)| x.0 == y.0 && near(x.1, y.1)), "{p:?} {q:?}");
    assert!(without.get("saved_states").is_none() && !b.join("record_states").exists(), "absent means no block and no folder");
    let keys = |r: &serde_json::Value| r.as_object().unwrap().keys().filter(|k| *k != "saved_states").cloned().collect::<Vec<_>>();
    assert_eq!(keys(&with), keys(&without));
    for k in ["steps", "simulated_time_s", "stability", "derived", "params"] { assert_eq!(with[k], without[k], "{k}"); }
    for dir in [a, b] { std::fs::remove_dir_all(dir).unwrap(); }
}

/// States of two runs never mix: the folder of an earlier run is refused before the first step.
#[cfg(feature = "gpu")]
#[test]
fn gpu_an_existing_folder_is_refused() {
    let gpu = Gpu::new(0).unwrap();
    let (_, dir) = run_in(&gpu, &small_fall(vec![0.0]), "twice");
    let e = run(&gpu, &small_fall(vec![0.0]), 0, &dir.join("record_probes.csv"), None).err().unwrap().to_string();
    assert!(e.contains("folder of the states"), "{e}");
    std::fs::remove_dir_all(dir).unwrap();
}
