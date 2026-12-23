//! M1-081: in a scene case with circulation, oil that passes the speed limit is taken out in the step in which it passes and counted;
//! above 1 % of the initial oil the run fails. Other cases stop on the limit as before. Needs a CUDA device (`--features gpu`).
#![cfg(feature = "gpu")]
use particlesimulation::case::CaseFile;
use particlesimulation::saved_state::{SavedState, Saver};
use particlesimulation::scene::{build_solver, run_with, Continuation, SceneCase};
use particlesimulation::wcsph::{Precision, Solver};
use particlesimulation::Gpu;
use serde_json::{json, Value};

/// The small window case of gpu_saved_state.rs; the speed limit is 1.5 m/s.
fn small(precision: Precision, new_order: bool) -> SceneCase {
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
    let CaseFile::Scene(mut c) = CaseFile::parse(case).unwrap() else { panic!("scene") };
    (c.wcsph.precision, c.wcsph.density_rate_from_new_velocity) = (precision, new_order);
    c
}

fn settings() -> [(Precision, bool); 4] { [(Precision::F32, false), (Precision::F32, true), (Precision::F64, false), (Precision::F64, true)] }

fn ledger(gpu: &Gpu, s: &Solver) -> Value { serde_json::to_value(s.ledger(gpu).unwrap()).unwrap() }
fn n(v: &Value) -> u64 { v.as_u64().unwrap_or_else(|| panic!("no count: {v}")) }

/// Slots of the top layer of oil, spread over it.
fn top(gpu: &Gpu, s: &Solver, want: usize) -> Vec<usize> {
    let pos = s.snapshot(gpu).unwrap().pos;
    let high = pos.iter().map(|p| p[1]).fold(0.0, f64::max);
    let v: Vec<usize> = (0..pos.len()).filter(|&i| pos[i][1] > high - 1e-4).collect();
    assert!(v.len() >= want, "{} in the top layer, {want} wanted", v.len());
    (0..want).map(|k| v[k * v.len() / want]).collect()
}

/// Send these slots straight up at `speed`, everything else at rest.
fn throw(gpu: &Gpu, s: &mut Solver, who: &[usize], speed: f64) {
    let mut v = vec![[0.0; 3]; s.n_fluid as usize];
    for &i in who { v[i] = [0.0, speed, 0.0]; }
    s.set_velocities(gpu, &v).unwrap();
}

#[test]
fn a_runaway_leaves_in_its_step_and_two_in_one_step_both_count() {
    let gpu = Gpu::new(0).unwrap();
    for (precision, new_order) in settings() {
        for many in [1usize, 2] {
            let (mut s, _, _) = build_solver(&gpu, &small(precision, new_order)).unwrap();
            let who = top(&gpu, &s, many);
            throw(&gpu, &mut s, &who, 2.0);
            // One step, far from any guard readback.
            assert!(!s.guard_due());
            s.step(&gpu).unwrap();
            let off = s.removed_flags(&gpu).unwrap();
            let gone: Vec<usize> = (0..off.len()).filter(|&i| off[i] != 0).collect();
            assert_eq!(gone, who, "{precision:?} new order {new_order}");
            let l = ledger(&gpu, &s);
            assert_eq!((n(&l["excluded"]), n(&l["drained"]), n(&l["captured"]), n(&l["emitted"])), (many as u64, 0, 0, 0), "{l}");
            assert_eq!((n(&l["active"]), n(&l["max_abs_residual"])), (off.len() as u64 - many as u64, 0), "{l}");
            // The run goes on past the next guard readback, and nothing is counted twice or comes back.
            for _ in 0..120 { s.step(&gpu).unwrap(); }
            let l = ledger(&gpu, &s);
            assert_eq!((n(&l["excluded"]), n(&l["max_abs_residual"]), n(&l["steps_not_closing"])), (many as u64, 0, 0), "{l}");
            assert_eq!(n(&l["active"]) + n(&l["drained"]) + n(&l["excluded"]), off.len() as u64 + n(&l["emitted"]), "{l}");
            assert!(n(&l["emitted"]) <= n(&l["drained"]), "{l}");
        }
    }
}

/// The share counts all oil taken out since the start; exactly 1 % is allowed, one particle more is not.
#[test]
fn the_run_fails_strictly_above_one_percent() {
    let gpu = Gpu::new(0).unwrap();
    for (precision, new_order) in settings() {
        let mut c = small(precision, new_order);
        c.wcsph.guard_interval_steps = 1;
        for more in [0usize, 1] {
            let (mut s, st, _) = build_solver(&gpu, &c).unwrap();
            let allowed = st.fluid.len() / 100;
            let who = top(&gpu, &s, allowed + more);
            // In two goes, so that the share is the sum over steps.
            let (a, b) = who.split_at(allowed / 2);
            throw(&gpu, &mut s, a, 2.0);
            s.step(&gpu).unwrap();
            throw(&gpu, &mut s, b, 2.0);
            let r = s.step(&gpu);
            assert_eq!(n(&ledger(&gpu, &s)["excluded"]), (allowed + more) as u64);
            match more {
                0 => { r.unwrap(); }
                _ => { let e = r.unwrap_err().to_string(); assert!(e.contains("1 % of the initial oil"), "{e}"); }
            }
        }
    }
}

/// Without a window there is no count and no removal: the run stops on the limit.
#[test]
fn a_case_without_circulation_still_stops() {
    let gpu = Gpu::new(0).unwrap();
    for (precision, new_order) in settings() {
        let mut c = small(precision, new_order);
        (c.circulation, c.wcsph.guard_interval_steps) = (None, 1);
        let (mut s, _, _) = build_solver(&gpu, &c).unwrap();
        let who = top(&gpu, &s, 1);
        throw(&gpu, &mut s, &who, 2.0);
        let e = s.step(&gpu).unwrap_err().to_string();
        assert!(e.contains("exceeds 0.1 c0") && e.contains(&format!("first exceeding particle {} at step 1", who[0])), "{e}");
        assert!(s.removed_flags(&gpu).unwrap().iter().all(|r| *r == 0));
    }
}

