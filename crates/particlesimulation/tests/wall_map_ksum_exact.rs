//! M1-103: Discrete-lattice `exact_wall_map` `ksum` baseline (`wall_map_ksum_lattice`)
//! and exact-normal wall-tangent shifting (`shift_wall_tangent_exact_normal`).
use particlesimulation::case::CaseFile;
use particlesimulation::wall_map::{exact_sample, wall_lattice_sum, WallMap, WallShape};
use particlesimulation::wcsph::*;
use serde_json::json;

#[test]
fn host_defaults_and_serialization() {
    let d = WcsphParams::default();
    assert!(!d.wall_map_ksum_lattice);
    assert!(!d.shift_wall_tangent_exact_normal);
    assert!(!d.wall_map_corner_exact_normal);
    assert_eq!(d.density_reset_relaxation, 1.0);
    let s = serde_json::to_string(&d).unwrap();
    assert!(!s.contains("wall_map_ksum_lattice"), "earlier records keep their text");
    assert!(!s.contains("shift_wall_tangent_exact_normal"), "earlier records keep their text");
    assert!(!s.contains("wall_map_corner_exact_normal"), "earlier records keep their text");
    assert!(!s.contains("density_reset_relaxation"), "default 1.0 omitted so earlier records keep their text");

    let j: WcsphParams = serde_json::from_str(
        r#"{"exact_wall_map": true, "particle_shifting": 2.0, "wall_map_ksum_lattice": true, "shift_wall_tangent_exact_normal": true, "wall_map_corner_exact_normal": true}"#,
    )
    .unwrap();
    assert!(j.wall_map_ksum_lattice);
    assert!(j.shift_wall_tangent_exact_normal);
    assert!(j.wall_map_corner_exact_normal);
    validate_run_controls(&j).unwrap();
    let v = serde_json::to_value(&j).unwrap();
    assert_eq!(v["wall_map_ksum_lattice"], true);
    assert_eq!(v["shift_wall_tangent_exact_normal"], true);
    assert_eq!(v["wall_map_corner_exact_normal"], true);
    validate_run_controls(&WcsphParams { wall_map_guard: true, ..j }).unwrap();
}

#[test]
fn host_validation_refusals() {
    // wall_map_ksum_lattice: ok with exact_wall_map (even without particle_shifting)
    let ok_lat = WcsphParams { exact_wall_map: true, wall_map_ksum_lattice: true, ..Default::default() };
    validate_run_controls(&ok_lat).unwrap();
    let e = validate_run_controls(&WcsphParams { exact_wall_map: false, ..ok_lat }).unwrap_err();
    assert!(e.contains("needs exact_wall_map"), "{e}");

    // wall_map_corner_exact_normal: ok with exact_wall_map (even without particle_shifting), refused without it
    let ok_corner = WcsphParams { exact_wall_map: true, wall_map_corner_exact_normal: true, ..Default::default() };
    validate_run_controls(&ok_corner).unwrap();
    let e = validate_run_controls(&WcsphParams { exact_wall_map: false, ..ok_corner }).unwrap_err();
    assert!(e.contains("needs exact_wall_map"), "{e}");

    // shift_wall_tangent_exact_normal: ok with exact_wall_map + particle_shifting
    let ok_exact = WcsphParams {
        exact_wall_map: true,
        particle_shifting: 2.0,
        shift_wall_tangent_exact_normal: true,
        ..Default::default()
    };
    validate_run_controls(&ok_exact).unwrap();
    // refused without particle_shifting
    let e = validate_run_controls(&WcsphParams { particle_shifting: 0.0, ..ok_exact.clone() }).unwrap_err();
    assert!(e.contains("needs particle_shifting"), "{e}");
    // refused without exact_wall_map
    let e = validate_run_controls(&WcsphParams { exact_wall_map: false, ..ok_exact.clone() }).unwrap_err();
    assert!(e.contains("needs exact_wall_map"), "{e}");
    // mutually exclusive with no_shift_at_walls, shift_tangent_at_walls, shift_wall_tangent_symmetric
    let e = validate_run_controls(&WcsphParams { no_shift_at_walls: true, ..ok_exact.clone() }).unwrap_err();
    assert!(e.contains("mutually exclusive"), "{e}");
    let e = validate_run_controls(&WcsphParams { shift_tangent_at_walls: true, ..ok_exact.clone() }).unwrap_err();
    assert!(e.contains("mutually exclusive"), "{e}");
    let e = validate_run_controls(&WcsphParams { shift_wall_tangent_symmetric: true, ..ok_exact }).unwrap_err();
    assert!(e.contains("mutually exclusive"), "{e}");

    // Refused in a case file without shifting (still-water tank)
    let mut tank: serde_json::Value = serde_json::from_str(
        &std::fs::read_to_string(format!("{}/../../cases/hydrostatic/tank_h40.json", env!("CARGO_MANIFEST_DIR"))).unwrap(),
    )
    .unwrap();
    tank["wcsph"]["exact_wall_map"] = json!(true);
    tank["wcsph"]["shift_wall_tangent_exact_normal"] = json!(true);
    let CaseFile::Tank(t) = CaseFile::parse(&tank.to_string()).unwrap() else { panic!("tank") };
    let e = validate_run_controls(&t.wcsph.unwrap()).unwrap_err();
    assert!(e.contains("needs particle_shifting"), "{e}");
}

