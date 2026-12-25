//! M1-064: `density_reset_interval_steps`. Every so many steps the density becomes the larger of the kernel sum over the particle
//! positions (walls included) and the rest density. The host tests need no device; the others need one (`--features gpu`).
use particlesimulation::wcsph::*;

const DP: f64 = 0.004;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const M: f64 = RHO0 * DP * DP * DP;

/// Reset densities of `fluid` by the host oracle, every pair visited.
fn oracle(fluid: &[[f64; 3]], walls: &[[f64; 3]], mass: f64) -> Vec<f64> {
    let far = |a: &[f64; 3], b: &[f64; 3]| (0..3).map(|k| (a[k] - b[k]).powi(2)).sum::<f64>().sqrt();
    (0..fluid.len()).map(|i| {
        let f: Vec<f64> = (0..fluid.len()).filter(|&j| j != i).map(|j| far(&fluid[i], &fluid[j])).collect();
        let w: Vec<f64> = walls.iter().map(|x| far(&fluid[i], x)).collect();
        reset_density(&f, &w, mass, DP.powi(3), H, RHO0)
    }).collect()
}

fn at(i: i32, j: i32, k: i32) -> [f64; 3] { [i, j, k].map(|q| (q as f64 + 0.5) * DP) }

/// A basin of 7 x 7 x 7 liquid particles on three layers of floor and side walls, open at the top.
fn basin() -> (Vec<[f64; 3]>, Vec<[f64; 3]>) {
    let (mut fluid, mut walls) = (Vec::new(), Vec::new());
    for j in -3..7 { for i in -3..10 { for k in -3..10 {
        if j >= 0 && (0..7).contains(&i) && (0..7).contains(&k) { fluid.push(at(i, j, k)) } else { walls.push(at(i, j, k)) }
    } } }
    (fluid, walls)
}

