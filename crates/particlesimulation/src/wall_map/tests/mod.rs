use std::f64::consts::PI;
use crate::gear_sump::{InvoluteGear, InvoluteGearDistance};
use super::*;
use crate::wcsph::{validate_run_controls, WallPressure, WallVelocity, WcsphParams};

mod half_floats;
mod central_viscosity;

const DP: f64 = 0.002;
const H: f64 = 1.5 * DP;
const G0: f64 = 0.5 / DP; // push of a flat wall at its surface is 0.49 / spacing

fn disk() -> WallShape { WallShape::Cylinder { centre: [0.01, -0.02, 0.03], radius: 0.0203, half_length: 0.0125 } }
fn floor() -> WallShape { WallShape::Outside { lo: [f64::NEG_INFINITY, 0.0, f64::NEG_INFINITY], hi: INF3 } }
fn len(v: [f64; 3]) -> f64 { v.iter().map(|x| x * x).sum::<f64>().sqrt() }

/// Even but irregular points in [0, 1)^3.
fn scatter(n: usize) -> impl Iterator<Item = [f64; 3]> { (1..=n).map(|i| [0.8191725134, 0.6710436067, 0.5497004779].map(|a: f64| (a * i as f64).fract())) }

/// Very small wall particles around `x`: offset from x and volume.
fn fine_walls(s: &WallShape, x: [f64; 3]) -> Vec<([f64; 3], f64)> {
    let c = DP / 10.0;
    let m = (2.0 * H / c).ceil() as i32;
    let gear_dist = match s {
        WallShape::InvoluteGear(g) => Some(InvoluteGearDistance::new(g, 2.0 * c)),
        _ => None,
    };
    let sd_at = |y: [f64; 3]| match &gear_dist {
        Some(gd) => involute_signed_distance(gd, y),
        None => s.signed_distance(y),
    };
    let mut v = Vec::new();
    for i in -m..m { for j in -m..m { for k in -m..m {
        let d = [i, j, k].map(|a| (a as f64 + 0.5) * c);
        if len(d) >= 2.0 * H { continue; }
        let y: [f64; 3] = std::array::from_fn(|q| x[q] + d[q]);
        let sd = sd_at(y);
        let share = if sd.abs() > c { (sd < 0.0) as u32 as f64 } else {
            let mut n = 0;
            for a in 0..10 { for b in 0..10 { for e in 0..10 { let o = [a, b, e].map(|t| ((t as f64 + 0.5) / 10.0 - 0.5) * c); n += s.is_inside(std::array::from_fn(|q| y[q] + o[q])) as u32; } } }
            n as f64 / 1000.0
        };
        if share > 0.0 { v.push((d, share * c * c * c)); }
    } } }
    v
}

/// Distance of 0.2 to 2.5 spacings at places around each kind of wall.
fn sites() -> Vec<(&'static str, WallShape, [f64; 3])> {
    let s = 0.5f64.sqrt();
    let hole = WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(([0.0, 0.012, 0.01], [0.01, 0.03, 0.03])) };
    let mut v = Vec::new();
    for d in [0.2, 0.5, 1.1, 2.0].map(|d| d * DP) {
        v.push(("floor", floor(), [0.3 * DP, d, 0.0]));
        v.push(("rim", disk(), [0.01 + 0.6 * (0.0203 + d), -0.02 + 0.8 * (0.0203 + d), 0.0313]));
        v.push(("disk edge", disk(), [0.01 - 0.0203 - d * s, -0.02, 0.0175 - d * s]));
        v.push(("ring outer wall", WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.0965 }, [0.0, -(0.0965 - d), 0.4]));
        v.push(("corner", WallShape::Outside { lo: [0.0; 3], hi: [0.1, 0.1, f64::INFINITY] }, [d, 0.1 - d, 0.05]));
        v.push(("window edge", hole.clone(), [-d * s, 0.012 + d * s, 0.02]));
    }
    v
}

