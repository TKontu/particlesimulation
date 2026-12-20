//! Host tests of the reach test (M1-115): wherever a kernel would be ended early, the host copies of the map reads show that it had nothing to do.
use super::*;
use crate::gear_sump::InvoluteGear;
use crate::kinematics::RotatingBody;
use crate::wall_map::{build_maps, guard, WallShape};
use crate::wcsph::{validate_run_controls, ViscosityForm, WcsphParams};

const DP: f64 = 0.003;
const H: f64 = 1.5 * DP;
const REACH: f64 = 2.0 * H;
const INF: f64 = f64::INFINITY;

/// Every kind of wall the program builds a map for.
fn shapes() -> Vec<(&'static str, WallShape)> {
    vec![("tank", WallShape::Outside { lo: [0.0; 3], hi: [0.05, 0.041, 0.033] }),
         ("floor and one side, endless", WallShape::Outside { lo: [0.0, 0.0, -INF], hi: [INF; 3] }),
         ("block with a window", WallShape::Box { lo: [0.0; 3], hi: [0.04; 3], hole: Some(([0.0, 0.0135, 0.0113], [0.008, 0.0289, 0.0287])) }),
         ("disk", WallShape::Cylinder { centre: [0.01, -0.02, 0.03], radius: 0.0203, half_length: 0.0125 }),
         ("inner wall of a ring", WallShape::Cylinder { centre: [0.0; 3], radius: 0.03, half_length: INF }),
         ("outer wall of a ring", WallShape::OutsideCylinder { centre: [0.0; 3], radius: 0.05 }),
         ("gear", WallShape::InvoluteGear(InvoluteGear { centre_m: [0.003, 0.0, 0.005], module_m: 2.25e-3, teeth: 16, pressure_angle_deg: 20.0, profile_shift: 0.1817,
             tip_diameter_m: 41.25e-3, root_diameter_m: 31.195e-3, face_width_m: 8.0e-3 }))]
}

