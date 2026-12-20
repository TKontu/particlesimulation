//! M1-115, milestone 2 of decision 0033: `shift_single_precision`. The pair sums of the particle shift in single precision; the differences of positions before them and
//! everything after them stay in double precision. The host tests need no device (they compile the kernel source with the host's C++ compiler), the others need one
//! (`--features gpu`). `host_study_for_the_record` is run by hand: validation/runs/M1-115/shift_f32/HOST_STUDY.md.
use particlesimulation::case::CaseFile;
use particlesimulation::scene::SceneCase;
use particlesimulation::wall_map::build_maps;
use particlesimulation::wcsph::*;
use serde_json::{json, Value};
use std::io::Write;
use std::process::{Command, Stdio};

const OPTION: &str = "shift_single_precision";
const DP: f64 = 0.002;
const H: f64 = 1.5 * DP;
const RHO0: f64 = 885.0;
const M: f64 = RHO0 * DP * DP * DP;
const A: f64 = 2.0;
const DT: f64 = 1e-5;
const CAP: f64 = SHIFT_MAX_FRACTION * DP;
/// Largest difference allowed between the two precisions, in A |u| dt: the sums have the size 1/h, so this is their relative error.
const CLOSE: f64 = 1e-5;

fn with(more: Value) -> WcsphParams {
    let mut p = json!({"particle_shifting": A, "precision": "f32", OPTION: true});
    p.as_object_mut().unwrap().extend(more.as_object().unwrap().clone());
    serde_json::from_value(p).unwrap()
}

#[test]
fn host_off_by_default_absent_from_old_records_and_read_from_the_case_file() {
    let text = |p: &WcsphParams| serde_json::to_value(p).unwrap();
    assert!(text(&WcsphParams::default()).get(OPTION).is_none(), "earlier records keep their text");
    assert!(text(&with(json!({OPTION: false}))).get(OPTION).is_none());
    assert_eq!(text(&with(json!({})))[OPTION], true);
    let mut c: Value = serde_json::from_str(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap();
    c["scene"]["wcsph"].as_object_mut().unwrap().extend(json!({"particle_shifting": A, "precision": "f32", OPTION: true}).as_object().unwrap().clone());
    let CaseFile::Scene(s) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("scene") };
    assert_eq!(serde_json::to_value(&s).unwrap()["wcsph"][OPTION], true, "from the case file to the record");
}

#[test]
fn host_refused_by_name_with_what_it_cannot_go_with() {
    validate_run_controls(&with(json!({}))).unwrap();
    for (more, names) in [(json!({"particle_shifting": 0.0}), ["particle_shifting", "no shift"]), (json!({"precision": "f64"}), ["precision f32", "double"]),
                          (json!({"density_follows_shift": "first_term"}), ["density_follows_shift", "no GPU test"])] {
        let e = validate_run_controls(&with(more)).unwrap_err();
        assert!(e.contains(OPTION) && names.iter().all(|n| e.contains(n)), "{e}");
    }
    // With the locked scheme it goes, and with each rule for walls.
    let locked: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
    validate_run_controls(&with(locked)).unwrap();
    validate_run_controls(&with(json!({"no_shift_at_walls": true}))).unwrap();
    for k in ["shift_tangent_at_walls", "shift_wall_tangent_symmetric", "shift_wall_tangent_exact_normal"] { validate_run_controls(&with(json!({"exact_wall_map": true, k: true}))).unwrap(); }
}

/// walls: wall particles. sums: S and G of the wall map; empty: no map.
struct Oil { x: Vec<[f64; 3]>, u: Vec<[f64; 3]>, rho: Vec<f64>, removed: Vec<bool>, walls: Vec<[f64; 3]>, sums: Vec<[f64; 4]>, period_z: f64 }

/// What the shift needs beside the oil.
#[derive(Clone, Copy)]
struct Setting { h: f64, dp: f64, mass: f64, dt: f64, wall_mode: i32 }
const SMALL: Setting = Setting { h: H, dp: DP, mass: M, dt: DT, wall_mode: 0 };

struct Pass { shift: Vec<[f64; 3]>, class: Vec<u8> }

