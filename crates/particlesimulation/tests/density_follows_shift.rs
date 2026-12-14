//! M1-083: `density_follows_shift`. The density takes part in the particle shifting, with the first term alone or with both terms of the delta-plus scheme.
//! The host tests need no device; the others need one (`--features gpu`).
use particlesimulation::wcsph::DensityFollowsShift::{BothTerms, FirstTerm, None as Off};
use particlesimulation::wcsph::*;

const DP: f64 = 0.004;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const MASS: f64 = RHO0 * DP * DP * DP;

fn minus(a: [f64; 3], b: [f64; 3]) -> [f64; 3] { std::array::from_fn(|k| a[k] - b[k]) }

/// Change at a particle in the middle of a lattice whose particles move by `shift` (place to shift).
fn on_lattice(form: DensityFollowsShift, shift: &dyn Fn([f64; 3]) -> [f64; 3]) -> f64 {
    let r = -4i32..=4;
    let oil: Vec<_> = r.clone().flat_map(|i| r.clone().flat_map(move |j| (-4i32..=4).map(move |k| [i, j, k]))).filter(|c| *c != [0; 3])
        .map(|c| c.map(|q| q as f64 * DP)).map(|x| (x, shift(x), RHO0)).collect();
    density_change_by_shift(form, RHO0, shift([0.0; 3]), &oil, &[], [0.0; 3], MASS, DP.powi(3), H)
}

#[test]
fn host_first_term_follows_the_spacing_and_the_pair_cancels_where_the_shift_is_smooth() {
    // Oil that moves apart by 1 part in 10 000 in each direction has 3 parts in 10 000 less density.
    let apart = |x: [f64; 3]| x.map(|c| 1e-4 * c);
    let first = on_lattice(FirstTerm, &apart) / RHO0;
    assert!((first + 3e-4).abs() < 0.05 * 3e-4, "{first}");
    assert!(on_lattice(BothTerms, &apart).abs() < 1e-12 * RHO0);
    assert_eq!(on_lattice(Off, &apart), 0.0);
    // All oil moved alike: nothing opens.
    for f in [FirstTerm, BothTerms] { assert!(on_lattice(f, &|_| [1e-5, -2e-5, 3e-5]).abs() < 1e-12 * RHO0); }
}

#[test]
fn host_second_term_moves_mass_between_particles_and_makes_none() {
    // Two particles: what one gains in mass per volume, weighted with its volume, the other loses.
    let (d, si, sj, ri, rj) = ([0.7 * DP, 0.2 * DP, 0.0], [1e-5, 0.0, 2e-5], [-3e-5, 1e-5, 0.0], RHO0 * 1.01, RHO0 * 0.97);
    let second = |r: f64, s, d: [f64; 3], so, ro| density_change_by_shift(BothTerms, r, s, &[(d, so, ro)], &[], [0.0; 3], MASS, DP.powi(3), H)
        - density_change_by_shift(FirstTerm, r, s, &[(d, so, ro)], &[], [0.0; 3], MASS, DP.powi(3), H);
    let (a, b) = (second(ri, si, d, sj, rj), second(rj, sj, minus([0.0; 3], d), si, ri));
    assert!(a.abs() > 1e-6 && (a / ri + b / rj).abs() < 1e-12 * a.abs(), "{a} {b}");
}

#[test]
fn host_a_wall_counts_in_the_first_term_only() {
    let (s, w) = ([0.0, 1e-5, 0.0], [[0.0, -DP, 0.0]]);
    let change = |f| density_change_by_shift(f, RHO0, s, &[], &w, [0.0; 3], MASS, DP.powi(3), H);
    assert!(change(FirstTerm) < 0.0, "away from the wall: thinner");
    assert_eq!(change(FirstTerm), change(BothTerms));
}