/// The maps of [`shapes`], computed once for all tests: in a debug build that takes most of the time.
fn maps() -> &'static [(&'static str, WallMap)] {
    static MAPS: std::sync::OnceLock<Vec<(&'static str, WallMap)>> = std::sync::OnceLock::new();
    MAPS.get_or_init(|| shapes().into_iter().map(|(name, s)| (name, WallMap::build_for(0, s, DP, H, ViscosityForm::MonaghanCentral).unwrap())).collect())
}

/// Even but irregular points in [0, 1)^3.
fn scatter(n: usize) -> impl Iterator<Item = [f64; 3]> { (1..=n).map(|i| [0.8191725134, 0.6710436067, 0.5497004779].map(|a: f64| (a * i as f64).fract())) }

/// Whether the kernel that asks for `bit` would change a number at `p`, from the host copies of what it reads.
fn changes(map: &WallMap, p: [f64; 3], bit: u8) -> bool { changes_with(map, p, bit, REACH / DP) }

/// `reach_dp`: 2h in spacings, as `Solver::launch_shift` gives it to the shift projection.
fn changes_with(map: &WallMap, p: [f64; 3], bit: u8, reach_dp: f64) -> bool {
    match bit {
        FIELDS => {
            let w = map.read(p);
            // Sums start at +0 on the device: adding the fields must leave these bits, also when a turned G gives -0.
            w.l > 0.0 || [w.s, w.g[0], w.g[1], w.g[2], -w.g[0], -w.g[1], -w.g[2]].iter().any(|v| (0.0 + v).to_bits() != 0)
        }
        BEHIND => map.distance(p).0 < 0.0 || guard(map, p, [1.0, -2.0, 0.5]).is_some(),
        _ => {
            let (d, s) = map.distance(p);
            d < reach_dp && s.iter().map(|v| v * v).sum::<f64>().sqrt() > 1e-12
        }
    }
}

/// Places all over the grid and beyond it, at nodes and on both sides of them, on the edges of the blocks, and on both sides of the reach and the surface.
fn places(map: &WallMap, r: &ReachMap) -> Vec<[f64; 3]> {
    let size: [f64; 3] = std::array::from_fn(|k| (map.dims[k] - 1) as f64 * map.step);
    let mut v: Vec<[f64; 3]> = scatter(6_000).map(|u| std::array::from_fn(|k| map.origin[k] + u[k] * size[k] + (u[k] - 0.5) * 6.0 * DP)).collect();
    let near = |x: f64, q: usize| [x, x.next_up(), x.next_down(), x + 1e-9 * DP, x - 1e-9 * DP][q % 5];
    for (n, u) in scatter(6_000).enumerate() {
        // A node, every other time one at the edge of a block; then the same node moved by next to nothing along each axis.
        v.push(std::array::from_fn(|k| {
            let i = (u[k] * map.dims[k] as f64) as u32;
            let i = if n % 2 == 0 || i == 0 { i } else { (1 + ((i - 1) >> r.shift << r.shift)).min(map.dims[k] - 1) };
            near(map.origin[k] + i as f64 * map.step, n / 2 + k * (n / 10))
        }));
    }
    // Along the slope of the exact distance to the reach and to the surface.
    for (n, u) in scatter(3_000).enumerate() {
        let mut p: [f64; 3] = std::array::from_fn(|k| map.origin[k] + u[k] * size[k]);
        let to = [REACH, 0.0, REACH + 0.5 * DP][n % 3] + [0.0, 1e-12, -1e-12, 1e-6, -1e-6, 0.4, -0.4][n % 7] * DP;
        for _ in 0..3 {
            let d = map.shape.signed_distance(p);
            let e = 1e-7;
            let s: [f64; 3] = std::array::from_fn(|k| { let mut q = p; q[k] += e; (map.shape.signed_distance(q) - d) / e });
            let l = s.iter().map(|v| v * v).sum::<f64>().max(1e-3);
            for k in 0..3 { p[k] += (to - d) * s[k] / l; }
        }
        v.push(p);
    }
    v
}

/// The heart of it: no place is skipped where a field, the slope or a distance below 0 would have been used, for every shape and any size of block.
#[test]
fn a_skipped_read_would_have_changed_nothing() {
    let (mut all_skipped, mut all_idle) = (0, 0);
    for (name, map) in maps() {
        for shift in [0, 1, BLOCK_SHIFT, 3] {
            let r = ReachMap::with_blocks(map, shift);
            assert_eq!(r.bits.len(), r.dims.iter().map(|d| *d as usize).product::<usize>());
            let at = places(map, &r);
            let mut text = String::new();
            for (bit, what) in [(FIELDS, "fields"), (SLOPE, "slope"), (BEHIND, "behind")] {
                let (mut skipped, mut idle) = (0, 0);
                for p in &at {
                    let (acts, changes) = (r.acts(map, *p, bit), changes(map, *p, bit));
                    assert!(acts || !changes, "{name}, blocks of {}: {what} skipped at {p:?}: {:?}, distance {:?}", 1 << shift, map.read(*p), map.distance(*p));
                    skipped += !acts as usize;
                    idle += !changes as usize;
                }
                // The test must find what there is to find: with blocks of one cell nearly all of it. These bodies are small beside larger blocks, so there much
                // is lost; the share on a real case is counted in validation/runs/M1-115/reach_test/RULES.md.
                assert!(idle > 1000 && (shift > 0 || 10 * skipped > 8 * idle), "{name}, blocks of {}: {what}: {skipped} skipped of {idle} without effect", 1 << shift);
                if shift == BLOCK_SHIFT { all_skipped += skipped; all_idle += idle; }
                text += &format!("  {what} {:.3} of {:.3}", skipped as f64 / at.len() as f64, idle as f64 / at.len() as f64);
            }
            println!("{name}, blocks of {}: {} bytes for a map of {}; skipped of without effect:{text}", 1 << shift, r.bits.len(), map.bytes());
            if shift == BLOCK_SHIFT { assert!(r.bits.len() as u64 * 400 < map.bytes(), "{name}: {} bytes", r.bits.len()); }
        }
    }
    assert!(10 * all_skipped > all_idle, "{all_skipped} skipped of {all_idle} without effect");
}

/// The central viscosity form (M1-118) reads a second table, K. The test has no bit for it and needs none: the kernel of that form also ends on `!(w.l > 0)` before it
/// reads K, and the trace of K is L. So where a read is skipped the kernel would not have read K, and there is none to read; where there is some, nothing is skipped.
#[test]
fn a_skipped_read_would_have_found_no_k() {
    let (mut skipped, mut held) = (0, 0);
    for (name, map) in maps() {
        assert_eq!(map.central.len() * PER_NODE, map.data.len() * super::super::CENTRAL_FIELDS, "{name}: the map has the table");
        let r = ReachMap::build(map);
        for p in places(map, &r) {
            let w = map.read(p);
            let most = w.k.iter().fold(0.0f64, |m, v| m.max(v.abs())) * DP * DP;
            if r.acts(map, p, FIELDS) { held += (most > 1e-3) as usize; continue; }
            skipped += 1;
            assert!(!(w.l > 0.0) && most < 1e-9, "{name}: skipped at {p:?} with L {} and K {:?}", w.l, w.k);
        }
    }
    assert!(skipped > 10_000 && held > 10_000, "{skipped} skipped, {held} with friction");
}

/// A body that turns about a tilted axis away from its own middle: the place goes through the pose as in the kernels, and a particle within reach of the turned
/// body by the exact distance is never skipped.
#[test]
fn turned_bodies_are_read_where_they_are() {
    let body = RotatingBody { origin_m: [0.06, 0.02, 0.03], axis: [0.2, -0.3, 0.9], omega_rad_s: -56.0, ramp_s: 0.04 };
    for (name, map) in maps().iter().filter(|s| ["block with a window", "disk", "gear"].contains(&s.0)) {
        let (shape, r) = (&map.shape, ReachMap::build(map));
        let (mut within, mut skipped) = (0, 0);
        for t in [0.0, 0.0213, 0.9] {
            let (m, o) = (body.rotation_matrix(t), body.origin_m);
            for u in scatter(8_000) {
                let x: [f64; 3] = std::array::from_fn(|k| o[k] + (u[k] - 0.5) * 0.14);
                let d = [x[0] - o[0], x[1] - o[1], x[2] - o[2]];
                let p: [f64; 3] = std::array::from_fn(|k| o[k] + (0..3).map(|j| m[j][k] * d[j]).sum::<f64>());
                for bit in [FIELDS, SLOPE, BEHIND] { assert!(r.acts(map, p, bit) || !changes(map, p, bit), "{name} at {t} s: {x:?}"); }
                let exact = shape.signed_distance(p);
                if exact.abs() < 0.95 * REACH { within += 1; assert!(r.acts(map, p, FIELDS) && r.acts(map, p, SLOPE), "{name} at {t} s: {x:?} lies {exact} m from the surface"); }
                skipped += !r.acts(map, p, FIELDS) as usize;
            }
        }
        println!("{name}: {within} places within reach, {skipped} of 24000 skipped");
        assert!(within > 300 && skipped > 5000, "{name}: {within} {skipped}");
    }
}

/// A place that is not a number is read at the first node by the kernels; the test looks there too.
#[test]
fn a_place_that_is_no_number_finds_the_cell_the_kernels_find() {
    let map = &maps()[0].1;
    let r = ReachMap::build(map);
    assert_eq!(map.cell([f64::NAN; 3]).0, [0; 3]);
    for p in [[f64::NAN; 3], [INF; 3], [-INF; 3]] { r.acts(map, p, FIELDS); } // inside the table
}

/// Every cell lies in one block, whose nodes include both of its own; the blocks leave no node out.
#[test]
fn blocks_cover_the_cells() {
    for n in 1..40u32 { for shift in 0..4 {
        let cells = n.max(2) as usize - 1;
        let mut seen = vec![0; blocks(n, shift) as usize];
        for i in 0..cells {
            let b = block(i, n, shift);
            seen[b] += 1;
            let r = nodes(b as u32, n, shift);
            assert!(r.contains(&i) && r.contains(&(i + 1).min(n as usize - 1)), "{n} nodes, 2^{shift}: cell {i} in block {b} with nodes {r:?}");
        }
        assert!(seen.iter().all(|c| (1..=1 << shift).contains(c)) && seen[0] == 1 && seen[seen.len() - 1] == 1, "{n} nodes, 2^{shift}: {seen:?}");
        assert_eq!((*nodes(0, n, shift).start(), *nodes(seen.len() as u32 - 1, n, shift).end()), (0, n as usize - 1));
    } }
}

#[test]
fn the_option_is_off_by_default_and_needs_the_map() {
    let on = WcsphParams { exact_wall_map: true, wall_map_reach_test: true, ..Default::default() };
    validate_run_controls(&on).unwrap();
    assert!(!WcsphParams::default().wall_map_reach_test);
    let without = serde_json::to_string(&WcsphParams { wall_map_reach_test: false, ..on.clone() }).unwrap();
    assert!(!without.contains("reach_test"), "off: the record is as before");
    let e = validate_run_controls(&WcsphParams { exact_wall_map: false, ..on }).unwrap_err();
    assert!(e.contains("wcsph.wall_map_reach_test needs exact_wall_map"), "{e}");
}

/// A saved state belongs to the case with and without the option.
#[test]
fn a_run_may_go_on_with_or_without_the_test() {
    let crate::case::CaseFile::Scene(mut c) = crate::case::CaseFile::parse(include_str!("../../../../../cases/splash_collector/splash_collector.json")).unwrap() else { panic!("scene") };
    c.wcsph.exact_wall_map = true;
    let was = crate::saved_state::case_hash(&c).unwrap();
    c.wcsph.wall_map_reach_test = true;
    assert!(serde_json::to_string(&c).unwrap().contains("wall_map_reach_test"), "the record names it");
    assert_eq!(was, crate::saved_state::case_hash(&c).unwrap());
    c.wcsph.wall_map_guard = true;
    assert_ne!(was, crate::saved_state::case_hash(&c).unwrap());
}

/// Not part of the gate: the share of the reads that is skipped on saved states, per body, kernel and size of block, with the time to build the tables.
/// REACH_CASE: case file of a scene. REACH_PLACES: files of x, y, z (f64, little endian) as TIME=PATH, separated by commas (validation/runs/M1-115/reach_test/count_reads.py).
#[test]
#[ignore = "needs a saved state; started by count_reads.py"]
fn reads_skipped_on_saved_states() {
    let case = std::fs::read_to_string(std::env::var("REACH_CASE").expect("REACH_CASE")).unwrap();
    let crate::case::CaseFile::Scene(c) = crate::case::CaseFile::parse(&case).unwrap() else { panic!("scene") };
    let h = c.derive().unwrap().h_m;
    let t = std::time::Instant::now();
    let maps = build_maps(&c.wall_shapes().unwrap(), c.spacing_m, h).unwrap();
    let map_bytes: u64 = maps.iter().map(WallMap::bytes).sum();
    let mut out = serde_json::json!({"map_bytes": map_bytes, "maps_built_in_s": t.elapsed().as_secs_f64(), "blocks": {}});
    let states: Vec<(f64, Vec<[f64; 3]>)> = std::env::var("REACH_PLACES").expect("REACH_PLACES").split(',').map(|s| {
        let (t, path) = s.split_once('=').unwrap();
        let raw = std::fs::read(path).unwrap();
        let v: Vec<f64> = raw.chunks_exact(8).map(|b| f64::from_le_bytes(b.try_into().unwrap())).collect();
        (t.parse().unwrap(), v.chunks_exact(3).map(|p| [p[0], p[1], p[2]]).collect())
    }).collect();
    for shift in 0..4 {
        let t = std::time::Instant::now();
        let tables: Vec<ReachMap> = maps.iter().map(|m| ReachMap::with_blocks(m, shift)).collect();
        let built = t.elapsed().as_secs_f64();
        let mut rows = Vec::new();
        for (time, places) in &states {
            for (m, r) in maps.iter().zip(&tables) {
                let pose = (m.group as usize).checked_sub(1).map(|k| { let b = &c.motions()[k]; (b.rotation_matrix(*time), b.origin_m) });
                let mut n = [0u64; 6];
                for x in places {
                    let p = pose.map_or(*x, |(q, o)| std::array::from_fn(|k| o[k] + (0..3).map(|j| q[j][k] * (x[j] - o[j])).sum::<f64>()));
                    for (e, bit) in [FIELDS, SLOPE, BEHIND].into_iter().enumerate() {
                        let (acts, changes) = (r.acts(m, p, bit), changes_with(m, p, bit, 2.0 * h / c.spacing_m));
                        assert!(acts || !changes, "{time} s, group {}: {p:?} skipped", m.group);
                        n[e] += !acts as u64;
                        n[e + 3] += !changes as u64;
                    }
                }
                let share = |k: usize| n[k] as f64 / places.len() as f64;
                rows.push(serde_json::json!({"time_s": time, "group": m.group, "particles": places.len(), "skipped": {"fields": share(0), "slope": share(1), "behind": share(2)},
                    "without_effect": {"fields": share(3), "slope": share(4), "behind": share(5)}}));
            }
        }
        out["blocks"][(1u32 << shift).to_string()] = serde_json::json!({"bytes": tables.iter().map(|r| r.bits.len()).sum::<usize>(), "built_in_s": built, "reads": rows});
    }
    std::fs::write(std::env::var("REACH_OUT").expect("REACH_OUT"), serde_json::to_string_pretty(&out).unwrap()).unwrap();
}
