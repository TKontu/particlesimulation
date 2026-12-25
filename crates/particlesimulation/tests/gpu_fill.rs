//! GPU tests: need a CUDA device; built only with `--features gpu` (see README). Ordinal 0 is the
//! first device visible under CUDA_VISIBLE_DEVICES.
#![cfg(feature = "gpu")]
use particlesimulation::*;

fn reference() -> TankCase {
    serde_json::from_str(include_str!("../../../cases/tank/tank.json")).unwrap()
}

fn assert_same_set(mut got: Vec<[f64; 3]>, mut want: Vec<[f64; 3]>) {
    let key = |p: &[f64; 3]| (p[2], p[1], p[0]);
    got.sort_by(|a, b| key(a).partial_cmp(&key(b)).unwrap());
    want.sort_by(|a, b| key(a).partial_cmp(&key(b)).unwrap());
    assert_eq!(got.len(), want.len());
    for (g, w) in got.iter().zip(&want) {
        for d in 0..3 {
            assert!((g[d] - w[d]).abs() < 1e-12, "got {g:?} want {w:?}");
        }
    }
}

#[test]
fn gpu_reference_tank_positions() {
    let c = reference();
    let plan = c.plan().unwrap();
    assert_eq!(plan.count, 32);
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.fill(&plan, c.spacing_m).unwrap();
    let got = gpu.read_back(&dev).unwrap();
    assert_same_set(got, expected_positions(&plan, c.spacing_m));
}

#[test]
fn gpu_zero_fill() {
    let c = TankCase { fill_height_m: 0.0, ..reference() };
    let plan = c.plan().unwrap();
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.fill(&plan, c.spacing_m).unwrap();
    assert_eq!(dev.count, 0);
    assert!(gpu.read_back(&dev).unwrap().is_empty());
}

#[test]
fn gpu_multi_block_partial_tail_visits_every_cell_once() {
    // 13 x 11 x 7 = 1001 particles: 3 full blocks of 256 + a 233-thread tail.
    let s = 0.001;
    let c = TankCase {
        tank_length_x_m: 13.0 * s,
        tank_width_y_m: 11.0 * s,
        tank_height_m: 10.0 * s,
        fill_height_m: 7.0 * s,
        spacing_m: s,
        density_kg_m3: 1000.0,
        max_particles: 10_000,
        wcsph: None,
    };
    let plan = c.plan().unwrap();
    assert_eq!(plan.count, 1001);
    assert!(plan.count > BLOCK_SIZE && !plan.count.is_multiple_of(BLOCK_SIZE));
    let gpu = Gpu::new(0).unwrap();
    let dev = gpu.fill(&plan, s).unwrap();
    let got = gpu.read_back(&dev).unwrap();
    // Every cell exactly once: map each position back to its integer cell index.
    let mut seen = vec![0u32; plan.count as usize];
    for p in &got {
        let i = (p[0] / s - 0.5).round() as u32;
        let j = (p[1] / s - 0.5).round() as u32;
        let k = (p[2] / s - 0.5).round() as u32;
        assert!(i < plan.nx && j < plan.ny && k < plan.nz, "out of range {p:?}");
        seen[(i + plan.nx * (j + plan.ny * k)) as usize] += 1;
    }
    assert!(seen.iter().all(|&n| n == 1));
    assert_same_set(got, expected_positions(&plan, s));
}
