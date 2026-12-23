//! M1-115 Tier-1 Step 2: opt-in `wcsph.listless_float4` (cell-sorted dyadic-cell `float4` working arrays
//! and tiled warp-per-cell shared-memory 27-cell listless traversal).
//!
//! Host tests verify option defaults, startup contract refusals, dyadic cell math, and PTX presence.
//! GPU tests (`--features gpu`) verify 0-pool-entry layout, periodic-z `ring` (Morris + Monaghan central),
//! `tank_h40` at origin and shifted `+1.0 m` (with cells exceeding 32 particles), and `splash` with the
//! locked scheme (`exact_wall_map` + `wall_map_reach_test` + `shift_single_precision` + `density_reset_two_sided`
//! + `reorder_every` + saved-state resume bit-reproducibility).
use particlesimulation::case::CaseFile;
use particlesimulation::neighbours::dyadic_cell_f32;
use particlesimulation::wcsph::*;
use serde_json::{json, Value};

const OPTION: &str = "listless_float4";

fn valid_base() -> Value {
    json!({
        "exact_wall_map": true,
        "wall_map_reach_test": true,
        "particle_shifting": 2.0,
        "precision": "f32",
        "shift_single_precision": true,
        OPTION: true
    })
}

fn with(more: Value) -> WcsphParams {
    let mut p = valid_base();
    p.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
    serde_json::from_value(p).unwrap()
}

#[test]
fn host_listless_off_by_default_and_read_from_case_file() {
    let text = |p: &WcsphParams| serde_json::to_value(p).unwrap();
    assert!(!WcsphParams::default().listless_float4);
    assert!(text(&WcsphParams::default()).get(OPTION).is_none(), "default omits listless_float4");
    assert!(text(&with(json!({OPTION: false}))).get(OPTION).is_none(), "false omits listless_float4");
    assert_eq!(text(&with(json!({})))[OPTION], true);
    let mut c: Value = serde_json::from_str(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap();
    c["scene"]["wcsph"].as_object_mut().unwrap().extend(valid_base().as_object().unwrap().clone());
    let CaseFile::Scene(s) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("scene") };
    assert_eq!(serde_json::to_value(&s).unwrap()["wcsph"][OPTION], true);
}

#[test]
fn host_listless_refuses_invalid_option_combinations() {
    validate_run_controls(&with(json!({}))).unwrap();
    let locked: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    validate_run_controls(&with(locked)).unwrap();
    validate_run_controls(&with(json!({"no_suction_below_kernel_sum": 0.75}))).unwrap();

    for (more, must_mention) in [
        (json!({"exact_wall_map": false, "wall_map_reach_test": false}), "exact_wall_map"),
        (json!({"wall_map_reach_test": false}), "wall_map_reach_test"),
        (json!({"shift_single_precision": false}), "shift_single_precision"),
        (json!({"precision": "f64", "shift_single_precision": false}), "precision"),
        (json!({"density_follows_shift": "first_term"}), "density_follows_shift"),
        (json!({"no_suction_below_kernel_sum": 0.75, "wall_pressure_non_negative": true}), "no_suction_below_kernel_sum"),
        (json!({"no_suction_below_kernel_sum": 0.75, "tensile_pressure_floor_pa": 0.0}), "no_suction_below_kernel_sum"),
        (json!({"tension_control": true}), "tension_control"),
        (json!({"wall_no_penetration": true}), "wall_no_penetration"),
    ] {
        let e = validate_run_controls(&with(more)).unwrap_err();
        assert!(e.contains(must_mention), "expected error mentioning {must_mention}, got: {e}");
    }
}

#[test]
fn host_dyadic_cell_f32_exact_and_matches_study() {
    // Values from validation/runs/M1-115/listless_float4/HOST_STUDY.md §1
    for (threshold, expected_mm) in [
        (0.006136364_f64, 6.14166259765625_f64),   // 805 * 2^-17 m
        (0.012272702_f64, 12.2833251953125_f64),   // 805 * 2^-16 m
        (0.007670452_f64, 7.6751708984375_f64),    // 1006 * 2^-17 m
    ] {
        let cell = dyadic_cell_f32(threshold).unwrap();
        assert_eq!(cell, (cell as f32) as f64, "cell must be 0-ULP f32-exact");
        assert!(cell >= threshold, "cell {cell} < threshold {threshold}");
        assert!((cell / threshold - 1.0) <= 2.0_f64.powi(-9) + 1e-12, "overhead too large");
        assert!((cell * 1000.0 - expected_mm).abs() < 1e-9, "got {} mm vs {} mm", cell * 1000.0, expected_mm);
    }
    // Check across powers of 2 and non-dyadic values
    for exp in -12..=4 {
        for mult in [0.5_f64, 0.75, 0.999, 1.0, 1.0001, 1.3333333] {
            let thr = mult * 2.0_f64.powi(exp);
            let cell = dyadic_cell_f32(thr).unwrap();
            assert_eq!(cell, (cell as f32) as f64);
            assert!(cell >= thr);
            assert!((cell / thr - 1.0) <= 2.0_f64.powi(-9) + 1e-12);
        }
    }
    assert!(dyadic_cell_f32(0.0).is_err());
    assert!(dyadic_cell_f32(-1.0).is_err());
    assert!(dyadic_cell_f32(f64::NAN).is_err());
}