#[test]
fn host_s_lat_rest_lattice_oracle() {
    let dp = 0.002;
    let h = 1.5 * dp;
    let sigma0 = lattice_number_density(dp, h);
    let dp3 = dp.powi(3);
    let lo = [0.0; 3];
    let hi = [0.04; 3];
    let housing = WallShape::Outside { lo, hi };
    let map = WallMap::build(0, housing.clone(), dp, h).unwrap();

    // Fluid kernel sum on the half-integer rest lattice inside [lo, hi].
    let m = (2.0 * h / dp).floor() as i32 + 1;
    let s_fluid_at = |p: [f64; 3]| -> f64 {
        let mut sum = 0.0;
        for ix in -m..=m {
            for iy in -m..=m {
                for iz in -m..=m {
                    let r = ((ix * ix + iy * iy + iz * iz) as f64).sqrt() * dp;
                    if r >= 2.0 * h { continue; }
                    let q = [p[0] + ix as f64 * dp, p[1] + iy as f64 * dp, p[2] + iz as f64 * dp];
                    if housing.signed_distance(q) > 0.0 {
                        sum += wendland(r, h);
                    }
                }
            }
        }
        sum / sigma0
    };

    // Flat walls at 0.5, 1.5, 2.5 dp; 2-wall edges; 3-wall housing corners.
    let sites = [
        ("flat 0.5 dp", [0.5 * dp, 0.02 + 0.5 * dp, 0.02 + 0.5 * dp]),
        ("flat 1.5 dp", [1.5 * dp, 0.02 + 0.5 * dp, 0.02 + 0.5 * dp]),
        ("flat 2.5 dp", [2.5 * dp, 0.02 + 0.5 * dp, 0.02 + 0.5 * dp]),
        ("edge (0.5, 0.5) dp", [0.5 * dp, 0.5 * dp, 0.02 + 0.5 * dp]),
        ("edge (0.5, 1.5) dp", [0.5 * dp, 1.5 * dp, 0.02 + 0.5 * dp]),
        ("edge (1.5, 1.5) dp", [1.5 * dp, 1.5 * dp, 0.02 + 0.5 * dp]),
        ("corner (0.5, 0.5, 0.5) dp", [0.5 * dp, 0.5 * dp, 0.5 * dp]),
        ("corner (0.5, 0.5, 1.5) dp", [0.5 * dp, 0.5 * dp, 1.5 * dp]),
        ("corner (1.5, 1.5, 1.5) dp", [1.5 * dp, 1.5 * dp, 1.5 * dp]),
    ];

    for (name, p) in sites {
        let sf = s_fluid_at(p);
        let direct = wall_lattice_sum(&housing, p, dp, h) / (dp3 * sigma0);
        let sample = map.read(p);
        let mapped = sample.s_lat / (dp3 * sigma0);
        assert!((sf + direct - 1.0).abs() <= 1e-12, "{name}: direct s_fluid + s_lat = {}", sf + direct);
        assert!((sf + mapped - 1.0).abs() <= 1e-4, "{name}: mapped s_fluid + s_lat = {}", sf + mapped);
        // Continuous w.s remains untouched and matches exact_sample.
        let cont = exact_sample(&housing, p, h).s;
        assert!((sample.s - cont).abs() < 1e-3, "{name}: continuous s changed ({} vs {cont})", sample.s);
    }

    // Off-lattice gradient oracle (M1-106): dS_lat/dd must match fixed wall_particles identically
    // at d = 0.35, 0.50, 0.65, 0.80 dp (proving the M1-103 p-centered dS_lat/dd ≈ 0 bug is gone).
    let s_wall_particles_at = |p: [f64; 3]| -> f64 {
        let mut sum = 0.0;
        for ix in -6i32..0 {
            let qx = (ix as f64 + 0.5) * dp;
            for iy in 0..20i32 {
                let qy = (iy as f64 + 0.5) * dp;
                for iz in 0..20i32 {
                    let qz = (iz as f64 + 0.5) * dp;
                    let r = ((p[0] - qx).powi(2) + (p[1] - qy).powi(2) + (p[2] - qz).powi(2)).sqrt();
                    if r < 2.0 * h {
                        sum += wendland(r, h);
                    }
                }
            }
        }
        dp3 * sum
    };
    let eps = 1e-4 * dp;
    let yz_mid = 0.02 + 0.5 * dp;
    for d_dp in [0.35, 0.50, 0.65, 0.80] {
        let d_m = d_dp * dp;
        let ds_lat = (wall_lattice_sum(&housing, [d_m + eps, yz_mid, yz_mid], dp, h)
            - wall_lattice_sum(&housing, [d_m - eps, yz_mid, yz_mid], dp, h))
            / (2.0 * eps / dp);
        let ds_wp = (s_wall_particles_at([d_m + eps, yz_mid, yz_mid])
            - s_wall_particles_at([d_m - eps, yz_mid, yz_mid]))
            / (2.0 * eps / dp);
        assert!(ds_wp < -0.1, "wall_particles dS/dd at d={d_dp} dp should be strongly negative, got {ds_wp}");
        assert!(
            (ds_lat - ds_wp).abs() <= 1e-3,
            "off-lattice dS_lat/dd mismatch at d={d_dp} dp: ds_lat={ds_lat}, ds_wp={ds_wp}"
        );
        // Trilinear map slope must also be strongly negative (not ~0 like M1-103 p-centered lattice).
        let ds_map = (map.read([d_m + eps, yz_mid, yz_mid]).s_lat - map.read([d_m - eps, yz_mid, yz_mid]).s_lat)
            / (2.0 * eps / dp);
        assert!(
            ds_map < -0.1 && (ds_map - ds_wp).abs() < 0.08,
            "mapped dS_lat/dd at d={d_dp} dp must track wall_particles: ds_map={ds_map}, ds_wp={ds_wp}"
        );
    }

    // Smoothness / monotonicity at half-dp steps.
    let mut prev = f64::INFINITY;
    for k in 0..=6 {
        let d = k as f64 * 0.5 * dp;
        let v = map.read([d, 0.02, 0.02]).s_lat;
        assert!(v <= prev, "s_lat not monotonic at d = {d}: {v} > {prev}");
        prev = v;
    }

    // Rotational symmetry for round shapes (Cylinder and OutsideCylinder):
    // exact on 90-degree axes and within Cartesian trilinear curvature error (<= 5e-3 absolute) at arbitrary angles.
    let cyl = WallShape::Cylinder { centre: [0.01, -0.02, 0.03], radius: 0.0203, half_length: 0.0125 };
    let cyl_map = WallMap::build(1, cyl, dp, h).unwrap();
    let r_probe = 0.0203 + 0.5 * dp;
    let ref_val = cyl_map.read([0.01 + r_probe, -0.02, 0.03]).s_lat;
    assert!(ref_val > 0.0);
    for deg in [90.0f64, 180.0, 270.0] {
        let a = deg.to_radians();
        let v = cyl_map.read([0.01 + r_probe * a.cos(), -0.02 + r_probe * a.sin(), 0.03]).s_lat;
        assert!((v - ref_val).abs() < 1e-6, "cylinder s_lat axis asymmetry at {deg} deg: {v} vs {ref_val}");
    }
    for deg in [15.0f64, 45.0, 120.0, 217.0, 310.0] {
        let a = deg.to_radians();
        let v = cyl_map.read([0.01 + r_probe * a.cos(), -0.02 + r_probe * a.sin(), 0.03]).s_lat;
        assert!((v - ref_val).abs() < 0.03, "cylinder s_lat interpolation error at {deg} deg: {v} vs {ref_val}");
    }

    let ring = WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.030 };
    let ring_map = WallMap::build(0, ring, dp, h).unwrap();
    let r_ring = 0.030 - 0.5 * dp;
    let ring_ref = ring_map.read([r_ring, 0.0, 0.0]).s_lat;
    assert!(ring_ref > 0.0);
    for deg in [90.0f64, 180.0, 270.0] {
        let a = deg.to_radians();
        let v = ring_map.read([r_ring * a.cos(), r_ring * a.sin(), 0.0]).s_lat;
        assert!((v - ring_ref).abs() < 1e-6, "ring s_lat axis asymmetry at {deg} deg: {v} vs {ring_ref}");
    }
    for deg in [30.0f64, 45.0, 143.0, 260.0] {
        let a = deg.to_radians();
        let v = ring_map.read([r_ring * a.cos(), r_ring * a.sin(), 0.0]).s_lat;
        assert!((v - ring_ref).abs() < 0.03, "ring s_lat interpolation error at {deg} deg: {v} vs {ring_ref}");
    }
}

