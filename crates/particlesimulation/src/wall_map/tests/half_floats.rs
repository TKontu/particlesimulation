//! M1-115 step 4, host-only part: does a wall map stored in IEEE half floats stay inside the read-accuracy limits of M1-079?
//! Nothing here is used by the solver, which stores, uploads and reads f32 as before. The GPU part of M1-115 step 4 would wire the conversion in.
//! Figures of record and how to repeat them: validation/runs/M1-115/f16_read_accuracy/NOTES.md. LLM-built, not expert-reviewed.
use super::*;
use crate::case::CaseFile;

/// Limits of [`map_reads_the_true_wall`] in the same order: S, G (of a full push), L, M, d, T. The first two are those of M1-079.
const LIMITS: [f64; 6] = [0.02, 0.10, 0.06, 0.06, 0.2, 0.04];

/// Nearest half float, ties to the even one; beyond 65504 + 8 infinity, below 2^-25 (a tie included) zero.
fn to_half(x: f32) -> u16 {
    let b = x.to_bits();
    let sign = (b >> 16) as u16 & 0x8000;
    let (e, m) = ((b >> 23 & 0xff) as i32, b & 0x7f_ffff);
    if e == 0xff { return sign | 0x7c00 | if m != 0 { 0x200 } else { 0 }; }
    let e = e - 112; // 127 - 15
    if e > 30 { return sign | 0x7c00; }
    if e < -10 { return sign; }
    let (m, cut, above) = if e > 0 { (m, 13, (e as u32) << 10) } else { (m | 0x80_0000, 14 - e, 0) };
    let (kept, rest, tie) = (above + (m >> cut), m & ((1 << cut) - 1), 1 << (cut - 1));
    sign | (kept + (rest > tie || rest == tie && kept & 1 == 1) as u32) as u16 // a carry moves on into the exponent
}

fn from_half(h: u16) -> f32 {
    let (sign, e, m) = ((h as u32 & 0x8000) << 16, h as u32 >> 10 & 0x1f, h as u32 & 0x3ff);
    match e {
        0 => f32::from_bits(sign | (m as f32 / (1 << 24) as f32).to_bits()),
        31 => f32::from_bits(sign | 0x7f80_0000 | m << 13),
        _ => f32::from_bits(sign | (e + 112) << 23 | m << 13),
    }
}

fn half(x: f32) -> f32 { from_half(to_half(x)) }

/// x with `bits` significant bits (a half float has 11), ties to even, exponent range of f32: the control that must fail when coarse enough.
fn coarse(x: f32, bits: u32) -> f32 {
    let (b, cut) = (x.to_bits(), 24 - bits);
    let (kept, rest, tie) = (b >> cut, b & ((1 << cut) - 1), 1 << (cut - 1));
    f32::from_bits((kept + (rest > tie || rest == tie && kept & 1 == 1) as u32) << cut)
}

fn stored_as(map: &WallMap, f: impl Fn(f32) -> f32) -> WallMap {
    WallMap { group: map.group, shape: map.shape.clone(), spacing: map.spacing, origin: map.origin, anchor: map.anchor, step: map.step, dims: map.dims,
        data: map.data.iter().map(|v| f(*v)).collect(), central: Vec::new() }
}

