//! M1-068: `no_suction_below_kernel_sum`. The two floors at 0 (oil pairs, wall pressure) act only on particles with a small kernel sum,
//! walls included, in every step. The host tests need no device; the others need one (`--features gpu`).
use particlesimulation::wcsph::*;

const DP: f64 = 0.004;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const M: f64 = RHO0 * DP * DP * DP;
const THRESHOLD: f64 = 0.56;

fn at(i: i32, j: i32, k: i32) -> [f64; 3] { [i, j, k].map(|q| (q as f64 + 0.5) * DP) }

fn far(a: &[f64; 3], b: &[f64; 3]) -> f64 { (0..3).map(|k| (a[k] - b[k]).powi(2)).sum::<f64>().sqrt() }

/// Kernel sums of `fluid` over rest by the host oracle, every pair visited.
fn sums(fluid: &[[f64; 3]], walls: &[[f64; 3]], mass: f64) -> Vec<f64> {
    (0..fluid.len()).map(|i| {
        let f: Vec<f64> = (0..fluid.len()).filter(|&j| j != i).map(|j| far(&fluid[i], &fluid[j])).collect();
        let w: Vec<f64> = walls.iter().map(|x| far(&fluid[i], x)).collect();
        kernel_sum_over_rest(&f, &w, mass, DP.powi(3), H, RHO0)
    }).collect()
}

/// A block of 7 x 7 x 7 liquid particles, ids x-major, then y, then z.
fn block() -> Vec<[f64; 3]> { (0..343).map(|q| at(q / 49, q / 7 % 7, q % 7)).collect() }

#[test]
fn host_threshold_lies_between_an_edge_and_a_film() {
    let s = sums(&block(), &[], M);
    let id = |i: usize, j: usize, k: usize| 49 * i + 7 * j + k;
    let near = |a: f64, b: f64| (a - b).abs() < 5e-5;
    assert!(near(s[id(3, 3, 3)], 1.0) && near(s[id(0, 3, 3)], 0.7505) && near(s[id(0, 0, 3)], 0.5626) && near(s[id(0, 0, 0)], 0.4214));
    let film: Vec<_> = (0..49).map(|q| at(q / 7, 0, q % 7)).collect();
    assert!(near(sums(&film, &[], M)[24], 0.5010) && near(sums(&film[..1], &[], M)[0], 0.1234));
    // Suction stays inside, on a flat surface and on a straight edge; it goes at the 8 corners and on the 24 places of an edge next to one,
    // in a film of one layer and in a lone drop.
    assert_eq!(s.iter().filter(|s| **s < THRESHOLD).count(), 32);
    // A wall counts as liquid: the film on a wall is a flat surface.
    let wall: Vec<_> = (-3..0).flat_map(|j| (0..49).map(move |q| at(q / 7, j, q % 7))).collect();
    assert!(near(sums(&film, &wall, M)[24], 0.7505));
}

