//! M1-120 regression tests for `exact_wall_map` `start_angle_rad` pose rotation.
//! Verifies that bodies with non-zero `start_angle_rad` (e.g., FZG C-PT wheel at pi/24)
//! align their `WallMap` pose with `BodySolid::rest` across both classic and `cuda-floor-030`
//! (`wall_map_fast_f32` + `wall_map_half` + `wall_map_reach_test` + `listless_float4` + `listless_slim_f32`) paths.

#![cfg(feature = "gpu")]

use particlesimulation::case::{BodySpec, Shape};
use particlesimulation::gear_sump::{Housing, InvoluteGear};
use particlesimulation::saved_state::{SavedState, Saver};
use particlesimulation::scene::{self, Continuation, SceneCase};
use particlesimulation::wcsph::{DensityFollowsShift, Precision, WallPressure, WcsphParams};
use particlesimulation::Gpu;
use std::f64::consts::PI;

fn wcsph_profile(cuda_floor_030: bool) -> WcsphParams {
    if cuda_floor_030 {
        WcsphParams {
            h_ratio: 1.5,
            viscosity_pa_s: 864.0 * 95e-6,
            gravity_m_s2: 9.81,
            wall_layers: 3,
            cfl: 0.41,
            viscous_cfl: 0.125,
            guard_interval_steps: 50,
            hydrostatic_init: true,
            riemann_dissipation_limiter: true,
            riemann_dissipation_min_beta: 0.5,
            riemann_dissipation_gravity_cut: 0.018,
            riemann_dissipation_froude_scale: 40.0,
            wall_acceleration_pressure: true,
            precision: Precision::F32,
            density_diffusion_delta: 0.1,
            density_follows_shift: DensityFollowsShift::None,
            density_rate_from_new_velocity: true,
            density_reset_interval_steps: 100,
            density_reset_two_sided: true,
            density_reset_relaxation: 0.02,
            particle_shifting: 2.0,
            shift_interval_steps: 3,
            shift_single_precision: true,
            no_shift_at_walls: false,
            shift_tangent_at_walls: false,
            shift_wall_tangent_exact_normal: true,
            shift_wall_tangent_symmetric: false,
            tensile_pressure_floor_pa: Some(-100_000.0),
            wall_pressure: WallPressure::Pair,
            wall_dissipation_normal_only: true,
            exact_wall_map: true,
            wall_map_guard: true,
            wall_map_inward_damping: false,
            wall_map_ksum_lattice: true,
            wall_map_corner_exact_normal: true,
            wall_map_corner_convex_only: true,
            wall_map_reach_test: true,
            wall_map_half: true,
            listless_float4: true,
            wall_map_fast_f32: true,
            listless_slim_f32: true,
            end_time_s: 1.0,
            ..WcsphParams::default()
        }
    } else {
        WcsphParams {
            h_ratio: 1.5,
            viscosity_pa_s: 864.0 * 95e-6,
            gravity_m_s2: 9.81,
            wall_layers: 3,
            cfl: 0.25,
            viscous_cfl: 0.125,
            hydrostatic_init: true,
            riemann_dissipation_limiter: true,
            wall_acceleration_pressure: true,
            precision: Precision::F32,
            density_diffusion_delta: 0.1,
            density_rate_from_new_velocity: true,
            particle_shifting: 2.0,
            shift_wall_tangent_exact_normal: true,
            exact_wall_map: true,
            wall_map_guard: true,
            wall_map_ksum_lattice: true,
            wall_map_corner_exact_normal: true,
            wall_map_corner_convex_only: true,
            end_time_s: 1.0,
            ..WcsphParams::default()
        }
    }
}

fn fzg_cpt_2mm_case(cuda_floor_030: bool, steps: u64) -> SceneCase {
    let omega1 = 2.0 * PI * 540.0 / 60.0; // OP-03: 540 rpm CCW
    let omega2 = -omega1 * (16.0 / 24.0); // 360 rpm CW
    let mut case = SceneCase {
        housing: Housing { size_m: [0.260, 0.171, 0.056] },
        bodies: vec![
            BodySpec {
                label: "pinion".into(),
                shape: Shape::InvoluteGear(InvoluteGear {
                    centre_m: [0.08425, 0.0855, 0.028],
                    module_m: 4.5e-3,
                    teeth: 16,
                    pressure_angle_deg: 20.0,
                    profile_shift: 0.182,
                    tip_diameter_m: 82.5e-3,
                    root_diameter_m: 62.39e-3,
                    face_width_m: 14.0e-3,
                }),
                start_angle_rad: 0.0,
                omega_rad_s: Some(omega1),
                ramp_s: 0.05,
            },
            BodySpec {
                label: "wheel".into(),
                shape: Shape::InvoluteGear(InvoluteGear {
                    centre_m: [0.17575, 0.0855, 0.028],
                    module_m: 4.5e-3,
                    teeth: 24,
                    pressure_angle_deg: 20.0,
                    profile_shift: 0.171,
                    tip_diameter_m: 118.4e-3,
                    root_diameter_m: 98.29e-3,
                    face_width_m: 14.0e-3,
                }),
                start_angle_rad: PI / 24.0,
                omega_rad_s: Some(omega2),
                ramp_s: 0.05,
            },
        ],
        circulation: None,
        fill_height_m: 0.0533,
        spacing_m: 0.002,
        density_kg_m3: 864.0,
        sound_speed_m_s: 23.33,
        clearance_spacings: 0.5,
        max_particles: 1_000_000,
        sample_every_steps: 200,
        step_average_body_loads: false,
        wcsph: wcsph_profile(cuda_floor_030),
    };
    let d = case.derive().expect("derive FZG C-PT 2mm case");
    case.wcsph.end_time_s = (steps as f64 - 0.1) * d.dt_s;
    case
}