#[test]
fn half_float_conversion_rounds_to_nearest_even() {
    let p = |n: i32| 2.0f32.powi(n);
    for (x, h) in [(0.0, 0x0000), (1.0, 0x3c00), (-2.0, 0xc000), (0.5, 0x3800), (1.5, 0x3e00), (65504.0, 0x7bff), // exact
                   (1.0 + p(-11), 0x3c00), (1.0 + 3.0 * p(-11), 0x3c02), (1.0 + p(-11) + p(-23), 0x3c01), (2.0 - p(-11), 0x4000), // ties and a carry
                   (p(-14), 0x0400), (p(-14) - p(-24), 0x03ff), (p(-24), 0x0001), (3.0 * p(-25), 0x0002), (p(-25), 0x0000), (p(-25) + p(-48), 0x0001), (p(-26), 0x0000), (p(-140), 0x0000), // subnormal
                   (65519.996, 0x7bff), (65520.0, 0x7c00), (1e30, 0x7c00), (f32::INFINITY, 0x7c00)] { // overflow
        assert_eq!((to_half(x), to_half(-x)), (h, h ^ 0x8000), "{x:e}");
    }
    assert_eq!((half(-0.0).to_bits(), half(0.0).to_bits()), (0x8000_0000, 0));
    assert!(half(f32::NAN).is_nan());
    for (h, x) in [(0x0001, p(-24)), (0x03ff, 1023.0 * p(-24)), (0x0400, p(-14)), (0x3555, 0.333_251_95), (0x7bff, 65504.0)] { assert_eq!(from_half(h), x); }
    // Every finite half float comes back; between every two neighbours the nearer one is taken and the middle goes to the even one.
    for h in 0..0x7c00u16 {
        let x = from_half(h);
        assert_eq!((to_half(x), to_half(-x)), (h, h | 0x8000));
        if h == 0x7bff { break; }
        let mid = 0.5 * (x + from_half(h + 1)); // exact in f32
        let (lower, upper) = (f32::from_bits(mid.to_bits() - 1), f32::from_bits(mid.to_bits() + 1));
        assert_eq!((to_half(lower), to_half(mid), to_half(upper)), (h, h + (h & 1), h + 1), "{x:e}");
    }
    for x in [0.1f32, -0.7, 2.9, 1e-3] { assert!((coarse(x, 11) - half(x)).abs() == 0.0 && (coarse(x, 4) - x).abs() <= x.abs() / 16.0); }
}

/// The piece of a housing or tank box around its first corner, with the corner of the window: same faces at the same places of the grid, the far ones left out.
/// It costs a tenth of the whole wall; other shapes stay whole.
fn first_corner(shape: &WallShape) -> WallShape {
    match *shape {
        WallShape::Outside { lo, .. } => WallShape::Outside { lo, hi: INF3 },
        WallShape::Box { lo, hole: Some((a, b)), .. } => WallShape::Box { lo: [lo[0], f64::NEG_INFINITY, lo[2]], hi: INF3, hole: Some((a, [b[0], f64::INFINITY, f64::INFINITY])) },
        _ => shape.clone(),
    }
}

/// Places within 4 spacings of the faces, edges and corners (the existing checks spread theirs evenly, so few of them lie at a corner).
fn places(shape: &WallShape, dp: f64, n: usize) -> Vec<[f64; 3]> {
    let breaks: [Vec<f64>; 3] = std::array::from_fn(|k| shape.breaks(k));
    let near = |k: usize, u: f64| { if breaks[k].is_empty() { return 0.0; } let t = u * breaks[k].len() as f64; breaks[k][t as usize] + (t.fract() - 0.5) * 8.0 * dp }; // every break in turn
    let about = |c: [f64; 3], from: f64, to: f64, u: [f64; 3]| { let (a, r) = (2.0 * PI * u[0], from + u[1] * (to - from)); [c[0] + r * a.cos(), c[1] + r * a.sin(), near(2, u[2])] };
    scatter(n).map(|u| match shape {
        WallShape::Cylinder { centre, radius, .. } => about(*centre, radius - 4.0 * dp, radius + 4.0 * dp, u),
        WallShape::InvoluteGear(g) => about(g.centre_m, g.root_radius_m() - 2.0 * dp, g.tip_radius_m() + 4.0 * dp, u),
        _ => std::array::from_fn(|k| near(k, u[k])),
    }).collect()
}

/// The places with the true wall there.
fn truth(shape: &WallShape, at: &[[f64; 3]], h: f64) -> Vec<([f64; 3], WallSample)> {
    std::thread::scope(|s| {
        let jobs: Vec<_> = at.chunks(at.len().div_ceil(8).max(1)).map(|c| s.spawn(move || c.iter().map(|p| (*p, exact_sample(shape, *p, h))).collect::<Vec<_>>())).collect();
        jobs.into_iter().flat_map(|j| j.join().unwrap()).collect()
    })
}

/// Worst read errors, taken as in [`map_reads_the_true_wall`].
fn read_errors(map: &WallMap, truth: &[([f64; 3], WallSample)]) -> [f64; 6] {
    let (dp, mut worst) = (map.spacing, [0.0f64; 6]);
    for (p, b) in truth {
        let a = map.read(*p);
        let e = [(a.s - b.s).abs(), len(std::array::from_fn(|k| a.g[k] - b.g[k])) * 2.0 * dp, (a.l - b.l).abs() * dp * dp, (a.m - b.m).abs() * dp, (a.d - b.d).abs() / dp,
                 (0..6).map(|q| (a.t[q] - b.t[q]).abs()).fold(0.0, f64::max)];
        for k in 0..6 { worst[k] = worst[k].max(e[k]); }
    }
    worst
}