#[test]
fn host_option_is_off_by_default_shown_in_the_record_and_refused_without_shifting() {
    let d = WcsphParams::default();
    assert!(d.density_follows_shift.is_none() && serde_json::to_value(&d).unwrap().get("density_follows_shift").is_none(), "an unchanged case keeps its record and its hash");
    for (name, form) in [("first_term", FirstTerm), ("both_terms", BothTerms)] {
        let j: WcsphParams = serde_json::from_str(&format!(r#"{{"density_follows_shift": "{name}", "particle_shifting": 2.0}}"#)).unwrap();
        assert_eq!(j.density_follows_shift, form);
        validate_run_controls(&j).unwrap();
        assert_eq!(serde_json::to_value(&j).unwrap()["density_follows_shift"], name);
        assert!(validate_run_controls(&WcsphParams { particle_shifting: 0.0, ..j }).unwrap_err().contains("needs particle_shifting"));
    }
    assert!(serde_json::from_str::<WcsphParams>(r#"{"density_follows_shift": "second_term"}"#).is_err());
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::kinematics::RotatingBody;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps, WallShape};
    use particlesimulation::Gpu;

    const DT: f64 = 1.36e-5;
    const PERIOD: f64 = 12.0 * DP;

    fn at(i: i32, j: i32, k: i32) -> [f64; 3] { [i, j, k].map(|q| (q as f64 + 0.5) * DP) }

    /// 8 x 8 x 8 oil moved by up to 15 % of the spacing; its upper and outer sides are free surfaces.
    fn oil() -> Vec<[f64; 3]> {
        (0..512).map(|q: i32| {
            let mut x = at(q / 64, q / 8 % 8, q % 8);
            for (k, c) in x.iter_mut().enumerate() { *c += 0.15 * DP * (((q as usize * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0); }
            x
        }).collect()
    }
    fn velocities(n: usize) -> Vec<[f64; 3]> { (0..n).map(|i| [2.0 + 0.01 * (i % 9) as f64, -1.0 + 0.02 * (i % 5) as f64, 0.5]).collect() }
    fn densities(n: usize) -> Vec<f64> { (0..n).map(|i| RHO0 * (1.0 + 2e-3 * ((i * 31 % 17) as f64 / 8.0 - 1.0))).collect() }

    #[derive(Clone, Copy, PartialEq, Debug)]
    enum Walls { Particles, Periodic, Map }

    /// A fixed wall beside x = 0 (group 0) and a moving piece over the oil (group 1); with a map the wall alone.
    fn walls(kind: Walls) -> (Vec<[f64; 3]>, Vec<u32>) {
        if kind == Walls::Map { return (vec![], vec![]); }
        let mut w: Vec<_> = (0..192).map(|q| at(-1 - q / 64, q / 8 % 8, q % 8)).collect();
        let mut g = vec![0; w.len()];
        w.extend([at(6, 9, 4), at(7, 9, 4)]);
        g.extend([1, 1]);
        (w, g)
    }
    fn shape() -> Vec<(u32, WallShape)> { vec![(0, WallShape::Outside { lo: [0.0, -0.1, -0.1], hi: [0.1; 3] })] }
    fn cached_maps() -> Vec<particlesimulation::wall_map::WallMap> {
        static MAPS: std::sync::OnceLock<Vec<particlesimulation::wall_map::WallMap>> = std::sync::OnceLock::new();
        MAPS.get_or_init(|| build_maps(&shape(), DP, H).unwrap()).clone()
    }

    fn prm(precision: Precision, coef: f64, form: DensityFollowsShift) -> WcsphParams {
        WcsphParams { precision, particle_shifting: coef, density_follows_shift: form, riemann_dissipation_limiter: true, density_rate_from_new_velocity: true, damping_time_s: 0.0, speed_guard_fraction: 0.3, ..Default::default() }
    }

    fn solver(gpu: &Gpu, kind: Walls, mut prm: WcsphParams) -> Solver {
        let (x, (w, groups)) = (oil(), walls(kind));
        prm.exact_wall_map = kind == Walls::Map;
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: 100.0, particle_mass_kg: MASS, wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0, steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let wg = WallGeometry { normals: vec![[0.0, 1.0, 0.0]; w.len()], depths: vec![0.0; w.len()], groups };
        let (z, period) = if kind == Walls::Periodic { ((0.0, PERIOD), PERIOD) } else { ((-0.02, 0.06), 0.0) };
        let domain = Domain { min: [-0.02, -0.02, z.0], max: [0.06, 0.06, z.1] };
        let body = RotatingBody { origin_m: at(3, 9, 4), axis: [0.0, 1.0, 0.0], omega_rad_s: 500.0, ramp_s: 0.0 };
        let maps = if kind == Walls::Map { cached_maps() } else { vec![] };
        let bodies: &[RotatingBody] = if kind == Walls::Map { &[] } else { &[body] };
        let mut s = Solver::from_particles_with_maps(gpu, &x, &densities(x.len()), &w, &wg, domain, period, bodies, RHO0, d, prm, maps).unwrap();
        s.set_velocities(gpu, &velocities(x.len())).unwrap();
        s
    }

    fn apart(a: &[f64; 3], b: &[f64; 3], kind: Walls) -> [f64; 3] {
        let mut d = minus(*a, *b);
        if kind == Walls::Periodic { d[2] -= PERIOD * (d[2] / PERIOD).round(); }
        d
    }

    /// One step of the solver: only the density differs from the step without the option, and by what the host finds from the shifts of that step.
    #[test]
    fn gpu_step_changes_the_density_as_the_host_says_and_nothing_else() {
        let gpu = Gpu::new(0).unwrap();
        for kind in [Walls::Particles, Walls::Periodic, Walls::Map] { for precision in [Precision::F64, Precision::F32] { for pool in [None, Some(0)] {
            let step = |coef: f64, form| { let mut s = solver(&gpu, kind, WcsphParams { neighbour_pool_entries: pool, ..prm(precision, coef, form) }); s.step(&gpu).unwrap(); s.snapshot(&gpu).unwrap() };
            let (still, off) = (step(0.0, Off), step(2.0, Off));
            assert!(still.rho == off.rho, "the shift alone leaves the density");
            let (w, n) = (walls(kind).0, off.pos.len());
            let maps = if kind == Walls::Map { cached_maps() } else { vec![] };
            let shift: Vec<[f64; 3]> = (0..n).map(|i| apart(&off.pos[i], &still.pos[i], kind)).collect();
            let mut size = [0.0f64; 2];
            for (q, form) in [FirstTerm, BothTerms].into_iter().enumerate() {
                let on = step(2.0, form);
                assert!(on.pos == off.pos && on.vel == off.vel, "{kind:?} {form:?}: only the density");
                for i in 0..n {
                    let nb: Vec<_> = (0..n).filter(|&j| j != i).map(|j| (apart(&still.pos[j], &still.pos[i], kind), shift[j], off.rho[j])).collect();
                    let wall: Vec<_> = w.iter().map(|w| apart(w, &still.pos[i], kind)).collect();
                    let g = maps.iter().map(|m| m.read(still.pos[i]).g).fold([0.0; 3], |a, b| std::array::from_fn(|k| a[k] + b[k]));
                    let want = density_change_by_shift(form, off.rho[i], shift[i], &nb, &wall, g, MASS, DP.powi(3), H);
                    let got = on.rho[i] - off.rho[i];
                    assert!((got - want).abs() < 1e-6, "{kind:?} {precision:?} {form:?} {i}: {got} for {want}");
                    size[q] = size[q].max(got.abs());
                }
            }
            assert!(size.iter().all(|s| *s > 1e-2), "{kind:?}: the term is seen: {size:?}");
        } } }
    }

    /// Shifting held at walls (M1-072): oil that is not shifted still feels its shifted neighbours; the density reset (M1-064) sets the density of its step anew.
    #[test]
    fn gpu_option_works_with_no_shift_at_walls_and_the_reset() {
        let gpu = Gpu::new(0).unwrap();
        for kind in [Walls::Particles, Walls::Map] {
            let run = |form| {
                let mut s = solver(&gpu, kind, WcsphParams { no_shift_at_walls: true, density_reset_interval_steps: 5, ..prm(Precision::F32, 2.0, form) });
                for _ in 0..20 { s.step(&gpu).unwrap(); }
                s.snapshot(&gpu).unwrap()
            };
            let (off, on) = (run(Off), run(FirstTerm));
            assert!(on.rho.iter().all(|r| r.is_finite()) && on.rho != off.rho, "{kind:?}");
        }
    }
}