fn single_gear_case(start_angle_rad: f64, omega_rad_s: Option<f64>, steps: u64) -> SceneCase {
    let mut case = SceneCase {
        housing: Housing { size_m: [0.140, 0.120, 0.040] },
        bodies: vec![BodySpec {
            label: "gear".into(),
            shape: Shape::InvoluteGear(InvoluteGear {
                centre_m: [0.070, 0.060, 0.020],
                module_m: 4.5e-3,
                teeth: 16,
                pressure_angle_deg: 20.0,
                profile_shift: 0.182,
                tip_diameter_m: 82.5e-3,
                root_diameter_m: 62.39e-3,
                face_width_m: 14.0e-3,
            }),
            start_angle_rad,
            omega_rad_s,
            ramp_s: 0.02,
        }],
        circulation: None,
        fill_height_m: 0.045,
        spacing_m: 0.0025,
        density_kg_m3: 864.0,
        sound_speed_m_s: 20.0,
        clearance_spacings: 0.5,
        max_particles: 300_000,
        sample_every_steps: steps,
        step_average_body_loads: false,
        wcsph: wcsph_profile(true),
    };
    let d = case.derive().expect("derive single gear case");
    case.wcsph.end_time_s = (steps as f64 - 0.1) * d.dt_s;
    case
}

fn assert_fzg_meshing_aligned(gpu: &Gpu, cuda_floor_030: bool) {
    let label = if cuda_floor_030 { "cuda-floor-030" } else { "classic" };
    let case = fzg_cpt_2mm_case(cuda_floor_030, 200);
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let (res, pass) = scene::run(gpu, &case, free, None)
        .unwrap_or_else(|e| panic!("FZG 2mm ({label}) failed: {e}"));
    let acc = &res["acceptance"];
    let deep = acc["fluid_deeper_than_spacing_inside_bodies"].as_u64().unwrap();
    let outside = res["fluid_inside_housing_walls_end"]["inside"].as_u64().unwrap();
    let guard_totals = res["wall_map_guard"]["totals"].as_array().unwrap();
    let pinion_uses = guard_totals[1]["uses"].as_u64().unwrap();
    let wheel_uses = guard_totals[2]["uses"].as_u64().unwrap();
    eprintln!(
        "[{label}] pass={pass}, acceptance.pass={}, deep_inside={deep}, outside={outside}, guard_uses=(pinion={pinion_uses}, wheel={wheel_uses})",
        acc["pass"]
    );
    assert_eq!(acc["pass"], true, "[{label}] acceptance failed: {acc}");
    assert!(pass, "[{label}] scene::run pass=false");
    assert_eq!(deep, 0, "[{label}] fluid_deeper_than_spacing_inside_bodies={deep}");
    assert_eq!(outside, 0, "[{label}] fluid_inside_housing_walls_end.inside={outside}");
    assert!(
        wheel_uses < 500,
        "[{label}] wheel wall_map_guard uses={wheel_uses} (>= 500; pinion={pinion_uses})"
    );
}

#[test]
fn fzg_cpt_2mm_exact_wall_map_start_angle_classic_and_fast() {
    let gpu = Gpu::new(0).expect("CUDA GPU required");
    assert_fzg_meshing_aligned(&gpu, false);
    assert_fzg_meshing_aligned(&gpu, true);
}