fn within(e: &[f64; 6]) -> bool { (0..6).all(|k| e[k] < LIMITS[k]) }

/// Everything the notes quote for one wall at one spacing, as a line of JSON, and the verdict: no value overflows; a half-float map meets every limit that
/// the f32 map meets and is nowhere worse by more than the rounding of a node; with 3 significant bits the same check fails. Limits that the f32 map
/// itself misses are returned. `at`: places of the read check, `bits`: coarser roundings to try.
fn measure(name: &str, shape: &WallShape, dp: f64, h: f64, at: &[[f64; 3]], bits: &[u32]) -> Vec<usize> {
    let map = WallMap::build(0, shape.clone(), dp, h).unwrap();
    let gear = match shape { WallShape::InvoluteGear(g) => Some(InvoluteGearDistance::new(g, f64::INFINITY)), _ => None };
    let depth = |p: [f64; 3]| gear.as_ref().map_or_else(|| shape.signed_distance(p), |g| involute_signed_distance(g, p)) / dp;
    let small = stored_as(&map, half);

    // The rounding itself, over all nodes (lengths in spacings). Interpolation weights add up to 1, so no read differs by more.
    let (mut rounding, mut largest, mut by_distance) = ([0.0f64; FIELDS], [0.0f64; FIELDS], [0.0f64; 4]);
    let (mut overflow, mut friction_lost, mut lattice_sum_there) = (0usize, 0usize, 0.0f64);
    for (a, b) in map.data.chunks_exact(FIELDS).zip(small.data.chunks_exact(FIELDS)) {
        for q in 0..FIELDS {
            rounding[q] = rounding[q].max((a[q] as f64 - b[q] as f64).abs());
            largest[q] = largest[q].max(a[q].abs() as f64);
            overflow += !b[q].is_finite() as usize;
        }
        let band = [0.5, 1.0, 2.0].iter().filter(|v| a[6].abs() >= **v).count();
        by_distance[band] = by_distance[band].max((a[6] as f64 - b[6] as f64).abs());
        if a[4] > 0.0 && b[4] == 0.0 { friction_lost += 1; lattice_sum_there = lattice_sum_there.max(a[13] as f64); }
    }

    // Read accuracy in front of the wall.
    let truth = truth(shape, at, h);
    let (single, halved) = (read_errors(&map, &truth), read_errors(&small, &truth));
    let by_bits: Vec<(u32, [f64; 6])> = bits.iter().map(|n| (*n, read_errors(&stored_as(&map, |v| coarse(v, *n)), &truth))).collect();
    // Direction of the slope of d, which turns the shift and the push at corners.
    let mut turned = 0.0f64;
    for p in at {
        let ((d, a), (_, b)) = (map.distance(*p), small.distance(*p));
        if d < 2.0 * h / dp && len(a) > 0.5 { turned = turned.max((len([a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]) / (len(a) * len(b))).asin().to_degrees()); }
    }

    // The S_lat lattice of kernels/wall_map.cu takes the sign of d at its points (boxes and gears; the disk goes by its radius).
    let lattice = (shape.cylindrical_params().0 == 0).then(|| {
        let (mut n, mut changed, mut f32_wrong, mut half_wrong, mut closest) = (0usize, 0usize, 0usize, 0usize, f64::INFINITY);
        let first: [i64; 3] = std::array::from_fn(|k| ((map.origin[k] - map.anchor[k]) / dp).floor() as i64);
        let [nx, ny, nz] = map.dims.map(|n| n as i64 / 2 + 1);
        for c in 0..nz { for b in 0..ny { for a in 0..nx {
            let q: [f64; 3] = std::array::from_fn(|k| map.anchor[k] + ((first[k] + [a, b, c][k]) as f64 + 0.5) * dp);
            let d = map.distance(q).0;
            if d.abs() > 1.0 { continue; }
            let (e, inside) = (small.distance(q).0, shape.is_inside(q));
            n += 1; closest = closest.min(d.abs());
            changed += ((d < 0.0) != (e < 0.0)) as usize; f32_wrong += ((d < 0.0) != inside) as usize; half_wrong += ((e < 0.0) != inside) as usize;
        } } }
        serde_json::json!({ "points_within_1_spacing": n, "sign_changed_by_half": changed, "f32_against_true_shape": f32_wrong, "half_against_true_shape": half_wrong, "least_distance_f32": closest })
    });

    // The guard on the surface the rounded map shows.
    let (mut used, mut differ, mut apart, mut deepest, mut left) = (0, 0, 0.0f64, [0.0f64; 2], [0.0f64; 2]);
    for p in places(shape, dp, 6000) {
        if !(-2.0..0.5).contains(&depth(p)) { continue; }
        let to = [&map, &small].map(|m| (m, guard(m, p, [0.0; 3]).map(|g| g.0)));
        for (k, (m, x)) in to.iter().enumerate() { if let Some(x) = x { deepest[k] = deepest[k].max(-depth(*x)); left[k] = left[k].max(-m.distance(*x).0); } }
        match (to[0].1, to[1].1) {
            (Some(a), Some(b)) => { used += 1; apart = apart.max(len(std::array::from_fn(|k| a[k] - b[k])) / dp); }
            (None, None) => {}
            _ => differ += 1,
        }
    }
    let missed: Vec<usize> = (0..6).filter(|k| single[*k] >= LIMITS[*k]).collect();
    println!("{}", serde_json::json!({ "shape": name, "spacing_mm": dp * 1e3, "dims": map.dims, "places": truth.len(), "worst_f32": single, "worst_half": halved,
        "largest_value": largest, "node_rounding": rounding, "distance_rounding_by_band": by_distance, "not_finite_in_half": overflow,
        "nodes_where_l_becomes_0": friction_lost, "largest_s_lat_there": lattice_sum_there, "slope_turned_deg": turned, "lattice": lattice,
        "guard": { "both_put_back": used, "only_one_did": differ, "largest_gap": apart, "deepest_behind_true_surface": deepest, "left_behind_own_surface": left },
        "worst_by_bits": by_bits, "limits_missed_by_f32": missed }));
    assert_eq!(overflow, 0, "{name}: beyond the largest half float");
    let most = |from: usize, to: usize| rounding[from..to].iter().fold(0.0f64, |a, v| a.max(*v));
    let room = [most(0, 1), 2.0 * len([rounding[1], rounding[2], rounding[3]]), most(4, 5), most(5, 6), most(6, 7), most(7, 13)];
    for k in 0..6 {
        assert!(halved[k] < LIMITS[k] || missed.contains(&k), "{name} {dp}: half floats miss limit {k}: {halved:?}, f32 {single:?}");
        assert!(halved[k] <= single[k] + room[k] + 1e-12, "{name} {dp}: {k} worse than the rounding explains: {halved:?} {single:?} {room:?}");
    }
    for (n, e) in &by_bits { assert!(*n > 3 || !within(e), "{name} {dp}: {n} significant bits must break the check: {e:?}"); }
    missed
}

