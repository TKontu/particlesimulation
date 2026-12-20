//! Host tests of the central viscosity form at the wall map (M1-118): K against small wall particles, the friction and its moment against the pair force of the liquid, and
//! the steady ring against the figures of the desk study (validation/runs/M1-118/shear_torque/summary.json, another program: Python, its own wall integrals).
use super::*;
use crate::couette::{ring_points, Analytic};
use crate::gear_sump::InvoluteGear;
use crate::wcsph::{viscous_pair_acceleration, wendland_dw, ViscosityForm::{MonaghanCentral, Morris}};

fn central() -> WcsphParams { WcsphParams { exact_wall_map: true, viscosity_form: MonaghanCentral, viscous_cfl: MAX_CENTRAL_VISCOUS_CFL, ..Default::default() } }
fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] { [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]] }
fn minus(a: [f64; 3], b: [f64; 3]) -> [f64; 3] { std::array::from_fn(|k| a[k] - b[k]) }

#[test]
fn the_form_is_served_with_its_short_step_only() {
    assert_eq!(WcsphParams::default().viscosity_form, Morris, "off by default");
    validate_run_controls(&central()).unwrap();
    validate_run_controls(&WcsphParams { wall_map_reach_test: true, wall_map_guard: true, ..central() }).unwrap();
    for cfl in [0.0501, 0.125, f64::NAN] {
        let e = validate_run_controls(&WcsphParams { viscous_cfl: cfl, ..central() }).unwrap_err();
        assert!(["exact_wall_map", "monaghan_central", "viscous_cfl", "0.05", "M1-002"].iter().all(|w| e.contains(w)), "{e}");
    }
    // Nothing else is refused that was accepted before: the other form with the map, and this form with wall particles.
    validate_run_controls(&WcsphParams { viscosity_form: Morris, viscous_cfl: 0.125, ..central() }).unwrap();
    validate_run_controls(&WcsphParams { exact_wall_map: false, viscous_cfl: 0.125, ..central() }).unwrap();
}

/// With the numbers of the map as half floats (M1-115) the form is refused by name. Rounding a map leaves K as it is: that table stays in single precision.
#[test]
fn the_form_is_refused_with_half_floats() {
    let half = |form| validate_run_controls(&WcsphParams { wall_map_half: true, viscosity_form: form, ..central() });
    half(Morris).unwrap();
    let e = half(MonaghanCentral).unwrap_err();
    assert!(["wall_map_half", "monaghan_central", "no GPU test"].iter().all(|w| e.contains(w)), "{e}");
    let map = WallMap::build_for(0, floor(), DP, H, MonaghanCentral).unwrap();
    let mut rounded = map.clone();
    rounded.round_to_half().unwrap();
    assert!(rounded.data != map.data && !map.central.is_empty() && rounded.central.iter().zip(&map.central).all(|(a, b)| a.to_bits() == b.to_bits()));
}

/// Friction and its moment are those of the pair force of the liquid (`viscous_pair_acceleration`) with very small wall particles that mirror the speed, at every kind
/// of wall, the wall turning about a tilted axis. So the turning speed drops out, and the moment is that of the pair forces at the wall particles.
#[test]
fn friction_and_moment_are_those_of_the_pair_force() {
    let (mu, rho, mass) = (0.1, 885.0, 0.007);
    let prm = WcsphParams { viscosity_pa_s: mu, ..central() };
    for (name, shape, x) in sites() {
        let w = exact_sample(&shape, x, H);
        assert!((w.k[0] + w.k[3] + w.k[5] - w.l).abs() <= 1e-12 * w.l, "{name}: the trace of K is L: {:?} {}", w.k, w.l);
        let (u, v, omega) = ([0.7, -0.4, 0.5], [-0.3, 0.6, 0.2], [30.0, -80.0, 50.0]);
        let (mut want, mut moment) = ([0.0f64; 3], [0.0f64; 3]);
        for (d, volume) in fine_walls(&shape, x) {
            let (r, turn) = (len(d), cross(omega, d));
            let mirror: [f64; 3] = std::array::from_fn(|k| 2.0 * (v[k] + turn[k]) - u[k]);
            let a = viscous_pair_acceleration(MonaghanCentral, mu, volume, rho, wendland_dw(r, H), r, minus(u, mirror), d.map(|q| q / r));
            let m = cross(std::array::from_fn(|k| x[k] + d[k]), a.map(|q| -mass * q));
            for k in 0..3 { want[k] += a[k]; moment[k] += m[k]; }
        }
        let (_, f, _) = wall_rates(&prm, rho, 100.0, 2.0 * H, &Oil { u, rho, thin: false }, &w, &WallMotion { v, omega, pull: [0.0; 3] });
        let (force, m) = wall_load(x, mass, [0.0; 3], f, &w, MonaghanCentral);
        let full = 20.0 * mu / rho / (DP * DP) * len(minus(u, v)); // of a wall all around, K would be about a third of this
        assert!(len(minus(f, want)) < 3e-3 * full, "{name}: friction {f:?}, small wall particles {want:?}, of {full}");
        assert!(len(minus(m, moment)) < 3e-3 * full * mass * len(x) && len(minus(force, f.map(|q| -mass * q))) == 0.0, "{name}: moment {m:?} {moment:?}");
    }
}

