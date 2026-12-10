# Tank fill case (M0-001)

`tank.json`: 0.04 m x 0.04 m base, 0.04 m tank height, 0.02 m fill, 0.01 m spacing,
1000 kg/m³ density, allocation limit `max_particles` (checked before any device allocation).
Expected: 32 cell-centred particles, 0.032 kg.

## First run

Requires Rust/Cargo, CUDA toolkit (`nvcc` on PATH, or set `NVCC`; tested with 12.8) and an NVIDIA GPU.
The build compiles `kernels/tank_fill.cu` to PTX with nvcc (`build.rs`); cudarc's driver API loads and launches it.

```sh
cargo run --release -p particlesimulation -- run cases/tank/tank.json --out validation/runs/M0-001/run_record.json
```

Omit `--out` to print the JSON run record to stdout; `--device N` selects a CUDA ordinal (default 0).
The record holds the case inputs, lattice, particle count, initial mass, device name and code revision
(`-dirty` suffix if tracked files were modified at build time).

Tests (GPU tests in `crates/particlesimulation/tests/gpu_fill.rs` need CUDA device 0):

```sh
cargo test --workspace
```