/// Moved by up to 15 % of the spacing in each direction, so the sum is above rest at some places and below at others.
#[cfg(feature = "gpu")]
fn stirred(mut x: Vec<[f64; 3]>) -> Vec<[f64; 3]> {
    for (i, p) in x.iter_mut().enumerate() { for (k, c) in p.iter_mut().enumerate() { *c += 0.15 * DP * (((i * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0); } }
    x
}

#[test]
fn host_default_interval_and_due_once_per_interval_from_the_first_step() {
    let d = WcsphParams::default();
    assert_eq!(d.density_reset_interval_steps, 100);
    assert!((0..50).all(|k| !density_reset_due(0, k)));
    let j: WcsphParams = serde_json::from_str(r#"{"density_reset_interval_steps": 13}"#).unwrap();
    assert_eq!((0..40).filter(|&k| density_reset_due(j.density_reset_interval_steps, k)).collect::<Vec<u64>>(), [0, 13, 26, 39]);
    assert_eq!(serde_json::to_value(&j).unwrap()["density_reset_interval_steps"], 13, "the run record shows it");
}

#[test]
fn host_sum_is_rest_on_the_lattice_and_at_a_surface_and_higher_where_crowded() {
    let (fluid, walls) = basin();
    let rest = oracle(&fluid, &walls, M);
    assert!(rest.iter().all(|r| (r / RHO0 - 1.0).abs() < 1e-12), "walls complete the lattice, the surface is held at rest");
    // Without walls every side is a free surface.
    assert!(oracle(&fluid, &[], M).iter().all(|r| (r / RHO0 - 1.0).abs() < 1e-12));
    // Squeezed by 1 % in each direction: 3 % denser inside (the kernel sum is not exact off the lattice spacing).
    let near: Vec<_> = fluid.iter().map(|p| p.map(|c| 0.99 * c)).collect();
    let mid = 3 * 49 + 3 * 7 + 3;
    let rise = oracle(&near, &[], M)[mid] / RHO0 - 1.0;
    assert!((rise - 0.03).abs() < 0.005, "{rise}");
    // A particle 0.3 spacings inside the floor with liquid above it is too dense, one alone is not (M1-059, test 2).
    let mut sunk = fluid.clone();
    let low = 3 * 7 + 3;
    sunk[low][1] = -0.3 * DP;
    let dense = oracle(&sunk, &walls, M)[low] / RHO0 - 1.0;
    assert!(dense > 0.03 && dense < 0.15, "{dense}");
    assert_eq!(oracle(&[sunk[low]], &[], M), [RHO0]);
}

#[test]
fn host_two_sided_reset_controls_and_oracle() {
    let d = WcsphParams::default();
    assert!(d.density_reset_two_sided);
    assert_eq!(serde_json::to_value(&d).unwrap()["density_reset_two_sided"], true);
    let bad: WcsphParams = serde_json::from_str(r#"{"density_reset_interval_steps": 0, "density_reset_two_sided": true}"#).unwrap();
    assert!(validate_run_controls(&bad).unwrap_err().contains("density_reset_interval_steps"));
    let ok: WcsphParams = serde_json::from_str(r#"{"density_reset_interval_steps": 10, "density_reset_two_sided": true}"#).unwrap();
    validate_run_controls(&ok).unwrap();
    assert_eq!(serde_json::to_value(&ok).unwrap()["density_reset_two_sided"], true);

    let c0 = 100.0;
    // Inside Marrone 2h band: always one-sided max(rho0, rho0 * S).
    assert_eq!(reset_density_two_sided(0.85, true, RHO0, c0, None), RHO0);
    assert_eq!(reset_density_two_sided(0.85, true, RHO0, c0, Some(-1e5)), RHO0);
    assert!((reset_density_two_sided(1.03, true, RHO0, c0, None) - 1.03 * RHO0).abs() < 1e-12);
    // Outside 2h band (interior): two-sided rho0 * S, clamped at tensile_pressure_floor_pa when set.
    assert!((reset_density_two_sided(0.85, false, RHO0, c0, None) - 0.85 * RHO0).abs() < 1e-12);
    assert!((reset_density_two_sided(0.995, false, RHO0, c0, Some(-1e5)) - 0.995 * RHO0).abs() < 1e-12);
    let floor_rho = eos_density(-1e5, RHO0, c0);
    assert!((reset_density_two_sided(0.85, false, RHO0, c0, Some(-1e5)) - floor_rho).abs() < 1e-12);
    assert_eq!(reset_density_two_sided(0.85, false, RHO0, c0, Some(0.0)), RHO0);
    assert!((reset_density_two_sided(1.03, false, RHO0, c0, Some(-1e5)) - 1.03 * RHO0).abs() < 1e-12);
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::Gpu;

    const C0: f64 = 100.0;
    const DT: f64 = 0.25 * H / (1.1 * C0);
    const BOTH: [Precision; 2] = [Precision::F64, Precision::F32];

    #[allow(clippy::too_many_arguments)] // GPU test fixture builder forwarding solver inputs directly
    fn solver(gpu: &Gpu, fluid: &[[f64; 3]], rho: &[f64], walls: &[[f64; 3]], groups: Vec<u32>, bodies: &[RotatingBody], mass: f64, prm: WcsphParams) -> Solver {
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: mass, wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let wg = WallGeometry { groups, normals: vec![[0.0, 1.0, 0.0]; walls.len()], depths: vec![0.0; walls.len()] };
        Solver::from_particles(gpu, fluid, rho, walls, &wg, Domain { min: [-0.02; 3], max: [0.06; 3] }, 0.0, bodies, RHO0, d, prm).unwrap()
    }

    fn params(precision: Precision, every: u32) -> WcsphParams {
        WcsphParams { precision, density_reset_interval_steps: every, riemann_dissipation_limiter: true, density_rate_from_new_velocity: true, damping_time_s: 0.0, ..WcsphParams::legacy_f64_dummy_wall() }
    }

    /// Largest relative difference; 1e-7 of the density is 0.9 Pa at 100 m/s.
    fn apart(a: &[f64], b: &[f64]) -> f64 {
        assert_eq!(a.len(), b.len());
        a.iter().zip(b).map(|(x, y)| (x / y - 1.0).abs()).fold(0.0, f64::max)
    }

    fn tolerance(p: Precision) -> f64 { if p == Precision::F64 { 1e-13 } else { 3e-7 } }

    /// Stirred liquid with a free surface beside walls, both list layouts, and a particle mass that is not that of the wall volume.
    #[test]
    fn gpu_sum_agrees_with_the_host() {
        let gpu = Gpu::new(0).unwrap();
        let (fluid, walls) = basin();
        let fluid = stirred(fluid);
        for precision in BOTH { for pool in [None, Some(0)] { for mass in [M, 1.03 * M] {
            let want = oracle(&fluid, &walls, mass);
            let (held, above) = (want.iter().filter(|r| **r == RHO0).count(), want.iter().filter(|r| **r > 1.01 * RHO0).count());
            assert!(held > 20 && above > 20, "both branches: {held} held at rest, {above} above");
            let prm = WcsphParams { neighbour_pool_entries: pool, ..params(precision, 1) };
            let mut s = solver(&gpu, &fluid, &vec![0.95 * RHO0; fluid.len()], &walls, vec![0; walls.len()], &[], mass, prm);
            let e = apart(&s.density_reset_preview(&gpu).unwrap(), &want);
            eprintln!("{precision:?}, pool {pool:?}, mass {:.2}: off by {e:.1e}", mass / M);
            assert!(e < tolerance(precision), "{precision:?}: {e:e}");
        } } }
    }

    /// A block in the open with suction everywhere: rest density at its surface (and, on the lattice, inside) after the reset.
    #[test]
    fn gpu_free_surface_gets_rest_density() {
        let gpu = Gpu::new(0).unwrap();
        let fluid = basin().0;
        for precision in BOTH {
            let mut s = solver(&gpu, &fluid, &vec![RHO0 - 0.5; fluid.len()], &[], vec![], &[], M, params(precision, 1));
            let got = s.density_reset_preview(&gpu).unwrap();
            assert!(got.iter().all(|r| *r >= RHO0), "no suction left");
            for (p, r) in fluid.iter().zip(&got) {
                let edge = p.iter().any(|c| *c < DP || *c > 6.0 * DP);
                assert!(if edge { *r == RHO0 } else { (r / RHO0 - 1.0).abs() < tolerance(precision) }, "{precision:?} {p:?}: {r}");
            }
        }
    }

    /// In the solver's step: the reset acts at steps 0, 3 and 6, on the positions at the start of the step with the walls where the
    /// body has turned them, before the rates; in between the density is the rate's alone. Load steps are no exception.
    #[test]
    fn gpu_step_resets_once_per_interval_before_the_rates() {
        let gpu = Gpu::new(0).unwrap();
        let (fluid, walls) = basin();
        let fluid = stirred(fluid);
        let body = RotatingBody { origin_m: [0.014, 0.0, 0.014], axis: [0.0, 1.0, 0.0], omega_rad_s: 300.0, ramp_s: 0.0 };
        let groups: Vec<u32> = walls.iter().map(|w| (w[1] < 0.0) as u32).collect(); // the floor turns
        let rho: Vec<f64> = (0..fluid.len()).map(|i| RHO0 * (1.0 + 1e-5 * ((i * 31) % 17) as f64)).collect();
        for precision in BOTH { for loads in [false, true] {
            let mut s = solver(&gpu, &fluid, &rho, &walls, groups.clone(), std::slice::from_ref(&body), M, WcsphParams { speed_guard_fraction: 0.3, ..params(precision, 3) });
            for k in 0..8u64 {
                let (before, t) = (s.snapshot(&gpu).unwrap(), s.time_s);
                s.record_loads = loads;
                s.step(&gpu).unwrap();
                let turned: Vec<_> = walls.iter().zip(&groups).map(|(w, g)| if *g == 1 { body.position(*w, t) } else { *w }).collect();
                let start = if k % 3 == 0 { oracle(&before.pos, &turned, M) } else { before.rho.clone() };
                let want: Vec<f64> = start.iter().zip(s.density_rates(&gpu).unwrap()).map(|(r, d)| r + DT * d).collect();
                let e = apart(&s.snapshot(&gpu).unwrap().rho, &want);
                assert!(e < tolerance(precision), "{precision:?}, loads {loads}, step {k}: off by {e:e}");
                if k % 3 == 0 { assert!(apart(&start, &before.rho) > 1e-5, "step {k}: the reset must matter"); }
            }
        } }
    }

    fn sub(a: &[f64; 3], b: &[f64; 3]) -> [f64; 3] { std::array::from_fn(|k| a[k] - b[k]) }
    fn far(a: &[f64; 3], b: &[f64; 3]) -> f64 { sub(a, b).iter().map(|v| v * v).sum::<f64>().sqrt() }

    /// Host oracle for Marrone-gated two-sided reset (M1-096).
    fn oracle_two_sided(fluid: &[[f64; 3]], rho_in: &[f64], walls: &[[f64; 3]], mass: f64, floor: Option<f64>) -> (Vec<bool>, Vec<f64>) {
        let surf: Vec<bool> = (0..fluid.len()).map(|i| {
            let oil = (0..fluid.len()).filter(|&j| j != i).map(|j| (sub(&fluid[j], &fluid[i]), mass / rho_in[j]));
            surface_test(&oil.chain(walls.iter().map(|w| (sub(w, &fluid[i]), DP.powi(3)))).collect::<Vec<_>>(), H, DP).1
        }).collect();
        let band: Vec<bool> = (0..fluid.len()).map(|i| {
            surf[i] || (0..fluid.len()).any(|j| surf[j] && far(&fluid[i], &fluid[j]) < 2.0 * H * (1.0 - 1e-9))
        }).collect();
        let out = (0..fluid.len()).map(|i| {
            let f: Vec<f64> = (0..fluid.len()).filter(|&j| j != i).map(|j| far(&fluid[i], &fluid[j])).collect();
            let w: Vec<f64> = walls.iter().map(|x| far(&fluid[i], x)).collect();
            let s = kernel_sum_over_rest(&f, &w, mass, DP.powi(3), H, RHO0);
            reset_density_two_sided(s, band[i], RHO0, C0, floor)
        }).collect();
        (band, out)
    }

    /// M1-096: Marrone-gated two-sided reset matches host oracle in f64 and f32, with and without tensile floor.
    #[test]
    fn gpu_two_sided_reset_agrees_with_host() {
        let gpu = Gpu::new(0).unwrap();
        let (fluid, walls) = basin();
        let fluid = stirred(fluid);
        let rho_in = vec![RHO0; fluid.len()];
        for precision in BOTH {
            for floor in [None, Some(-1e5), Some(0.0)] {
                let (band, want) = oracle_two_sided(&fluid, &rho_in, &walls, M, floor);
                let in_band_n = band.iter().filter(|&&b| b).count();
                let interior_thin = band.iter().zip(&want).filter(|&(&b, &r)| !b && r < RHO0 - 1e-6).count();
                assert!(in_band_n > 50, "must have surface-band particles: {in_band_n}");
                if floor != Some(0.0) {
                    assert!(interior_thin > 10, "must have thin interior particles reset below rho0: {interior_thin}");
                }
                let prm = WcsphParams { density_reset_two_sided: true, tensile_pressure_floor_pa: floor, ..params(precision, 1) };
                let mut s = solver(&gpu, &fluid, &rho_in, &walls, vec![0; walls.len()], &[], M, prm);
                let got = s.density_reset_preview(&gpu).unwrap();
                let e = apart(&got, &want);
                eprintln!("two_sided {precision:?}, floor {floor:?}: off by {e:.1e} (band {in_band_n}, thin {interior_thin})");
                assert!(e < tolerance(precision), "{precision:?}, floor {floor:?}: {e:e}");
                // Surface-band particles never drop below rho0.
                for (i, (&b, &r)) in band.iter().zip(&got).enumerate() {
                    if b { assert!(r >= RHO0, "{precision:?} surface-band particle {i} dropped to {r}"); }
                }
            }
        }
    }

    /// M1-096: Marrone-gated two-sided reset works with exact_wall_map (no wall particles) in f64 and f32.
    #[test]
    fn gpu_two_sided_reset_with_exact_wall_map() {
        use particlesimulation::wall_map::{build_maps, WallShape};
        let gpu = Gpu::new(0).unwrap();
        // 2 % stretched basin inside a matching open-top box: interior particles are ~6 % thin (S ~ 0.94).
        let scale = 1.02;
        let fluid: Vec<[f64; 3]> = basin().0.into_iter().map(|p| p.map(|c| c * scale)).collect();
        let rho_in = vec![RHO0; fluid.len()];
        let shape = WallShape::Outside { lo: [0.0, 0.0, 0.0], hi: [7.0 * scale * DP, f64::INFINITY, 7.0 * scale * DP] };
        let maps = build_maps(&[(0, shape)], DP, H).unwrap();
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: M, wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        for precision in BOTH {
            let prm = WcsphParams { exact_wall_map: true, density_reset_two_sided: true, tensile_pressure_floor_pa: Some(-1e5), ..params(precision, 1) };
            let mut s = Solver::from_particles_with_maps(&gpu, &fluid, &rho_in, &[], &WallGeometry::default(),
                Domain { min: [-0.02; 3], max: [0.06; 3] }, 0.0, &[], RHO0, d, prm, maps.clone()).unwrap();
            let got = s.density_reset_preview(&gpu).unwrap();
            let floor_rho = eos_density(-1e5, RHO0, C0);
            let thin_interior = got.iter().enumerate().filter(|&(i, &r)| fluid[i][1] < 3.0 * scale * DP && r < RHO0 - 1e-3).count();
            let top_below = got.iter().enumerate().filter(|&(i, &r)| fluid[i][1] > 5.0 * scale * DP && r < RHO0 - 1e-12).count();
            eprintln!("exact_wall_map {precision:?}: thin_interior={thin_interior}, top_below={top_below}");
            assert!(thin_interior > 50, "{precision:?}: exact_wall_map interior thin particles must reset below rho0 (got {thin_interior})");
            assert_eq!(top_below, 0, "{precision:?}: top free-surface band must stay >= rho0");
            assert!(got.iter().all(|&r| r >= floor_rho - 1e-12), "{precision:?}: must respect tensile floor");
        }
    }
}