/// The map holds K as close as the other fields, turned and mirrored with the shape, and its other numbers are those of the map without it.
#[test]
fn the_map_reads_the_true_k() {
    let gear = InvoluteGear { centre_m: [0.003, 0.0, 0.005], module_m: 2.25e-3, teeth: 16, pressure_angle_deg: 20.0, profile_shift: 0.1817, tip_diameter_m: 41.25e-3, root_diameter_m: 31.195e-3, face_width_m: 8.0e-3 };
    for (name, shape, at) in [("disk", disk(), [0.01, -0.02, 0.03]), ("ring", WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.0265 }, [0.0; 3]),
                          ("box with a window", WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(([0.0, 0.012, 0.01], [0.01, 0.03, 0.03])) }, [0.02; 3]), ("gear", WallShape::InvoluteGear(gear), [0.003, 0.0, 0.005])] {
        let (map, without) = (WallMap::build_for(0, shape.clone(), DP, H, MonaghanCentral).unwrap(), WallMap::build(0, shape.clone(), DP, H).unwrap());
        assert!(without.central.is_empty() && map.central.len() * FIELDS == map.data.len() * CENTRAL_FIELDS, "{name}: the table exists only for the form");
        assert!(map.data.iter().zip(&without.data).all(|(a, b)| a.to_bits() == b.to_bits()), "{name}: the other numbers are the same bit for bit");
        let (mut worst, mut largest, mut n) = (0.0f64, 0.0f64, 0);
        for u in scatter(1500) {
            let p: [f64; 3] = std::array::from_fn(|k| at[k] + (u[k] - 0.5) * 0.06);
            let d = shape.signed_distance(p);
            if d < 0.5 * DP || d > 3.2 * DP { continue; }
            n += 1;
            let (a, b) = (map.read(p), exact_sample(&shape, p, H));
            for q in 0..6 { (worst, largest) = (worst.max((a.k[q] - b.k[q]).abs() * DP * DP), largest.max(b.k[q].abs() * DP * DP)); }
        }
        println!("{name}: {n} places, worst K {worst:.4} of {largest:.3}");
        assert!(n > 100 && worst < 0.1 * largest && largest > 0.15, "{name}: {worst} of {largest} at {n} places");
    }
}

/// The wall's friction on the first three layers of a liquid sheared evenly, over the shear stress: 1.167 by the desk study, 17 % too much, because particles half a
/// spacing apart sample a smooth integral.
#[test]
fn friction_on_three_layers_is_that_of_the_desk_study() {
    let (dp, rho, mu) = (0.0005, 1000.0, 1.0);
    let wall = WallShape::Cylinder { centre: [0.0; 3], radius: 0.05, half_length: f64::INFINITY };
    let prm = WcsphParams { viscosity_pa_s: mu, ..central() };
    let stress: f64 = (0..3).map(|k| {
        let z = (k as f64 + 0.5) * dp;
        let w = exact_sample(&wall, [0.05 + z, 0.0, 0.0], 1.5 * dp);
        let (_, f, _) = wall_rates(&prm, rho, 1.0, 3.0 * dp, &Oil { u: [0.0, z, 0.0], rho, thin: false }, &w, &WallMotion::default());
        -f[1] * rho * dp
    }).sum();
    println!("friction over the exact stress {:.4}", stress / mu);
    assert!((stress / mu - 1.167).abs() < 0.002, "{stress}");
}