/// Walls of the M1-035 cases (validation/runs/M1-050/make_cases.py: the stored 4 mm case with disk axis and window 2 mm higher) as the solver gets them,
/// and the gears of the FZG C-PT case (validation/data/fzg_cpt/rig.csv). Smoothing length of both: 1.5 spacings.
fn case_walls(dp: f64) -> Vec<(&'static str, WallShape)> {
    let CaseFile::Scene(mut c) = CaseFile::parse(include_str!("../../../../../cases/splash_collector/splash_collector.json")).unwrap() else { panic!() };
    let crate::case::Shape::Cylinder { centre_m, .. } = &mut c.bodies[0].shape else { panic!() };
    centre_m[1] = 0.1384;
    c.circulation.as_mut().unwrap().window.centre_m[1] = 0.2059;
    c.spacing_m = dp;
    let mut v: Vec<_> = ["housing", "disk", "tank box"].into_iter().zip(c.wall_shapes().unwrap().into_iter().map(|s| s.1)).collect();
    let pinion = InvoluteGear { profile_shift: 0.182, ..fzg_cpt_pinion() };
    v.push(("FZG pinion", WallShape::InvoluteGear(pinion)));
    v.push(("FZG wheel", WallShape::InvoluteGear(InvoluteGear { centre_m: [0.17575, 0.0855, 0.028], teeth: 24, profile_shift: 0.171, tip_diameter_m: 0.1184, root_diameter_m: 0.09829, ..pinion })));
    v
}

/// Those of `at` where the existing checks look: 0.5 to 3.2 spacings in front of the wall.
fn in_front(shape: &WallShape, dp: f64, at: Vec<[f64; 3]>) -> Vec<[f64; 3]> {
    let gear = match shape { WallShape::InvoluteGear(g) => Some(InvoluteGearDistance::new(g, f64::INFINITY)), _ => None };
    at.into_iter().filter(|p| (0.5..=3.2).contains(&(gear.as_ref().map_or_else(|| shape.signed_distance(*p), |g| involute_signed_distance(g, *p)) / dp))).collect()
}