#[test]
fn host_off_by_default_shown_in_the_record_and_refused_beside_the_floors_for_all() {
    let d = WcsphParams::default();
    assert_eq!(d.no_suction_below_kernel_sum, 0.0);
    let j: WcsphParams = serde_json::from_str(r#"{"no_suction_below_kernel_sum": 0.56}"#).unwrap();
    assert!(validate_run_controls(&j).is_ok());
    assert_eq!(serde_json::to_value(&j).unwrap()["no_suction_below_kernel_sum"], 0.56);
    for bad in [-0.1, f64::NAN, f64::INFINITY] { assert!(validate_run_controls(&WcsphParams { no_suction_below_kernel_sum: bad, ..d.clone() }).is_err()); }
    assert!(validate_run_controls(&WcsphParams { wall_pressure_non_negative: true, ..j.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { tensile_pressure_floor_pa: Some(0.0), ..j }).is_err());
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

    /// Floor and side walls, three layers, around the block; open at the top.
    fn basin() -> Vec<[f64; 3]> {
        (0..13 * 10 * 13).map(|q| (q / 130 - 3, q / 13 % 10 - 3, q % 13 - 3)).filter(|&(i, j, k)| j < 0 || !(0..7).contains(&i) || !(0..7).contains(&k)).map(|(i, j, k)| at(i, j, k)).collect()
    }

    /// The block moved by up to 15 % of the spacing, a particle sitting on it, and in the air above a lone drop and a drop of two.
    fn oil() -> Vec<[f64; 3]> {
        let mut x = block();
        for (i, p) in x.iter_mut().enumerate() { for (k, c) in p.iter_mut().enumerate() { *c += 0.15 * DP * (((i * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0); } }
        x.extend([at(3, 7, 3), at(0, 12, 0), at(6, 12, 6), at(7, 12, 6)]);
        x
    }

    /// Pressures of both signs, mostly suction (-9 to +2 kPa), as densities.
    fn pulled(n: usize) -> Vec<f64> { (0..n).map(|i| eos_density(2000.0 - 1000.0 * ((i * 31) % 12) as f64, RHO0, C0)).collect() }

    fn solver(gpu: &Gpu, fluid: &[[f64; 3]], rho: &[f64], walls: &[[f64; 3]], bodies: &[RotatingBody], dt: f64, prm: WcsphParams) -> Solver {
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: C0, particle_mass_kg: M, wall_volume_m3: DP.powi(3), dt_s: dt, dt_acoustic_s: dt, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let groups = walls.iter().map(|w| (!bodies.is_empty() && w[1] < 0.0) as u32).collect(); // the floor turns
        let wg = WallGeometry { groups, normals: vec![[0.0, 1.0, 0.0]; walls.len()], depths: vec![0.0; walls.len()] };
        Solver::from_particles(gpu, fluid, rho, walls, &wg, Domain { min: [-0.02; 3], max: [0.06; 3] }, 0.0, bodies, RHO0, d, prm).unwrap()
    }

    /// Nothing but pressure: no viscosity, gravity or density diffusion.
    fn pressure_only(precision: Precision, below: f64, wall_pressure: WallPressure) -> WcsphParams {
        WcsphParams { precision, no_suction_below_kernel_sum: below, wall_pressure, viscosity_pa_s: 0.0, riemann_dissipation_limiter: true, damping_time_s: 0.0,
            density_rate_from_new_velocity: true, ..Default::default() }
    }

    /// Acceleration and density rate of every particle at rest, by the rule: each liquid particle's pressure in the force is floored
    /// at 0 by its own sum; the wall pressure of a pair by the sum of the liquid particle.
    fn oracle(fluid: &[[f64; 3]], rho: &[f64], walls: &[[f64; 3]], below: f64, adami: bool) -> Vec<([f64; 3], f64)> {
        let thin: Vec<bool> = sums(fluid, walls, M).iter().map(|s| *s < below).collect();
        let floor = |p: f64, i: usize| tensile_cutoff(p, thin[i].then_some(0.0));
        let eos = |r: f64| eos_pressure(r, RHO0, C0);
        let pw: Vec<f64> = walls.iter().map(|w| {
            let nb: Vec<_> = fluid.iter().zip(rho).map(|(x, r)| (wendland(far(w, x), H), eos(*r), *r, [0.0; 3])).collect();
            adami_wall_pressure(&nb, [0.0; 3], false)                                              // the mean sees the pressures as they are
        }).collect();
        (0..fluid.len()).map(|i| {
            let (mut a, mut rate, pi) = ([0.0; 3], 0.0, eos(rho[i]));
            let mut pair = |x: &[f64; 3], rj: f64, pj_force: f64, pj_rate: f64, v: f64| {
                let r = far(&fluid[i], x);
                if r >= 2.0 * H { return; }
                let dw = wendland_dw(r, H);
                let f = 2.0 * (rj * floor(pi, i) + rho[i] * pj_force) / (rho[i] + rj) * v * dw / rho[i];
                for k in 0..3 { a[k] += f * (x[k] - fluid[i][k]) / r; }
                rate += 2.0 * rho[i] * v * 0.5 * (pi - pj_rate) / (0.5 * (rho[i] + rj) * C0) * dw;
            };
            for j in (0..fluid.len()).filter(|&j| j != i) { pair(&fluid[j], rho[j], floor(eos(rho[j]), j), eos(rho[j]), M / rho[j]); }
            for (w, p) in walls.iter().zip(&pw) {
                let p = floor(if adami { *p } else { pi }, i);
                pair(w, if adami { RHO0 + p / (C0 * C0) } else { rho[i] }, p, p, DP.powi(3));
            }
            (a, rate)
        }).collect()
    }

    #[test]
    fn gpu_sum_agrees_with_the_host() {
        let gpu = Gpu::new(0).unwrap();
        let (fluid, walls) = (oil(), basin());
        let want = sums(&fluid, &walls, M);
        for precision in BOTH { for pool in [None, Some(0)] {
            let mut s = solver(&gpu, &fluid, &pulled(fluid.len()), &walls, &[], DT, WcsphParams { neighbour_pool_entries: pool, ..pressure_only(precision, THRESHOLD, WallPressure::Pair) });
            let e = s.kernel_sum_preview(&gpu).unwrap().iter().zip(&want).map(|(a, b)| (a / b - 1.0).abs()).fold(0.0, f64::max);
            eprintln!("{precision:?}, pool {pool:?}: off by {e:.1e}");
            assert!(e < if precision == Precision::F64 { 1e-13 } else { 3e-7 }, "{precision:?}: {e:e}");
        } }
    }

    /// Block, particle on its surface and drops, in the open and beside walls: forces, and the density rate of both passes.
    #[test]
    fn gpu_floors_follow_each_particles_own_sum() {
        let gpu = Gpu::new(0).unwrap();
        let fluid = oil();
        let rho = pulled(fluid.len());
        for walls in [vec![], basin()] {
            let s = sums(&fluid, &walls, M);
            assert!(s.iter().all(|s| (s - THRESHOLD).abs() > 1e-5), "no sum so near the threshold that rounding decides");
            let thin = s.iter().filter(|s| **s < THRESHOLD).count();
            assert!(thin > 3 && thin < 60, "{thin}");
            for adami in [false, true] {
                let want = oracle(&fluid, &rho, &walls, THRESHOLD, adami);
                let off = oracle(&fluid, &rho, &walls, 0.0, adami);
                let top = |v: &[([f64; 3], f64)]| v.iter().fold((0.0f64, 0.0f64), |m, (a, r)| (a.iter().fold(m.0, |m, x| m.max(x.abs())), m.1.max(r.abs())));
                let (big, fast) = top(&want);
                assert!(want.iter().zip(&off).any(|(a, b)| far(&a.0, &b.0) > 0.01 * big), "the floors matter");
                for precision in BOTH {
                    let tol = if precision == Precision::F64 { 1e-11 } else { 3e-6 };
                    let prm = pressure_only(precision, THRESHOLD, if adami { WallPressure::Adami } else { WallPressure::Pair });
                    let mut s = solver(&gpu, &fluid, &rho, &walls, &[], 1e-14, prm); // so short a step that the second pass still sees oil at rest
                    s.gravity = [0.0; 3];
                    for pass in ["rates", "step"] {
                        if pass == "rates" {
                            let a = s.rates_preview(&gpu).unwrap();
                            for (i, (a, w)) in a.iter().zip(&want).enumerate() { assert!(far(a, &w.0) < tol * big, "{precision:?}, adami {adami}, {i}: {a:?} for {:?}", w.0); }
                        } else { s.step(&gpu).unwrap(); }
                        for (i, (r, w)) in s.density_rates(&gpu).unwrap().iter().zip(&want).enumerate() {
                            assert!((r - w.1).abs() < tol.max(1e-9) * fast, "{pass}, {precision:?}, adami {adami}, {i}: density rate {r} for {}", w.1);
                        }
                    }
                }
            }
        }
        // The drop of two pulls itself together without the option and is left alone with it.
        let two = [at(6, 12, 6), at(7, 12, 6)];
        for (below, pulls) in [(0.0, true), (THRESHOLD, false)] {
            let mut s = solver(&gpu, &two, &[RHO0 - 0.5; 2], &[], &[], DT, pressure_only(Precision::F32, below, WallPressure::Pair));
            s.gravity = [0.0; 3];
            let a = s.rates_preview(&gpu).unwrap();
            assert!(if pulls { a[0][0] > 1.0 && a[1][0] < -1.0 } else { a == [[0.0; 3]; 2] }, "{a:?}");
        }
    }

    /// Pairs with one floored particle push both sides equally: momentum of the liquid, and of liquid and walls together.
    #[test]
    fn gpu_mixed_pairs_conserve_momentum() {
        let gpu = Gpu::new(0).unwrap();
        let fluid = oil();
        let rho = pulled(fluid.len());
        let s = sums(&fluid, &[], M);
        let mixed = (0..fluid.len()).filter(|&i| s[i] < THRESHOLD && rho[i] < RHO0).map(|i| (0..fluid.len()).filter(|&j| s[j] >= THRESHOLD && far(&fluid[i], &fluid[j]) < 2.0 * H).count()).sum::<usize>();
        assert!(mixed > 50, "{mixed}");
        for walls in [vec![], basin()] { for precision in BOTH {
            let mut s = solver(&gpu, &fluid, &rho, &walls, &[], DT, pressure_only(precision, THRESHOLD, WallPressure::Pair));
            s.gravity = [0.0; 3];
            s.record_loads = true;
            let a = s.rates_preview(&gpu).unwrap();
            let load = s.wall_loads(&gpu).unwrap()[0].force_n;
            let size: f64 = a.iter().map(|a| M * far(a, &[0.0; 3])).sum();
            for k in 0..3 {
                let left = a.iter().map(|a| M * a[k]).sum::<f64>() + load[k];
                assert!(left.abs() < size * if precision == Precision::F64 { 1e-13 } else { 1e-7 }, "{precision:?}, {} walls, axis {k}: {left:e} of {size:e}", walls.len());
            }
        } }
    }

    /// In the solver's steps, bit by bit: with every particle below the threshold the option is the two floors for all; with none, or
    /// switched off, it is no floor. Both update orders, shifting, gravity and a turning floor.
    #[test]
    fn gpu_steps_equal_both_floors_if_all_are_thin_and_none_if_none_is() {
        let gpu = Gpu::new(0).unwrap();
        let (fluid, walls) = (oil(), basin());
        let rho = pulled(fluid.len());
        let body = RotatingBody { origin_m: [0.014, 0.0, 0.014], axis: [0.0, 1.0, 0.0], omega_rad_s: 300.0, ramp_s: 0.0 };
        for precision in BOTH { for wall_pressure in [WallPressure::Pair, WallPressure::Adami] { for new_order in [false, true] {
            let run = |below: f64, floors: bool| {
                let prm = WcsphParams { density_rate_from_new_velocity: new_order, viscosity_pa_s: 0.1, density_diffusion_delta: 0.1, particle_shifting: 2.0, speed_guard_fraction: 0.3,
                    wall_pressure_non_negative: floors, tensile_pressure_floor_pa: floors.then_some(0.0), ..pressure_only(precision, below, wall_pressure) };
                let mut s = solver(&gpu, &fluid, &rho, &walls, &[body.clone()], DT, prm);
                for k in 0..12 { s.record_loads = k == 11; s.step(&gpu).unwrap(); }
                let load = s.wall_loads(&gpu).unwrap();
                let q = s.snapshot(&gpu).unwrap();
                (q.pos, q.vel, q.rho, load)
            };
            let (on, off) = (run(0.0, true), run(0.0, false));
            let what = format!("{precision:?}, {wall_pressure:?}, new order {new_order}");
            assert!(run(100.0, false) == on, "{what}: all thin");
            assert!(run(1e-3, false) == off, "{what}: none thin");
            let some = run(THRESHOLD, false);
            assert!(some != on && some != off, "{what}: some thin");
        } } }
    }
}