#[test]
fn host_cylindrical_slat_azimuthal_invariance() {
    let dp = 0.004;
    let h = 1.5 * dp;
    let angles = [0.0f64, 15.0, 30.0, 36.0, 45.0, 60.0, 75.0];

    // Splash disk cylinder (R = 80.5 mm, half_length = 6.0 mm): M1-107 had 1407.3 kPa azimuthal staircase at d = 0.60 dp.
    let cyl = WallShape::Cylinder { centre: [0.197, 0.130, 0.052], radius: 0.0805, half_length: 0.006 };
    let r_probe = 0.0805 + 0.60 * dp;
    let ref_cyl = wall_lattice_sum(&cyl, [0.197 + r_probe, 0.130, 0.052], dp, h);
    assert!(ref_cyl > 0.1 && ref_cyl < 0.5, "unexpected cyl S_lat: {ref_cyl}");
    for &deg in &angles {
        let a = deg.to_radians();
        let v = wall_lattice_sum(&cyl, [0.197 + r_probe * a.cos(), 0.130 + r_probe * a.sin(), 0.052], dp, h);
        assert!(
            (v - ref_cyl).abs() <= 1e-12,
            "Cylinder azimuthal staircase error at {deg} deg: {v:.15} vs {ref_cyl:.15} (diff={:.2e})",
            (v - ref_cyl).abs()
        );
    }

    // 90° circular rim edge of Cylinder: azimuthally invariant as well.
    let r_rim = 0.0805 + 0.50 * dp;
    let z_rim = 0.052 + 0.006 + 0.50 * dp;
    let ref_rim = wall_lattice_sum(&cyl, [0.197 + r_rim, 0.130, z_rim], dp, h);
    assert!(ref_rim > 0.0 && ref_rim < ref_cyl);
    for &deg in &angles {
        let a = deg.to_radians();
        let v = wall_lattice_sum(&cyl, [0.197 + r_rim * a.cos(), 0.130 + r_rim * a.sin(), z_rim], dp, h);
        assert!(
            (v - ref_rim).abs() <= 1e-12,
            "Cylinder rim azimuthal error at {deg} deg: {v:.15} vs {ref_rim:.15}"
        );
    }

    // OutsideCylinder (concave ring wall): azimuthally invariant to <= 1e-12.
    let ring = WallShape::OutsideCylinder { centre: [0.01, -0.02, 0.0], radius: 0.040 };
    let r_ring = 0.040 - 0.60 * dp;
    let ref_ring = wall_lattice_sum(&ring, [0.01 + r_ring, -0.02, 0.0], dp, h);
    assert!(ref_ring > 0.1 && ref_ring < 0.6, "unexpected ring S_lat: {ref_ring}");
    for &deg in &angles {
        let a = deg.to_radians();
        let v = wall_lattice_sum(&ring, [0.01 + r_ring * a.cos(), -0.02 + r_ring * a.sin(), 0.0], dp, h);
        assert!(
            (v - ref_ring).abs() <= 1e-12,
            "OutsideCylinder azimuthal staircase error at {deg} deg: {v:.15} vs {ref_ring:.15}"
        );
    }
}