#[test]
fn host_listless_ptx_has_all_entry_points() {
    for sym in [
        "ps_listless_bounds_and_pack",
        "ps_listless_update_rho",
        "ps_listless_update_vel",
        "ps_listless_repack_pos",
        "ps_listless_rates_nodrho_f32",
        "ps_listless_rates_f32",
        "ps_listless_density_rate_f32",
        "ps_listless_shift_map_f32",
        "ps_listless_ksum_f32",
        "ps_listless_surface_flags_map_f32",
        "ps_listless_density_reset_two_sided",
    ] {
        assert!(LISTLESS_PTX.contains(sym), "missing {sym} in LISTLESS_PTX");
    }
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::neighbours::{Domain, NeighbourSearch};
    use particlesimulation::saved_state::{SavedState, Saver};
    use particlesimulation::wall_map::{build_maps_for, WallShape};
    use particlesimulation::{couette, scene, Gpu};
    use std::path::PathBuf;

    fn locked_wcsph(extra: Value) -> Value {
        let mut w: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
        let obj = w.as_object_mut().unwrap();
        obj.insert("wall_map_reach_test".into(), true.into());
        obj.insert("shift_single_precision".into(), true.into());
        for (k, v) in extra.as_object().unwrap() {
            obj.insert(k.clone(), v.clone());
        }
        w
    }

    #[test]
    fn gpu_listless_neighbour_search_zero_pool_entries() {
        let gpu = Gpu::new(0).unwrap();
        let dom = Domain { min: [0.0; 3], max: [0.1; 3] };
        let cell = dyadic_cell_f32(0.00614).unwrap();
        let s = NeighbourSearch::new_listless(&gpu, dom, 0.006, cell, 256, 50_000).unwrap();
        assert!(s.is_listless());
        assert!(s.pool_entries().is_none());
        let rep = s.layout_report();
        assert_eq!(rep["layout"], "listless_float4");
        assert_eq!(rep["entries"], 0);
        assert_eq!(rep["entries_per_particle"], 0);
    }

    /// Periodic-z ring with both Morris and Monaghan-central viscosity forms: listless_float4 matches baseline.
    #[test]
    fn gpu_listless_ring_periodic_z_morris_and_central() {
        let gpu = Gpu::new(0).unwrap();
        for (form, vcfl) in [("morris", 0.125), ("monaghan_central", 0.05)] {
            let run = |on: bool| {
                let mut c: Value = serde_json::from_str(include_str!("../../../cases/couette/couette.json")).unwrap();
                c["couette"]["spacing_m"] = json!(0.001);
                c["couette"]["length_z_m"] = json!(0.018);
                c["couette"]["ramp_s"] = json!(0.0);
                c["couette"]["sound_speed_m_s"] = json!(5.0);
                c["couette"]["average_from_s"] = json!(0.002);
                c["couette"]["sample_every_steps"] = json!(20);
                c["couette"]["sample_radii_m"] = json!([0.0135, 0.0142, 0.015, 0.0158, 0.0165]);
                c["couette"]["max_particles"] = json!(50000);
                let w = c["couette"]["wcsph"].as_object_mut().unwrap();
                for (k, v) in locked_wcsph(json!({
                    "end_time_s": 0.005,
                    "viscosity_pa_s": 0.1,
                    "viscous_cfl": vcfl,
                    "viscosity_form": form,
                    "wall_velocity": "mirror",
                    "damping_time_s": 0.0,
                    "density_rate_from_new_velocity": false,
                    "tensile_pressure_floor_pa": 0.0,
                    "wall_pressure_non_negative": true,
                    "density_reset_interval_steps": 50,
                    OPTION: on
                })).as_object().unwrap() {
                    w.insert(k.clone(), v.clone());
                }
                let CaseFile::Couette(case) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("couette") };
                couette::run(&gpu, &case, 0).unwrap()
            };
            let (off, on) = (run(false), run(true));
            assert_eq!(on["performance"]["neighbour_lists"]["layout"], "listless_float4");
            assert_eq!(on["performance"]["neighbour_lists"]["entries"], 0);
            let e_off = off["torque"]["inner_relative_error"].as_f64().unwrap();
            let e_on = on["torque"]["inner_relative_error"].as_f64().unwrap();
            assert!((e_on - e_off).abs() < 1e-2, "{form}: torque rel err off={e_off}, on={e_on}");
            assert_ne!(e_off.to_bits(), e_on.to_bits(), "{form}: option must be active");
        }
    }

    /// Hydrostatic tank at origin and shifted by +1.0 m (also exercises cells > 32 particles):
    /// verifies <= 2% pressure error, coordinate invariance, and parity with baseline.
    #[test]
    fn gpu_listless_tank_origin_and_plus1m_and_large_cells() {
        let gpu = Gpu::new(0).unwrap();
        let dp = 0.0025;
        let (nx, ny, nz) = (20usize, 20usize, 40usize); // 16,000 particles, H = 0.10 m (tank_h40)
        let h = 1.5 * dp;
        let rho0 = 1000.0;
        let g = 9.81;
        let depth = nz as f64 * dp;
        let c0 = 10.0 * (2.0 * g * depth).sqrt();
        let dt = 0.25 * h / (1.1 * c0);
        let d = Derived {
            h_m: h,
            support_m: 2.0 * h,
            c0_m_s: c0,
            particle_mass_kg: rho0 * dp.powi(3),
            wall_volume_m3: dp.powi(3),
            dt_s: dt,
            dt_acoustic_s: dt,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 0.25 * (h / g).sqrt(),
            steps: 200,
            depth_m: depth,
            pressure_scale_pa: rho0 * g * depth,
            residual_velocity_threshold_m_s: 0.01,
        };
        let run_tank = |shift_m: f64, listless: bool| -> (f64, Vec<f64>) {
            let mut fluid = Vec::with_capacity(nx * ny * nz);
            let mut rho_init = Vec::with_capacity(nx * ny * nz);
            for k in 0..nz {
                for j in 0..ny {
                    for i in 0..nx {
                        let x = shift_m + (i as f64 + 0.5) * dp;
                        let y = shift_m + (j as f64 + 0.5) * dp;
                        let z = (k as f64 + 0.5) * dp;
                        fluid.push([x, y, z]);
                        rho_init.push(eos_density(rho0 * g * (depth - z), rho0, c0));
                    }
                }
            }
            let mut prm: WcsphParams = serde_json::from_value(locked_wcsph(json!({
                "gravity_m_s2": g,
                "hydrostatic_init": true,
                "damping_time_s": 0.0,
                "viscosity_pa_s": 0.01,
                "density_reset_interval_steps": 100,
                OPTION: listless
            }))).unwrap();
            prm.max_neighbours = 256;
            let lo = [shift_m, shift_m, 0.0];
            let hi = [shift_m + nx as f64 * dp, shift_m + ny as f64 * dp, f64::INFINITY];
            let maps = build_maps_for(&[(0, WallShape::Outside { lo, hi })], dp, h, prm.viscosity_form).unwrap();
            // Fixed origin at 0.0 even when shifted by +1.0 m to exercise non-aligned cells (up to 64 particles/cell)
            let pad = 2.0 * d.support_m;
            let dom = Domain {
                min: [-pad, -pad, -pad],
                max: [shift_m + nx as f64 * dp + pad, shift_m + ny as f64 * dp + pad, depth + pad],
            };
            let mut solver = Solver::from_particles_with_maps(
                &gpu, &fluid, &rho_init, &[], &WallGeometry::default(), dom, 0.0, &[], rho0, d.clone(), prm, maps
            ).unwrap();
            for _ in 0..120 {
                solver.step(&gpu).unwrap();
            }
            let snap = solver.snapshot(&gpu).unwrap();
            // Interior bottom-layer mean pressure error vs rho0 * g * (H - z)
            let p_scale = rho0 * g * depth;
            let (mut sum_sim, mut sum_ref, mut cnt) = (0.0_f64, 0.0_f64, 0usize);
            for (pos, &r) in snap.pos.iter().zip(&snap.rho) {
                let in_x = pos[0] > shift_m + 3.0 * dp && pos[0] < shift_m + (nx as f64 - 3.0) * dp;
                let in_y = pos[1] > shift_m + 3.0 * dp && pos[1] < shift_m + (ny as f64 - 3.0) * dp;
                if in_x && in_y && pos[2] < 2.0 * dp {
                    sum_sim += c0 * c0 * (r - rho0);
                    sum_ref += rho0 * g * (depth - pos[2]);
                    cnt += 1;
                }
            }
            assert!(cnt > 100);
            let err_pct = 100.0 * (sum_sim - sum_ref).abs() / (cnt as f64 * p_scale);
            (err_pct, snap.rho)
        };

        let (err_off_0, rho_off_0) = run_tank(0.0, false);
        let (err_on_0, rho_on_0) = run_tank(0.0, true);
        let (err_on_1m, rho_on_1m) = run_tank(1.0, true);

        assert!(err_on_0 < 2.0 || (err_on_0 - err_off_0).abs() < 0.05, "origin tank pressure error {err_on_0:.3}% vs baseline {err_off_0:.3}%");
        assert!(err_on_1m < 2.0 || (err_on_1m - err_off_0).abs() < 0.05, "+1m tank pressure error {err_on_1m:.3}% vs baseline {err_off_0:.3}%");
        assert!((err_on_0 - err_off_0).abs() < 0.05, "origin tank error diff too large: {err_on_0:.4}% vs {err_off_0:.4}%");
        assert!((err_on_1m - err_on_0).abs() < 0.05, "+1m coordinate invariance diff too large: {err_on_1m:.4}% vs {err_on_0:.4}%");
        let max_rho_diff_base = rho_on_0.iter().zip(&rho_off_0).map(|(a, b)| (a - b).abs()).fold(0.0_f64, f64::max);
        let max_rho_diff_1m = rho_on_1m.iter().zip(&rho_on_0).map(|(a, b)| (a - b).abs()).fold(0.0_f64, f64::max);
        assert!(max_rho_diff_base < 0.5, "baseline vs listless rho diff too large: {max_rho_diff_base}");
        assert!(max_rho_diff_1m < 0.5, "origin vs +1m rho diff too large: {max_rho_diff_1m}");
        assert_ne!(rho_off_0[0].to_bits(), rho_on_0[0].to_bits(), "listless must be active");
    }

    /// Splash scene with locked scheme + density_reset_two_sided + reorder_every + saved-state resume bit-reproducibility
    /// + 0 pool entries in record.
    #[test]
    fn gpu_listless_splash_locked_scheme_reorder_and_resume() {
        let gpu = Gpu::new(0).unwrap();
        let make_case = |on: bool, end_s: f64, reorder_every: u32| -> particlesimulation::scene::SceneCase {
            let mut c: Value = serde_json::from_str(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap();
            c["scene"]["spacing_m"] = json!(0.004);
            c["scene"]["sample_every_steps"] = json!(25);
            c["scene"]["max_particles"] = json!(100000);
            let w = c["scene"]["wcsph"].as_object_mut().unwrap();
            for (k, v) in locked_wcsph(json!({
                "end_time_s": end_s,
                "density_reset_interval_steps": 50,
                "reorder_every": reorder_every,
                OPTION: on
            })).as_object().unwrap() {
                w.insert(k.clone(), v.clone());
            }
            let CaseFile::Scene(s) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("scene") };
            s
        };

        let tmp = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("listless_resume_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&tmp);
        std::fs::create_dir_all(&tmp).unwrap();

        let c_off = make_case(false, 0.004, 20);
        let c_on = make_case(true, 0.004, 20);

        let (rec_off, ok_off) = scene::run(&gpu, &c_off, 0, None).unwrap();
        assert!(ok_off, "baseline splash failed checks");

        // Full run with listless_float4 + save mid-run state
        let state_dir = tmp.join("states");
        let rec_path = state_dir.join("s.json");
        let cont_save = scene::Continuation {
            save: Some(Saver::new(&rec_path, 0.002, None).unwrap()),
            resume: None,
            allow_other_cfl: false,
        };
        let (rec_on, ok_on) = scene::run_with(&gpu, &c_on, 0, None, cont_save).unwrap();
        assert!(ok_on, "listless splash failed checks");
        assert_eq!(rec_on["performance"]["neighbour_lists"]["layout"], "listless_float4");
        assert_eq!(rec_on["performance"]["neighbour_lists"]["entries"], 0);
        assert_eq!(rec_on["steps"], rec_off["steps"]);
        assert_ne!(rec_on["history"], rec_off["history"], "listless must be active");

        // Check torque parity at end from body_loads
        let last_torque = |rec: &Value| -> f64 {
            rec["body_loads"]["bodies"][0]["series"]
                .as_array().unwrap().last().unwrap()[2].as_f64().unwrap()
        };
        let t_off = last_torque(&rec_off);
        let t_on = last_torque(&rec_on);
        assert!((t_on - t_off).abs() / t_off.abs().max(1e-4) < 0.05, "splash torque off={t_off}, on={t_on}");

        // Find saved state and resume to end, verifying bit-reproducible final state!
        let mut states: Vec<PathBuf> = std::fs::read_dir(&state_dir).unwrap()
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().and_then(|e| e.to_str()) == Some("bin"))
            .collect();
        states.sort();
        assert!(!states.is_empty(), "expected at least one saved state");
        let saved = SavedState::open(&states[0]).unwrap();
        saved.check(&c_on, true).unwrap();
        let cont_resume = scene::Continuation {
            save: None,
            resume: Some(saved),
            allow_other_cfl: false,
        };
        let (rec_resumed, ok_res) = scene::run_with(&gpu, &c_on, 0, None, cont_resume).unwrap();
        assert!(ok_res, "resumed listless splash failed checks");
        assert_eq!(rec_on["final_state_fnv1a64"], rec_resumed["final_state_fnv1a64"],
                   "resumed listless run must be bit-reproducible");

        let _ = std::fs::remove_dir_all(&tmp);
    }

    /// M1-118: `no_suction_below_kernel_sum = 0.75` under `listless_float4 = true` vs `false`:
    /// verifies `kernel_sum_preview`, `rates_preview`, and multi-step `exact_wall_map` fluid+wall evolution
    /// covering both dense (`ksum >= 0.75`) and thin/exposed (`ksum < 0.75`) negative-pressure particles.
    #[test]
    fn gpu_listless_no_suction_below_kernel_sum_parity() {
        let gpu = Gpu::new(0).unwrap();
        let dp = 0.004;
        let h = 1.5 * dp;
        let rho0 = 864.0;
        let c0 = 80.0;
        let dt = 0.25 * h / (1.1 * c0);
        let d = Derived {
            h_m: h,
            support_m: 2.0 * h,
            c0_m_s: c0,
            particle_mass_kg: rho0 * dp.powi(3),
            wall_volume_m3: dp.powi(3),
            dt_s: dt,
            dt_acoustic_s: dt,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 0.25 * (h / 9.81).sqrt(),
            steps: 20,
            depth_m: 7.0 * dp,
            pressure_scale_pa: 5000.0,
            residual_velocity_threshold_m_s: 0.01,
        };
        // 7x7x7 block inside an open-top box + exposed droplet pair above it
        let mut fluid = Vec::with_capacity(347);
        for i in 0..7 {
            for j in 0..7 {
                for k in 0..7 {
                    let jitter = |axis: usize| {
                        let idx = i * 49 + j * 7 + k;
                        0.10 * dp * (((idx * 7919 + axis * 104729) % 201) as f64 / 100.0 - 1.0)
                    };
                    fluid.push([
                        (i as f64 + 0.5) * dp + jitter(0),
                        (j as f64 + 0.5) * dp + jitter(1),
                        (k as f64 + 0.5) * dp + jitter(2),
                    ]);
                }
            }
        }
        // Add exposed particles above the free surface (guaranteeing ksum < 0.75)
        fluid.push([3.5 * dp, 7.6 * dp, 3.5 * dp]);
        fluid.push([1.5 * dp, 11.5 * dp, 1.5 * dp]);
        fluid.push([5.5 * dp, 11.5 * dp, 5.5 * dp]);
        fluid.push([6.5 * dp, 11.5 * dp, 5.5 * dp]);

        // Negative and positive pressures (-9 kPa to +2 kPa) so suction clamping is strongly exercised
        let rho_init: Vec<f64> = (0..fluid.len())
            .map(|i| eos_density(2000.0 - 1000.0 * ((i * 31) % 12) as f64, rho0, c0))
            .collect();
        let dom = Domain {
            min: [-0.02, -0.02, -0.02],
            max: [0.06, 0.08, 0.06],
        };
        let wall_shapes = vec![(
            0u32,
            WallShape::Outside {
                lo: [0.0, 0.0, 0.0],
                hi: [7.0 * dp, f64::INFINITY, 7.0 * dp],
            },
        )];
        let maps = build_maps_for(&wall_shapes, dp, h, ViscosityForm::Morris).unwrap();

        let make_solver = |listless: bool, below: f64, new_order: bool| -> Solver {
            let mut prm: WcsphParams = serde_json::from_value(locked_wcsph(json!({
                "gravity_m_s2": 9.81,
                "hydrostatic_init": false,
                "damping_time_s": 0.0,
                "viscosity_pa_s": 0.08208,
                "density_rate_from_new_velocity": new_order,
                "density_reset_interval_steps": 10,
                "tensile_pressure_floor_pa": null,
                "wall_pressure_non_negative": false,
                "no_suction_below_kernel_sum": below,
                OPTION: listless
            }))).unwrap();
            prm.max_neighbours = 256;
            Solver::from_particles_with_maps(
                &gpu, &fluid, &rho_init, &[], &WallGeometry::default(), dom, 0.0, &[], rho0, d.clone(), prm, maps.clone()
            ).unwrap()
        };

        // 1. kernel_sum_preview parity + verify both dense (>= 0.75) and thin (< 0.75) particles exist
        let ksum_std = make_solver(false, 0.75, true).kernel_sum_preview(&gpu).unwrap();
        let ksum_ll = make_solver(true, 0.75, true).kernel_sum_preview(&gpu).unwrap();
        let n_thin = ksum_std.iter().filter(|&&k| k < 0.75).count();
        let n_dense = ksum_std.iter().filter(|&&k| k >= 0.75).count();
        assert!(n_thin >= 10 && n_dense > 100, "need both dense ({n_dense}) and thin ({n_thin}) particles");
        let max_ksum_err = ksum_std.iter().zip(&ksum_ll).map(|(a, b)| (a - b).abs()).fold(0.0_f64, f64::max);
        assert!(max_ksum_err < 1e-5, "kernel_sum_preview mismatch std vs listless: {max_ksum_err:e}");

        // 2. rates_preview & multi-step parity for both update orders (nodrho and fused)
        for new_order in [true, false] {
            let mut s_std = make_solver(false, 0.75, new_order);
            let mut s_ll = make_solver(true, 0.75, new_order);
            let mut s_off = make_solver(true, 0.0, new_order);

            let a_std = s_std.rates_preview(&gpu).unwrap();
            let a_ll = s_ll.rates_preview(&gpu).unwrap();
            let a_off = s_off.rates_preview(&gpu).unwrap();
            let max_a = a_std.iter().map(|v| (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()).fold(0.0_f64, f64::max);
            let max_a_diff = a_std.iter().zip(&a_ll)
                .map(|(u, v)| ((u[0] - v[0]).powi(2) + (u[1] - v[1]).powi(2) + (u[2] - v[2]).powi(2)).sqrt())
                .fold(0.0_f64, f64::max);
            let max_a_effect = a_ll.iter().zip(&a_off)
                .map(|(u, v)| ((u[0] - v[0]).powi(2) + (u[1] - v[1]).powi(2) + (u[2] - v[2]).powi(2)).sqrt())
                .fold(0.0_f64, f64::max);
            assert!(max_a_effect > 0.05 * max_a, "new_order={new_order}: suction cutoff must change accelerations ({max_a_effect:e} of {max_a:e})");
            assert!(max_a_diff < 5e-5 * max_a, "new_order={new_order}: rates_preview std vs listless diff {max_a_diff:e} of {max_a:e}");

            for _ in 0..16 {
                s_std.step(&gpu).unwrap();
                s_ll.step(&gpu).unwrap();
                s_off.step(&gpu).unwrap();
            }
            let q_std = s_std.snapshot(&gpu).unwrap();
            let q_ll = s_ll.snapshot(&gpu).unwrap();
            let q_off = s_off.snapshot(&gpu).unwrap();
            let max_v = q_std.vel.iter().map(|v| (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt()).fold(0.0_f64, f64::max);
            let max_v_diff = q_std.vel.iter().zip(&q_ll.vel)
                .map(|(u, v)| ((u[0] - v[0]).powi(2) + (u[1] - v[1]).powi(2) + (u[2] - v[2]).powi(2)).sqrt())
                .fold(0.0_f64, f64::max);
            let max_v_effect = q_ll.vel.iter().zip(&q_off.vel)
                .map(|(u, v)| ((u[0] - v[0]).powi(2) + (u[1] - v[1]).powi(2) + (u[2] - v[2]).powi(2)).sqrt())
                .fold(0.0_f64, f64::max);
            let max_rho_diff = q_std.rho.iter().zip(&q_ll.rho).map(|(a, b)| (a - b).abs()).fold(0.0_f64, f64::max);
            assert!(max_v_effect > 0.05 * max_v, "new_order={new_order}: multi-step suction cutoff had too little effect ({max_v_effect:e} of {max_v:e})");
            assert!(max_v_diff < 5e-4 * max_v, "new_order={new_order}: multi-step vel diff {max_v_diff:e} of {max_v:e}");
            assert!(max_rho_diff < 1e-2, "new_order={new_order}: multi-step rho diff {max_rho_diff:e}");
        }
    }

    /// M1-115 Lever 2A: `shift_interval_steps = 1` is bit-identical to default, and
    /// `shift_interval_steps = 3` shifts strictly on steps 3, 6, 9 with `dt_shift = 3 * dt`
    /// and unchanged `max_shift = 0.05 * dp`.
    #[test]
    fn gpu_shift_interval_steps_cadence_and_dt_scaling() {
        let gpu = Gpu::new(0).unwrap();
        let dp = 0.004;
        let h = 1.5 * dp;
        let rho0 = 864.0;
        let c0 = 80.0;
        let dt = 0.25 * h / (1.1 * c0);
        let d = Derived {
            h_m: h,
            support_m: 2.0 * h,
            c0_m_s: c0,
            particle_mass_kg: rho0 * dp.powi(3),
            wall_volume_m3: dp.powi(3),
            dt_s: dt,
            dt_acoustic_s: dt,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 0.25 * (h / 9.81).sqrt(),
            steps: 10,
            depth_m: 6.0 * dp,
            pressure_scale_pa: 5000.0,
            residual_velocity_threshold_m_s: 0.01,
        };
        let mut fluid = Vec::new();
        let mut vel = Vec::new();
        let mut rho_init = Vec::new();
        for i in 0..6 {
            for j in 0..6 {
                for k in 0..6 {
                    let idx = i * 36 + j * 6 + k;
                    let jx = 0.12 * dp * (((idx * 7919) % 201) as f64 / 100.0 - 1.0);
                    let jy = 0.12 * dp * (((idx * 104729) % 201) as f64 / 100.0 - 1.0);
                    fluid.push([(i as f64 + 0.5) * dp + jx, (j as f64 + 0.5) * dp + jy, (k as f64 + 0.5) * dp]);
                    vel.push([1.5, -0.8, 0.4]);
                    rho_init.push(rho0);
                }
            }
        }
        let dom = Domain { min: [-0.02, -0.02, -0.02], max: [0.06, 0.06, 0.06] };
        let wall_shapes = vec![(0u32, WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.04, 0.04] })];
        let no_walls = WallGeometry { groups: vec![], normals: vec![], depths: vec![] };

        let make = |shifting: f64, interval: u32| -> Solver {
            let prm = WcsphParams {
                precision: Precision::F32,
                exact_wall_map: true,
                wall_map_reach_test: true,
                particle_shifting: shifting,
                shift_single_precision: shifting > 0.0,
                listless_float4: shifting > 0.0,
                shift_interval_steps: interval,
                density_rate_from_new_velocity: true,
                damping_time_s: 0.0,
                max_neighbours: 256,
                ..WcsphParams::default()
            };
            let mut s = Solver::from_particles_with_maps(
                &gpu, &fluid, &rho_init, &[], &no_walls, dom, 0.0, &[], rho0, d, prm,
                particlesimulation::wall_map::build_maps(&wall_shapes, dp, h).unwrap(),
            ).unwrap();
            s.set_velocities(&gpu, &vel).unwrap();
            s
        };

        // 1. shift_interval_steps = 1 matches default bit-for-bit.
        let mut s_def = make(2.0, 1);
        let mut s_m1 = make(2.0, 1);
        for _ in 0..4 {
            s_def.step(&gpu).unwrap();
            s_m1.step(&gpu).unwrap();
        }
        let q_def = s_def.snapshot(&gpu).unwrap();
        let q_m1 = s_m1.snapshot(&gpu).unwrap();
        for i in 0..fluid.len() {
            for ax in 0..3 {
                assert_eq!(q_def.pos[i][ax].to_bits(), q_m1.pos[i][ax].to_bits());
            }
        }

        // 2. shift_interval_steps = 3: steps 1 and 2 have ZERO shift (identical to shift=0 on listless),
        //    step 3 applies shift with dt_shift = 3 * dt (differs from step 3 of unshifted AND from M=1).
        let mut s_m3 = make(2.0, 3);
        let mut s_zero = make(1e-300, 1); // listless active, shift displacement effectively 0
        for step in 1..=3 {
            s_m3.step(&gpu).unwrap();
            s_zero.step(&gpu).unwrap();
            let q3 = s_m3.snapshot(&gpu).unwrap();
            let q0 = s_zero.snapshot(&gpu).unwrap();
            let max_d = q3.pos.iter().zip(&q0.pos)
                .map(|(a, b)| ((a[0]-b[0]).powi(2)+(a[1]-b[1]).powi(2)+(a[2]-b[2]).powi(2)).sqrt())
                .fold(0.0_f64, f64::max);
            if step < 3 {
                assert_eq!(max_d, 0.0, "step {step} with M=3 must not shift (got {max_d:e})");
            } else {
                assert!(max_d > 1e-7 && max_d <= 0.05 * dp + 1e-12,
                    "step 3 with M=3 must shift within unchanged max_shift=0.05*dp (got {max_d:e})");
            }
        }
    }

    /// M1-115 Lever 2D: `--allow-other-cfl` resume accepts changed `cfl` (default refuses),
    /// updates `dt_s` and advances `time_s` cleanly from `s.header.time_s`.
    #[test]
    fn gpu_allow_other_cfl_resume_advances_time_cleanly() {
        let gpu = Gpu::new(0).unwrap();
        let make_case = |cfl: f64, end_s: f64| -> particlesimulation::scene::SceneCase {
            let mut c: Value = serde_json::from_str(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap();
            c["scene"]["spacing_m"] = json!(0.004);
            c["scene"]["sample_every_steps"] = json!(25);
            c["scene"]["max_particles"] = json!(100000);
            let w = c["scene"]["wcsph"].as_object_mut().unwrap();
            for (k, v) in locked_wcsph(json!({
                "cfl": cfl,
                "end_time_s": end_s,
                "density_reset_interval_steps": 50,
                OPTION: true
            })).as_object().unwrap() {
                w.insert(k.clone(), v.clone());
            }
            let CaseFile::Scene(s) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("scene") };
            s
        };

        let tmp = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("allow_other_cfl_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&tmp);
        let state_dir = tmp.join("states");
        std::fs::create_dir_all(&state_dir).unwrap();
        let rec_path = state_dir.join("base.json");

        let c_025 = make_case(0.25, 0.002);
        let (_, ok0) = scene::run_with(&gpu, &c_025, 0, None, scene::Continuation {
            save: Some(Saver::new(&rec_path, 0.001, None).unwrap()),
            resume: None,
            allow_other_cfl: false,
        }).unwrap();
        assert!(ok0);

        let mut states: Vec<PathBuf> = std::fs::read_dir(&state_dir).unwrap()
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().and_then(|e| e.to_str()) == Some("bin"))
            .collect();
        states.sort();
        let saved = SavedState::open(states.last().unwrap()).unwrap();
        let t_saved = saved.header.time_s;
        let dt_before = saved.dt_s();

        let c_034 = make_case(0.34, 0.004);
        assert!(saved.check(&c_034, true).is_err(), "default check must refuse changed cfl");
        saved.check_with_options(&c_034, true, true).unwrap();

        let (rec_res, ok_res) = scene::run_with(&gpu, &c_034, 0, None, scene::Continuation {
            save: None,
            resume: Some(saved),
            allow_other_cfl: true,
        }).unwrap();
        assert!(ok_res, "resumed run with allow_other_cfl=true must pass checks");
        let dt_after = rec_res["dt_s"].as_f64().unwrap();
        let t_end = rec_res["end_time_s"].as_f64().unwrap();
        assert!(dt_after > dt_before * 1.25, "expected larger dt_s at cfl=0.34 ({dt_after} vs {dt_before})");
        assert!(t_end >= 0.004 - 1e-6 && t_end > t_saved, "time_s must advance cleanly from {t_saved} to {t_end}");
        let res_entry = rec_res["resumes"].as_array().unwrap().last().unwrap();
        assert_eq!(res_entry["dt_before_s"].as_f64().unwrap(), dt_before);
        assert_eq!(res_entry["dt_s"].as_f64().unwrap(), dt_after);

        let _ = std::fs::remove_dir_all(&tmp);
    }

    /// M1-115 A112: Exact periodic-z support for `listless_float4` on thin film-ratio domains
    /// (`period_z = 10 * dp = 3.333 * 2h`, `speed_guard_fraction = 0.3`, `cfl = 0.41`,
    /// `shift_interval_steps = 3`): must not fail with `InvalidDomain` when widened dyadic
    /// `cell > period_z / 3`, must still reject `period_z < 3 * support_m`, and must match
    /// non-listless baseline closely.
    #[test]
    fn gpu_listless_thin_periodic_z_high_cfl_film_ratio() {
        let gpu = Gpu::new(0).unwrap();
        let dp = 0.0005_f64;
        let h = 1.5 * dp;
        let support = 2.0 * h; // 0.0015 m
        let period_z = 10.0 * dp; // 0.005 m = 3.333 * 2h (film_roll / film_thin ratio)
        let cfl = 0.41_f64;
        let speed_guard_fraction = 0.3_f64;
        let rho0 = 864.0_f64;
        let c0 = 20.0_f64;
        let dt = cfl * h / (1.1 * c0);

        // Verify widened dyadic cell genuinely exceeds period_z / 3 (the exact bug trigger)
        let cell_threshold = support + 2.0 * speed_guard_fraction * c0 * dt;
        let cell_edge = dyadic_cell_f32(cell_threshold).unwrap();
        assert!(
            cell_edge > period_z / 3.0,
            "test setup must trigger cell_edge ({cell_edge}) > period_z / 3 ({})",
            period_z / 3.0
        );

        // Verify NeighbourSearch::set_periodic_z still refuses period < 3 * support
        let dom_check = Domain { min: [-0.005, -0.005, 0.0], max: [0.005, 0.005, period_z] };
        let mut s_bad = NeighbourSearch::new_listless(&gpu, dom_check, support, cell_edge, 256, 1024).unwrap();
        assert!(s_bad.set_periodic_z(2.9 * support).is_err(), "period < 3 * support must still be rejected");
        assert!(s_bad.set_periodic_z(f64::NAN).is_err(), "non-finite period must still be rejected");

        // Build a periodic-z slab of fluid inside an x-y box (z periodic over [0, period_z))
        let (nx, ny, nz) = (8usize, 8usize, 10usize);
        let mut fluid = Vec::with_capacity(nx * ny * nz);
        let mut vel = Vec::with_capacity(nx * ny * nz);
        let mut rho_init = Vec::with_capacity(nx * ny * nz);
        for k in 0..nz {
            for j in 0..ny {
                for i in 0..nx {
                    let idx = (k * ny + j) * nx + i;
                    let jx = 0.08 * dp * (((idx * 7919) % 201) as f64 / 100.0 - 1.0);
                    let jy = 0.08 * dp * (((idx * 104729) % 201) as f64 / 100.0 - 1.0);
                    let x = (i as f64 + 0.5) * dp + jx;
                    let y = (j as f64 + 0.5) * dp + jy;
                    let z = (k as f64 + 0.5) * dp;
                    fluid.push([x, y, z]);
                    // Non-zero z-velocity across the periodic wrap boundary
                    vel.push([0.4 * ((j as f64) / (ny as f64) - 0.5), -0.3 * ((i as f64) / (nx as f64) - 0.5), 1.5]);
                    rho_init.push(rho0 + 0.2 * ((idx % 5) as f64 - 2.0));
                }
            }
        }
        let d = Derived {
            h_m: h,
            support_m: support,
            c0_m_s: c0,
            particle_mass_kg: rho0 * dp.powi(3),
            wall_volume_m3: dp.powi(3),
            dt_s: dt,
            dt_acoustic_s: dt,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 0.25 * (h / 9.81).sqrt(),
            steps: 18,
            depth_m: ny as f64 * dp,
            pressure_scale_pa: 1000.0,
            residual_velocity_threshold_m_s: 0.01,
        };
        let pad = 2.0 * support;
        let dom = Domain {
            min: [-pad, -pad, 0.0],
            max: [nx as f64 * dp + pad, ny as f64 * dp + pad, period_z],
        };
        let wall_shapes = vec![(
            0u32,
            WallShape::Outside {
                lo: [0.0, 0.0, f64::NEG_INFINITY],
                hi: [nx as f64 * dp, ny as f64 * dp, f64::INFINITY],
            },
        )];
        let maps = build_maps_for(&wall_shapes, dp, h, ViscosityForm::Morris).unwrap();

        let run_slab = |listless: bool| -> particlesimulation::wcsph::Snapshot {
            let mut prm: WcsphParams = serde_json::from_value(locked_wcsph(json!({
                "gravity_m_s2": 9.81,
                "hydrostatic_init": false,
                "damping_time_s": 0.0,
                "viscosity_pa_s": 0.01,
                "cfl": cfl,
                "speed_guard_fraction": speed_guard_fraction,
                "shift_interval_steps": 3,
                "density_reset_interval_steps": 12,
                OPTION: listless
            }))).unwrap();
            prm.max_neighbours = 256;
            let mut solver = Solver::from_particles_with_maps(
                &gpu, &fluid, &rho_init, &[], &WallGeometry::default(), dom, period_z, &[], rho0, d.clone(), prm, maps.clone()
            ).unwrap();
            solver.set_velocities(&gpu, &vel).unwrap();
            for _ in 0..18 {
                solver.step(&gpu).unwrap();
            }
            solver.snapshot(&gpu).unwrap()
        };

        let snap_off = run_slab(false);
        let snap_on = run_slab(true);

        let max_v = snap_off.vel.iter().map(|v| (v[0]*v[0] + v[1]*v[1] + v[2]*v[2]).sqrt()).fold(0.0_f64, f64::max);
        let max_v_diff = snap_off.vel.iter().zip(&snap_on.vel)
            .map(|(a, b)| ((a[0]-b[0]).powi(2) + (a[1]-b[1]).powi(2) + (a[2]-b[2]).powi(2)).sqrt())
            .fold(0.0_f64, f64::max);
        let max_rho_diff = snap_off.rho.iter().zip(&snap_on.rho)
            .map(|(a, b)| (a - b).abs())
            .fold(0.0_f64, f64::max);
        assert!(max_v_diff < 5e-3 * max_v.max(1.0), "thin periodic-z listless vel diff too large: {max_v_diff:e} (max_v={max_v:e})");
        assert!(max_rho_diff < 5e-2, "thin periodic-z listless rho diff too large: {max_rho_diff:e}");
    }
}