#[test]
fn integrals_agree_with_very_small_wall_particles() {
    let window = &sites().pop().unwrap().1;
    assert!((window.signed_distance([0.0, 0.021, 0.02]) - 0.009).abs() < 1e-12, "no wall in the mouth of the window");
    for (name, shape, x) in sites() {
        let w = exact_sample(&shape, x, H);
        let mut t = WallSample::default();
        for (d, v) in fine_walls(&shape, x) {
            let (r, dw) = (len(d), -crate::wcsph::wendland_dw(len(d), H));
            t.s += v * crate::wcsph::wendland(r, H);
            for k in 0..3 { t.g[k] += v * dw * d[k] / r; }
            t.l += v * dw / r;
            t.m += v * dw;
            for (n, (k, l)) in [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)].into_iter().enumerate() { t.t[n] += v * dw * d[k] * d[l] / r; }
        }
        let eg = len(std::array::from_fn(|k| w.g[k] - t.g[k])) / G0;
        assert!((w.s - t.s).abs() < 1.5e-3 && eg < 3e-3, "{name} {x:?}: S {} {} G {:?} {:?}", w.s, t.s, w.g, t.g);
        assert!((w.l - t.l).abs() * DP * DP < 3e-3 && (w.m - t.m).abs() * DP < 3e-3, "{name}: L {} {} M {} {}", w.l, t.l, w.m, t.m);
        for n in 0..6 { assert!((w.t[n] - t.t[n]).abs() < 3e-3, "{name}: T {:?} {:?}", w.t, t.t); }
        assert!((shape.signed_distance(x) - w.d).abs() < 1e-15);
    }
}

/// The maps meet the limits of M1-079 (0.02 in S, 0.10 of a full push in G) at every kind of wall, and L, M and d are as close.
#[test]
fn map_reads_the_true_wall() {
    for (name, shape, at) in [("disk", disk(), [0.01, -0.02, 0.03]), ("ring", WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.0265 }, [0.0; 3]),
                          ("tank", WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.03, f64::INFINITY] }, [0.02, 0.015, 0.0]),
                          ("box with a window", WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(([0.0, 0.012, 0.01], [0.01, 0.03, 0.03])) }, [0.02; 3])] {
        let map = WallMap::build(0, shape.clone(), DP, H).unwrap();
        assert_eq!(map.data.len(), FIELDS * map.dims.iter().map(|d| *d as usize).product::<usize>());
        let (mut worst, mut n) = ([0.0f64; 6], 0);
        for u in scatter(4000) {
            let p: [f64; 3] = std::array::from_fn(|k| at[k] + (u[k] - 0.5) * 0.06);
            let d = shape.signed_distance(p);
            if d < 0.5 * DP || d > 3.2 * DP { continue; }
            n += 1;
            let (a, b) = (map.read(p), exact_sample(&shape, p, H));
            let e = [(a.s - b.s).abs(), len(std::array::from_fn(|k| a.g[k] - b.g[k])) / G0, (a.l - b.l).abs() * DP * DP, (a.m - b.m).abs() * DP, (a.d - b.d).abs() / DP, (0..6).map(|q| (a.t[q] - b.t[q]).abs()).fold(0.0, f64::max)];
            for k in 0..6 { worst[k] = worst[k].max(e[k]); }
        }
        println!("{name}: {n} places, worst S, G, L, M, d, T {worst:.4?}");
        assert!(n > 300 && worst[0] < 0.02 && worst[1] < 0.10 && worst[2] < 0.06 && worst[3] < 0.06 && worst[4] < 0.2 && worst[5] < 0.04, "{name}: {worst:?}");
    }
}

/// Beyond the grid and deep in the wall nothing pushes; a wall that does not change along an axis has one node there.
#[test]
fn map_ends_quietly() {
    let m = WallMap::build(1, disk(), DP, H).unwrap();
    assert_eq!(m.read([1.0, 1.0, 1.0]), WallSample { d: 2.0 * H, ..Default::default() });
    assert!((m.read([0.01, -0.02, 0.03]).s - 1.0).abs() < 1e-4 && len(m.read([0.01, -0.02, 0.03]).g) == 0.0);
    let m = WallMap::build(0, floor(), DP, H).unwrap();
    assert_eq!((m.dims[0], m.dims[2]), (1, 1));
    let w = m.read([5.0, -1.0, 3.0]);
    assert!((w.s - 1.0).abs() < 1e-4 && len(w.g) == 0.0 && w.d < 0.0);
}