/// The kernel source compiled for the host: `[double, single]`. fused: the compiler joins products and sums into one rounding where it can, as the card's compilers may.
fn kernel(o: &Oil, c: Setting, fused: bool) -> [Pass; 2] {
    static PROGRAM: [std::sync::OnceLock<std::path::PathBuf>; 2] = [const { std::sync::OnceLock::new() }; 2];
    let program = PROGRAM[fused as usize].get_or_init(|| {
        let out = std::path::Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!("shift_on_host_{fused}_{}", std::process::id()));
        let cxx = std::env::var("CXX").unwrap_or_else(|_| "g++".into());
        let r = Command::new(&cxx).args(["-std=c++17", "-O2"]).args(if fused { &["-mfma", "-ffp-contract=fast"][..] } else { &["-ffp-contract=off"] }).arg("-o").arg(&out)
            .arg(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/shift_on_host.cpp")).output().expect("a C++ compiler (nvcc needs one too)");
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        out
    });
    let n = o.x.len();
    let mut v = vec![n as f64, o.walls.len() as f64, c.h, wendland_alpha(c.h), c.mass, c.dp.powi(3), o.period_z, A, c.dt, wendland(c.dp, c.h), SHIFT_SURFACE_LO, SHIFT_SURFACE_HI,
        SHIFT_MAX_FRACTION * c.dp, c.wall_mode as f64, !o.sums.is_empty() as u8 as f64];
    for k in 0..3 { v.extend(o.x.iter().chain(&o.walls).map(|x| x[k])); }
    for k in 0..3 { v.extend(o.u.iter().map(|u| u[k])); }
    v.extend(&o.rho);
    v.extend(o.removed.iter().map(|&r| r as u8 as f64));
    for k in 0..4 { if o.sums.is_empty() { v.resize(v.len() + n, 0.0) } else { v.extend(o.sums.iter().map(|s| s[k])) } }
    let mut p = Command::new(program).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().unwrap();
    let mut to = p.stdin.take().unwrap();
    to.write_all(&v.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<_>>()).unwrap();
    drop(to);
    let r = p.wait_with_output().unwrap();
    assert!(r.status.success() && r.stdout.len() == 2 * 4 * n * 8, "{:?}, {} bytes", r.status, r.stdout.len());
    let out: Vec<f64> = r.stdout.chunks_exact(8).map(|b| f64::from_le_bytes(b.try_into().unwrap())).collect();
    std::array::from_fn(|q| { let a = &out[4 * n * q..]; Pass { shift: (0..n).map(|i| [a[i], a[n + i], a[2 * n + i]]).collect(), class: (0..n).map(|i| a[3 * n + i] as u8).collect() } })
}

fn builds() -> &'static [bool] {
    #[cfg(target_arch = "x86_64")]
    if std::is_x86_feature_detected!("fma") { return &[false, true]; }
    &[false]
}