fn check_case_wall(name: &str, dp: f64) -> Vec<usize> {
    let shape = first_corner(&case_walls(dp).into_iter().find(|w| w.0 == name).unwrap().1);
    let at = in_front(&shape, dp, places(&shape, dp, 1200));
    measure(name, &shape, dp, 1.5 * dp, &at, &[3])
}

#[test]
fn half_float_maps_of_the_housing_and_the_tank_box_read_the_true_wall() {
    for dp in [0.003, 0.002, 0.0015] { for name in ["housing", "tank box"] { assert!(check_case_wall(name, dp).is_empty(), "{name} {dp}"); } }
}

#[test]
fn half_float_maps_of_the_disk_read_the_true_wall() { for dp in [0.003, 0.002] { assert!(check_case_wall("disk", dp).is_empty(), "{dp}"); } }

/// At 3 mm the f32 map itself misses two limits between the teeth (S and d); half floats are not the cause and the limits stay as they are.
#[test]
fn half_float_maps_of_the_gear_read_the_true_wall() {
    assert!(check_case_wall("FZG pinion", 0.002).is_empty());
    assert_eq!(check_case_wall("FZG pinion", 0.003), [0, 4], "S 0.0209 of 0.02 and d 0.222 of 0.2, f32 and half alike");
}

/// Places of `involute_gear_wall_map_symmetry_and_read_accuracy`.
fn pinion_sites(g: &InvoluteGear, dp: f64) -> Vec<[f64; 3]> {
    let (c, ra, rf, rp, hl, pitch, psi) = (g.centre_m, g.tip_radius_m(), g.root_radius_m(), g.pitch_radius_m(), 0.5 * g.face_width_m, 2.0 * PI / g.teeth as f64, g.tooth_half_angle_pitch_rad());
    let mut v = Vec::new();
    for k in [0, 1, 3, 7, 11, 15] { for z in [-hl - 0.6 * dp, -0.5 * hl, 0.0, 0.5 * hl, hl + 0.6 * dp] {
        for (r, a) in [(ra + 0.6 * dp, 0.0), (ra + 0.8 * dp, 0.25 * pitch), (rp, psi + 0.03), (rp, -(psi + 0.03)), (rf + 0.7 * dp, 0.5 * pitch), (rf + 0.7 * dp, -0.5 * pitch)] {
            let th = k as f64 * pitch + a;
            v.push([c[0] + r * th.cos(), c[1] + r * th.sin(), c[2] + z]);
        }
    } }
    v
}

/// The figures of record: the existing checks at their own places, then the whole walls of both cases at 3, 2 and 1.5 mm (up to 31 million nodes).
#[test]
#[ignore = "record run, whole maps (about 6 GB of memory): see validation/runs/M1-115/f16_read_accuracy/NOTES.md"]
fn half_float_maps_for_the_record() {
    let bits: Vec<u32> = (2..=10).rev().collect();
    for (name, shape, at) in [("disk of the existing check", disk(), [0.01, -0.02, 0.03]), ("ring of the existing check", WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.0265 }, [0.0; 3]),
                              ("tank of the existing check", WallShape::Outside { lo: [0.0; 3], hi: [0.04, 0.03, f64::INFINITY] }, [0.02, 0.015, 0.0]),
                              ("box with a window of the existing check", WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(([0.0, 0.012, 0.01], [0.01, 0.03, 0.03])) }, [0.02; 3])] {
        let at = in_front(&shape, DP, scatter(4000).map(|u| std::array::from_fn(|k| at[k] + (u[k] - 0.5) * 0.06)).collect());
        assert!(measure(name, &shape, DP, H, &at, &bits).is_empty());
    }
    let pinion = fzg_cpt_pinion();
    assert!(measure("pinion of the existing check", &WallShape::InvoluteGear(pinion), DP, 1.3 * DP, &pinion_sites(&pinion, DP), &bits).is_empty());
    for dp in [0.003, 0.002, 0.0015] {
        for (name, shape) in case_walls(dp) {
            let at = in_front(&shape, dp, places(&shape, dp, 20_000));
            measure(name, &shape, dp, 1.5 * dp, &at, &bits);
        }
    }
}
