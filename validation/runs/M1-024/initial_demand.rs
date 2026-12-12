//! M1-024 diagnostic (not production code): neighbour-list entries the initial build needs in every bundled case, on
//! the host, without a device. Counts as the solver builds them: full lists for fluid, fluid-only lists for walls.
//! Run from the repository root: copy to crates/particlesimulation/examples/ and
//! `cargo run --release --example initial_demand > validation/runs/M1-024/initial_demand.json`.
use particlesimulation::{case::CaseFile, expected_positions, wcsph::{wall_positions, WcsphParams}};
use std::collections::HashMap;

/// (entries needed, longest list). `n_all`: particles or slots the pool is sized for.
fn demand(fluid: &[[f64; 3]], walls: &[[f64; 3]], h: f64, period_z: f64) -> (u64, usize) {
    let all: Vec<[f64; 3]> = fluid.iter().chain(walls).copied().collect();
    let edge = h * (1.0 + 1e-6); // padded as in neighbours.rs: rounding must not put a pair at r = h two cells apart
    let nz = if period_z > 0.0 { (period_z / edge).floor() as i64 } else { 0 };
    let z0 = all.iter().map(|p| p[2]).fold(f64::INFINITY, f64::min);
    let cz = if nz > 0 { period_z / nz as f64 } else { edge };
    let key = |p: &[f64; 3]| {
        let z = ((p[2] - z0) / cz).floor() as i64;
        [(p[0] / edge).floor() as i64, (p[1] / edge).floor() as i64, if nz > 0 { z.rem_euclid(nz) } else { z }]
    };
    let mut cells: HashMap<[i64; 3], Vec<u32>> = HashMap::new();
    for (i, p) in all.iter().enumerate() { cells.entry(key(p)).or_default().push(i as u32); }
    let (mut total, mut longest) = (0u64, 0usize);
    for (i, p) in all.iter().enumerate() {
        let c = key(p);
        let mut n = 0usize;
        for k in 0..27i64 {
            let mut q = [c[0] + k % 3 - 1, c[1] + k / 3 % 3 - 1, c[2] + k / 9 - 1];
            if nz > 0 { q[2] = q[2].rem_euclid(nz); }
            for &j in cells.get(&q).map_or(&[][..], |v| v) {
                let j = j as usize;
                if j == i || (i >= fluid.len() && j >= fluid.len()) { continue; }
                let mut d: [f64; 3] = std::array::from_fn(|a| all[j][a] - p[a]);
                if nz > 0 { d[2] -= period_z * (d[2] / period_z).round_ties_even(); }
                if (d[0] * d[0] + d[1] * d[1]) + d[2] * d[2] <= h * h { n += 1; }
            }
        }
        total += n as u64;
        longest = longest.max(n);
    }
    (total, longest)
}

fn main() {
    let mut files: Vec<_> = std::fs::read_dir("cases").unwrap().flat_map(|d| std::fs::read_dir(d.unwrap().path()).unwrap())
        .map(|f| f.unwrap().path()).filter(|p| p.extension().is_some_and(|e| e == "json")).collect();
    files.sort();
    let mut rows = vec![];
    for f in files {
        let name = f.display().to_string();
        let mut row = |label: String, prm: &WcsphParams, h: f64, fluid: &[[f64; 3]], walls: &[[f64; 3]], pz: f64, slots: usize| {
            let (e, longest) = demand(fluid, walls, h, pz);
            let n = slots + walls.len();
            rows.push(serde_json::json!({"case": label, "h_ratio": prm.h_ratio, "max_neighbours": prm.max_neighbours, "fluid": fluid.len(), "walls": walls.len(),
                "sized_for": n, "initial_demand": e, "per_particle": e as f64 / n as f64, "longest_list": longest, "share_of_128": e as f64 / (128 * n) as f64}));
            eprintln!("{}", rows.last().unwrap());
        };
        match CaseFile::parse(&std::fs::read_to_string(&f).unwrap()).unwrap() {
            CaseFile::DamBreak(c) => { let s = c.initial_state().unwrap(); row(name, &c.wcsph, c.derive().unwrap().support_m, &s.fluid, &s.walls, s.period_z_m, s.fluid.len()) }
            CaseFile::TankDrain(c) => { let s = c.initial_state().unwrap(); row(name, &c.wcsph, c.derive().unwrap().support_m, &s.fluid, &s.walls, 0.0, c.pool_capacity as usize) }
            CaseFile::Couette(c) => { let s = c.geometry().unwrap(); row(name, &c.wcsph, c.derive().unwrap().support_m, &s.fluid, &s.walls, s.length_z_m, s.fluid.len()) }
            CaseFile::Scene(c) => { let s = c.initial_state().unwrap(); row(name, &c.wcsph, c.derive().unwrap().support_m, &s.fluid, &s.walls, 0.0, s.fluid.len()) }
            CaseFile::GearSump(c) => {
                let mut fills = c.report_fill_heights_m.clone();
                if !fills.contains(&c.fill_height_m) { fills.push(c.fill_height_m); }
                for fill in fills {
                    let s = c.initial_state(fill).unwrap();
                    row(format!("{name} @ fill {fill} m"), &c.wcsph, c.derive(fill).unwrap().support_m, &s.fluid, &s.walls, 0.0, s.fluid.len());
                }
            }
            CaseFile::Tank(c) => {
                let Some(prm) = c.wcsph.clone() else { eprintln!("{name}: no wcsph block, no solver lists"); continue };
                let fluid = expected_positions(&c.plan().unwrap(), c.spacing_m);
                row(name, &prm, 2.0 * prm.h_ratio * c.spacing_m, &fluid, &wall_positions(&c, prm.wall_layers), 0.0, fluid.len())
            }
        }
    }
    println!("{}", serde_json::to_string_pretty(&rows).unwrap());
}
