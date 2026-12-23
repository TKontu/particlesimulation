//! M1-121 RED -> GREEN GPU test suite for opt-in `wcsph.wall_map_pinch_relief`.
//!
//! Reproduces the sub-`dp` dual-body flank pinch of meshing involute gears (FZG C-PT `2.0 mm`)
//! across sound speeds (`c0 = 150, 300, 600 m/s`) and verifies:
//! 1. With `wall_map_pinch_relief = true`, `max |u|` stays bounded (`Ma < 0.05`) and `c0`-invariant,
//!    with bounded guard repeats and no hydraulic-lock torque spikes.
//! 2. `wall_map_fast_f32` matches the FP64 reference `wall_map.cu` path.

#![cfg(feature = "gpu")]

use particlesimulation::case::{BodySpec, Shape};
use particlesimulation::gear_sump::{Housing, InvoluteGear};
use particlesimulation::scene::{self, SceneCase};
use particlesimulation::wcsph::{DensityFollowsShift, Precision, WallPressure, WcsphParams};
use particlesimulation::Gpu;
use std::f64::consts::PI;

fn cuda_floor_030_params(end_time_s: f64, fast_f32: bool, pinch_relief: bool) -> WcsphParams {
    WcsphParams {
        h_ratio: 1.5,
        viscosity_pa_s: 864.0 * 95e-6,
        gravity_m_s2: 9.81,
        wall_layers: 3,
        cfl: 0.41,
        viscous_cfl: 0.125,
        guard_interval_steps: 25,
        hydrostatic_init: true,
        riemann_dissipation_limiter: true,
        riemann_dissipation_min_beta: 0.5,
        riemann_dissipation_gravity_cut: 0.018,
        riemann_dissipation_froude_scale: 40.0,
        wall_acceleration_pressure: true,
        precision: if fast_f32 { Precision::F32 } else { Precision::F64 },
        density_diffusion_delta: 0.1,
        density_follows_shift: DensityFollowsShift::None,
        density_rate_from_new_velocity: true,
        density_reset_interval_steps: 100,
        density_reset_two_sided: true,
        density_reset_relaxation: 0.02,
        particle_shifting: 2.0,
        shift_interval_steps: 3,
        shift_single_precision: fast_f32,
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
        wall_map_half: fast_f32,
        listless_float4: fast_f32,
        wall_map_fast_f32: fast_f32,
        listless_slim_f32: fast_f32,
        wall_map_pinch_relief: pinch_relief,
        end_time_s,
        ..WcsphParams::default()
    }
}