/// Sliding or turning along a round wall gives no push and no density; oil that turns with it feels no friction beyond the curvature term.
#[test]
fn turning_along_the_rim_gives_no_push() {
    let (shape, omega) = (disk(), [0.0, 0.0, 100.0]);
    let map = WallMap::build(1, shape.clone(), DP, H).unwrap();
    let prm = WcsphParams { riemann_dissipation_limiter: true, viscosity_pa_s: 0.1, ..Default::default() };
    for k in 0..50 {
        let (a, r) = (k as f64 * 0.7, 0.0203 + 0.5 * DP);
        let x = [0.01 + r * a.cos(), -0.02 + r * a.sin(), 0.03];
        let v = [-omega[2] * (x[1] + 0.02), omega[2] * (x[0] - 0.01), 0.0];
        let oil = Oil { u: [0.0; 3], rho: 885.0, thin: false };
        for (w, tol) in [(exact_sample(&shape, x, H), 5e-4), (map.read(x), 0.01)] {
            let (push, f, rate) = wall_rates(&prm, 885.0, 100.0, 2.0 * H, &oil, &w, &WallMotion { v, omega, pull: [0.0; 3] });
            let full = 2.0 * 885.0 * len(v) * G0;
            assert!(rate.abs() < tol * full, "density {rate} of {full}");
            // With the limiter the dissipation is quadratic in the approach.
            assert!(len(push) < 3.0 * 4.0 * (tol * len(v)).powi(2) * 2.0 * G0 + 1e-9, "push {push:?}");
            assert!(f[0] * v[0] + f[1] * v[1] > 0.9 * len(f) * len(v), "friction drags along");
        }
    }
}

/// Oil at rest in a tank: what the liquid side leaves of gravity, the wall's weight term makes up for, at a wall, an edge and a round wall alike; also when
/// the wall itself is accelerated and the oil falls with it. Without the weight a quarter of gravity is missing beside a side wall.
#[test]
fn the_weight_makes_up_for_the_missing_liquid() {
    let prm = WcsphParams { wall_map_pinch_relief: false, ..WcsphParams::default() };
    let pull = [0.0, -9.81, 0.0];
    for (name, shape, x) in sites() {
        let w = exact_sample(&shape, x, H);
        // Liquid everywhere but in the wall, hydrostatic, particle pressure 0: -(unit tensor - T) pull, so the wall has to give -T pull.
        let (push, f, rate) = wall_rates(&prm, 885.0, 100.0, 2.0 * H, &Oil { u: [0.0; 3], rho: 885.0, thin: false }, &w, &WallMotion { pull, ..Default::default() });
        let mut want = [0.0f64; 3];
        for (d, v) in fine_walls(&shape, x) { for k in 0..3 { want[k] += v * crate::wcsph::wendland_dw(len(d), H) * d[k] / len(d) * (pull[1] * d[1]); } }
        assert!(len(std::array::from_fn(|k| push[k] - want[k])) < 0.004 * 9.81, "{name}: {push:?} {want:?}");
        assert!(len(f) == 0.0 && rate.abs() < 1e-9, "weight alone changes no density");
    }
    let side = exact_sample(&WallShape::Outside { lo: [0.0, f64::NEG_INFINITY, f64::NEG_INFINITY], hi: INF3 }, [0.5 * DP, 0.0, 0.0], H);
    assert!((side.t[3] - 0.265).abs() < 0.002, "a quarter of gravity: {}", side.t[3]);
}

