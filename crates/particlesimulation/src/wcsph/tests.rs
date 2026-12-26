use std::f64::consts::PI;

use crate::TankCase;
use super::*;
use super::device_types::{load_totals, split_by_body, SHARED};

/// Neighbours of the origin on a cubic lattice of spacing dp, with an optional hole half-space (y > cut).
fn lattice_nb(dp: f64, h: f64, offset: [f64; 3], y_cut: f64) -> Vec<([f64; 3], f64)> {
    let mut v = Vec::new();
    for i in -4i32..=4 { for j in -4i32..=4 { for k in -4i32..=4 {
        if (i, j, k) == (0, 0, 0) { continue; }
        let d = [i as f64 * dp - offset[0], j as f64 * dp - offset[1], k as f64 * dp - offset[2]];
        if j as f64 * dp > y_cut { continue; }
        if (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt() < 2.0 * h { v.push((d, dp.powi(3))); }
    }}}
    v
}

/// M1-024: the layout a case gets. Absent: pooled up to 256 neighbours, stored above. 0: stored. k: as given.
#[test]
fn neighbour_list_layout_default_and_choice() {
    let p = |t: &str| serde_json::from_str::<WcsphParams>(t).unwrap().list_pool_entries();
    assert_eq!(p("{}"), Some(128));
    assert_eq!(p(r#"{"neighbour_pool_entries": null}"#), Some(128));
    assert_eq!(p(r#"{"max_neighbours": 256}"#), Some(128));
    assert_eq!(p(r#"{"max_neighbours": 257}"#), None);
    assert_eq!(p(r#"{"neighbour_pool_entries": 0}"#), None);
    assert_eq!(p(r#"{"max_neighbours": 512, "neighbour_pool_entries": 0}"#), None);
    assert_eq!(p(r#"{"neighbour_pool_entries": 100}"#), Some(100));
    assert_eq!(p(r#"{"max_neighbours": 512, "neighbour_pool_entries": 100}"#), Some(100), "left to the error of the search");
}

/// M1-024: the default pool holds a full lattice, a lattice compressed by 1 % in length, and the mean number in a
/// disordered fluid, each with margin, at every ratio. Counted here by brute force, not with the code's own loop.
#[test]
fn default_pool_entries_cover_a_full_fluid_at_other_h_ratios() {
    let count = |r: f64| {
        let m = r.ceil() as i32;
        let mut n = 0u32;
        for i in -m..=m { for j in -m..=m { for k in -m..=m {
            if ((i * i + j * j + k * k) as f64) <= r * r { n += 1; }
        } } }
        n - 1
    };
    assert_eq!(count(3.0), 122);
    assert_eq!(default_pool_entries(1.5), 128);
    for q in 100..=180 {
        let (h, k) = (q as f64 / 100.0, default_pool_entries(q as f64 / 100.0));
        let need = (count(2.0 * h) as f64).max(count(2.0 * h * 1.01) as f64).max(4.0 / 3.0 * PI * (2.0 * h).powi(3));
        assert!(k as f64 > 1.02 * need && (k as f64) <= 1.05 * need, // 5 % less the rounding
            "h_ratio {h}: {k} entries for {need}");
    }
    assert_eq!(default_pool_entries(0.1), 1);
    for h in [3.0, 1e6, f64::INFINITY, f64::NAN, 0.0, -1.0] { assert_eq!(default_pool_entries(h), crate::neighbours::POOLED_MAX_NEIGHBOURS); }
}

/// M1-024: every bundled case parses to the layout decision 0011 gives it.
#[test]
fn bundled_cases_get_the_decided_layout() {
    use crate::case::CaseFile;
    let root = concat!(env!("CARGO_MANIFEST_DIR"), "/../../cases");
    let mut seen = 0;
    for d in std::fs::read_dir(root).unwrap() { for f in std::fs::read_dir(d.unwrap().path()).unwrap() {
        let f = f.unwrap().path();
        if f.extension().is_none_or(|e| e != "json") { continue; }
        let prm = match CaseFile::parse(&std::fs::read_to_string(&f).unwrap()).unwrap() {
            CaseFile::Scene(c) => c.wcsph, CaseFile::Couette(c) => c.wcsph, CaseFile::DamBreak(c) => c.wcsph,
            CaseFile::TankDrain(c) => c.wcsph, CaseFile::GearSump(c) => c.wcsph,
            CaseFile::Tank(c) => match c.wcsph { Some(w) => w, None => continue },
        };
        let want = if f.ends_with("tank_drain_flood.json") { None } else { Some(128) };
        assert_eq!(prm.list_pool_entries(), want, "{}", f.display());
        seen += 1;
    } }
    assert!(seen > 20, "{seen} cases");
}

/// M1-015 shifting oracle: no shift on a uniform lattice or at rest; a displaced particle is pushed back
/// towards its lattice site; a free-surface particle moves only tangentially; the cap holds.
#[test]
fn particle_shift_oracle() {
    let (dp, h, dt): (f64, f64, f64) = (0.005, 0.0075, 3.4e-5);
    let v = dp.powi(3);
    let (s, gam) = shift_displacement(&lattice_nb(dp, h, [0.0; 3], 1.0), v, 3.0, h, dp, 2.0, dt);
    assert!(s.iter().all(|c| c.abs() < 1e-15), "uniform lattice: {s:?}");
    assert!((gam - 1.0).abs() < 0.05, "bulk Gamma {gam}");
    // Particle displaced +x by 0.2 dp: neighbours seen at d - offset; the shift points back (-x).
    let off = [0.2 * dp, 0.0, 0.0];
    let (s, _) = shift_displacement(&lattice_nb(dp, h, off, 1.0), v, 3.0, h, dp, 2.0, dt);
    assert!(s[0] < 0.0 && s[1].abs() < 1e-15 && s[2].abs() < 1e-15, "{s:?}");
    assert_eq!(shift_displacement(&lattice_nb(dp, h, off, 1.0), v, 0.0, h, dp, 2.0, dt).0, [0.0; 3], "at rest");
    // Top layer of a free surface (no fluid above y = 0), displaced in x and y: Gamma ~0.5, no y shift.
    let off = [0.2 * dp, -0.2 * dp, 0.0];
    let (s, gam) = shift_displacement(&lattice_nb(dp, h, off, 0.0), v, 3.0, h, dp, 2.0, dt);
    assert!(gam > SHIFT_SURFACE_LO && gam < SHIFT_SURFACE_HI, "surface Gamma {gam}");
    assert!(s[0] < 0.0 && s[1].abs() < 0.1 * s[0].abs(), "mostly tangential: {s:?}");
    // Displaced only along the normal (y): by symmetry the normal is y, so nothing is left after projection.
    let (s, _) = shift_displacement(&lattice_nb(dp, h, [0.0, -0.2 * dp, 0.0], 0.0), v, 3.0, h, dp, 2.0, dt);
    assert!(s.iter().all(|c| c.abs() < 1e-18), "no normal shift: {s:?}");
    // Cap: a huge coefficient is limited to SHIFT_MAX_FRACTION dp.
    let (s, _) = shift_displacement(&lattice_nb(dp, h, [0.2 * dp, 0.0, 0.0], 1.0), v, 3.0, h, dp, 1e9, dt);
    assert!(((s[0] * s[0] + s[1] * s[1] + s[2] * s[2]).sqrt() - SHIFT_MAX_FRACTION * dp).abs() < 1e-15);
}

/// M1-016 wall pressure oracle: Adami eq. 27 reproduces a hydrostatic field exactly at the wall, a suction
/// neighbourhood gives a negative wall pressure that the non-negative option floors at 0; pair mode matches.
#[test]
fn adami_wall_pressure_oracle() {
    let (rho0, g, hgt, dp, h) = (1000.0, 9.81, 0.3, 0.005, 0.0075);
    let gv = [0.0, -g, 0.0];
    let yw = -0.5 * dp;
    let mut nb = Vec::new();
    for ix in -3i32..=3 { for iy in 0..3 { for iz in -3i32..=3 {
        let r = [ix as f64 * dp, iy as f64 * dp + 0.5 * dp, iz as f64 * dp];
        let d = [-r[0], yw - r[1], -r[2]];
        let dist = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt();
        nb.push((wendland(dist, h), rho0 * g * (hgt - r[1]), rho0, d));
    } } }
    let p = adami_wall_pressure(&nb, gv, false);
    assert!((p - rho0 * g * (hgt - yw)).abs() < 1e-9 * p, "hydrostatic: {p}");
    // Default defaults: off.
    let d = WcsphParams::default();
    assert_eq!((d.wall_pressure, d.wall_pressure_non_negative), (WallPressure::Pair, false));
    // Suction: fluid at -40 kPa near the wall.
    let suck: Vec<_> = nb.iter().map(|&(w, _, r, d)| (w, -4.0e4, r, d)).collect();
    assert!(adami_wall_pressure(&suck, gv, false) < -3.9e4);
    assert_eq!(adami_wall_pressure(&suck, gv, true), 0.0);
    assert_eq!(adami_wall_pressure(&[], gv, false), 0.0, "no fluid neighbour");
    // Pair mode: same hydrostatic extrapolation per pair, floored if asked.
    let pp = pair_wall_pressure(1000.0, rho0, gv, [0.0, -dp, 0.0], false);
    assert!((pp - (1000.0 + rho0 * g * dp)).abs() < 1e-9);
    assert_eq!(pair_wall_pressure(-4.0e4, rho0, gv, [0.0, -dp, 0.0], true), 0.0);
    let j: WcsphParams = serde_json::from_str(r#"{"wall_pressure":"adami","wall_pressure_non_negative":true}"#).unwrap();
    assert_eq!((j.wall_pressure, j.wall_pressure_non_negative), (WallPressure::Adami, true));
}

/// M1-017 tensile control oracle: off by default (no clipping), the cut-off clips only below the floor, and a
/// uniform negative-pressure block's interior particle feels the clipped pair force (zero at a uniform field,
/// and a clipped suction gradient gives no net pull towards the more negative side).
#[test]
fn tensile_cutoff_oracle() {
    let d = WcsphParams::default();
    assert_eq!(d.tensile_pressure_floor_pa, Some(-100_000.0), "Decision 0038 default floor");
    assert_eq!(tensile_cutoff(-5.0e4, None), -5.0e4);
    assert_eq!(tensile_cutoff(-5.0e4, Some(-1.0e4)), -1.0e4);
    assert_eq!(tensile_cutoff(2.0e3, Some(0.0)), 2.0e3);
    assert_eq!(tensile_cutoff(-1.0, Some(0.0)), 0.0);
    let j: WcsphParams = serde_json::from_str(r#"{"tensile_pressure_floor_pa": -10000.0}"#).unwrap();
    assert_eq!(j.tensile_pressure_floor_pa, Some(-1.0e4));
    validate_run_controls(&j).unwrap();
    assert!(validate_run_controls(&WcsphParams { tensile_pressure_floor_pa: Some(1.0), ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { tensile_pressure_floor_pa: Some(f64::NAN), ..d }).is_err());
    // Pressure gradient along x in a lattice, all pressures negative: unclipped, i is pulled towards the
    // more negative side (+x, the tensile pull); clipped at 0, the force vanishes.
    let (rho0, c0, dp) = (1000.0, 50.0, 0.005);
    let h = 1.5 * dp;
    let rho_at = |x: f64| rho0 - 10.0 - 400.0 * x;  // p = c0^2 (rho - rho0) < 0, more negative at +x
    let mut nb = Vec::new();
    for ix in -3i32..=3 { for iy in -3i32..=3 { for iz in -3i32..=3 {
        if ix == 0 && iy == 0 && iz == 0 { continue; }
        let d = [ix as f64 * dp, iy as f64 * dp, iz as f64 * dp];
        nb.push((d, rho_at(d[0])));
    } } }
    let m = rho0 * dp.powi(3);
    let raw = rest_pressure_acceleration(rho_at(0.0), &nb, m, h, rho0, c0, None);
    let cut = rest_pressure_acceleration(rho_at(0.0), &nb, m, h, rho0, c0, Some(0.0));
    let mid = rest_pressure_acceleration(rho_at(0.0), &nb, m, h, rho0, c0, Some(-2.0e4));
    assert!(raw[0] > 0.0, "tensile pull towards lower pressure: {raw:?}");
    assert!(cut.iter().all(|v| v.abs() < 1e-9), "clipped at 0: {cut:?}");
    assert!(mid[0] > 0.0 && mid[0] < raw[0], "partial floor reduces the pull: {mid:?} {raw:?}");
}

#[test]
fn shifting_and_guard_defaults_and_validation() {
    let d = WcsphParams::default();
    assert_eq!((d.particle_shifting, d.speed_guard_fraction), (2.0, 0.1));
    assert!(validate_run_controls(&WcsphParams { particle_shifting: -1.0, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { speed_guard_fraction: 0.0, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { speed_guard_fraction: 0.5, ..d }).is_err());
}

/// Midpoint-rule radial integral of W over the support sphere must be 1.
#[test]
fn wendland_normalised() {
    for h in [1.0, 0.013, 3.25e-3] {
        let n = 200_000;
        let dr = 2.0 * h / n as f64;
        let s: f64 = (0..n).map(|k| { let r = (k as f64 + 0.5) * dr; 4.0 * PI * r * r * wendland(r, h) * dr }).sum();
        assert!((s - 1.0).abs() < 1e-8, "h = {h}: integral {s}");
    }
}

/// Lattice sum (spacing dp, h = 1.3 dp) is close to 1, as the operators assume in the bulk.
#[test]
fn wendland_lattice_partition_of_unity() {
    let (dp, h) = (0.01, 0.013);
    let mut s = 0.0;
    for i in -3i32..=3 { for j in -3i32..=3 { for k in -3i32..=3 {
        let r = dp * ((i * i + j * j + k * k) as f64).sqrt();
        s += wendland(r, h) * dp.powi(3);
    }}}
    assert!((s - 1.0).abs() < 0.02, "lattice sum {s}");
}

#[test]
fn wendland_derivative_matches_finite_difference_and_vanishes_at_support() {
    let h = 0.5;
    for r in [0.05, 0.3, 0.5, 0.8, 0.99] {
        let e = 1e-6;
        let fd = (wendland(r + e, h) - wendland(r - e, h)) / (2.0 * e);
        assert!((fd - wendland_dw(r, h)).abs() < 1e-6 * wendland_alpha(h), "r = {r}");
        assert!(wendland_dw(r, h) < 0.0);
    }
    assert_eq!(wendland(1.0, h), 0.0);
    assert_eq!(wendland_dw(1.0, h), 0.0);
    assert_eq!(wendland_dw(0.0, h), 0.0);
}

#[test]
fn eos_linear_round_trip() {
    let (rho0, c0) = (1000.0, 19.8);
    assert_eq!(eos_pressure(rho0, rho0, c0), 0.0);
    for p in [-50.0, 0.0, 1962.0, 1e5] {
        let rho = eos_density(p, rho0, c0);
        assert!((eos_pressure(rho, rho0, c0) - p).abs() < 1e-9 * p.abs().max(1.0));
    }
    // 1 % compression at c0 = 19.8 m/s: p = c0^2 * 10 kg/m^3.
    assert!((eos_pressure(1010.0, rho0, c0) - 19.8f64.powi(2) * 10.0).abs() < 1e-9);
}

fn hydro_case() -> TankCase {
    serde_json::from_str(include_str!("../../../../cases/hydrostatic/tank_h40.json")).unwrap()
}

#[test]
fn derived_time_step_and_threshold() {
    let c = hydro_case();
    let prm = WcsphParams::default();
    let d = derive(&c, &prm).unwrap();
    let c0 = 10.0 * (2.0 * 9.81 * c.fill_height_m).sqrt();
    assert!((d.c0_m_s - c0).abs() < 1e-12);
    assert!(d.dt_s <= d.dt_acoustic_s && d.dt_s <= d.dt_viscous_s && d.dt_s <= d.dt_body_force_s);
    assert!((d.residual_velocity_threshold_m_s - 0.01 * (9.81 * c.fill_height_m).sqrt()).abs() < 1e-15);
    assert!((d.steps as f64 * d.dt_s - prm.end_time_s).abs() < 1e-9);
    assert!(derive(&c, &WcsphParams { wall_layers: 2, ..prm }).is_err(), "2 layers do not cover 2h = 2.6 dp");
}

#[test]
fn walls_surround_fluid_without_overlap() {
    let c = crate::tests::reference(); // 4 x 4 cells base, height 4 cells, 3 layers
    let w = wall_positions(&c, 3);
    // (4+6)^2 * (4+3) cells minus the 4*4*4 interior.
    assert_eq!(w.len(), 10 * 10 * 7 - 64);
    let fluid = crate::expected_positions(&c.plan().unwrap(), c.spacing_m);
    assert!(fluid.iter().all(|f| w.iter().all(|x| (0..3).any(|d| (x[d] - f[d]).abs() > 1e-9))));
    let dom = solver_domain(&c, 3);
    assert!(w.iter().all(|x| (0..3).all(|d| x[d] >= dom.min[d] && x[d] <= dom.max[d])));
}

#[test]
fn ghost_velocity_rule() {
    // Stationary wall: the M1-001 rule u_w = -u_i.
    assert_eq!(ghost_velocity([0.3, -0.2, 0.1], [0.0; 3]), [-0.3, 0.2, -0.1]);
    // Moving wall: the pair mean equals the wall velocity; a fluid moving with the wall sees it.
    let (u, v) = ([0.01, 0.02, -0.03], [0.5, -0.25, 0.125]);
    let g = ghost_velocity(u, v);
    for d in 0..3 { assert!((0.5 * (g[d] + u[d]) - v[d]).abs() < 1e-15); }
    assert_eq!(ghost_velocity(v, v), v);
}

/// Both viscosity forms reproduce the Laplacian of a divergence-free field on a lattice
/// (simple shear u = (γ z, 0, 0) with a parabolic term: ∇²u = (2 κ, 0, 0) for u_x = γ z + κ z²);
/// only the central form gives zero net pair moment (angular momentum) for a rigid rotation.
#[test]
fn viscosity_forms_laplacian_and_angular_momentum() {
    let (dp, h, mu, rho) = (1e-3, 1.5e-3, 1.0, 1000.0);
    let (g, kap) = (2.0, 300.0);
    let u = |p: [f64; 3]| [g * p[2] + kap * p[2] * p[2], 0.0, 0.0];
    for form in [ViscosityForm::Morris, ViscosityForm::MonaghanCentral] {
        let mut a = [0.0; 3];
        for i in -3i32..=3 { for j in -3i32..=3 { for k in -3i32..=3 {
            let rv = [i as f64 * dp, j as f64 * dp, k as f64 * dp];
            let r = (rv[0] * rv[0] + rv[1] * rv[1] + rv[2] * rv[2]).sqrt();
            if r == 0.0 { continue; }
            let e = [rv[0] / r, rv[1] / r, rv[2] / r];
            let uj = u(rv);
            let pa = viscous_pair_acceleration(form, mu, dp.powi(3), rho, wendland_dw(r, h), r, [-uj[0], -uj[1], -uj[2]], e);
            for d in 0..3 { a[d] += pa[d]; }
        }}}
        let want = mu / rho * 2.0 * kap;
        eprintln!("{form:?}: lattice Laplacian ratio {}", a[0] / want);
        assert!((a[0] / want - 1.0).abs() < 0.08, "{form:?}: {a:?} vs {want}");
        assert!(a[1].abs() < 1e-12 && a[2].abs() < 1e-12 * want.abs().max(1.0) + 1e-9, "{form:?}: {a:?}");
    }
    // Rigid rotation about z: pair (i at 0, j at r) with u_ij = -(w x r_j); moment r_j x F about i.
    let rj: [f64; 3] = [1e-3, 5e-4, 0.0];
    let r = (rj[0] * rj[0] + rj[1] * rj[1]).sqrt();
    let e = [rj[0] / r, rj[1] / r, 0.0];
    let uij = [5e-4, -1e-3, 0.0]; // -(w x r_j), w = 1 z
    let mz = |f: [f64; 3]| rj[0] * f[1] - rj[1] * f[0];
    let m_central = mz(viscous_pair_acceleration(ViscosityForm::MonaghanCentral, mu, 1e-9, rho, wendland_dw(r, h), r, uij, e));
    let m_morris = mz(viscous_pair_acceleration(ViscosityForm::Morris, mu, 1e-9, rho, wendland_dw(r, h), r, uij, e));
    assert!(m_central.abs() < 1e-30 && m_morris.abs() > 1e-20, "{m_central} {m_morris}");
}

#[test]
fn box_wall_geometry_diagonal_at_corner() {
    // Beside the corner of a box the normal points along the diagonal.
    let (n, depth) = box_wall_geometry(&[[-0.5, -0.5, 3.0], [2.5, 1.0, 1.0]], [2.0, 2.0, f64::INFINITY]);
    assert!((n[0][0] - 0.5f64.sqrt()).abs() < 1e-12 && n[0][2] == 0.0 && (depth[0] - 0.5f64.sqrt()).abs() < 1e-12);
    assert_eq!((n[1], depth[1]), ([-1.0, 0.0, 0.0], 0.5));
}

/// M1-056: sliding gives no approach, motion along the normal gives the one of the pair rule; off by default, limiter needed.
#[test]
fn wall_dissipation_sees_only_the_normal_motion() {
    let d = WcsphParams::default();
    assert!(d.wall_dissipation_normal_only && wall_dissipation_note(&d).contains("along the wall normal"));
    let off = WcsphParams::legacy_f64_dummy_wall();
    assert!(!off.wall_dissipation_normal_only && wall_dissipation_note(&off).is_empty());
    let on: WcsphParams = serde_json::from_str(r#"{"wall_dissipation_normal_only": true, "riemann_dissipation_limiter": true}"#).unwrap();
    assert!(wall_dissipation_note(&on).contains("along the wall normal"));
    validate_run_controls(&on).unwrap();
    assert!(validate_run_controls(&WcsphParams { riemann_dissipation_limiter: false, ..on }).unwrap_err().contains("riemann_dissipation_limiter"));
    let (n, u) = (Some([0.0, 1.0, 0.0]), [0.4, -0.5, 0.1]);
    let (dp, h, c0) = (0.004, 0.006, 100.0);
    for i in -2..=2 { for k in -2..=2 {
        let r = [i as f64 * dp + 0.0005, -dp, k as f64 * dp];
        let l = r.iter().map(|v| v * v).sum::<f64>().sqrt();
        let e = r.map(|v| v / l);
        let slide = ghost_velocity([0.0; 3], [8.43, 0.0, 2.0]);
        assert_eq!(wall_approach_speed(n, [0.0; 3], slide, e), 0.0);
        assert!(wall_approach_speed(None, [0.0; 3], slide, e).abs() > 0.1);
        let hit = ghost_velocity([0.0, u[1], 0.0], [0.0, 1.0, 0.0]);
        let (a, b) = (wall_approach_speed(n, [0.0, u[1], 0.0], hit, e), wall_approach_speed(None, [0.0, u[1], 0.0], hit, e));
        assert!(a > 0.0 && (a - b).abs() < 1e-14);
        let f = wall_dissipation_acceleration(a, r, dp.powi(3), h, c0);
        assert!(f[1] >= 0.0 && wall_dissipation_acceleration(-a, r, dp.powi(3), h, c0).iter().all(|v| *v == 0.0), "away from the wall, on approach only");
    } }
}

#[test]
fn extrapolated_ghost_velocity_continues_linear_shear() {
    // Plane wall z = 0 moving with v_w = (0.2, 0, 0); fluid shear u = v_w + g z x̂.
    let (g, vw) = (5.0, [0.2, 0.0, 0.0]);
    let u = |z: f64| [vw[0] + g * z, 0.0, 0.0];
    let (ri, rj, n) = ([0.3, 0.1, 0.0015], [0.1, -0.2, -0.002], [0.0, 0.0, 1.0]);
    let gh = extrapolated_ghost_velocity(u(ri[2]), vw, ri, rj, n, 0.002, 1e-4);
    for k in 0..3 { assert!((gh[k] - u(rj[2])[k]).abs() < 1e-13, "{gh:?}"); }
    // Floor: a fluid particle on the surface uses d_floor.
    let gh = extrapolated_ghost_velocity([1.0, 0.0, 0.0], [0.0; 3], [0.0; 3], [0.0, 0.0, -0.001], n, 0.001, 0.0005);
    assert!((gh[0] + 2.0).abs() < 1e-12);
}

#[test]
fn shepard_ghost_velocity_rigid_rotation_is_stress_free() {
    // Fluid in rigid rotation w x r around a wall particle at r_w moving with w x r_w: the
    // Shepard mean of a linear field over a symmetric stencil is exact, so the ghost equals v_w
    // (no spurious shear), whereas the per-pair mirror differs by 2 w x (r_w - r_i).
    let w = 3.0;
    let vel = |p: [f64; 3]| [-w * p[1], w * p[0], 0.0];
    let rw = [0.01, 0.002, 0.0];
    let (h, dp) = (7.5e-4, 5e-4);
    let mut nb = Vec::new();
    for i in -3i32..=3 { for j in -3i32..=3 { for k in -3i32..=3 {
        let p = [rw[0] + i as f64 * dp, rw[1] + j as f64 * dp, k as f64 * dp];
        let r = ((i * i + j * j + k * k) as f64).sqrt() * dp;
        if r > 0.0 { nb.push((wendland(r, h), vel(p))); }
    }}}
    let g = shepard_ghost_velocity(&nb, vel(rw));
    for d in 0..3 { assert!((g[d] - vel(rw)[d]).abs() < 1e-15, "{g:?}"); }
    let pi = [rw[0] + dp, rw[1], 0.0];
    assert!((ghost_velocity(vel(pi), vel(rw))[1] - vel(rw)[1]).abs() > 1e-4);
    assert_eq!(shepard_ghost_velocity(&[], [1.0, 2.0, 3.0]), [1.0, 2.0, 3.0]);
}

#[test]
fn performance_controls_default_parse_and_validate() {
    let d = WcsphParams::default();
    assert_eq!((d.precision, d.guard_interval_steps), (Precision::F32, 50), "Decision 0038 defaults");
    let p: WcsphParams = serde_json::from_str(r#"{"precision": "f64", "guard_interval_steps": 1}"#).unwrap();
    assert_eq!((p.precision, p.guard_interval_steps), (Precision::F64, 1));
    assert!(serde_json::from_str::<WcsphParams>(r#"{"precision": "f16"}"#).is_err());
    assert!(validate_run_controls(&p).is_ok());
    assert!(validate_run_controls(&WcsphParams { guard_interval_steps: 0, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { guard_interval_steps: MAX_GUARD_INTERVAL + 1, ..d }).is_err());
}

#[test]
fn split_by_body_sums_owned_and_shared_particles_in_any_record_order() {
    // 4 fluid particles: 0 loads body 1, 1 loads bodies 1 and 3, 2 loads none, 3 loads body 3. Body 2 is dry.
    let n = 4;
    let row = |q: usize| [1.0, 30.0, 0.0, 5.0].map(|x: f64| x * (q + 1) as f64);
    let mut v = vec![9.0; 6 * n]; // stationary rows: never attributed to a body
    for q in 0..6 { v.extend(row(q)); }
    let rec = |x: f64| -> Vec<f64> { (0..6).map(|q| x * (q + 1) as f64).collect() };
    let a = split_by_body(&v, n, &[1, SHARED, 0, 3], &[1, 1, 1, 3], &[rec(10.0), rec(20.0)].concat(), 3);
    let b = split_by_body(&v, n, &[1, SHARED, 0, 3], &[1, 3, 1, 1], &[rec(20.0), rec(10.0)].concat(), 3);
    assert_eq!(a, b);
    assert_eq!(a[0].force_n, [11.0, 22.0, 33.0]);
    assert_eq!(a[1], WallLoad::default());
    assert_eq!(a[2].moment_origin_nm, [100.0, 125.0, 150.0]);
    let t = load_totals(&v, n);
    assert_eq!(t[0].force_n, [36.0; 3]);
    for q in 0..3 { assert_eq!(a[0].force_n[q] + a[2].force_n[q], t[1].force_n[q]); }
}

#[test]
fn wall_load_torque_about_offset_axis() {
    // Force (0, 1, 0) N applied at (2, 0, 0): moment about origin (0, 0, 2); about x = 1: 1.
    let l = WallLoad { force_n: [0.0, 1.0, 0.0], moment_origin_nm: [0.0, 0.0, 2.0] };
    assert!((l.torque_about([0.0; 3], [0.0, 0.0, 1.0]) - 2.0).abs() < 1e-15);
    assert!((l.torque_about([1.0, 0.0, 5.0], [0.0, 0.0, 1.0]) - 1.0).abs() < 1e-15);
}

#[test]
fn shepard_sample_of_uniform_field() {
    let pos = vec![[0.0, 0.0, 0.0], [0.01, 0.0, 0.0]];
    let v = sample_pressure([0.005, 0.0, 0.0], &pos, &[5.0, 5.0], &[1000.0, 1000.0], 1e-3, 0.013).unwrap();
    assert!((v - 5.0).abs() < 1e-12);
    assert!(sample_pressure([1.0, 0.0, 0.0], &pos, &[5.0, 5.0], &[1000.0, 1000.0], 1e-3, 0.013).is_none());
}

#[test]
fn shift_interval_steps_defaults_and_validation() {
    let d = WcsphParams::default();
    assert_eq!(d.shift_interval_steps, 3);
    assert!(validate_run_controls(&WcsphParams { shift_interval_steps: 0, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { shift_interval_steps: 3, particle_shifting: 0.0, ..d.clone() }).is_err());
    let ok = WcsphParams { shift_interval_steps: 3, particle_shifting: 2.0, ..d };
    validate_run_controls(&ok).unwrap();
    let js = serde_json::to_string(&ok).unwrap();
    assert!(js.contains("\"shift_interval_steps\":3"), "{js}");
    let back: WcsphParams = serde_json::from_str(&js).unwrap();
    assert_eq!(back.shift_interval_steps, 3);
}

#[test]
fn m1_127_c1_params_defaults_validation_and_balsara_oracle() {
    let d = WcsphParams::default();
    assert_eq!(d.riemann_shear_limiter, RiemannShearLimiter::None);
    assert_eq!(d.shift_wall_tangent_within_spacings, None);
    let js = serde_json::to_string(&d).unwrap();
    assert!(!js.contains("riemann_shear_limiter"), "default must be omitted: {js}");
    assert!(!js.contains("shift_wall_tangent_within_spacings"), "default must be omitted: {js}");

    // Balsara validation
    let balsara_ok = WcsphParams { riemann_shear_limiter: RiemannShearLimiter::Balsara, ..d.clone() };
    validate_run_controls(&balsara_ok).unwrap();
    let js_b = serde_json::to_string(&balsara_ok).unwrap();
    assert!(js_b.contains("\"riemann_shear_limiter\":\"balsara\""), "{js_b}");
    assert_eq!(serde_json::from_str::<WcsphParams>(&js_b).unwrap(), balsara_ok);

    assert!(validate_run_controls(&WcsphParams {
        riemann_shear_limiter: RiemannShearLimiter::Balsara,
        riemann_dissipation_limiter: false,
        wall_dissipation_normal_only: false,
        riemann_dissipation_min_beta: 0.0,
        riemann_dissipation_gravity_cut: 0.0,
        riemann_dissipation_froude_scale: 0.0,
        ..d.clone()
    }).is_err());
    assert!(validate_run_controls(&WcsphParams {
        riemann_shear_limiter: RiemannShearLimiter::Balsara,
        precision: Precision::F64,
        ..d.clone()
    }).is_err());
    assert!(validate_run_controls(&WcsphParams {
        riemann_shear_limiter: RiemannShearLimiter::Balsara,
        density_rate_from_new_velocity: false,
        ..d.clone()
    }).is_err());

    // C1_shift validation
    let shift_ok = WcsphParams { shift_wall_tangent_within_spacings: Some(0.75), ..d.clone() };
    validate_run_controls(&shift_ok).unwrap();
    let js_s = serde_json::to_string(&shift_ok).unwrap();
    assert!(js_s.contains("\"shift_wall_tangent_within_spacings\":0.75"), "{js_s}");
    assert_eq!(serde_json::from_str::<WcsphParams>(&js_s).unwrap(), shift_ok);
    assert!(validate_run_controls(&WcsphParams { shift_wall_tangent_within_spacings: Some(-0.1), ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { shift_wall_tangent_within_spacings: Some(f64::NAN), ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams {
        shift_wall_tangent_exact_normal: false,
        shift_wall_tangent_within_spacings: Some(0.75),
        ..d.clone()
    }).is_err());

    // Analytical SPH div/curl & Balsara switch on 3D cubic lattice:
    // 1. Simple shear v = (gamma * y, 0, 0) => div v == 0, |curl v| == |gamma|, f_B == 0.
    // 2. 1D compression v = (-alpha * x, 0, 0) => div v == -alpha, |curl v| == 0, f_B -> 1.
    let (dp, h, c0) = (0.002, 0.003, 30.0);
    let nb = lattice_nb(dp, h, [0.0; 3], 1.0);
    let gamma = 500.0;
    let (mut div_s, mut curl_s) = (0.0, [0.0; 3]);
    for &(r_ji, vj) in &nb {
        let r = (r_ji[0] * r_ji[0] + r_ji[1] * r_ji[1] + r_ji[2] * r_ji[2]).sqrt();
        let w_r = -vj * wendland_dw(r, h) / r; // > 0
        let dv = [-gamma * r_ji[1], 0.0, 0.0]; // v_i - v_j
        div_s += -w_r * (dv[0] * r_ji[0] + dv[1] * r_ji[1] + dv[2] * r_ji[2]);
        curl_s[0] += -w_r * (dv[1] * r_ji[2] - dv[2] * r_ji[1]);
        curl_s[1] += -w_r * (dv[2] * r_ji[0] - dv[0] * r_ji[2]);
        curl_s[2] += -w_r * (dv[0] * r_ji[1] - dv[1] * r_ji[0]);
    }
    assert!(div_s.abs() < 1e-10, "simple shear div_v = {div_s}");
    let curl_mag = (curl_s[0].powi(2) + curl_s[1].powi(2) + curl_s[2].powi(2)).sqrt();
    assert!((curl_mag - gamma).abs() / gamma < 0.05, "simple shear |curl| = {curl_mag} vs {gamma}");
    assert!(balsara_switch(div_s, curl_s, c0, h) < 1e-12);

    let alpha = 500.0;
    let (mut div_c, mut curl_c) = (0.0, [0.0; 3]);
    for &(r_ji, vj) in &nb {
        let r = (r_ji[0] * r_ji[0] + r_ji[1] * r_ji[1] + r_ji[2] * r_ji[2]).sqrt();
        let w_r = -vj * wendland_dw(r, h) / r;
        let dv = [alpha * r_ji[0], 0.0, 0.0]; // v_i - v_j for v = (-alpha * x, 0, 0)
        div_c += -w_r * (dv[0] * r_ji[0] + dv[1] * r_ji[1] + dv[2] * r_ji[2]);
        curl_c[0] += -w_r * (dv[1] * r_ji[2] - dv[2] * r_ji[1]);
        curl_c[1] += -w_r * (dv[2] * r_ji[0] - dv[0] * r_ji[2]);
        curl_c[2] += -w_r * (dv[0] * r_ji[1] - dv[1] * r_ji[0]);
    }
    assert!((div_c + alpha).abs() / alpha < 0.05, "1D compression div_v = {div_c} vs -{alpha}");
    let curl_c_mag = (curl_c[0].powi(2) + curl_c[1].powi(2) + curl_c[2].powi(2)).sqrt();
    assert!(curl_c_mag < 1e-10, "1D compression |curl| = {curl_c_mag}");
    let fb_c = balsara_switch(div_c, curl_c, c0, h);
    assert!(fb_c > 0.95, "1D compression f_B = {fb_c}");
}

/// M1-127 Wave 2A (`C2_ksum_splash_gate` & `C3_sps_les_wallfn`): param defaults, JSON omission,
/// validation, and pure-Rust host oracles.
#[test]
fn m1_127_c2_c3_params_and_oracles() {
    let d = WcsphParams::default();
    assert!(!d.wall_map_ksum_splash_gate);
    assert!(!d.wall_map_turbulent_wall_stress);
    assert!(!d.sps_les_smagorinsky);
    let js = serde_json::to_string(&d).unwrap();
    assert!(!js.contains("wall_map_ksum_splash_gate"), "{js}");
    assert!(!js.contains("wall_map_turbulent_wall_stress"), "{js}");
    assert!(!js.contains("sps_les_smagorinsky"), "{js}");

    // Valid opt-ins
    let c2_ok = WcsphParams { wall_map_ksum_splash_gate: true, ..d.clone() };
    validate_run_controls(&c2_ok).unwrap();
    let c3_ok = WcsphParams { wall_map_turbulent_wall_stress: true, sps_les_smagorinsky: true, ..d.clone() };
    validate_run_controls(&c3_ok).unwrap();
    assert_eq!(serde_json::from_str::<WcsphParams>(&serde_json::to_string(&c3_ok).unwrap()).unwrap(), c3_ok);

    // Refused combinations
    assert!(validate_run_controls(&WcsphParams { wall_map_ksum_splash_gate: true, precision: Precision::F64, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { wall_map_turbulent_wall_stress: true, precision: Precision::F64, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { wall_map_turbulent_wall_stress: true, viscosity_pa_s: 0.0, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { sps_les_smagorinsky: true, viscosity_pa_s: 0.0, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams { sps_les_smagorinsky: true, density_rate_from_new_velocity: false, ..d.clone() }).is_err());
    assert!(validate_run_controls(&WcsphParams {
        sps_les_smagorinsky: true,
        riemann_shear_limiter: RiemannShearLimiter::Balsara,
        ..d
    }).is_err());

    // C2 suction gate oracle
    assert_eq!(ksum_splash_suction_gate(0.0), 0.0);
    assert_eq!(ksum_splash_suction_gate(0.65), 0.0);
    assert!((ksum_splash_suction_gate(0.75) - 0.5).abs() < 1e-12);
    assert_eq!(ksum_splash_suction_gate(0.85), 1.0);
    assert_eq!(ksum_splash_suction_gate(1.0), 1.0);

    // C2 sparse Riemann cap oracle
    let p_stag = 0.5 * 864.0 * 15.0 * 15.0;
    let p_riem = 12.0 * 864.0 * 15.0 * 15.0;
    assert!((ksum_splash_riemann_pressure(0.0, 864.0, 15.0, p_riem) - p_stag).abs() < 1e-9);
    assert!((ksum_splash_riemann_pressure(0.75, 864.0, 15.0, p_riem) - p_riem).abs() < 1e-9);
    assert!((ksum_splash_riemann_pressure(0.375, 864.0, 15.0, p_riem) - 0.5 * (p_stag + p_riem)).abs() < 1e-9);
    assert!((ksum_splash_riemann_pressure(0.2, 864.0, -5.0, -1000.0) - (-1000.0)).abs() < 1e-9);

    // C3a turbulent wall stress oracle
    assert_eq!(turbulent_wall_viscosity_ratio(0.0), 1.0);
    assert_eq!(turbulent_wall_viscosity_ratio(130.0), 1.0);
    assert!((turbulent_wall_viscosity_ratio(130.001) - 1.0).abs() < 1e-3);
    assert!((turbulent_wall_viscosity_ratio(1000.0) - 2.9933).abs() < 0.01);
    assert!((turbulent_wall_viscosity_ratio(5000.0) - 10.1319).abs() < 0.02);
    assert_eq!(turbulent_wall_viscosity_ratio(100_000.0), 20.0);

    // C3b Smagorinsky oracle
    assert_eq!(smagorinsky_eddy_viscosity(864.0, 1.0, 0.002, 0.002, 0.08208), 0.0);
    let mu_t = smagorinsky_eddy_viscosity(864.0, 15.0, 0.002, 0.002, 0.08208);
    assert!(mu_t > 0.0 && mu_t <= 20.0 * 0.08208, "mu_t={mu_t}");
}