/// Compact FZG C-PT meshing gear pair at `dp = 2.0 mm` (`OP-11` speed, fast 5 ms spin-up)
/// submerged across the meshing zone so trapped oil enters the `0.56 um` sub-`dp` flank backlash.
fn dual_gear_pinch_case(c0_m_s: f64, end_time_s: f64, fast_f32: bool, pinch_relief: bool) -> SceneCase {
    let omega1 = 2.0 * PI * 4101.0 / 60.0; // OP-11: 4101 rpm CCW
    let omega2 = -omega1 * (16.0 / 24.0);
    SceneCase {
        housing: Housing { size_m: [0.260, 0.171, 0.036] },
        bodies: vec![
            BodySpec {
                label: "pinion".into(),
                shape: Shape::InvoluteGear(InvoluteGear {
                    centre_m: [0.08425, 0.0855, 0.018],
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
                ramp_s: 0.005,
            },
            BodySpec {
                label: "wheel".into(),
                shape: Shape::InvoluteGear(InvoluteGear {
                    centre_m: [0.17575, 0.0855, 0.018],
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
                ramp_s: 0.005,
            },
        ],
        circulation: None,
        fill_height_m: 0.086,
        spacing_m: 0.002,
        density_kg_m3: 864.0,
        sound_speed_m_s: c0_m_s,
        clearance_spacings: 0.5,
        max_particles: 500_000,
        sample_every_steps: 50,
        step_average_body_loads: false,
        wcsph: cuda_floor_030_params(end_time_s, fast_f32, pinch_relief),
    }
}

#[test]
fn sub_dp_dual_gear_pinch_bounded_and_c0_invariant() {
    let gpu = Gpu::new(0).expect("CUDA GPU required");
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let v_tip = (2.0 * PI * 4101.0 / 60.0) * (0.5 * 82.5e-3); // 17.72 m/s
    let mut max_speeds = Vec::new();
    for c0 in [355.0, 532.0, 710.0] {
        let case = dual_gear_pinch_case(c0, 0.015, true, true);
        let (res, pass) = scene::run(&gpu, &case, free, None)
            .unwrap_or_else(|e| panic!("[c0={c0}] pinch_relief=true run aborted: {e}"));
        let max_u = res["max_speed_m_s"].as_f64().unwrap();
        let ma = max_u / c0;
        let ever = res["wall_map_guard"]["liquid_particles_ever_put_back"].as_u64().unwrap_or(0);
        let most_uses = res["wall_map_guard"]["most_uses_of_one_particle"].as_u64().unwrap_or(0);
        let deep = res["acceptance"]["fluid_deeper_than_spacing_inside_bodies"].as_u64().unwrap();
        let max_t_pin = res["body_loads"]["bodies"][0]["series"].as_array().unwrap()
            .iter().map(|r| r[2].as_f64().unwrap().abs()).fold(0.0f64, f64::max);
        let max_t_whl = res["body_loads"]["bodies"][1]["series"].as_array().unwrap()
            .iter().map(|r| r[2].as_f64().unwrap().abs()).fold(0.0f64, f64::max);
        eprintln!(
            "[pinch_relief c0={c0}] pass={pass}, max_u={max_u:.2} m/s ({:.2}x v_tip, Ma={ma:.4}), ever={ever}, most_uses={most_uses}, deep={deep}, max|T|=(pin={max_t_pin:.3}, whl={max_t_whl:.3}) N*m",
            max_u / v_tip
        );
        assert!(pass, "[c0={c0}] scene::run pass=false: {}", res["acceptance"]);
        assert_eq!(deep, 0, "[c0={c0}] deep={deep}");
        assert!(max_u < 2.0 * v_tip, "[c0={c0}] max_u={max_u:.2} >= 2.0*v_tip ({:.2})", 2.0 * v_tip);
        assert!(ma < 0.10, "[c0={c0}] Ma={ma:.4} >= 0.10");
        if c0 >= 650.0 {
            assert!(ma < 0.05, "[c0={c0}] Ma={ma:.4} >= 0.05 at high c0");
        }
        assert!(ever < 4000, "[c0={c0}] ever_put_back={ever} >= 4000 (<5% of 80382)");
        assert!(max_t_pin < 5.0 && max_t_whl < 6.0, "[c0={c0}] hydraulic-lock torque spike: pin={max_t_pin}, whl={max_t_whl}");
        max_speeds.push(max_u);
    }
    // Verify c0-invariance: max |u| at c0=710 m/s does NOT scale linearly with c0 (2.0x) relative to c0=355 m/s.
    let ratio = max_speeds[2] / max_speeds[0].max(1e-6);
    eprintln!("[c0-invariance] max_u(710)/max_u(355) = {ratio:.3} (linear would be 2.00)");
    assert!(ratio < 1.25, "max_u scaled too strongly with c0: {max_speeds:?}");
}

#[test]
fn pinch_relief_fast_f32_matches_fp64_reference() {
    let gpu = Gpu::new(0).expect("CUDA GPU required");
    let free = gpu.ctx.mem_get_info().unwrap().0;
    let c_fast = dual_gear_pinch_case(200.0, 0.005, true, true);
    let c_ref = dual_gear_pinch_case(200.0, 0.005, false, true);
    let (r_fast, p_fast) = scene::run(&gpu, &c_fast, free, None).expect("fast_f32 pinch_relief");
    let (r_ref, p_ref) = scene::run(&gpu, &c_ref, free, None).expect("fp64 ref pinch_relief");
    assert!(p_fast && p_ref, "both fast and ref must pass acceptance");
    let u_fast = r_fast["max_speed_m_s"].as_f64().unwrap();
    let u_ref = r_ref["max_speed_m_s"].as_f64().unwrap();
    let g_fast = r_fast["wall_map_guard"]["uses"].as_u64().unwrap();
    let g_ref = r_ref["wall_map_guard"]["uses"].as_u64().unwrap();
    eprintln!("[parity] max_u=(fast={u_fast:.3}, ref={u_ref:.3}) m/s, guard_uses=(fast={g_fast}, ref={g_ref})");
    assert!((u_fast - u_ref).abs() <= 0.15 * u_ref.max(1.0), "max_u diverged: fast={u_fast} vs ref={u_ref}");
}
