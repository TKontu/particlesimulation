//! M1-116 Phase 1: block-sparse `4 x 4 x 4` exact-wall maps (`wcsph.wall_map_sparse`) GPU parity tests.
//!
//! Verifies that sparse maps produce bit-identical GPU states and wall loads compared to dense maps across:
//! - Standard `wall_map.cu` kernels (FP32/FP64, FP32/FP16 bricks, Morris & MonaghanCentral viscosity,
//!   `wall_map_reach_test`, `wall_map_guard`, `density_reset_two_sided`, `shift_wall_tangent_exact_normal`,
//!   `wall_map_ksum_lattice`, `wall_map_pinch_relief`).
//! - Fast multi-body `wall_map_fast.cu` (`cuda-floor-030` stack: `listless_float4` + `wall_map_reach_test` +
//!   `wall_map_half` + `wall_map_fast_f32` + `wall_map_pinch_relief` + `wall_map_sparse`).
#![cfg(feature = "gpu")]

use particlesimulation::kinematics::RotatingBody;
use particlesimulation::neighbours::Domain;
use particlesimulation::wall_map::{build_maps_with_sparse, WallShape};
use particlesimulation::wcsph::*;
use particlesimulation::Gpu;

const DP: f64 = 0.002;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const MASS: f64 = RHO0 * DP * DP * DP;
const C0: f64 = 30.0;
const GRAVITY: [f64; 3] = [0.0, -9.81, 0.0];

fn multi_body_scene() -> (Vec<(u32, WallShape)>, Vec<RotatingBody>, Vec<[f64; 3]>, Vec<[f64; 3]>, Vec<f64>) {
    let shapes = vec![
        (0, WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [0.06, 0.05, 0.04] }),
        (1, WallShape::Cylinder { centre: [0.03, 0.025, 0.02], radius: 0.011, half_length: 0.008 }),
        (
            2,
            WallShape::Box {
                lo: [0.044, 0.006, 0.010],
                hi: [0.056, 0.032, 0.030],
                hole: Some(([0.044, 0.014, 0.016], [0.050, 0.024, 0.024])),
            },
        ),
    ];
    let bodies = vec![
        RotatingBody { origin_m: [0.03, 0.025, 0.02], axis: [0.0, 0.0, 1.0], omega_rad_s: 120.0, ramp_s: 0.01 },
        RotatingBody { origin_m: [0.05, 0.019, 0.02], axis: [0.0, 0.0, 1.0], omega_rad_s: 0.0, ramp_s: 0.0 },
    ];
    let mut x = Vec::new();
    let mut v = Vec::new();
    let mut rho = Vec::new();
    for ix in 1..29 {
        for iy in 1..24 {
            for iz in 1..19 {
                let p = [
                    (ix as f64 + 0.5) * DP + 1.3e-4,
                    (iy as f64 + 0.5) * DP - 1.1e-4,
                    (iz as f64 + 0.5) * DP + 1.7e-4,
                ];
                if !shapes.iter().all(|(_, s)| s.signed_distance(p) > 0.45 * DP) {
                    continue;
                }
                x.push(p);
                v.push([0.4 * (p[1] - 0.025), -0.3 * (p[0] - 0.03), 0.1 * (p[2] - 0.02)]);
                rho.push(RHO0 * (1.0 + 1.5e-3 * (0.025 - p[1]) / 0.025));
            }
        }
    }
    (shapes, bodies, x, v, rho)
}

