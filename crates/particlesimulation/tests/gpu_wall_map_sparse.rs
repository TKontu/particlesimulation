//! M1-116 Phase 1: block-sparse `4 x 4 x 4` exact-wall maps (`wcsph.wall_map_sparse`) GPU parity tests.
//!
//! Verifies that sparse maps produce bit-identical GPU states and wall loads compared to dense maps across:
//! - Standard `wall_map.cu` kernels (FP32/FP64, FP32/FP16 bricks, Morris & MonaghanCentral viscosity,
//!   `wall_map_reach_test`, `wall_map_guard`, `density_reset_two_sided`, `shift_wall_tangent_exact_normal`,
//!   `wall_map_ksum_lattice`, `wall_map_pinch_relief`).
//! - Fast multi-body `wall_map_fast.cu` (`cuda-floor-030` stack: `listless_float4` + `wall_map_reach_test` +
//!   `wall_map_half` + `wall_map_fast_f32` + `wall_map_pinch_relief` + `wall_map_sparse`).
#![cfg(feature = "gpu")]

use particlesimulation::case::{BodySpec, Geometry, Housing, SceneCase, Shape};
use particlesimulation::gpu::Gpu;
use particlesimulation::scene::build_solver;
use particlesimulation::wall_map::{build_maps_with_sparse, WallShape};
use particlesimulation::wcsph::{Precision, Solver, ViscosityForm, WcsphParams};

fn multi_body_scene(prm: WcsphParams) -> SceneCase {
    let mut case = SceneCase {
        name: "sparse_parity_test".into(),
        spacing_m: 0.004,
        density_kg_m3: 885.0,
        fill_height_m: 0.032,
        housing: Housing {
            size_m: [0.096, 0.064, 0.048],
            gravity_m_s2: [0.0, -9.81, 0.0],
        },
        bodies: vec![
            BodySpec {
                label: "disk".into(),
                shape: Shape::Cylinder {
                    centre_m: [0.048, 0.032, 0.024],
                    radius_m: 0.016,
                    length_m: 0.012,
                },
                axis: [0.0, 0.0, 1.0],
                omega_rad_s: 120.0,
                ramp_s: 0.01,
                start_angle_rad: 0.0,
            },
            BodySpec {
                label: "baffle".into(),
                shape: Shape::Box {
                    lo_m: [0.072, 0.008, 0.012],
                    hi_m: [0.084, 0.036, 0.036],
                },
                axis: [0.0, 0.0, 1.0],
                omega_rad_s: 0.0,
                ramp_s: 0.0,
                start_angle_rad: 0.0,
            },
        ],
        collector: None,
        circulation: None,
        wcsph: prm,
    };
    case.wcsph.exact_wall_map = true;
    case
}

fn assert_solver_bit_identical(label: &str, gpu: &Gpu, a: &Solver, b: &Solver) {
    let (pa, va, ra) = a.read_state(gpu).unwrap();
    let (pb, vb, rb) = b.read_state(gpu).unwrap();
    assert_eq!(pa.len(), pb.len(), "{label}: particle count");
    for i in 0..pa.len() {
        for k in 0..3 {
            assert_eq!(
                pa[i][k].to_bits(),
                pb[i][k].to_bits(),
                "{label}: pos[{i}][{k}] {} vs {}",
                pa[i][k],
                pb[i][k]
            );
            assert_eq!(
                va[i][k].to_bits(),
                vb[i][k].to_bits(),
                "{label}: vel[{i}][{k}] {} vs {}",
                va[i][k],
                vb[i][k]
            );
        }
        assert_eq!(
            ra[i].to_bits(),
            rb[i].to_bits(),
            "{label}: rho[{i}] {} vs {}",
            ra[i],
            rb[i]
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
    let mut prm_dense = base_prm.clone();
    prm_dense.wall_map_sparse = false;
    let mut prm_sparse = base_prm;
    prm_sparse.wall_map_sparse = true;

    let case_dense = multi_body_scene(prm_dense);
    let case_sparse = multi_body_scene(prm_sparse);

    let (mut s_dense, _, _) = build_solver(gpu, &case_dense).unwrap();
    let (mut s_sparse, _, _) = build_solver(gpu, &case_sparse).unwrap();

    for _ in 0..steps {
        s_dense.step(gpu).unwrap();
        s_sparse.step(gpu).unwrap();
    }

    assert_solver_bit_identical(label, gpu, &s_dense, &s_sparse);

    // Verify wall_map_report reports sparse metadata and smaller or valid bytes.
    let rep_sparse = s_sparse.wall_map_report().expect("sparse report");
    assert!(rep_sparse.get("sparse").is_some(), "{label}: missing sparse report block");
    let rep_dense = s_dense.wall_map_report().expect("dense report");
    assert!(rep_dense.get("sparse").is_none(), "{label}: dense report must not include sparse block");
}

#[test]
fn gpu_sparse_matches_dense_wall_map_cu_variants() {
    let gpu = Gpu::new().expect("CUDA GPU");

    // 1. Classic FP64 + Morris + reach + guard + exact-normal shift + two-sided reset + ksum_lattice.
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

    // 2. FP32 + Half bricks + MonaghanCentral viscosity + pinch relief.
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
    let gpu = Gpu::new().expect("CUDA GPU");

    // Full cuda-floor-030 stack: listless_float4 + wall_map_reach_test + wall_map_half + wall_map_fast_f32 + wall_map_pinch_relief.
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

    // Also test wall_map_fast with f32 bricks + MonaghanCentral.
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
    let gpu = Gpu::new().expect("CUDA GPU");
    let shape = WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.04, 0.04] };
    let dp = 0.004;
    let h = 1.5 * dp;
    let dense_maps = build_maps_with_sparse(&[(0, shape.clone())], dp, h, ViscosityForm::Morris, false).unwrap();
    let prm_sparse = WcsphParams { exact_wall_map: true, wall_map_sparse: true, ..WcsphParams::default() };
    let case = multi_body_scene(prm_sparse.clone());
    let st = case.initial_state().unwrap();
    let d = particlesimulation::wcsph::derive_for(&case.housing, dp, case.density_kg_m3, case.fill_height_m, &prm_sparse, 0.0).unwrap();
    let err = Solver::from_particles_with_maps(
        &gpu,
        &st.fluid,
        &vec![case.density_kg_m3; st.fluid.len()],
        &[],
        &Default::default(),
        particlesimulation::neighbours::Domain { min: [0.0; 3], max: case.housing.size_m },
        0.0,
        &[],
        case.density_kg_m3,
        d,
        prm_sparse,
        dense_maps,
    )
    .err()
    .expect("must reject dense map when wall_map_sparse = true");
    assert!(err.to_string().contains("wall_map_sparse"), "{err}");
}
