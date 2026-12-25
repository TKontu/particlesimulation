//! M1-073: `wall_velocity = extrapolated` in a scene case. The ghost velocity goes linearly through the true surface, so the solver needs the
//! wall's normals and depths; with depth 0 it silently takes the wall velocity itself. A case without normals (gears) refuses the rule.
//! The host tests need no device; the others need one (`--features gpu`).
use particlesimulation::case::CaseFile;
use particlesimulation::scene::SceneCase;
use particlesimulation::wcsph::*;

fn scene(text: &str) -> SceneCase { match CaseFile::parse(text).unwrap() { CaseFile::Scene(c) => c, _ => panic!("scene") } }
fn gears() -> SceneCase { scene(include_str!("../../../cases/two_body/two_gears.json")) }
fn splash() -> SceneCase { scene(include_str!("../../../cases/splash_collector/splash_collector.json")) }

#[test]
fn host_report_shows_the_normals_the_rule_uses() {
    let mut c = splash();
    c.wcsph = WcsphParams::legacy_f64_dummy_wall();
    let st = c.initial_state().unwrap();
    assert!(c.init_report(&st).get("wall_normals").is_none(), "mirror needs none");
    c.wcsph.wall_velocity = WallVelocity::Extrapolated;
    assert_eq!(c.init_report(&st)["wall_normals"]["walls"], st.walls.len());
    let mut g = gears();
    g.wcsph.wall_velocity = WallVelocity::Extrapolated;
    let e = g.init_report(&g.initial_state().unwrap())["wall_normals"]["error"].to_string();
    assert!(e.contains("extrapolated") && e.contains("no wall normals for the gear"), "{e}");
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::scene::build_solver;
    use particlesimulation::Gpu;

    const DP: f64 = 0.002;
    const CENTRE: [f64; 3] = [0.04, 0.03, 0.02];
    const RADIUS: f64 = 0.015;
    const LENGTH: f64 = 0.02;

    /// A turning disk half in the liquid of a small closed box.
    fn roller(precision: Precision) -> SceneCase {
        let mut c = scene(r#"{"scene": {
            "housing": {"size_m": [0.08, 0.06, 0.04]}, "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.04, 0.03, 0.02], "radius_m": 0.015, "length_m": 0.02}}, "omega_rad_s": 60.0, "ramp_s": 0.0}],
            "fill_height_m": 0.03, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49, "max_particles": 100000, "sample_every_steps": 50,
            "wcsph": {"end_time_s": 0.04, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "max_neighbours": 256, "hydrostatic_init": false, "riemann_dissipation_limiter": true, "wall_dissipation_normal_only": true, "wall_velocity": "extrapolated", "exact_wall_map": false, "wall_map_guard": false, "wall_map_sparse": false, "wall_map_ksum_lattice": false, "wall_map_corner_exact_normal": false, "wall_map_pinch_relief": false, "shift_wall_tangent_exact_normal": false, "particle_shifting": 0.0, "shift_interval_steps": 1, "density_reset_interval_steps": 0, "density_reset_two_sided": false, "density_reset_relaxation": 1.0, "density_diffusion_delta": 0.0, "density_rate_from_new_velocity": false, "tensile_pressure_floor_pa": null, "riemann_dissipation_min_beta": 0.0, "riemann_dissipation_gravity_cut": 0.0, "riemann_dissipation_froude_scale": 0.0, "cfl": 0.25, "guard_interval_steps": 1}}}"#);
        c.wcsph.precision = precision;
        c
    }

    /// Normal into the liquid and depth of a wall particle at rest, written anew from the geometry: the nearest face of the disk, or the box.
    fn surface(p: [f64; 3], group: u32) -> ([f64; 3], f64) {
        let unit = |v: [f64; 3]| { let l = v.iter().map(|x| x * x).sum::<f64>().sqrt(); (v.map(|x| x / l), l) };
        if group == 0 { return unit(std::array::from_fn(|k| p[k].clamp(0.0, [0.08, 0.06, 0.04][k]) - p[k])); }
        let q: [f64; 3] = std::array::from_fn(|k| p[k] - CENTRE[k]);
        let r = q[0].hypot(q[1]);
        let (rim, side) = (RADIUS - r, 0.5 * LENGTH - q[2].abs());
        let (a, b) = ([q[0] / r, q[1] / r, 0.0], [0.0, 0.0, q[2].signum()]);
        if (rim - side).abs() < 1e-9 { return (unit(std::array::from_fn(|k| a[k] + b[k])).0, rim); }
        if rim < side { (a, rim) } else { (b, side) }
    }

    /// Largest difference between the device and the pair sums of the host, over the largest acceleration, and the same for depth 0.
    fn off_by(gpu: &Gpu, precision: Precision, t0: f64) -> (f64, f64) {
        let c = roller(precision);
        let (mut s, st, d) = build_solver(gpu, &c).unwrap();
        let (h, c0, rho0, mu, dt) = (d.h_m, d.c0_m_s, c.density_kg_m3, c.wcsph.viscosity_pa_s, 1e-9);
        s.gravity = [0.0; 3]; // at rest density: no pressure, so only viscosity and dissipation act
        s.d.dt_s = dt;
        s.time_s = t0;
        let vel: Vec<[f64; 3]> = (0..st.fluid.len()).map(|i| std::array::from_fn(|k| 0.3 * ((i * 7919 + k * 104729) % 101) as f64 / 101.0 - 0.15)).collect();
        s.set_velocities(gpu, &vel).unwrap();
        s.step(gpu).unwrap();
        let dev: Vec<[f64; 3]> = s.snapshot(gpu).unwrap().vel.iter().zip(&vel).map(|(a, b)| std::array::from_fn(|k| (a[k] - b[k]) / dt)).collect();
        let m = c.motions()[0];
        let walls: Vec<_> = st.walls.iter().zip(&st.groups).map(|(p, &g)| {
            let (n, depth) = surface(*p, g);
            if g == 0 { return (*p, [0.0; 3], n, depth); }
            let (x, r) = (m.position(*p, t0), m.rotation_matrix(t0));
            (x, m.point_velocity(x, t0), std::array::from_fn(|q| (0..3).map(|k| r[q][k] * n[k]).sum()), depth)
        }).collect();
        // Only liquid with the disk in reach.
        let far = |x: &[f64; 3], y: &[f64; 3]| (0..3).map(|k| (y[k] - x[k]).powi(2)).sum::<f64>().sqrt();
        let near: Vec<usize> = (0..st.fluid.len()).filter(|&i| walls.iter().zip(&st.groups).any(|(w, &g)| g == 1 && far(&st.fluid[i], &w.0) < 2.0 * h)).collect();
        assert!(near.len() > 200, "{} particles at the disk", near.len());
        let host = |surface_known: bool| -> Vec<[f64; 3]> { near.iter().map(|&i| {
            let (x, u) = (&st.fluid[i], &vel[i]);
            let mut a = [0.0; 3];
            let mut pair = |y: [f64; 3], w: [f64; 3], v: f64, n: Option<[f64; 3]>| {
                let e: [f64; 3] = std::array::from_fn(|k| y[k] - x[k]);
                let r = e.iter().map(|q| q * q).sum::<f64>().sqrt();
                if r >= 2.0 * h { return; }
                let unit = e.map(|q| q / r);
                let f = wall_dissipation_acceleration(wall_approach_speed(n, *u, w, unit), e, v, h, c0);
                let g = viscous_pair_acceleration(ViscosityForm::Morris, mu, v, rho0, wendland_dw(r, h), r, std::array::from_fn(|k| u[k] - w[k]), unit);
                for k in 0..3 { a[k] += f[k] + g[k]; }
            };
            for (j, y) in st.fluid.iter().enumerate() { if j != i { pair(*y, vel[j], d.particle_mass_kg / rho0, None); } }
            for (y, vw, n, depth) in &walls { pair(*y, extrapolated_ghost_velocity(*u, *vw, *x, *y, *n, if surface_known { *depth } else { 0.0 }, 0.5 * DP), d.wall_volume_m3, Some(*n)); }
            a
        }).collect() };
        let apart = |b: &[[f64; 3]]| near.iter().zip(b).flat_map(|(&i, h)| (0..3).map(move |k| (i, k, h[k]))).fold((0.0f64, 0.0f64), |m, (i, k, v)| (m.0.max((dev[i][k] - v).abs()), m.1.max(v.abs())));
        let ((right, scale), (no_depth, _)) = (apart(&host(true)), apart(&host(false)));
        (right / scale, no_depth / scale)
    }

    #[test]
    fn gpu_disk_wall_follows_the_host_rule_through_the_true_surface() {
        let gpu = Gpu::new(0).unwrap();
        for (precision, tol) in [(Precision::F64, 1e-6), (Precision::F32, 1e-4)] {
            for t0 in [1e-12, 0.02] { // at the start, and after a turn of 1.2 rad
                let (right, no_depth) = off_by(&gpu, precision, t0);
                println!("{precision:?}, t {t0}: off by {right:.1e} of the largest acceleration, by {no_depth:.1e} from the rule with depth 0");
                assert!(right < tol, "{precision:?}, t {t0}: off by {right:e}; from the rule with depth 0 by {no_depth:e}");
                assert!(no_depth > 0.1, "the depth must matter: {no_depth:e}");
            }
        }
    }

    #[test]
    fn gpu_gears_refuse_the_rule() {
        let gpu = Gpu::new(0).unwrap();
        let mut c = gears();
        c.spacing_m = 0.0015;
        assert!(build_solver(&gpu, &c).is_ok(), "mirror runs");
        c.wcsph.wall_velocity = WallVelocity::Extrapolated;
        let e = build_solver(&gpu, &c).err().expect("extrapolated without normals must be refused").to_string();
        assert!(e.contains("no wall normals for the gear"), "{e}");
    }
}