fn make_solver(
    gpu: &Gpu,
    shapes: &[(u32, WallShape)],
    bodies: &[RotatingBody],
    x: &[[f64; 3]],
    v: &[[f64; 3]],
    rho: &[f64],
    prm: WcsphParams,
) -> Solver {
    let maps = build_maps_with_sparse(shapes, DP, H, prm.viscosity_form, prm.wall_map_sparse).unwrap();
    let dt = prm.cfl * H / C0;
    let d = Derived {
        h_m: H,
        support_m: 2.0 * H,
        c0_m_s: C0,
        particle_mass_kg: MASS,
        wall_volume_m3: DP.powi(3),
        dt_s: dt,
        dt_acoustic_s: dt,
        dt_viscous_s: f64::INFINITY,
        dt_body_force_s: 1.0,
        steps: 100,
        depth_m: 0.05,
        pressure_scale_pa: 1.0,
        residual_velocity_threshold_m_s: 0.0,
    };
    let mut s = Solver::from_particles_with_maps(
        gpu,
        x,
        rho,
        &[],
        &WallGeometry::default(),
        Domain { min: [-0.01; 3], max: [0.07, 0.06, 0.05] },
        0.0,
        bodies,
        RHO0,
        d,
        prm,
        maps,
    )
    .unwrap();
    s.gravity = GRAVITY;
    s.set_velocities(gpu, v).unwrap();
    s.record_loads = true;
    s
}

fn assert_solver_bit_identical(label: &str, gpu: &Gpu, a: &Solver, b: &Solver) {
    let sta = a.snapshot(gpu).unwrap();
    let stb = b.snapshot(gpu).unwrap();
    assert_eq!(sta.pos.len(), stb.pos.len(), "{label}: particle count");
    for i in 0..sta.pos.len() {
        for k in 0..3 {
            assert_eq!(
                sta.pos[i][k].to_bits(),
                stb.pos[i][k].to_bits(),
                "{label}: pos[{i}][{k}] {} vs {}",
                sta.pos[i][k],
                stb.pos[i][k]
            );
            assert_eq!(
                sta.vel[i][k].to_bits(),
                stb.vel[i][k].to_bits(),
                "{label}: vel[{i}][{k}] {} vs {}",
                sta.vel[i][k],
                stb.vel[i][k]
            );
        }
        assert_eq!(
            sta.rho[i].to_bits(),
            stb.rho[i].to_bits(),
            "{label}: rho[{i}] {} vs {}",
            sta.rho[i],
            stb.rho[i]
        );
    }
    let la = a.wall_loads(gpu).unwrap();
    let lb = b.wall_loads(gpu).unwrap();
    for g in 0..2 {
        for k in 0..3 {
            assert_eq!(
                la[g].force_n[k].to_bits(),
                lb[g].force_n[k].to_bits(),
                "{label}: load[{g}].force[{k}]"
            );
            assert_eq!(
                la[g].moment_origin_nm[k].to_bits(),
                lb[g].moment_origin_nm[k].to_bits(),
                "{label}: load[{g}].moment[{k}]"
            );
        }
    }
}

fn run_dense_vs_sparse(label: &str, gpu: &Gpu, base_prm: WcsphParams, steps: u32) {
    let (shapes, bodies, x, v, rho) = multi_body_scene();
    let mut prm_dense = base_prm.clone();
    prm_dense.wall_map_sparse = false;
    let mut prm_sparse = base_prm;
    prm_sparse.wall_map_sparse = true;

    let mut s_dense = make_solver(gpu, &shapes, &bodies, &x, &v, &rho, prm_dense);
    let mut s_sparse = make_solver(gpu, &shapes, &bodies, &x, &v, &rho, prm_sparse);

    for _ in 0..steps {
        s_dense.step(gpu).unwrap();
        s_sparse.step(gpu).unwrap();
    }

    assert_solver_bit_identical(label, gpu, &s_dense, &s_sparse);

    let rep_sparse = s_sparse.wall_map_report().expect("sparse report");
    assert!(rep_sparse.get("sparse").is_some(), "{label}: missing sparse report block");
    let rep_dense = s_dense.wall_map_report().expect("dense report");
    assert!(rep_dense.get("sparse").is_none(), "{label}: dense report must not include sparse block");
}

