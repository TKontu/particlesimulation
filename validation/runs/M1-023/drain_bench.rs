//! M1-023 timing (not production code): `DevicePool::drain_and_ledger` (drain, stack push, count, ledger) on a bare pool.
//! Uses only API that exists in both revisions, so the same file is built against 937c83d and the head.
//! Run: copy to crates/particlesimulation/examples/ and `cargo run --release --features gpu --example drain_bench`.
//! One call per fresh pool; the time is launch to stream synchronised. Prints one JSON line per case.
use particlesimulation::neighbours::Domain;
use particlesimulation::pool::{DevicePool, Outlet, Parking, PoolLayout};
use particlesimulation::Gpu;

fn main() {
    let gpu = Gpu::new(0).unwrap();
    let s = &gpu.stream;
    let half = 1.0e3;
    let o = Outlet { centre_m: [0.0; 3], normal: [0.0, 0.0, -1.0], axis_u: [1.0, 0.0, 0.0], half_extents_m: [1.0, 1.0], hole_depth_m: 0.0, capture_half_extents_m: Some([half, half]) };
    let bounds = Domain { min: [-half; 3], max: [half; 3] };
    for cap in [18_000u32, 1_000_000, 10_000_000] {
        let layout = PoolLayout::new(cap, cap).unwrap();
        for drained in [0, 2, cap / 100, cap] {
            let stride = if drained == 0 { 1 } else { cap / drained };
            let hit = |i: u32| drained > 0 && i % stride == 0 && i / stride < drained;
            let hz: Vec<f64> = (0..cap).map(|i| if hit(i) { -0.5 } else { 5.0 }).collect();
            let hw: Vec<f64> = (0..cap).map(|i| if hit(i) { -1.0 } else { 0.0 }).collect();
            let zeros = vec![0.0f64; cap as usize];
            let mut ms = vec![];
            for _ in 0..21 {
                let mut pool = DevicePool::new(&gpu, &layout, cap, Parking::new(&bounds, 1.0), bounds, 1.0, 1000.0, &[], std::slice::from_ref(&o), &[]).unwrap();
                let up = |v: &[f64]| s.clone_htod(v).unwrap();
                let (mut x, mut y, mut z, mut vx, mut vy, mut vz) = (up(&zeros), up(&zeros), up(&hz), up(&zeros), up(&zeros), up(&hw));
                let mut removed = s.clone_htod(&layout.removed).unwrap();
                s.synchronize().unwrap();
                let t = std::time::Instant::now();
                pool.drain_and_ledger(&gpu, 1.0, &mut x, &mut y, &mut z, &mut vx, &mut vy, &mut vz, &mut removed, None).unwrap();
                s.synchronize().unwrap();
                ms.push(t.elapsed().as_secs_f64() * 1e3);
                assert_eq!(pool.ledger(&gpu, None).unwrap().drained, drained as u64);
            }
            ms.sort_by(f64::total_cmp);
            println!("{{\"slots\": {cap}, \"drained\": {drained}, \"median_ms\": {:.4}, \"min_ms\": {:.4}, \"max_ms\": {:.4}, \"repeats\": {}}}", ms[10], ms[0], ms[20], ms.len());
        }
    }
}
