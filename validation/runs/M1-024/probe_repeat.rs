//! M1-024 diagnostic (not production code): why can a probe maximum differ between the two list layouts when the probe
//! CSV and the frames are byte-identical? Steps the dam break on both layouts, checks that the states are bitwise
//! equal, then reads one frozen state 500 times from each. Gauges sit on the wet wall x = 0, at the case's heights.
//! Run: copy to crates/particlesimulation/examples/, build with `cargo build --release --example probe_repeat`, run the
//! binary from the repository root under a gq lease.
use particlesimulation::{case::CaseFile, dam_break::{build_solver, DeviceProbes}, Gpu};
use std::collections::BTreeMap;

fn main() {
    assert!(std::env::var("CUDA_VISIBLE_DEVICES").is_ok_and(|v| !v.is_empty()), "run under a gq lease");
    let text = std::fs::read_to_string("cases/dam_break/lobovsky_h300_limiter_delta_shift_pairnn_tc0.json").unwrap();
    let CaseFile::DamBreak(case) = CaseFile::parse(&text).unwrap() else { panic!("dam break") };
    let gpu = Gpu::new(0).unwrap();
    let mut probes = case.probes.clone();
    for p in &mut probes { p.x_m = 0.0; }
    let mut runs: Vec<_> = [("stored", Some(0)), ("default", None)].into_iter().map(|(n, k)| {
        let mut c = case.clone();
        c.wcsph.neighbour_pool_entries = k;
        (n, build_solver(&gpu, &c).unwrap().0, DeviceProbes::new(&gpu, &probes).unwrap())
    }).collect();
    for k in 1..=2000 {
        for r in &mut runs { r.1.step(&gpu).unwrap(); }
        if k % 500 == 0 {
            let s: Vec<_> = runs.iter().map(|r| r.1.snapshot(&gpu).unwrap()).collect();
            let bits = |i: usize| -> Vec<u64> { s[i].pos.iter().chain(&s[i].vel).flatten().chain(&s[i].rho).map(|v| v.to_bits()).collect() };
            println!("step {k}: positions, velocities and densities bitwise equal: {}", bits(0) == bits(1));
        }
    }
    let mut seen = vec![vec![BTreeMap::<u64, u32>::new(); probes.len()]; 2];
    for _ in 0..500 { for (i, r) in runs.iter_mut().enumerate() {
        let x = r.2.read(&gpu, &r.1, case.density_kg_m3, case.front_band_m).unwrap();
        for (g, p) in x.pressure_pa.iter().enumerate() { *seen[i][g].entry(p.unwrap().to_bits()).or_default() += 1; }
    } }
    for (g, p) in probes.iter().enumerate() { for (i, r) in runs.iter().enumerate() {
        let v: Vec<f64> = seen[i][g].keys().map(|b| f64::from_bits(*b)).collect();
        let (lo, hi) = (v.iter().copied().fold(f64::INFINITY, f64::min), v.iter().copied().fold(f64::NEG_INFINITY, f64::max));
        println!("{} {:8}: {} distinct values in 500 reads of one state, {lo:e} to {hi:e} Pa, relative spread {:.2e}", p.name, r.0, v.len(), (hi - lo) / hi.abs());
    } }
}