/// The floors act on the mean wall pressure: a floored wall gives its floor times G and nothing along the wall, and the density takes the jump.
#[test]
fn a_floored_wall_has_no_weight() {
    let prm = WcsphParams { wall_pressure_non_negative: true, tensile_pressure_floor_pa: Some(0.0), ..Default::default() };
    let w = exact_sample(&floor(), [0.0, 0.5 * DP, 0.0], H);
    let rates = |pull, p: f64| wall_rates(&prm, 885.0, 100.0, 2.0 * H, &Oil { u: [0.0; 3], rho: 885.0 + p / 1e4, thin: false }, &w, &WallMotion { pull, ..Default::default() });
    let (a, _, r) = rates([3.0, 9.81, 0.0], 0.0); // the wall lies above the liquid
    assert!(len(a) == 0.0 && r > 0.0, "{a:?} {r}");
    let (a, _, r) = rates([3.0, -9.81, 0.0], 0.0);
    assert!(a[1] > 0.4 * 9.81 && a[0] < 0.0 && r.abs() < 1e-9, "{a:?} {r}");
    let (a, _, _) = rates([0.0, -9.81, 0.0], -1e4);
    assert!(len(a) == 0.0, "far below the floor the weight does not help: {a:?}");
}

/// The guard puts oil on the true surface: on a face exactly, at edges within 0.2 spacings, and takes only the speed into the wall.
#[test]
fn guard_puts_oil_back_on_the_surface() {
    let hole = ([0.0, 0.0123, 0.01], [0.01, 0.0301, 0.03]);
    for (name, shape, at, faces) in [("tank", WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.03, f64::INFINITY] }, [0.0, 0.03, 0.02], 0.0), ("disk", disk(), [0.01, 0.0003, 0.0425], 0.2),
                                    ("box with a window", WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(hole) }, [0.0, 0.0123, 0.02], 0.2)] {
        let map = WallMap::build(0, shape.clone(), DP, H).unwrap();
        let (mut behind, mut worst, mut left) = (0, 0.0f64, 0.0f64);
        for (i, u) in scatter(6000).enumerate() {
            let p: [f64; 3] = std::array::from_fn(|k| at[k] + (u[k] - 0.5) * 4.0 * DP);
            let d = shape.signed_distance(p);
            let rel = [0, 1, 2].map(|k| ((i * 37 + k * 101) % 17) as f64 - 8.0);
            match guard(&map, p, rel) {
                None => assert!(d > -0.2 * DP, "{name}: {p:?} stays {d} behind"),
                Some((x, v)) => {
                    assert!(d < 0.2 * DP, "{name}: free oil moved");
                    behind += 1;
                    worst = worst.max(-shape.signed_distance(x) / DP);
                    let way: [f64; 3] = std::array::from_fn(|k| (x[k] - p[k]) / len(std::array::from_fn(|k| x[k] - p[k])));
                    let part = |q: [f64; 3]| (0..3).map(|k| q[k] * way[k]).sum::<f64>();
                    assert!((part(v) - part(rel).max(0.0)).abs() < 1e-9 && len(v) <= len(rel) + 1e-9);
                    assert!((len(std::array::from_fn(|k| v[k] - part(v) * way[k])) - len(std::array::from_fn(|k| rel[k] - part(rel) * way[k]))).abs() < 1e-9, "the speed along the wall stays");
                    left = left.max(-map.distance(x).0);
                }
            }
        }
        println!("{name}: {behind} put back, deepest afterwards {worst}, behind the surface of the map {left}");
        assert!(behind > 1000 && left < 0.05 && worst <= faces, "{name}: {worst}");
    }
    let map = WallMap::build(0, WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(hole) }, DP, H).unwrap();
    for u in scatter(2000) { // oil on its way through the window
        let p = [-0.002 + u[0] * 0.01, 0.0133 + u[1] * 0.0158, 0.011 + u[2] * 0.018];
        assert!(guard(&map, p, [1.0, 0.0, 0.0]).is_none(), "{p:?}");
    }
    assert!(guard(&map, [0.02, 0.005, 0.02], [0.0; 3]).is_some() && guard(&map, [0.03, 0.02, 0.02], [0.0; 3]).is_none(), "no way out is shown deep in a wall");
}