#[test]
fn gpu_sparse_matches_dense_wall_map_cu_variants() {
    let gpu = Gpu::new(0).expect("CUDA GPU");

    let prm_f64 = WcsphParams {
        exact_wall_map: true,
        wall_map_reach_test: true,
        wall_map_guard: true,
        wall_map_ksum_lattice: true,
        wall_map_corner_exact_normal: true,
        wall_map_corner_convex_only: true,
        shift_wall_tangent_exact_normal: true,
        particle_shifting: 2.0,
        density_reset_interval_steps: 5,
        density_reset_two_sided: true,
        density_rate_from_new_velocity: true,
        riemann_dissipation_limiter: true,
        wall_density_prescribed_velocity: true,
        precision: Precision::F64,
        ..WcsphParams::default()
    };
    run_dense_vs_sparse("wall_map.cu_f64_morris", &gpu, prm_f64.clone(), 20);

    let prm_central_half = WcsphParams {
        precision: Precision::F32,
        wall_map_half: true,
        wall_map_pinch_relief: true,
        viscosity_form: ViscosityForm::MonaghanCentral,
        viscous_cfl: 0.05,
        density_reset_two_sided: false,
        ..prm_f64
    };
    run_dense_vs_sparse("wall_map.cu_f32_half_central_pinch", &gpu, prm_central_half, 20);
}

#[test]
fn gpu_sparse_matches_dense_wall_map_fast_cuda_floor_030() {
    let gpu = Gpu::new(0).expect("CUDA GPU");

    let prm_fast_half = WcsphParams {
        exact_wall_map: true,
        wall_map_reach_test: true,
        wall_map_half: true,
        wall_map_fast_f32: true,
        wall_map_pinch_relief: true,
        wall_map_guard: true,
        wall_map_ksum_lattice: true,
        wall_map_corner_exact_normal: true,
        wall_map_corner_convex_only: true,
        shift_wall_tangent_exact_normal: true,
        shift_single_precision: true,
        listless_float4: true,
        particle_shifting: 2.0,
        density_reset_interval_steps: 5,
        density_rate_from_new_velocity: true,
        riemann_dissipation_limiter: true,
        wall_density_prescribed_velocity: true,
        precision: Precision::F32,
        ..WcsphParams::default()
    };
    run_dense_vs_sparse("wall_map_fast_half_cuda_floor_030", &gpu, prm_fast_half.clone(), 30);

    let prm_fast_f32_central = WcsphParams {
        wall_map_half: false,
        viscosity_form: ViscosityForm::MonaghanCentral,
        viscous_cfl: 0.05,
        ..prm_fast_half
    };
    run_dense_vs_sparse("wall_map_fast_f32_central", &gpu, prm_fast_f32_central, 20);
}

#[test]
fn gpu_sparse_rejects_mismatched_storage_flag() {
    let gpu = Gpu::new(0).expect("CUDA GPU");
    let shape = WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.04, 0.04] };
    let dense_maps = build_maps_with_sparse(&[(0, shape)], DP, H, ViscosityForm::Morris, false).unwrap();
    let prm_sparse = WcsphParams { exact_wall_map: true, wall_map_sparse: true, ..WcsphParams::default() };
    let dt = prm_sparse.cfl * H / C0;
    let d = Derived {
        h_m: H,
        support_m: 2.0 * H,
        c0_m_s: C0,
        particle_mass_kg: MASS,
        wall_volume_m3: DP.powi(3),
        dt_s: dt,
        dt_acoustic_s: dt,
        dt_viscous_s: f64::INFINITY,
        dt_body_force_s: 1.0,
        steps: 10,
        depth_m: 0.04,
        pressure_scale_pa: 1.0,
        residual_velocity_threshold_m_s: 0.0,
    };
    let err = Solver::from_particles_with_maps(
        &gpu,
        &[[0.02, 0.02, 0.02]],
        &[RHO0],
        &[],
        &WallGeometry::default(),
        Domain { min: [0.0; 3], max: [0.04; 3] },
        0.0,
        &[],
        RHO0,
        d,
        prm_sparse,
        dense_maps,
    )
    .err()
    .expect("must reject dense map when wall_map_sparse = true");
    assert!(err.to_string().contains("wall_map_sparse"), "{err}");
}
