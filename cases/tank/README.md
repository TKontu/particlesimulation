# Tank fill case (M0-001, neighbours M0-002)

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

`run` also builds fixed-radius GPU neighbour lists on the same device-resident positions (M0-002):
`--radius <m>` (default `2 * spacing_m`), `--max-neighbours <n>` (default 128; exceeding it is an
error, never a silent truncation). Cutoff convention: `j != i` and `r^2 <= h^2` in f64 without FMA.
Up to 20 000 particles the record carries an exhaustive host-oracle comparison and the command fails
on any mismatch. On a shared host, select the device by PCI bus order:

```sh
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=1 cargo run --release -p particlesimulation -- run cases/tank/tank.json --out validation/runs/M0-002/run_record.json
```

`run` advances the liquid with the WCSPH solver (M1-001) when the case has a `"wcsph"` block or
`--advance` is given: `--end-time <s>` (settled time), `--damping-time <s>` (velocity relaxation
time, 0 = off) and `--no-damping`. Every step rebuilds the neighbour lists on the same device buffers.
The record (schema v2) adds pressure samples against ρ0·g·d, the residual velocity against its
threshold, initial and final count and mass, steps, simulated and wall time and peak device memory.
The command exits non-zero when acceptance is not met, after it has written the record. See
`cases/hydrostatic/README.md`.

Tests. Host-only (no GPU needed), then GPU tests (`tests/gpu_*.rs`, behind the `gpu` feature; ordinal 0 is
the first visible device):

```sh
cargo test --workspace
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=1 cargo test --workspace --features gpu
```

The build always needs the CUDA toolkit (nvcc, CUB headers, `libcudart_static.a`; set `CUDA_LIB_DIR` if
it is not found next to nvcc), even for host-only tests.