/// Two boxes side by side are one wall: their S and G add up, also at the joint.
#[test]
fn touching_bodies_add_up() {
    let b = |x0, x1| WallShape::Box { lo: [x0, -0.02, -0.02], hi: [x1, 0.0, 0.02], hole: None };
    let maps = [b(-0.02, 0.0), b(0.0, 0.02), b(-0.02, 0.02)].map(|s| WallMap::build(0, s, DP, H).unwrap());
    for u in scatter(200) {
        let p = [(u[0] - 0.5) * 0.01, u[1] * 0.006, (u[2] - 0.5) * 0.01];
        let [l, r, one] = [0, 1, 2].map(|k| maps[k].read(p));
        assert!((l.s + r.s - one.s).abs() < 1e-5);
        for k in 0..6 { assert!((l.t[k] + r.t[k] - one.t[k]).abs() < 1e-4, "{p:?}"); }
        for k in 0..3 { assert!((l.g[k] + r.g[k] - one.g[k]).abs() < 1e-4 * G0, "{p:?}"); }
    }
}

#[test]
fn settings_it_cannot_serve_are_refused() {
    let on = WcsphParams::default();
    assert!(on.exact_wall_map && on.wall_map_guard, "on by default per Decision 0038");
    validate_run_controls(&on).unwrap();
    validate_run_controls(&WcsphParams { wall_acceleration_pressure: true, ..on.clone() }).unwrap();
    let legacy = WcsphParams::legacy_f64_dummy_wall();
    assert!(validate_run_controls(&WcsphParams { wall_map_guard: true, ..legacy }).unwrap_err().contains("needs exact_wall_map"));
    for (p, word) in [(WcsphParams { wall_velocity: WallVelocity::Extrapolated, ..on.clone() }, "wall_velocity"),
                      (WcsphParams { wall_velocity: WallVelocity::Shepard, ..on.clone() }, "wall_velocity"), (WcsphParams { wall_pressure: WallPressure::Adami, ..on.clone() }, "wall_pressure")] {
        let e = validate_run_controls(&p).unwrap_err();
        assert!(e.contains("exact_wall_map") && e.contains(word), "{word}: {e}");
    }
}

#[test]
fn a_map_beyond_the_bound_is_refused_with_its_size() {
    let e = build_maps(&[(0, WallShape::Outside { lo: [0.0; 3], hi: [1.0, 0.6, 0.6] })], 0.001, 0.0015).unwrap_err();
    assert!(e.contains("nodes") && e.contains("bound"), "{e}");
}

#[test]
fn housing_1_5mm_fits_and_0_5mm_is_refused() {
    let housing = WallShape::Outside { lo: [0.0; 3], hi: [0.394, 0.266, 0.104] };
    let dp = 0.0015;
    let (_, dims, _) = map_size(&housing, dp, 1.3 * dp).expect("1.5 mm housing fits within MAX_MAP_NODES");
    assert_eq!(dims, [541, 370, 154]);
    let nodes = dims.iter().map(|&d| d as u64).product::<u64>();
    assert_eq!(nodes, 30_826_180);
    assert!(nodes > (1u64 << 30) / (FIELDS as u64 * 4) && nodes <= MAX_MAP_NODES);

    let dp_fine = 0.0005;
    let e = map_size(&housing, dp_fine, 1.3 * dp_fine).unwrap_err();
    let expected_gb = format!("{:.1} GB", MAX_MAP_NODES as f64 * FIELDS as f64 * 4e-9);
    assert!(e.contains("nodes") && e.contains(&expected_gb), "{e}");
    // 20 numbers per node with the table of K (M1-118): 80 bytes, not 56.
    assert!(e.contains(&format!("{:.1} GB)", MAX_MAP_NODES as f64 * 80e-9)) && e.contains("GB with viscosity_form monaghan_central"), "{e}");
}