#[test]
fn single_involute_gear_tooth_pitch_periodicity() {
    let gpu = Gpu::new(0).expect("CUDA GPU required");
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let pitch = 2.0 * PI / 16.0;
    let c0 = single_gear_case(0.0, Some(40.0), 100);
    let c1 = single_gear_case(pitch, Some(40.0), 100);
    let (r0, p0) = scene::run(&gpu, &c0, free, None).expect("gear start_angle=0");
    let (r1, p1) = scene::run(&gpu, &c1, free, None).expect("gear start_angle=2pi/z");
    assert!(p0 && p1, "both runs must pass acceptance");
    let g0 = r0["wall_map_guard"]["totals"][1]["uses"].as_u64().unwrap();
    let g1 = r1["wall_map_guard"]["totals"][1]["uses"].as_u64().unwrap();
    let t0 = r0["body_loads"]["bodies"][0]["series"].as_array().unwrap().last().unwrap()[2].as_f64().unwrap();
    let t1 = r1["body_loads"]["bodies"][0]["series"].as_array().unwrap().last().unwrap()[2].as_f64().unwrap();
    let u0 = r0["max_speed_m_s"].as_f64().unwrap();
    let u1 = r1["max_speed_m_s"].as_f64().unwrap();
    eprintln!(
        "[periodicity] guard=(0:{g0}, 2pi/z:{g1}), torque=(0:{t0:.6e}, 2pi/z:{t1:.6e}), max_u=(0:{u0:.6}, 2pi/z:{u1:.6})"
    );
    assert_eq!(r0["acceptance"]["fluid_deeper_than_spacing_inside_bodies"], 0);
    assert_eq!(r1["acceptance"]["fluid_deeper_than_spacing_inside_bodies"], 0);
    assert!((g0 as i64 - g1 as i64).abs() <= 5, "guard uses diverged: {g0} vs {g1}");
    assert!((t0 - t1).abs() <= 2e-2 * t0.abs().max(1e-3), "torque diverged: {t0} vs {t1}");
    assert!((u0 - u1).abs() <= 3e-2 * u0.max(1e-2), "max_u diverged: {u0} vs {u1}");
}

#[test]
fn stationary_rotated_gear_has_zero_penetration_and_near_zero_guard() {
    let gpu = Gpu::new(0).expect("CUDA GPU required");
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let c = single_gear_case(PI / 24.0, None, 100);
    let (res, pass) = scene::run(&gpu, &c, free, None).expect("stationary rotated gear");
    let deep = res["acceptance"]["fluid_deeper_than_spacing_inside_bodies"].as_u64().unwrap();
    let gear_uses = res["wall_map_guard"]["totals"][1]["uses"].as_u64().unwrap();
    eprintln!("[stationary] pass={pass}, deep_inside={deep}, gear_guard_uses={gear_uses}");
    assert!(pass, "acceptance failed: {}", res["acceptance"]);
    assert_eq!(deep, 0);
    assert!(gear_uses < 50, "stationary rotated gear guard uses too high: {gear_uses}");
}

#[test]
fn resumed_rotated_gear_pair_matches_uninterrupted_bit_identically() {
    let gpu = Gpu::new(0).expect("CUDA GPU required");
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let mut c = fzg_cpt_2mm_case(true, 100);
    c.spacing_m = 0.003; // lighter 3mm FZG pair for fast resume parity check
    c.sample_every_steps = 50;
    let d = c.derive().expect("derive 3mm FZG pair");
    c.wcsph.end_time_s = (100.0 - 0.1) * d.dt_s;
    let mid_t = (50.0 - 0.1) * d.dt_s;

    let tmp = std::env::temp_dir().join(format!("ps_m1_120_resume_{}", std::process::id()));
    std::fs::create_dir_all(&tmp).unwrap();
    let save_whole = Some(Saver::new(&tmp.join("whole.json"), mid_t, None).unwrap());
    let (whole, p_whole) = scene::run_with(
        &gpu,
        &c,
        free,
        None,
        Continuation { save: save_whole, resume: None, ..Default::default() },
    )
    .expect("uninterrupted rotated gear pair");
    assert!(p_whole, "whole run acceptance failed: {}", whole["acceptance"]);

    let mut states: Vec<_> = std::fs::read_dir(&tmp)
        .unwrap()
        .map(|e| e.unwrap().path())
        .filter(|p| p.to_str().unwrap().contains("whole.state_"))
        .collect();
    states.sort();
    let state = SavedState::open(&states[0]).unwrap();
    state.check(&c, true).unwrap();

    let save_resumed = Some(Saver::new(&tmp.join("resumed.json"), 1.0, None).unwrap());
    let (resumed, p_resumed) = scene::run_with(
        &gpu,
        &c,
        free,
        None,
        Continuation { save: save_resumed, resume: Some(state), ..Default::default() },
    )
    .expect("resumed rotated gear pair");
    std::fs::remove_dir_all(&tmp).unwrap();

    assert!(p_resumed, "resumed run acceptance failed: {}", resumed["acceptance"]);
    assert_eq!(
        resumed["final_state_fnv1a64"], whole["final_state_fnv1a64"],
        "resumed rotated gear pair must be bit-identical to uninterrupted run"
    );
    assert_eq!(
        resumed["wall_map_guard"]["totals"], whole["wall_map_guard"]["totals"],
        "resumed guard totals must match uninterrupted run"
    );
}