/// A whole run whose limit is set so low that some oil passes it: the record has total, share, series and one row per particle, and
/// a run stopped in between and resumed gives the same record and state.
#[test]
fn the_record_accounts_for_the_excluded_oil_and_survives_a_resume() {
    let gpu = Gpu::new(0).unwrap();
    for precision in [Precision::F32, Precision::F64] {
        let mut c = small(precision, true);
        c.wcsph.speed_guard_fraction = FRACTION;
        let d = std::env::temp_dir().join(format!("ps_gpu_runaway_{}_{precision:?}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        let save = Saver::new(&d.join("whole.json"), 0.035, None).unwrap();
        let (whole, pass) = run_with(&gpu, &c, 0, None, Continuation { save: Some(save), resume: None, ..Default::default() }).unwrap();
        let k = &whole["circulation"];
        println!("{precision:?}: {} {} {}", k["ledger"], k["stopped"], k["excluded_oil"]["share"]);
        assert!(pass, "{k}");
        let (l, x) = (&k["ledger"], &k["excluded_oil"]);
        let (n0, total) = (n(&k["initial_particles"]), n(&x["particles"]));
        assert!(total > 2 && total * 100 <= n0, "{total} of {n0}");
        assert_eq!((total, n(&l["active"]) + n(&l["drained"]) + total), (n(&l["excluded"]), n0 + n(&l["emitted"])), "{l}");
        assert_eq!(x["share"].as_f64().unwrap(), total as f64 / n0 as f64);
        // M1-084: removed beside collected oil, from the same counts.
        let (w, kg) = (&k["removed_and_collected"]["whole_run"], 885.0 * 0.002f64.powi(3));
        for (key, count) in [("removed_kg", total), ("collected_kg", n(&l["drained"]))] {
            assert!((w[key].as_f64().unwrap() - count as f64 * kg).abs() < 1e-12, "{key}: {w}");
        }
        assert!(n(&l["drained"]) > 0 && (w["removed_over_collected"].as_f64().unwrap() - total as f64 / n(&l["drained"]) as f64).abs() < 1e-12, "{w}");
        // One row per particle: in order of time, no id twice, above the limit.
        let rows = x["each"].as_array().unwrap();
        let at = |r: &Value, q: usize| r[q].as_f64().unwrap();
        assert_eq!(rows.len() as u64, total);
        assert!(rows.windows(2).all(|w| at(&w[0], 0) <= at(&w[1], 0)));
        assert!(rows.iter().all(|r| at(r, 5) > 15.0 * FRACTION && at(r, 5) < 15.0), "{x}");
        let mut ids: Vec<u64> = rows.iter().map(|r| n(&r[1])).collect();
        ids.sort_unstable();
        ids.dedup();
        assert_eq!(ids.len() as u64, total);
        // The series ends at the total and agrees with the rows at every readback.
        let series = x["series"].as_array().unwrap();
        for s in series { assert_eq!(rows.iter().filter(|r| at(r, 0) <= at(s, 0) + 1e-9).count() as u64, n(&s[1]), "{s}"); }
        assert_eq!(n(&series.last().unwrap()[1]), total);
        // Stopped and resumed, with excluded oil before and after the stop.
        let mut files: Vec<_> = std::fs::read_dir(&d).unwrap().map(|e| e.unwrap().path()).filter(|p| p.extension().is_some_and(|e| e == "bin")).collect();
        files.sort();
        let s = SavedState::open(&files[0]).unwrap();
        s.check(&c, true).unwrap();
        let before = rows.iter().filter(|r| at(r, 0) <= s.header.time_s + 1e-9).count();
        assert!(before > 0 && before < rows.len(), "{before} of {} before the stop at {}", rows.len(), s.header.time_s);
        let (resumed, _) = run_with(&gpu, &c, 0, None, Continuation { save: None, resume: Some(s), ..Default::default() }).unwrap();
        let part = |r: &Value| json!([r["circulation"]["excluded_oil"], r["circulation"]["removed_and_collected"], r["circulation"]["ledger"], r["circulation"]["series"], r["final_state_fnv1a64"], r["history"]]);
        assert_eq!(part(&resumed), part(&whole), "{precision:?}");
        std::fs::remove_dir_all(&d).unwrap();
    }
}

/// Share of the sound speed at which the roller throws a little oil over the limit, less than 1 %.
const FRACTION: f64 = 0.03;

/// More runaways than the list on the device has rows: the count and the balance stay exact, the rest has no row.
#[test]
fn a_full_list_keeps_the_count_exact() {
    let gpu = Gpu::new(0).unwrap();
    let (mut s, _, _) = build_solver(&gpu, &small(Precision::F32, true)).unwrap();
    s.pool.as_mut().unwrap().exclude_runaways(&gpu, 3).unwrap();
    let who = top(&gpu, &s, 9);
    for (part, total, listed) in [(&who[..2], 2u64, 2usize), (&who[2..], 9, 3)] {
        throw(&gpu, &mut s, part, 2.0);
        s.step(&gpu).unwrap();
        let l = ledger(&gpu, &s);
        assert_eq!((n(&l["excluded"]), n(&l["max_abs_residual"])), (total, 0), "{l}");
        assert_eq!(s.pool.as_ref().unwrap().excluded_rows(&gpu).unwrap().len(), listed);
    }
}