fn fzg_cpt_pinion() -> InvoluteGear {
    InvoluteGear {
        centre_m: [0.08425, 0.0855, 0.028],
        module_m: 4.5e-3,
        teeth: 16,
        pressure_angle_deg: 20.0,
        profile_shift: 0.1817,
        tip_diameter_m: 82.5e-3,
        root_diameter_m: 62.39e-3,
        face_width_m: 14.0e-3,
    }
}

#[test]
fn involute_gear_exact_sample_matches_fine_walls() {
    let g = fzg_cpt_pinion();
    let shape = WallShape::InvoluteGear(g);
    let c = g.centre_m;
    let (ra, rf, rp, hl) = (g.tip_radius_m(), g.root_radius_m(), g.pitch_radius_m(), 0.5 * g.face_width_m);
    let pitch = 2.0 * PI / g.teeth as f64;
    let psi_p = g.tooth_half_angle_pitch_rad();
    // Sites: tooth tip, tooth flank (just outside at pitch radius), root valley, and axial face edge.
    let flank_th = psi_p + 0.03;
    let valley_th = 0.5 * pitch;
    let gear_sites = [
        ("tooth tip", [c[0] + ra + 0.5 * DP, c[1], c[2]]),
        ("tooth flank", [c[0] + rp * flank_th.cos(), c[1] + rp * flank_th.sin(), c[2]]),
        ("root valley", [c[0] + (rf + 0.6 * DP) * valley_th.cos(), c[1] + (rf + 0.6 * DP) * valley_th.sin(), c[2]]),
        ("axial face edge", [c[0] + (ra + 0.4 * DP), c[1], c[2] + hl + 0.4 * DP]),
    ];
    for (name, x) in gear_sites {
        let w = exact_sample(&shape, x, H);
        let mut t = WallSample::default();
        for (d, v) in fine_walls(&shape, x) {
            let (r, dw) = (len(d), -crate::wcsph::wendland_dw(len(d), H));
            t.s += v * crate::wcsph::wendland(r, H);
            for k in 0..3 { t.g[k] += v * dw * d[k] / r; }
            t.l += v * dw / r;
            t.m += v * dw;
            for (n, (k, l)) in [(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)].into_iter().enumerate() { t.t[n] += v * dw * d[k] * d[l] / r; }
        }
        let eg = len(std::array::from_fn(|k| w.g[k] - t.g[k])) / G0;
        assert!((w.s - t.s).abs() < 2.5e-3 && eg < 5e-3, "{name} {x:?}: S {} {} G {:?} {:?}", w.s, t.s, w.g, t.g);
        assert!((w.l - t.l).abs() * DP * DP < 5e-3 && (w.m - t.m).abs() * DP < 5e-3, "{name}: L {} {} M {} {}", w.l, t.l, w.m, t.m);
        for n in 0..6 { assert!((w.t[n] - t.t[n]).abs() < 5e-3, "{name}: T {:?} {:?}", w.t, t.t); }
        assert!((shape.signed_distance(x) - w.d).abs() < 1e-12, "{name}: d {} {}", shape.signed_distance(x), w.d);
    }
}

