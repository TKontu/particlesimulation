//! GPU test of the film start of the ring case (M1-118): a short run of film_thin. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::couette::{self, CouetteCase};
use particlesimulation::Gpu;

fn short() -> CouetteCase {
    let v: serde_json::Value = serde_json::from_str(include_str!("../../../cases/couette/film_thin.json")).unwrap();
    let mut c: CouetteCase = serde_json::from_value(v["couette"].clone()).unwrap();
    (c.wcsph.end_time_s, c.average_from_s) = (0.03, 0.015); // 203 steps; viscosity settles a film of this thickness in about 3 ms
    c
}

#[test]
fn gpu_short_film_run_writes_its_record() {
    let c = short();
    let gpu = Gpu::new(0).unwrap();
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let rec = couette::run(&gpu, &c, free).unwrap();
    let (f, a) = (&rec["film"], &rec["acceptance"]);
    assert!(f["stopped"].is_null(), "{}", f["stopped"]);
    assert_eq!(rec["steps"].as_u64().unwrap(), c.derive().unwrap().steps);
    assert_eq!(rec["fluid_particles"].as_u64().unwrap() as usize, c.geometry().unwrap().fluid.len());
    // In 30 ms the wall turns by 2 degrees: the oil still stands where it was put, so gravity pulls it down on the rising side (+x) and the wall has to be turned.
    assert_eq!((a["thrown_off"].as_u64(), a["lost"].as_u64()), (Some(0), Some(0)));
    let start = f["start"]["weight_moment_over_analytic_torque"].as_f64().unwrap() * f["analytic"]["torque_per_length_n"].as_f64().unwrap();
    let now = rec["torque"]["weight_moment_mean_per_length_n"].as_f64().unwrap();
    assert!((now / start - 1.0).abs() < 0.2, "weight moment {now} against {start} at the start");
    assert!(rec["torque"]["mean_per_length_n"].as_f64().unwrap() > 0.0);
    assert_eq!(f["sectors"].as_array().unwrap().len(), 12);
    assert!(f["sectors"].as_array().unwrap().iter().all(|s| s["thickness_m"].as_f64().unwrap() > 0.0));
    assert!(!f["last_layer"].as_array().unwrap().is_empty() && rec["wall_map_guard"]["uses"].is_u64() && rec["wall_map"]["bytes"].is_u64());
}

/// A run that a guard ends still gives a record, which says where it ended and has no means.
#[test]
fn gpu_film_run_that_stops_says_so() {
    let mut c = short();
    c.wcsph.speed_guard_fraction = 0.005; // 0.05 m/s, half the speed of the wall
    let gpu = Gpu::new(0).unwrap();
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let rec = couette::run(&gpu, &c, free).unwrap();
    assert!(rec["film"]["stopped"].as_str().unwrap().contains("step "));
    assert!(rec["torque"]["mean_per_length_n"].is_null() && rec["acceptance"]["pass"] == false);
}