fn size(a: [f64; 3]) -> f64 { (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt() }
fn minus(a: [f64; 3], b: [f64; 3]) -> [f64; 3] { std::array::from_fn(|k| a[k] - b[k]) }
fn at(i: i32, j: i32, k: i32) -> [f64; 3] { [i, j, k].map(|q| (q as f64 + 0.5) * DP) }
fn noise(i: usize, k: usize) -> f64 { ((i * 7919 + k * 104729) % 201) as f64 / 100.0 - 1.0 }

/// Liquid in a block of 8 x 8 x 8, each moved by up to 15 % of the spacing, at up to 30 m/s, every fiftieth slot empty; three layers of wall particles under it.
fn oil(walls: bool) -> Oil {
    let x: Vec<[f64; 3]> = (0..512).map(|q| { let p = at(q / 64, q / 8 % 8, q % 8); std::array::from_fn(|k| p[k] + 0.15 * DP * noise(q as usize, k)) }).collect();
    Oil { u: (0..512).map(|i| [0, 3, 6].map(|k| 17.0 * noise(i, k))).collect(), rho: (0..512).map(|i| RHO0 * (1.0 + 0.01 * noise(i, 9))).collect(), removed: (0..512).map(|i| i % 50 == 7).collect(),
        walls: if walls { (0..8 * 8 * 3).map(|q| at(q / 24, -1 - q % 3, q / 3 % 8)).collect() } else { vec![] }, sums: vec![], period_z: 0.0, x }
}

/// The rule in double precision for one particle of `oil`, from [`shift_displacement`].
fn by_rule(o: &Oil, i: usize, off_walls: bool) -> ([f64; 3], f64) {
    if o.removed[i] { return ([0.0; 3], 0.0); }
    let d = |p: &[f64; 3]| { let mut e = minus(*p, o.x[i]); if o.period_z > 0.0 { e[2] -= o.period_z * (e[2] / o.period_z).round(); } e };
    let oil: Vec<_> = (0..o.x.len()).filter(|&j| j != i && !o.removed[j]).map(|j| (d(&o.x[j]), M / o.rho[j])).collect();
    let walls: Vec<_> = o.walls.iter().map(d).collect();
    let all: Vec<_> = oil.iter().copied().chain(walls.iter().map(|d| (*d, DP.powi(3)))).collect();
    let (s, gam) = shift_displacement(&all, M / o.rho[i], size(o.u[i]), H, DP, A, DT);
    (if off_walls { shift_displacement_off_walls(&oil, &walls, M / o.rho[i], size(o.u[i]), H, DP, A, DT) } else { s }, gam)
}

/// Worst difference of the two precisions, each in the A |u| dt of its particle.
fn worst(o: &Oil, a: &[[f64; 3]], b: &[[f64; 3]]) -> f64 { (0..a.len()).map(|i| size(minus(a[i], b[i])) / (A * size(o.u[i]) * DT).max(1e-30)).fold(0.0, f64::max) }

#[test]
fn host_kernel_source_in_double_is_the_rule_and_in_single_is_close_to_it() {
    for walls in [false, true] { for period_z in [0.0, 8.0 * DP] { for wall_mode in [0, 1] { for &fused in builds() {
        let o = Oil { period_z, ..oil(walls) };
        let [double, single] = kernel(&o, Setting { wall_mode, ..SMALL }, fused);
        let what = format!("walls {walls}, period {period_z}, mode {wall_mode}, fused {fused}");
        let rule: Vec<_> = (0..o.x.len()).map(|i| by_rule(&o, i, wall_mode == 1)).collect();
        let want: Vec<_> = rule.iter().map(|r| r.0).collect();
        assert!(worst(&o, &double.shift, &want) < 1e-12, "{what}: double {:e}", worst(&o, &double.shift, &want));
        assert!(worst(&o, &single.shift, &want) < CLOSE, "{what}: single {:e}", worst(&o, &single.shift, &want));
        assert!(single.shift != double.shift, "{what}: the option must do something here");
        let class: Vec<u8> = rule.iter().zip(&o.removed).map(|((_, g), r)| if *r { 0 } else { (*g >= SHIFT_SURFACE_LO) as u8 + (*g >= SHIFT_SURFACE_HI) as u8 }).collect();
        assert!(double.class == class && single.class == class, "{what}: the surface classes");
        let capped = single.shift.iter().filter(|s| size(**s) > 0.999 * CAP).count();
        assert!(single.shift.iter().all(|s| size(*s) < CAP * (1.0 + 1e-14)), "{what}: the cap holds to double precision");
        assert!(wall_mode == 1 && walls || capped > 0 && capped < 400 && class.iter().filter(|c| **c == 1).count() > 50, "{what}: {capped} capped");
        for i in (0..o.x.len()).filter(|&i| o.removed[i]) { assert_eq!(single.shift[i], [0.0; 3]); }
    } } } }
}

/// The walls of a map: S and G enter the sums, and what the modes take away along G goes exactly, because it is taken away in double precision.
#[test]
fn host_kernel_source_takes_the_wall_map_as_in_double() {
    let mut o = oil(false);
    o.sums = (0..o.x.len()).map(|i| if o.x[i][1] > 2.0 * H { [0.0; 4] } else { let s = 0.45 * (1.0 - o.x[i][1] / (2.0 * H)).powi(2); [s, 0.1 * s / H * noise(i, 1), -s / H, 0.1 * s / H * noise(i, 2)] }).collect();
    for wall_mode in 0..4 { for &fused in builds() {
        let [double, single] = kernel(&o, Setting { wall_mode, ..SMALL }, fused);
        assert!(worst(&o, &double.shift, &single.shift) < CLOSE && double.class == single.class && double.shift != single.shift, "mode {wall_mode}: {:e}", worst(&o, &double.shift, &single.shift));
        let mut near = 0;
        for i in (0..o.x.len()).filter(|&i| !o.removed[i] && o.sums[i][0] > 0.0) {
            let (g, s) = (&o.sums[i][1..], single.shift[i]);
            let along = -(0..3).map(|k| s[k] * g[k]).sum::<f64>() / size([g[0], g[1], g[2]]);
            match wall_mode { 1 => assert_eq!(s, [0.0; 3]), 2 => assert!(along > -1e-14 * DP, "{i}: {along:e}"), 3 => assert!(along.abs() < 1e-14 * DP, "{i}: {along:e}"), _ => {} }
            near += 1;
        }
        assert!(near > 100);
    } }
}

/// Far from the origin single precision could not tell two particles apart: the differences are taken first, in double precision.
#[test]
fn host_kernel_source_takes_the_differences_of_places_in_double() {
    let (o, mut far) = (oil(true), oil(true));
    for x in far.x.iter_mut().chain(&mut far.walls) { for c in x { *c += 1000.0; } }
    for pair in [kernel(&o, SMALL, false), kernel(&far, SMALL, false)].map(|p| p.map(|p| p.shift)).windows(2) {
        for q in 0..2 { assert!(worst(&o, &pair[0][q], &pair[1][q]) < CLOSE, "{q}: {:e}", worst(&o, &pair[0][q], &pair[1][q])); }
    }
}

/// With `no_shift_at_walls` one wall particle decides whether there is a shift at all, and on a lattice it lies at exactly 2h: both precisions must decide alike there.
#[test]
fn host_kernel_source_asks_for_a_wall_within_reach_in_double() {
    for (off, held) in [(-1e-10, true), (1e-10, false)] {
        let mut o = oil(false);
        const I: usize = 36; // in the middle of the face towards -x: enough neighbours to have a shift
        o.walls = vec![[o.x[I][0] - 2.0 * H * (1.0 + off), o.x[I][1], o.x[I][2]]];
        for p in kernel(&o, Setting { wall_mode: 1, ..SMALL }, false) { assert_eq!(p.shift[I] == [0.0; 3], held, "{off:e}"); }
    }
}

/// On a lattice nothing pushes; at rest there is exactly no shift, in motion what rounding leaves.
#[test]
fn host_kernel_source_leaves_a_lattice_alone() {
    let mut o = oil(false);
    (o.x, o.rho) = ((0..512).map(|q| at(q / 64, q / 8 % 8, q % 8)).collect(), vec![RHO0; 512]);
    o.removed = vec![false; 512];
    let middle = |p: &Pass| (0..512).filter(|q| [q / 64, q / 8 % 8, q % 8].iter().all(|c| (3..5).contains(c))).map(|q| size(p.shift[q])).fold(0.0, f64::max);
    let [_, moving] = kernel(&o, SMALL, false);
    assert!(middle(&moving) < CLOSE * A * 30.0 * DT, "{:e}", middle(&moving));
    o.u = vec![[0.0; 3]; 512];
    for p in kernel(&o, SMALL, false) { assert!(p.shift.iter().flatten().all(|s| *s == 0.0)); }
}

// ---- the study

/// Arrays of a saved state: x, y, z, vx, vy, vz, rho and removed (docs of saved_state.rs), with its header.
fn saved(path: &str) -> (Value, Oil) {
    let b = std::fs::read(path).unwrap_or_else(|e| panic!("{path}: {e}"));
    particlesimulation::saved_state::SavedState::open(path.as_ref()).unwrap(); // checksum and format
    let word = |at: usize| u64::from_le_bytes(b[at..at + 8].try_into().unwrap()) as usize;
    let head: Value = serde_json::from_slice(&b[20..20 + word(12)]).unwrap();
    let (mut at, mut rows) = (20 + word(12), vec![]);
    while rows.len() < head["host_arrays"].as_u64().unwrap() as usize + 8 {
        let (bytes, n) = (u32::from_le_bytes(b[at..at + 4].try_into().unwrap()) as usize, word(at + 4));
        rows.push((bytes, &b[at + 12..at + 12 + bytes * n]));
        at += 12 + bytes * n;
    }
    let rows = &rows[rows.len() - 8..];
    let col = |k: usize| -> Vec<f64> { assert_eq!(rows[k].0, 8); rows[k].1.chunks_exact(8).map(|b| f64::from_le_bytes(b.try_into().unwrap())).collect() };
    let three = |k: usize| -> Vec<[f64; 3]> { let c = [col(k), col(k + 1), col(k + 2)]; (0..c[0].len()).map(|i| [c[0][i], c[1][i], c[2][i]]).collect() };
    assert_eq!(rows[7].0, 4);
    let removed = rows[7].1.chunks_exact(4).map(|b| b != [0; 4]).collect();
    (head, Oil { x: three(0), u: three(3), rho: col(6), removed, walls: vec![], sums: vec![], period_z: 0.0 })
}

/// S and G of every wall at every particle at time t, as `ps_wall_map_sums` adds them.
fn wall_sums(case: &SceneCase, d: &Derived, x: &[[f64; 3]], t: f64) -> Vec<[f64; 4]> {
    let (maps, bodies) = (build_maps(&case.wall_shapes().unwrap(), case.spacing_m, d.h_m).unwrap(), case.motions());
    let mut out = vec![[0.0; 4]; x.len()];
    for m in &maps {
        let (r, o) = if m.group == 0 { ([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], [0.0; 3]) } else { let b = &bodies[m.group as usize - 1]; (b.rotation_matrix(t), b.origin_m) };
        for (x, out) in x.iter().zip(&mut out) {
            let w = m.read(std::array::from_fn(|k| o[k] + (0..3).map(|j| r[j][k] * (x[j] - o[j])).sum::<f64>()));
            if w.l <= 0.0 { continue; }
            out[0] += w.s;
            for k in 0..3 { out[k + 1] += (0..3).map(|j| r[k][j] * w.g[j]).sum::<f64>(); }
        }
    }
    out
}

fn share(v: &mut [f64], q: f64) -> f64 { v.sort_by(f64::total_cmp); v[((v.len() - 1) as f64 * q) as usize] }

fn compare(name: &str, o: &Oil, c: Setting) -> Value {
    let live: Vec<usize> = (0..o.x.len()).filter(|&i| !o.removed[i]).collect();
    let mut rows = vec![];
    for &fused in builds() {
        let [a, b] = kernel(o, c, fused);
        let mut apart: Vec<f64> = live.iter().map(|&i| size(minus(a.shift[i], b.shift[i])) / c.dp).collect();
        let mut long: Vec<f64> = live.iter().map(|&i| size(a.shift[i]) / c.dp).collect();
        let moved: Vec<usize> = live.iter().copied().filter(|&i| size(a.shift[i]) > 0.0).collect();
        let of_shift = |least: f64| -> Vec<f64> { moved.iter().filter(|&&i| size(a.shift[i]) > least * c.dp).map(|&i| size(minus(a.shift[i], b.shift[i])) / size(a.shift[i])).collect() };
        let some = |mut v: Vec<f64>| if v.is_empty() { Value::Null } else { json!({"particles": v.len(), "median": share(&mut v, 0.5), "p99": share(&mut v, 0.99), "worst": share(&mut v, 1.0)}) };
        let changes = |of: &dyn Fn(u8, u8) -> bool| live.iter().filter(|&&i| of(a.class[i], b.class[i])).count();
        let kept = live.iter().filter(|&&i| a.class[i] == b.class[i]).map(|&i| size(minus(a.shift[i], b.shift[i])) / c.dp).fold(0.0, f64::max);
        let in_class: Vec<usize> = (0..3).map(|k| changes(&|p, _| p == k)).collect();
        rows.push(json!({"fused": fused, "shift_in_spacings": {"median": share(&mut long, 0.5), "worst": share(&mut long, 1.0)},
            "difference_in_spacings": {"median": share(&mut apart, 0.5), "p99": share(&mut apart, 0.99), "worst": share(&mut apart, 1.0), "worst_without_class_change": kept},
            "difference_of_the_shift": some(of_shift(0.0)), "difference_of_the_shift_above_1e-6_spacings": some(of_shift(1e-6)),
            "in_class": in_class, "class_changes": changes(&|p, q| p != q)}));
    }
    json!({"state": name, "liquid": live.len(), "spacing_m": c.dp, "step_s": c.dt, "fastest_m_s": live.iter().map(|&i| size(o.u[i])).fold(0.0, f64::max), "results": rows})
}

/// Single against double for every particle of saved states, before the projection at walls (which is the same double-precision pass for both). Prints one JSON line.
#[test]
#[ignore = "reads saved states from the data folder; run by hand, HOST_STUDY.md"]
fn host_study_for_the_record() {
    const DATA: &str = "/work/particlesimulation-data/validation";
    let mut out = vec![];
    for (name, path) in [("mixed oil, base_2mm at 3.0 s", format!("{DATA}/metrics/small_set/states/base_2mm_3s.bin")),
                         ("oil at rest, rest_4mm at 3.3 ms", format!("{DATA}/runs/M1-118/first_run/quick1/rest_4mm/states/record.state_0000000245.bin"))] {
        let (head, mut o) = saved(&path);
        let mut case = head["case"].clone();
        case["wcsph"]["end_time_s"] = json!(f64::from_bits(head["end_time_bits"].as_u64().unwrap()));
        let case: SceneCase = serde_json::from_value(case).unwrap();
        let d = case.derive().unwrap();
        let c = Setting { h: d.h_m, dp: case.spacing_m, mass: d.particle_mass_kg, dt: f64::from_bits(head["dt_bits"].as_u64().unwrap()), wall_mode: 0 };
        o.sums = wall_sums(&case, &d, &o.x, head["time_s"].as_f64().unwrap());
        out.push(compare(name, &o, c));
        if name.starts_with("oil at rest") {
            let x = case.initial_state().unwrap().fluid;
            let n = x.len();
            let mut o = Oil { sums: wall_sums(&case, &d, &x, 0.0), x, u: vec![[0.0; 3]; n], rho: vec![case.density_kg_m3; n], removed: vec![false; n], walls: vec![], period_z: 0.0 };
            out.push(compare("its start lattice, at rest", &o, c));
            o.u = vec![[0.1 * d.c0_m_s, 0.0, 0.0]; n];
            out.push(compare("its start lattice, every particle at a tenth of the speed of sound", &o, c));
        }
    }
    println!("STUDY {}", json!(out));
}

#[cfg(feature = "gpu")]
mod gpu {
    use super::*;
    use particlesimulation::neighbours::Domain;
    use particlesimulation::wall_map::WallShape;
    use particlesimulation::{scene, Gpu};

    fn solver(gpu: &Gpu, o: &Oil, more: Value) -> Solver {
        let none = std::iter::repeat_n(0, o.walls.len());
        let wg = WallGeometry { groups: none.collect(), normals: vec![[0.0, 1.0, 0.0]; o.walls.len()], depths: vec![0.5 * DP; o.walls.len()] };
        let d = Derived { h_m: H, support_m: 2.0 * H, c0_m_s: 1000.0, particle_mass_kg: M, wall_volume_m3: DP.powi(3), dt_s: DT, dt_acoustic_s: DT, dt_viscous_s: f64::INFINITY, dt_body_force_s: 1.0,
            steps: 1_000_000, depth_m: 0.03, pressure_scale_pa: 1.0, residual_velocity_threshold_m_s: 0.0 };
        let prm = with(more);
        let maps = if prm.exact_wall_map { build_maps(&[(0, floor())], DP, H).unwrap() } else { vec![] };
        let mut s = Solver::from_particles_with_maps(gpu, &o.x, &o.rho, &o.walls, &wg, Domain { min: [-0.02; 3], max: [0.04; 3] }, 0.0, &[], RHO0, d, prm, maps).unwrap();
        s.set_velocities(gpu, &o.u).unwrap();
        s
    }
    fn floor() -> WallShape { let inf = f64::INFINITY; WallShape::Outside { lo: [-inf, 0.0, -inf], hi: [inf; 3] } }
    /// `oil` without empty slots: a solver made from particles has none.
    fn full(walls: bool) -> Oil { let mut o = oil(walls); o.removed = vec![false; o.x.len()]; o }

    /// With wall particles and with a wall map, for every rule at walls: the card gives the host rule in double and, with the option, comes as close to it as the host does.
    #[test]
    fn gpu_single_precision_shift_is_close_to_the_rule_for_every_rule_at_walls() {
        let gpu = Gpu::new(0).unwrap();
        for (key, wall_mode) in [("none", 0), ("no_shift_at_walls", 1), ("shift_tangent_at_walls", 2), ("shift_wall_tangent_symmetric", 3)] { for map in [false, true] {
            if !map && wall_mode > 1 { continue; }
            let mut o = full(!map);
            if map { let m = build_maps(&[(0, floor())], DP, H).unwrap(); o.sums = o.x.iter().map(|x| { let w = m[0].read(*x); [w.s, w.g[0], w.g[1], w.g[2]] }).collect(); }
            let shift = |on: bool| {
                let mut more = json!({OPTION: on, "exact_wall_map": map, "speed_guard_fraction": 0.3});
                if wall_mode > 0 { more[key] = true.into(); }
                solver(&gpu, &o, more).shift_preview(&gpu).unwrap()
            };
            let (off, on, [host, _]) = (shift(false), shift(true), kernel(&o, Setting { wall_mode, ..SMALL }, false));
            assert!(worst(&o, &off, &host.shift) < 1e-10, "{key}, map {map}: without the option {:e}", worst(&o, &off, &host.shift));
            assert!(worst(&o, &on, &host.shift) < CLOSE, "{key}, map {map}: with the option {:e}", worst(&o, &on, &host.shift));
            assert!(on != off, "{key}, map {map}: the option must do something");
            assert!(on.iter().all(|s| size(*s) < CAP * (1.0 + 1e-14)));
        } }
    }

    /// The rule of the locked scheme at walls is a pass of its own, in double precision with the option too: nothing is left along the wall's normal.
    #[test]
    fn gpu_shift_of_the_locked_scheme_stays_along_the_wall_with_the_option() {
        let gpu = Gpu::new(0).unwrap();
        let o = full(false);
        let shift = |on: bool| solver(&gpu, &o, json!({OPTION: on, "exact_wall_map": true, "shift_wall_tangent_exact_normal": true, "speed_guard_fraction": 0.3})).shift_preview(&gpu).unwrap();
        let (off, on) = (shift(false), shift(true));
        assert!(on != off && worst(&o, &on, &off) < CLOSE, "{:e}", worst(&o, &on, &off));
        let near: Vec<_> = (0..o.x.len()).filter(|&i| o.x[i][1] < 1.5 * H).collect();
        assert!(near.len() > 50 && near.iter().all(|&i| on[i][1].abs() < 1e-13 * DP), "at the floor the shift has no part across it");
    }

    /// Case file to run record with the locked scheme and its wall maps: the run goes to its end with the option, and is not the one without it. The roller is slow beside
    /// the speed guard (0.45 of 1.5 m/s).
    #[test]
    fn gpu_scene_with_the_locked_scheme_runs_with_the_shift_in_single_precision() {
        let gpu = Gpu::new(0).unwrap();
        let locked: Value = serde_json::from_str(include_str!("../../../validation/runs/M1-035/SCHEME.json")).unwrap();
        let run = |on: bool| {
            let mut c = json!({"scene": {"housing": {"size_m": [0.08, 0.06, 0.04]}, "bodies": [{"label": "roller", "shape": {"cylinder": {"centre_m": [0.04, 0.03, 0.02], "radius_m": 0.015, "length_m": 0.02}}, "omega_rad_s": 30.0, "ramp_s": 0.0}],
                "fill_height_m": 0.03, "spacing_m": 0.002, "density_kg_m3": 885.0, "sound_speed_m_s": 15.0, "clearance_spacings": 0.49, "max_particles": 100000, "sample_every_steps": 20,
                "wcsph": {"end_time_s": 0.01, "viscosity_pa_s": 0.1, "damping_time_s": 0.0, "max_neighbours": 256}}});
            c["scene"]["wcsph"].as_object_mut().unwrap().extend(locked.as_object().unwrap().clone());
            if on { c["scene"]["wcsph"][OPTION] = true.into(); }
            let CaseFile::Scene(c) = CaseFile::parse(&c.to_string()).unwrap() else { panic!("scene") };
            scene::run(&gpu, &c, 0, None).unwrap().0
        };
        let (on, off) = (run(true), run(false));
        assert_ne!(on["history"], off["history"]);
        assert!(on["history"].as_array().unwrap().len() == off["history"].as_array().unwrap().len() && on["steps"] == off["steps"], "both whole");
    }
}