#[test]
fn involute_gear_wall_map_symmetry_and_read_accuracy() {
    let g = fzg_cpt_pinion();
    let shape = WallShape::InvoluteGear(g);
    let dp = 0.002;
    let h = 1.3 * dp;
    let t0 = std::time::Instant::now();
    let map = WallMap::build(1, shape.clone(), dp, h).unwrap();
    let elapsed = t0.elapsed();
    println!("FZG C-PT pinion WallMap::build (dp=2mm, h=2.6mm): dims={:?}, bytes={}, elapsed={elapsed:.2?}", map.dims, map.bytes());
    assert_eq!(map.data.len(), FIELDS * map.dims.iter().map(|d| *d as usize).product::<usize>());
    assert_eq!(shape.cylindrical_params(), (0, 0.0, 0.0, 0.0, 0.0, -1.0));
    assert_eq!(map.anchor, [g.centre_m[0], g.centre_m[1], g.centre_m[2] - 0.5 * g.face_width_m]);

    let c = g.centre_m;
    let (ra, rf, rp, hl) = (g.tip_radius_m(), g.root_radius_m(), g.pitch_radius_m(), 0.5 * g.face_width_m);
    let pitch = 2.0 * PI / g.teeth as f64;
    let psi_p = g.tooth_half_angle_pitch_rad();
    let g0 = 0.5 / dp;

    // Check across multiple teeth (k = 0, 1, 3, 7, 11, 15) and both z > cz and z < cz sides,
    // including positive and negative local angles (testing both flip_y = false and flip_y = true).
    let mut worst = [0.0f64; 6];
    let mut n = 0usize;
    for &k in &[0usize, 1, 3, 7, 11, 15] {
        for &z_off in &[-hl - 0.6 * dp, -0.5 * hl, 0.0, 0.5 * hl, hl + 0.6 * dp] {
            for &(r, dth) in &[
                (ra + 0.6 * dp, 0.0),
                (ra + 0.8 * dp, 0.25 * pitch),
                (rp, psi_p + 0.03),
                (rp, -(psi_p + 0.03)),
                (rf + 0.7 * dp, 0.5 * pitch),
                (rf + 0.7 * dp, -0.5 * pitch),
            ] {
                let th = k as f64 * pitch + dth;
                let p = [c[0] + r * th.cos(), c[1] + r * th.sin(), c[2] + z_off];
                let (a, b) = (map.read(p), exact_sample(&shape, p, h));
                let e = [
                    (a.s - b.s).abs(),
                    len(std::array::from_fn(|j| a.g[j] - b.g[j])) / g0,
                    (a.l - b.l).abs() * dp * dp,
                    (a.m - b.m).abs() * dp,
                    (a.d - b.d).abs() / dp,
                    (0..6).map(|q| (a.t[q] - b.t[q]).abs()).fold(0.0, f64::max),
                ];
                for j in 0..6 { worst[j] = worst[j].max(e[j]); }
                // Verify G_z sign matches on both z > cz and z < cz sides whenever |G_z| is significant.
                if b.g[2].abs() > 0.05 * g0 {
                    assert_eq!(a.g[2].signum(), b.g[2].signum(), "G_z sign mismatch at k={k} z_off={z_off}: map={:?} exact={:?}", a.g, b.g);
                }
                n += 1;
            }
        }
    }
    println!("FZG C-PT pinion read accuracy: {n} sites across 6 teeth & +/-z, worst S, G, L, M, d, T = {worst:.4?}");
    assert!(worst[0] < 0.02 && worst[1] < 0.10 && worst[2] < 0.06 && worst[3] < 0.06 && worst[4] < 0.2 && worst[5] < 0.04,
        "pinion map read accuracy exceeded M1-079 bounds: {worst:?}");
}

