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
fn host_off_by_default_and_due_once_per_interval_from_the_first_step() {
    let d = WcsphParams::default();
    assert_eq!(d.density_reset_interval_steps, 0);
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

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::Gpu;

    const C0: f64 = 100.0;
    const DT: f64 = 0.25 * H / (1.1 * C0);
    const BOTH: [Precision; 2] = [Precision::F64, Precision::F32];

    fn solver(gpu: &Gpu, fluid: &[[f64; 3]], rho: &[f64], walls: &[[f64; 3]], groups: Vec<u32>, bodies: &[RotatingBody], mass: f64, prm: WcsphParams) -> Solver {
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: mass, wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let wg = WallGeometry { groups, normals: vec![[0.0, 1.0, 0.0]; walls.len()], depths: vec![0.0; walls.len()] };
        Solver::from_particles(gpu, fluid, rho, walls, &wg, Domain { min: [-0.02; 3], max: [0.06; 3] }, 0.0, bodies, RHO0, d, prm).unwrap()
    }

    fn params(precision: Precision, every: u32) -> WcsphParams {
        WcsphParams { precision, density_reset_interval_steps: every, riemann_dissipation_limiter: true, density_rate_from_new_velocity: true, damping_time_s: 0.0, ..Default::default() }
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
            let mut s = solver(&gpu, &fluid, &rho, &walls, groups.clone(), &[body.clone()], M, WcsphParams { speed_guard_fraction: 0.3, ..params(precision, 3) });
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
}