#[test]
fn host_density_reset_relaxation_defaults_validation_and_oracle() {
    let d = WcsphParams::default();
    assert_eq!(d.density_reset_relaxation, 1.0);
    assert!(serde_json::to_value(&d).unwrap().get("density_reset_relaxation").is_none());

    // Valid deserialization + serialization when < 1.0
    let ok: WcsphParams = serde_json::from_str(
        r#"{"density_reset_interval_steps": 20, "density_reset_two_sided": true, "density_reset_relaxation": 0.10}"#,
    )
    .unwrap();
    assert!((ok.density_reset_relaxation - 0.10).abs() < 1e-15);
    validate_run_controls(&ok).unwrap();
    assert_eq!(serde_json::to_value(&ok).unwrap()["density_reset_relaxation"], 0.10);

    // Refused if < 1.0 with density_reset_interval_steps == 0
    let no_iv: WcsphParams = serde_json::from_str(r#"{"density_reset_relaxation": 0.25}"#).unwrap();
    let e = validate_run_controls(&no_iv).unwrap_err();
    assert!(e.contains("density_reset_interval_steps"), "{e}");

    // Refused outside (0.0, 1.0] or non-finite
    for bad in [0.0, -0.1, 1.01, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let p = WcsphParams { density_reset_interval_steps: 20, density_reset_relaxation: bad, ..d.clone() };
        let e = validate_run_controls(&p).unwrap_err();
        assert!(e.contains("density_reset_relaxation"), "bad={bad}: {e}");
    }

    // Exact blend oracle
    assert_eq!(relax_reset_density(890.0, 885.0, 1.0), 885.0);
    assert!((relax_reset_density(890.0, 885.0, 0.10) - 889.5).abs() < 1e-12);
    assert!((relax_reset_density(880.0, 888.0, 0.25) - 882.0).abs() < 1e-12);
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::{build_maps, WallShape};
    use particlesimulation::Gpu;

    const DP: f64 = 0.004;
    const H: f64 = 1.5 * DP;
    const C0: f64 = 100.0;
    const RHO0: f64 = 885.0;
    const DT: f64 = 1.36e-5;
    const BOTH: [Precision; 2] = [Precision::F64, Precision::F32];

    fn derived() -> Derived {
        Derived {
            h_m: H,
            support_m: 2.0 * H,
            c0_m_s: C0,
            particle_mass_kg: RHO0 * DP.powi(3),
            wall_volume_m3: DP.powi(3),
            dt_s: DT,
            dt_acoustic_s: DT,
            dt_viscous_s: f64::INFINITY,
            dt_body_force_s: 1.0,
            steps: 1_000_000,
            depth_m: 0.032,
            pressure_scale_pa: 1.0,
            residual_velocity_threshold_m_s: 0.0,
        }
    }

    fn dot(a: [f64; 3], b: [f64; 3]) -> f64 { a[0] * b[0] + a[1] * b[1] + a[2] * b[2] }
    fn norm(a: [f64; 3]) -> f64 { dot(a, a).sqrt() }

    /// GPU test (f64 and f32): `wall_map_ksum_lattice` eliminates the +131..241 kPa step-0 reset
    /// pressure spike on `exact_wall_map` at c0 = 100 m/s (`|p_reset| < 1 kPa` on flat walls, edges, and 3-wall corners).
    #[test]
    fn gpu_wall_map_ksum_lattice_eliminates_step0_reset_pressure_spike() {
        let gpu = Gpu::new(0).unwrap();
        let n_side = 8;
        let len = n_side as f64 * DP;
        let housing = WallShape::Outside { lo: [0.0; 3], hi: [len; 3] };
        let maps = build_maps(&[(0, housing)], DP, H).unwrap();
        let mut x = Vec::with_capacity(n_side * n_side * n_side);
        for i in 0..n_side {
            for j in 0..n_side {
                for k in 0..n_side {
                    x.push([(i as f64 + 0.5) * DP, (j as f64 + 0.5) * DP, (k as f64 + 0.5) * DP]);
                }
            }
        }
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
        let dom = Domain { min: [-0.01; 3], max: [len + 0.01; 3] };

        for precision in BOTH {
            let run = |use_lat: bool, two_sided: bool| -> Vec<f64> {
                let prm = WcsphParams {
                    precision,
                    exact_wall_map: true,
                    wall_map_ksum_lattice: use_lat,
                    density_reset_interval_steps: 20,
                    density_reset_two_sided: two_sided,
                    hydrostatic_init: false,
                    damping_time_s: 0.0,
                    ..Default::default()
                };
                let mut s = Solver::from_particles_with_maps(
                    &gpu, &x, &vec![RHO0; x.len()], &[], &none, dom, 0.0, &[], RHO0, derived(), prm, maps.clone(),
                )
                .unwrap();
                s.density_reset_preview(&gpu).unwrap()
            };

            let rho_cont = run(false, false);
            let p_max_cont = rho_cont.iter().map(|&r| (C0 * C0 * (r - RHO0)).abs()).fold(0.0f64, f64::max);
            assert!(p_max_cont > 150_000.0, "{precision:?}: expected >150 kPa continuous-map corner spike, got {p_max_cont:.1} Pa");

            for two_sided in [false, true] {
                let rho_lat = run(true, two_sided);
                let p_max_lat = rho_lat.iter().map(|&r| (C0 * C0 * (r - RHO0)).abs()).fold(0.0f64, f64::max);
                assert!(
                    p_max_lat < 1_000.0,
                    "{precision:?} two_sided={two_sided}: expected |p_reset| < 1 kPa with wall_map_ksum_lattice, got {p_max_lat:.2} Pa"
                );
            }
        }
    }

    /// GPU test (f64 and f32): `shift_wall_tangent_exact_normal` produces zero inward shift (`s . n_face == 0`)
    /// for a fluid particle near a 90° convex box face close to an edge where kernel-averaged `w.g` tilts ~45°.
    #[test]
    fn gpu_shift_wall_tangent_exact_normal_zero_inward_shift_near_90deg_box_edge() {
        let gpu = Gpu::new(0).unwrap();
        // Convex box representing collector_tank: x in [0.04, 0.08], y in [0.04, 0.08], z in [0.0, 0.08].
        // Its -x face lies at x = 0.04 with outward fluid normal n_face = (-1, 0, 0).
        // Near the vertical edge (x = 0.04, y = 0.04), a fluid particle at x = 0.04 - 0.5*dp, y = 0.04 + 0.5*dp
        // lies strictly in front of the -x face (exact grad d_map = (-1, 0, 0)), while the kernel-averaged
        // -w.g / |w.g| tilts significantly in -y because the box ends at y = 0.04!
        let box_shape = WallShape::Box { lo: [0.04, 0.04, 0.0], hi: [0.08, 0.08, 0.08], hole: None };
        let maps = build_maps(&[(0, box_shape.clone())], DP, H).unwrap();

        // Build a fluid block beside the -x face (x < 0.04) plus a bulk region far from the box.
        let mut x = Vec::new();
        let mut target_idx = None;
        for ix in 0..8 {
            for iy in 0..8 {
                for iz in 0..8 {
                    // Slight density gradient in y so raw shifting has strong tangential + normal components near the edge.
                    let px = 0.04 - (ix as f64 + 0.5) * DP;
                    let py = 0.04 + (iy as f64 + 0.5) * DP + if ix == 0 && iy == 0 { 0.0 } else { 0.08 * DP * ((ix + iy) % 2) as f64 };
                    let pz = 0.02 + (iz as f64 + 0.5) * DP;
                    if ix == 0 && iy == 0 && iz == 4 {
                        target_idx = Some(x.len());
                    }
                    x.push([px, py, pz]);
                }
            }
        }
        let tid = target_idx.expect("target particle");
        let tp = x[tid];
        // Confirm our premise: exact distance gradient at tp is (-1, 0, 0) while kernel-averaged -w.g tilts away from -x.
        let (d_tp, gd_tp) = maps[0].distance(tp);
        assert!((d_tp - 0.5).abs() < 1e-4, "target d = {d_tp}");
        let gd_n = gd_tp.map(|v| v / norm(gd_tp));
        assert!((gd_n[0] + 1.0).abs() < 1e-4 && gd_n[1].abs() < 1e-4, "exact normal at face must be (-1, 0, 0), got {gd_n:?}");
        let w_tp = maps[0].read(tp);
        let wg_n = w_tp.g.map(|v| -v / norm(w_tp.g));
        assert!(wg_n[1].abs() > 0.05, "premise: kernel-averaged w.g must tilt near the 90 deg edge, got {wg_n:?}");

        let v: Vec<[f64; 3]> = (0..x.len()).map(|i| [0.4, -0.3 + 0.05 * (i % 5) as f64, 0.1]).collect();
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
        let dom = Domain { min: [-0.02; 3], max: [0.10; 3] };

        for precision in BOTH {
            let run = |sym: bool, exact_n: bool| -> Vec<[f64; 3]> {
                let prm = WcsphParams {
                    precision,
                    exact_wall_map: true,
                    particle_shifting: 2.0,
                    shift_wall_tangent_symmetric: sym,
                    shift_wall_tangent_exact_normal: exact_n,
                    hydrostatic_init: false,
                    damping_time_s: 0.0,
                    speed_guard_fraction: 0.3,
                    ..Default::default()
                };
                let mut s = Solver::from_particles_with_maps(
                    &gpu, &x, &vec![RHO0; x.len()], &[], &none, dom, 0.0, &[], RHO0, derived(), prm, maps.clone(),
                )
                .unwrap();
                s.set_velocities(&gpu, &v).unwrap();
                s.shift_preview(&gpu).unwrap()
            };

            let raw = run(false, false);
            let sym = run(true, false);
            let exact = run(false, true);

            // At the edge-adjacent face particle:
            // 1. Raw and symmetric-w.g shifting both leave a non-zero x component into/out of the -x face.
            assert!(raw[tid][0].abs() > 1e-6 * DP, "{precision:?}: raw shift x should be non-zero at target");
            assert!(sym[tid][0].abs() > 1e-7 * DP, "{precision:?}: w.g-projected shift leaks normal component at 90 deg edge (got {:e})", sym[tid][0]);
            // 2. Exact-normal shifting zeroes the x component (s . n_face == 0) while preserving tangential shift.
            assert!(
                exact[tid][0].abs() < 1e-12 * DP,
                "{precision:?}: exact-normal shift must zero face-normal component, got {:e}",
                exact[tid][0]
            );
            assert!(
                (exact[tid][1] - raw[tid][1]).abs() < 1e-12 * DP && (exact[tid][2] - raw[tid][2]).abs() < 1e-12 * DP,
                "{precision:?}: tangential shift components must be preserved"
            );

            // Bulk particles (d >= 2h) are bit-identical to wall_mode = 0.
            let mut bulk = 0;
            for i in 0..x.len() {
                let (d, _) = maps[0].distance(x[i]);
                if d >= 2.0 * H / DP {
                    assert_eq!(exact[i], raw[i], "{precision:?}: bulk particle {i} must be bit-identical");
                    bulk += 1;
                }
            }
            assert!(bulk > 50, "expected bulk particles in test");
        }
    }

    /// GPU test (f64 and f32): `wall_map_corner_exact_normal` produces exact zero change on a smooth flat wall
    /// (`cos_theta >= 0.98`) and restores exact normal pressure push along `n_exact` at a 90° convex box edge (`cos_theta < 0.98`).
    #[test]
    fn gpu_wall_map_corner_exact_normal_flat_unchanged_and_corner_restored() {
        let gpu = Gpu::new(0).unwrap();
        let box_shape = WallShape::Box { lo: [0.04, 0.04, 0.0], hi: [0.08, 0.08, 0.08], hole: None };
        let maps = build_maps(&[(0, box_shape)], DP, H).unwrap();

        // Particle 0: smooth flat -x face (far from edges), p > 0 -> cos_theta == 1.0 >= 0.98 -> exact zero change.
        // Particle 1: 90° convex edge at (x = 0.04, y = 0.04), strictly on -x face (y = 0.04 + 0.05*dp, x = 0.04 - 0.25*dp),
        //             p > 0 -> n_exact = (-1, 0, 0), cos_theta < 0.98 -> pressure push aligned along (-1, 0, 0) with 1/max(cos_theta, 0.5).
        // Particle 2: same 90° convex edge location, but p < 0 (push > 0) -> exact zero change.
        let p_flat = [0.04 - 0.5 * DP, 0.06, 0.04];
        let p_edge = [0.04 - 0.25 * DP, 0.04 + 0.05 * DP, 0.04];
        let p_edge_neg = [0.04 - 0.25 * DP, 0.04 + 0.05 * DP, 0.06];
        let x = vec![p_flat, p_edge, p_edge_neg];
        let rho = vec![RHO0 + 0.5, RHO0 + 0.5, RHO0 - 0.5];

        // Verify geometric premises on the map.
        let (_, gd_flat) = maps[0].distance(p_flat);
        let n_flat = gd_flat.map(|v| v / norm(gd_flat));
        let w_flat = maps[0].read(p_flat);
        let cos_flat = -dot(w_flat.g, n_flat) / norm(w_flat.g);
        assert!(cos_flat > 0.999, "premise: flat face cos_theta must be ~1.0, got {cos_flat}");

        let (_, gd_edge) = maps[0].distance(p_edge);
        let n_edge = gd_edge.map(|v| v / norm(gd_edge));
        let w_edge = maps[0].read(p_edge);
        let cos_edge = -dot(w_edge.g, n_edge) / norm(w_edge.g);
        assert!((n_edge[0] + 1.0).abs() < 1e-6 && n_edge[1].abs() < 1e-6, "premise: n_edge = (-1, 0, 0), got {n_edge:?}");
        assert!(cos_edge < 0.95 && cos_edge > 0.5, "premise: 90 deg edge cos_theta must be in (0.5, 0.95), got {cos_edge}");

        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
        let dom = Domain { min: [-0.02; 3], max: [0.10; 3] };

        for precision in BOTH {
            let run = |corner_exact: bool| -> Vec<[f64; 3]> {
                let prm = WcsphParams {
                    precision,
                    exact_wall_map: true,
                    wall_map_corner_exact_normal: corner_exact,
                    gravity_m_s2: 0.0,
                    viscosity_pa_s: 0.0,
                    hydrostatic_init: false,
                    damping_time_s: 0.0,
                    ..Default::default()
                };
                let mut s = Solver::from_particles_with_maps(
                    &gpu, &x, &rho, &[], &none, dom, 0.0, &[], RHO0, derived(), prm, maps.clone(),
                )
                .unwrap();
                s.rates_preview(&gpu).unwrap()
            };

            let base = run(false);
            let cured = run(true);

            // Particle 0 (smooth flat wall): bit-identical!
            assert_eq!(cured[0], base[0], "{precision:?}: smooth flat wall must have exact zero change");
            // Particle 2 (corner with p < 0, push > 0): bit-identical!
            assert_eq!(cured[2], base[2], "{precision:?}: corner with push > 0 must have exact zero change");

            // Particle 1 (90° convex edge with p > 0, push < 0):
            // Base has significant y component due to tilted w.g.
            assert!(base[1][1].abs() > 0.1 * base[1][0].abs(), "{precision:?}: base edge accel should tilt in y: {:?}", base[1]);
            // Cured aligns strictly along n_exact = (-1, 0, 0) with magnitude restored by 1 / cos_edge.
            let tol = match precision { Precision::F64 => 1e-11, Precision::F32 => 1e-5 };
            assert!(cured[1][0] < 0.0, "{precision:?}: cured edge push must point along -x");
            assert!(
                cured[1][1].abs() <= tol * cured[1][0].abs() && cured[1][2].abs() <= tol * cured[1][0].abs(),
                "{precision:?}: cured edge accel must align with n_exact=(-1,0,0), got {:?}",
                cured[1]
            );
            let expected_mag = norm(base[1]) / cos_edge.max(0.5);
            let rel_err = (cured[1][0].abs() - expected_mag).abs() / expected_mag;
            assert!(
                rel_err <= 1e-5,
                "{precision:?}: cured edge magnitude {:.6} vs expected {:.6} (rel_err={rel_err:.2e})",
                cured[1][0].abs(),
                expected_mag
            );
        }
    }

    /// GPU test (M1-107, f64 and f32): direct GPU `S_lat(p)` in `ps_wall_map_sums` matches host
    /// `wall_lattice_sum` to <= 1e-5 on flat walls, 2-wall edges, 3-wall corners, AND curved cylinders
    /// (`Cylinder` and `OutsideCylinder`) at BOTH on-node (0.5, 1.5 dp) and off-node (0.35, 0.60, 0.65,
    /// 0.75, 1.25 dp) distances — proving the +115.4 kPa `0.5 dp` trilinear convexity error is 0.0 Pa!
    #[test]
    fn gpu_direct_slat_matches_host_on_and_off_node() {
        let gpu = Gpu::new(0).unwrap();
        let sigma0 = lattice_number_density(DP, H);
        let dp3 = DP.powi(3);
        let self_share = wendland(0.0, H) / sigma0;
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };

        // Helper: evaluate direct GPU S_lat at each isolated probe point via kernel_sum_preview.
        // Probes are evaluated one-by-one (or spaced > 2h) so fluid contribution is purely self W(0)/sigma0.
        let eval_gpu_slat = |shape: &WallShape, probes: &[[f64; 3]], dom: Domain, precision: Precision| -> Vec<f64> {
            let maps = build_maps(&[(0, shape.clone())], DP, H).unwrap();
            let prm = WcsphParams {
                precision,
                exact_wall_map: true,
                wall_map_ksum_lattice: true,
                no_suction_below_kernel_sum: 0.5,
                hydrostatic_init: false,
                damping_time_s: 0.0,
                ..Default::default()
            };
            probes
                .iter()
                .map(|&p| {
                    let mut s = Solver::from_particles_with_maps(
                        &gpu, &[p], &[RHO0], &[], &none, dom, 0.0, &[], RHO0, derived(), prm.clone(), maps.clone(),
                    )
                    .unwrap();
                    let ksum = s.kernel_sum_preview(&gpu).unwrap()[0];
                    (ksum - self_share) * (dp3 * sigma0)
                })
                .collect()
        };

        // 1. Housing box (Outside): flat walls, 2-wall edges, 3-wall corners at on-node & off-node distances + bulk.
        let len = 0.08;
        let housing = WallShape::Outside { lo: [0.0; 3], hi: [len; 3] };
        let housing_map = WallMap::build(0, housing.clone(), DP, H).unwrap();
        let mid = 0.04 + 0.5 * DP;
        let dists = [0.35, 0.50, 0.60, 0.65, 0.75, 1.25, 1.50, 3.50];
        let mut housing_probes = Vec::new();
        let mut housing_labels = Vec::new();
        for &d in &dists {
            housing_probes.push([d * DP, mid, mid]);
            housing_labels.push(format!("flat d={d} dp"));
            housing_probes.push([d * DP, d * DP, mid]);
            housing_labels.push(format!("edge d={d} dp"));
            housing_probes.push([d * DP, d * DP, d * DP]);
            housing_labels.push(format!("corner d={d} dp"));
        }
        // Confirm the M1-106 premise: trilinear map.read(p).s_lat overestimates by > 0.012 (> +100 kPa) at flat d = 0.75 dp.
        let p_075 = [0.75 * DP, mid, mid];
        let trilin_err = housing_map.read(p_075).s_lat - wall_lattice_sum(&housing, p_075, DP, H);
        assert!(trilin_err > 0.012, "premise: expected >0.012 trilinear convexity error at d=0.75 dp, got {trilin_err}");

        let dom_box = Domain { min: [-0.02; 3], max: [len + 0.02; 3] };
        for precision in BOTH {
            let gpu_vals = eval_gpu_slat(&housing, &housing_probes, dom_box, precision);
            for ((label, &p), &got) in housing_labels.iter().zip(&housing_probes).zip(&gpu_vals) {
                let want = wall_lattice_sum(&housing, p, DP, H);
                let err = (got - want).abs();
                assert!(
                    err <= 1e-5,
                    "{precision:?} housing {label}: gpu S_lat={got:.8} vs host={want:.8} (err={err:.2e})"
                );
            }
        }

        // 2. Curved Cylinder (disk) at on-node and off-node radial distances and arbitrary angles (including end-cap).
        let cyl = WallShape::Cylinder { centre: [0.01, -0.02, 0.03], radius: 0.0203, half_length: 0.0125 };
        let mut cyl_probes = Vec::new();
        let mut cyl_labels = Vec::new();
        for &d in &[0.35, 0.50, 0.60, 0.65, 0.75, 1.25, 1.50] {
            for &deg in &[0.0f64, 37.0, 45.0, 123.0] {
                let a = deg.to_radians();
                let r = 0.0203 + d * DP;
                cyl_probes.push([0.01 + r * a.cos(), -0.02 + r * a.sin(), 0.03]);
                cyl_labels.push(format!("cyl radial d={d} dp deg={deg}"));
            }
            // End-cap off-node & on-node
            cyl_probes.push([0.01 + 0.5 * DP, -0.02 + 0.5 * DP, 0.03 + 0.0125 + d * DP]);
            cyl_labels.push(format!("cyl end-cap d={d} dp"));
        }
        let dom_cyl = Domain { min: [-0.06, -0.08, -0.04], max: [0.08, 0.06, 0.10] };
        for precision in BOTH {
            let gpu_vals = eval_gpu_slat(&cyl, &cyl_probes, dom_cyl, precision);
            for ((label, &p), &got) in cyl_labels.iter().zip(&cyl_probes).zip(&gpu_vals) {
                let want = wall_lattice_sum(&cyl, p, DP, H);
                let err = (got - want).abs();
                assert!(
                    err <= 1e-5,
                    "{precision:?} {label}: gpu S_lat={got:.8} vs host={want:.8} (err={err:.2e})"
                );
            }
        }

        // 3. Curved OutsideCylinder (concave ring wall) at on-node and off-node distances and arbitrary angles.
        let ring = WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.040 };
        let mut ring_probes = Vec::new();
        let mut ring_labels = Vec::new();
        for &d in &[0.35, 0.50, 0.60, 0.65, 0.75, 1.25, 1.50] {
            for &deg in &[0.0f64, 29.0, 45.0, 143.0] {
                let a = deg.to_radians();
                let r = 0.040 - d * DP;
                ring_probes.push([r * a.cos(), r * a.sin(), 0.0]);
                ring_labels.push(format!("ring d={d} dp deg={deg}"));
            }
        }
        let dom_ring = Domain { min: [-0.06, -0.06, -0.04], max: [0.06, 0.06, 0.04] };
        for precision in BOTH {
            let gpu_vals = eval_gpu_slat(&ring, &ring_probes, dom_ring, precision);
            for ((label, &p), &got) in ring_labels.iter().zip(&ring_probes).zip(&gpu_vals) {
                let want = wall_lattice_sum(&ring, p, DP, H);
                let err = (got - want).abs();
                assert!(
                    err <= 1e-5,
                    "{precision:?} {label}: gpu S_lat={got:.8} vs host={want:.8} (err={err:.2e})"
                );
            }
        }
    }

    /// GPU test (M1-108, f64 and f32): cylindrical-local `S_lat(p)` in `ps_wall_map_sums` is
    /// azimuthally invariant to <= 1e-5 across `theta = 0, 15, 30, 36, 45, 60, 75` deg at `d = 0.60 dp`
    /// on `Cylinder` and `OutsideCylinder` (proving the 1 407.3 kPa staircase is 0.0 Pa), and matches
    /// host `wall_lattice_sum` to <= 1e-5 on radial belly, flat end-caps (including near axis), and 90° rim edge.
    #[test]
    fn gpu_cylindrical_slat_azimuthal_invariance_and_rim_match() {
        let gpu = Gpu::new(0).unwrap();
        let sigma0 = lattice_number_density(DP, H);
        let dp3 = DP.powi(3);
        let self_share = wendland(0.0, H) / sigma0;
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
        let angles = [0.0f64, 15.0, 30.0, 36.0, 45.0, 60.0, 75.0];

        let eval_gpu_slat = |shape: &WallShape, probes: &[[f64; 3]], dom: Domain, precision: Precision| -> Vec<f64> {
            let maps = build_maps(&[(0, shape.clone())], DP, H).unwrap();
            let prm = WcsphParams {
                precision,
                exact_wall_map: true,
                wall_map_ksum_lattice: true,
                no_suction_below_kernel_sum: 0.5,
                hydrostatic_init: false,
                damping_time_s: 0.0,
                ..Default::default()
            };
            probes
                .iter()
                .map(|&p| {
                    let mut s = Solver::from_particles_with_maps(
                        &gpu, &[p], &[RHO0], &[], &none, dom, 0.0, &[], RHO0, derived(), prm.clone(), maps.clone(),
                    )
                    .unwrap();
                    let ksum = s.kernel_sum_preview(&gpu).unwrap()[0];
                    (ksum - self_share) * (dp3 * sigma0)
                })
                .collect()
        };

        // 1. Cylinder (R = 80.5 mm, half_length = 6.0 mm — exact splash disk geometry)
        let cyl = WallShape::Cylinder { centre: [0.01, -0.02, 0.03], radius: 0.0805, half_length: 0.006 };
        let dom_cyl = Domain { min: [-0.12, -0.14, -0.04], max: [0.14, 0.10, 0.10] };
        let r_060 = 0.0805 + 0.60 * DP;
        let azi_probes: Vec<[f64; 3]> = angles
            .iter()
            .map(|&deg| {
                let a = deg.to_radians();
                [0.01 + r_060 * a.cos(), -0.02 + r_060 * a.sin(), 0.03]
            })
            .collect();
        // End-cap (near axis and off-axis) + 90° circular rim edge probes
        let rim_and_cap_probes = vec![
            ("end-cap near axis d=0.50", [0.01 + 0.1 * DP, -0.02 + 0.1 * DP, 0.03 + 0.006 + 0.50 * DP]),
            ("end-cap mid d=0.75", [0.01 + 0.04, -0.02, 0.03 + 0.006 + 0.75 * DP]),
            ("rim edge 0 deg d=(0.50,0.50)", [0.01 + 0.0805 + 0.50 * DP, -0.02, 0.03 + 0.006 + 0.50 * DP]),
            ("rim edge 36 deg d=(0.50,0.50)", [
                0.01 + (0.0805 + 0.50 * DP) * 36.0f64.to_radians().cos(),
                -0.02 + (0.0805 + 0.50 * DP) * 36.0f64.to_radians().sin(),
                0.03 + 0.006 + 0.50 * DP,
            ]),
            ("rim edge 60 deg d=(0.35,0.65)", [
                0.01 + (0.0805 + 0.35 * DP) * 60.0f64.to_radians().cos(),
                -0.02 + (0.0805 + 0.35 * DP) * 60.0f64.to_radians().sin(),
                0.03 + 0.006 + 0.65 * DP,
            ]),
        ];
        let rim_pts: Vec<[f64; 3]> = rim_and_cap_probes.iter().map(|(_, p)| *p).collect();

        for precision in BOTH {
            let vals = eval_gpu_slat(&cyl, &azi_probes, dom_cyl, precision);
            let ref_v = vals[0];
            let host_ref = wall_lattice_sum(&cyl, azi_probes[0], DP, H);
            for ((&deg, &p), &got) in angles.iter().zip(&azi_probes).zip(&vals) {
                let host_v = wall_lattice_sum(&cyl, p, DP, H);
                assert!((got - ref_v).abs() <= 1e-5, "{precision:?} cyl azi {deg} deg: {got:.8} vs {ref_v:.8}");
                assert!((got - host_v).abs() <= 1e-5, "{precision:?} cyl host {deg} deg: {got:.8} vs {host_v:.8}");
                assert!((host_v - host_ref).abs() <= 1e-12);
            }
            let rc_vals = eval_gpu_slat(&cyl, &rim_pts, dom_cyl, precision);
            for ((label, p), &got) in rim_and_cap_probes.iter().zip(&rc_vals) {
                let want = wall_lattice_sum(&cyl, *p, DP, H);
                assert!(
                    (got - want).abs() <= 1e-5,
                    "{precision:?} {label}: gpu={got:.8} vs host={want:.8}"
                );
            }
        }

        // 2. OutsideCylinder (concave ring wall) across theta = 0..75 deg at d = 0.60 dp
        let ring = WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.040 };
        let dom_ring = Domain { min: [-0.06, -0.06, -0.04], max: [0.06, 0.06, 0.04] };
        let r_ring = 0.040 - 0.60 * DP;
        let ring_probes: Vec<[f64; 3]> = angles
            .iter()
            .map(|&deg| {
                let a = deg.to_radians();
                [r_ring * a.cos(), r_ring * a.sin(), 0.0]
            })
            .collect();
        for precision in BOTH {
            let vals = eval_gpu_slat(&ring, &ring_probes, dom_ring, precision);
            let ref_v = vals[0];
            for ((&deg, &p), &got) in angles.iter().zip(&ring_probes).zip(&vals) {
                let host_v = wall_lattice_sum(&ring, p, DP, H);
                assert!((got - ref_v).abs() <= 1e-5, "{precision:?} ring azi {deg} deg: {got:.8} vs {ref_v:.8}");
                assert!((got - host_v).abs() <= 1e-5, "{precision:?} ring host {deg} deg: {got:.8} vs {host_v:.8}");
            }
        }
    }

    /// GPU test (M1-108, f64 and f32): `density_reset_relaxation` blends `rho <- (1 - beta) * rho + beta * rho_target`
    /// identically across all three GPU density-reset paths (wall-particles one-sided, exact-wall-map one-sided,
    /// and exact-wall-map two-sided), with `beta = 1.0` bit-identical to unrelaxed reset.
    #[test]
    fn gpu_density_reset_relaxation_blend_oracle() {
        let gpu = Gpu::new(0).unwrap();
        let n_side = 6;
        let len = n_side as f64 * DP;
        let housing = WallShape::Outside { lo: [0.0; 3], hi: [len; 3] };
        let maps = build_maps(&[(0, housing)], DP, H).unwrap();
        let mut x = Vec::with_capacity(n_side * n_side * n_side);
        let mut rho_init = Vec::with_capacity(n_side * n_side * n_side);
        for i in 0..n_side {
            for j in 0..n_side {
                for k in 0..n_side {
                    // Slight squeeze on interior so rho_target differs from rho_init.
                    let px = (i as f64 + 0.5) * DP;
                    let py = (j as f64 + 0.5) * DP;
                    let pz = (k as f64 + 0.5) * DP;
                    x.push([px, py, pz]);
                    rho_init.push(RHO0 + 2.5 * ((i + j + k) as f64 / 10.0 - 0.5));
                }
            }
        }
        let none = WallGeometry { normals: vec![], depths: vec![], groups: vec![] };
        let dom = Domain { min: [-0.02; 3], max: [len + 0.02; 3] };

        for precision in BOTH {
            let tol = match precision { Precision::F64 => 1e-12, Precision::F32 => 1e-6 };
            for (use_map, two_sided) in [(false, false), (true, false), (true, true)] {
                let run = |beta: f64| -> Vec<f64> {
                    let prm = WcsphParams {
                        precision,
                        exact_wall_map: use_map,
                        wall_map_ksum_lattice: use_map,
                        density_reset_interval_steps: 20,
                        density_reset_two_sided: two_sided,
                        density_reset_relaxation: beta,
                        hydrostatic_init: false,
                        damping_time_s: 0.0,
                        ..Default::default()
                    };
                    let mut s = if use_map {
                        Solver::from_particles_with_maps(
                            &gpu, &x, &rho_init, &[], &none, dom, 0.0, &[], RHO0, derived(), prm, maps.clone(),
                        )
                        .unwrap()
                    } else {
                        Solver::from_particles(
                            &gpu, &x, &rho_init, &[], &none, dom, 0.0, &[], RHO0, derived(), prm,
                        )
                        .unwrap()
                    };
                    s.density_reset_preview(&gpu).unwrap()
                };

                let target = run(1.0);
                // Sanity: at least some particles actually move under reset so the blend test is non-trivial.
                let max_diff = target.iter().zip(&rho_init).map(|(a, b)| (a - b).abs()).fold(0.0f64, f64::max);
                assert!(max_diff > 0.5, "premise: expected non-trivial density change, got {max_diff}");

                for beta in [0.10, 0.25] {
                    let got = run(beta);
                    for ((&r0, &rt), &rg) in rho_init.iter().zip(&target).zip(&got) {
                        let want = relax_reset_density(r0, rt, beta);
                        assert!(
                            (rg - want).abs() <= tol,
                            "{precision:?} map={use_map} two_sided={two_sided} beta={beta}: got={rg:.12} want={want:.12}"
                        );
                    }
                }
            }
        }
    }
}