#[test]
fn pinch_relief_floored_wall_cavitation_and_helpers() {
    // 1. Validation: wall_map_pinch_relief requires exact_wall_map.
    let mut bad = WcsphParams::legacy_f64_dummy_wall();
    bad.wall_map_pinch_relief = true;
    assert!(check_settings(&bad).is_err());
    bad.exact_wall_map = true;
    assert!(check_settings(&bad).is_ok());

    // 2. Floored-wall Riemann cavitation jump in wall_rates (Fix 1).
    let rho0 = 864.0;
    let c0 = 200.0;
    let reach = 2.0 * H;
    let w = WallSample { s: 0.4, g: [0.0, -G0, 0.0], l: 1.0 / (DP * DP), m: 0.5 / DP, d: 0.5 * DP, t: [0.0; 6], s_lat: 0.4, k: [0.0; 6] };
    let oil = Oil { u: [0.0; 3], rho: rho0 - 500_000.0 / (c0 * c0), thin: false }; // p = -500 kPa
    let motion = WallMotion::default();
    let mut prm = WcsphParams { exact_wall_map: true, wall_map_pinch_relief: false, tensile_pressure_floor_pa: Some(-100_000.0), ..WcsphParams::default() };
    let (_, _, drho_off) = wall_rates(&prm, rho0, c0, reach, &oil, &w, &motion);
    assert_eq!(drho_off, 0.0, "baseline omits pfloor from continuity");
    prm.wall_map_pinch_relief = true;
    let (acc_on_rest, _, drho_on) = wall_rates(&prm, rho0, c0, reach, &oil, &w, &motion);
    let expected = -(-500_000.0 - (-100_000.0)) / c0 * w.m; // > 0, pulls density up out of cavitation
    assert!((drho_on - expected).abs() < 1e-9, "drho_on={drho_on} expected={expected}");
    assert!(drho_on > 0.0);

    // 2b. M1-122 contact-layer non-tensile ramp (w.d < 0.45*dp) & steric barrier (w.d < 0.35*dp).
    // At w.d = 0.50*dp (>= 0.45*dp), pressure acceleration is identical to pinch_relief = false.
    let mut prm_off = prm.clone();
    prm_off.wall_map_pinch_relief = false;
    let (acc_off_rest, _, _) = wall_rates(&prm_off, rho0, c0, reach, &oil, &w, &motion);
    assert_eq!(acc_on_rest, acc_off_rest, "must be 0 change at w.d = 0.50*dp");
    // At w.d = 0.10*dp (< 0.15*dp), negative pressure is zeroed and steric barrier pushes away (+y).
    let w_close = WallSample { d: 0.10 * DP, ..w };
    let (acc_off_close, _, _) = wall_rates(&prm_off, rho0, c0, reach, &oil, &w_close, &motion);
    let (acc_on_close, _, _) = wall_rates(&prm, rho0, c0, reach, &oil, &w_close, &motion);
    assert!(acc_off_close[1] < 0.0, "pre-fix pulls particle into solid (-y)");
    assert!(acc_on_close[1] > 0.0, "M1-122 pushes particle away from solid (+y)");

    // 3. Opposing-wall pinch gate w_pinch (Fix 2): 0 for <=1 body and 90-deg corner, 1 for opposing walls.
    assert_eq!(pinch_weight(&[]), 0.0);
    assert_eq!(pinch_weight(&[[1.0, 0.0, 0.0]]), 0.0);
    assert_eq!(pinch_weight(&[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), 0.0, "90-deg corner must have w_pinch == 0");
    assert_eq!(pinch_weight(&[[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0]]), 1.0, "opposing walls must have w_pinch == 1");

    // 4. Multi-body ksum overlap cap (Fix 3): single body unchanged, two overlapping bodies capped at 1.0.
    assert!((ksum_overlap_cap(0.6, &[0.5], 1.0) - 1.1).abs() < 1e-12, "single body must add normally");
    assert!((ksum_overlap_cap(0.6, &[0.3, 0.3], 1.0) - 1.0).abs() < 1e-12, "overlap must cap at 1.0");
    assert!((ksum_overlap_cap(0.8, &[0.4, 0.4], 1.0) - 1.2).abs() < 1e-12, "dominant wall adds normally, secondary capped at 0");

    // 5. Simultaneous 2-body wedge pushback (Fix 4): satisfies both planes for obtuse wedge, bounded for anti-parallel.
    let n0 = [1.0, 0.0, 0.0];
    let n1 = [-0.5, (0.75f64).sqrt(), 0.0]; // 120-deg obtuse wedge, c = -0.5 < -0.2
    let dx = guard_wedge_displacement(1e-4, n0, 1e-4, n1, DP);
    assert!((dx[0] * n0[0] + dx[1] * n0[1] - 1e-4).abs() < 1e-12);
    assert!((dx[0] * n1[0] + dx[1] * n1[1] - 1e-4).abs() < 1e-12);
    let dx_anti = guard_wedge_displacement(5e-4, [1.0, 0.0, 0.0], 5e-4, [-1.0, 0.0, 0.0], DP);
    let way_anti = (dx_anti[0] * dx_anti[0] + dx_anti[1] * dx_anti[1] + dx_anti[2] * dx_anti[2]).sqrt();
    assert!(way_anti <= 0.5 * DP + 1e-12 && dx_anti[2].abs() > 0.0, "anti-parallel must escape axially <= 0.5 dp");
}