/// Steady shear between the cylinders of cases/couette/couette.json, all sums those of the program: the pair force of the liquid, friction and load read from the maps.
/// Two layers of ring particles, periodic, the speed along the circle unknown. Returns the errors in percent: inner torque, outer torque, largest of the profile.
fn steady_ring(dp: f64, form: ViscosityForm) -> [f64; 3] {
    let (r1, r2, omega, mu, rho) = (0.01, 0.02, 1.0, 1.0, 1000.0);
    let (h, volume, exact) = (1.5 * dp, dp * dp * dp, Analytic::new(r1, r2, omega));
    let rings: Vec<f64> = (0..((r2 - r1) / dp).round() as usize).map(|k| r1 + (k as f64 + 0.5) * dp).collect();
    let x = ring_points(&rings, dp, 2);
    let radius: Vec<f64> = x.iter().map(|p| p[0].hypot(p[1])).collect();
    let along: Vec<[f64; 3]> = x.iter().zip(&radius).map(|(p, r)| [-p[1] / r, p[0] / r, 0.0]).collect();
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    // Acceleration of i along its circle: own[i] u_i + sum of row[i] u_j + given[i].
    let (mut own, mut given, mut rows) = (vec![0.0f64; x.len()], vec![0.0f64; x.len()], vec![Vec::<(u32, f64)>::new(); x.len()]);
    for i in 0..x.len() {
        for j in 0..x.len() {
            let (dx, dy) = (x[j][0] - x[i][0], x[j][1] - x[i][1]);
            if i == j || dx * dx + dy * dy >= 4.0 * h * h { continue; }
            for image in -2..=2 {
                let d = [dx, dy, x[j][2] - x[i][2] + image as f64 * 2.0 * dp];
                let r = len(d);
                if r >= 2.0 * h { continue; }
                let force = |u: [f64; 3]| dot(viscous_pair_acceleration(form, mu, volume, rho, wendland_dw(r, h), r, u, d.map(|q| q / r)), along[i]);
                own[i] += force(along[i]);
                rows[i].push((j as u32, force(along[j].map(|q| -q))));
            }
        }
    }
    let prm = WcsphParams { viscosity_pa_s: mu, viscosity_form: form, ..central() };
    let maps = build_maps_for(&[(1, WallShape::Cylinder { centre: [0.0; 3], radius: r1, half_length: f64::INFINITY }), (0, WallShape::OutsideCylinder { centre: [0.0; 3], radius: r2 })], dp, h, form).unwrap();
    let friction = |m: &WallMap, i: usize, u: f64| {
        let spin = [0.0, 0.0, if m.group == 1 { omega } else { 0.0 }];
        let w = m.read(x[i]);
        (wall_rates(&prm, rho, 1.0, 2.0 * h, &Oil { u: along[i].map(|q| q * u), rho, thin: false }, &w, &WallMotion { v: cross(spin, x[i]), omega: spin, pull: [0.0; 3] }).1, w)
    };
    for i in 0..x.len() { for m in &maps {
        let at_rest = dot(friction(m, i, 0.0).0, along[i]);
        given[i] += at_rest;
        own[i] += dot(friction(m, i, 1.0).0, along[i]) - at_rest;
    } }
    // Conjugate gradients on -(own + rows) u = given.
    let (mut u, mut res, mut way) = (vec![0.0f64; x.len()], given.clone(), given.clone());
    let (mut size, start) = (res.iter().map(|v| v * v).sum::<f64>(), given.iter().map(|v| v * v).sum::<f64>());
    for _ in 0..5000 {
        if size <= 1e-20 * start { break; }
        let a: Vec<f64> = (0..x.len()).map(|i| -own[i] * way[i] - rows[i].iter().map(|(j, c)| c * way[*j as usize]).sum::<f64>()).collect();
        let step = size / a.iter().zip(&way).map(|(p, q)| p * q).sum::<f64>();
        for i in 0..x.len() { u[i] += step * way[i]; res[i] -= step * a[i]; }
        let new = res.iter().map(|v| v * v).sum::<f64>();
        for i in 0..x.len() { way[i] = res[i] + new / size * way[i]; }
        size = new;
    }
    assert!(size <= 1e-20 * start, "no solution");
    let torque = |m: &WallMap| (0..x.len()).map(|i| { let (f, w) = friction(m, i, u[i]); wall_load(x[i], rho * volume, [0.0; 3], f, &w, form).1[2] }).sum::<f64>() / (2.0 * dp);
    let mut profile = 0.0f64;
    for at in [0.012, 0.013, 0.014, 0.015, 0.016, 0.017, 0.018] {
        let bin: Vec<f64> = (0..x.len()).filter(|i| (radius[*i] - at).abs() <= dp).map(|i| u[i] - exact.u_theta(radius[i])).collect();
        let e = bin.iter().sum::<f64>() / bin.len() as f64 / (omega * r1);
        if e.abs() > profile.abs() { profile = e; }
    }
    let t = exact.torque_per_length(mu);
    [100.0 * (-torque(&maps[0]) / t - 1.0), 100.0 * (torque(&maps[1]) / t - 1.0), 100.0 * profile]
}

#[test]
fn the_steady_ring_has_the_torque_of_the_desk_study() {
    // [inner, outer, profile] of summary.json: forms_with_wall_map and torque_error_inner_pct_by_spacing. The locked form stands beside it as the check of this test.
    for (dp, form, want) in [(0.0005, MonaghanCentral, [-0.80, -0.80, 2.04]), (0.0005, Morris, [-37.64, 1.01, -0.72]), (0.001, MonaghanCentral, [2.27, 2.27, f64::NAN])] {
        let got = steady_ring(dp, form);
        println!("{form:?} at {} mm: inner {:.2} %, outer {:.2} %, profile {:.2} %", 1000.0 * dp, got[0], got[1], got[2]);
        for (g, w) in got.iter().zip(want) { assert!(w.is_nan() || (g - w).abs() < 0.1, "{form:?} at {dp} m: {got:.3?}, desk study {want:?}"); }
        if form == MonaghanCentral { assert!((got[0] - got[1]).abs() < 1e-3, "what leaves one cylinder reaches the other: {got:?}"); }
    }
}
