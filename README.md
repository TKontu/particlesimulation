# particlesimulation

A GPU particle (SPH) simulator for viscous liquids around moving rigid parts, run from the command line. The bundled
example is a gear turning in an oil sump. It shows how the oil mass reaching a collector changes with the fill height.

Results are simulation baselines. They have not been compared with measurements, and the collector result still changes
with particle spacing, so do not use it as a design figure.

## Prerequisites

- Linux x86-64 with `git` and a C++ compiler (`g++`; tested with 13.3).
- Rust and Cargo 1.88 or newer (tested with 1.100.1). The first build downloads crates, so it needs network access.
- CUDA toolkit (tested with 12.8). `nvcc` must be on `PATH`, or set `NVCC` to its full path. If the build cannot find
  `libcudart_static.a`, set `CUDA_LIB_DIR` to the directory that holds it. The toolkit is needed even for host-only tests.
- To run a simulation: an NVIDIA GPU of the Ampere generation (RTX 30 series, RTX A2000) or newer, and a driver that
  supports CUDA 12.8 (tested with 595.112.07). The example uses about 130 MiB of device memory.

## Build and check

```sh
git clone https://github.com/TKontu/particlesimulation.git
cd particlesimulation
cargo build --release
# Initial state only, no GPU needed: expect 29000 fluid particles at 0.019 m and 38248 at 0.027 m
target/release/particlesimulation run cases/gear_sump/gear_sump.json --init-only --out out/init_only.json
```

## Run the fill-height comparison

This runs the same case with 19 mm and 27 mm of oil. It took 13 minutes on an RTX A2000.

```sh
target/release/particlesimulation run cases/gear_sump/gear_sump_collector.json --fill-pair 0.019 0.027 --out-dir out/fill_pair
```

With more than one GPU, add `--device N`, or set `CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=N` to number them as
`nvidia-smi` does.

`out/fill_pair/` then holds a run record (JSON) and a collected-mass curve (CSV) for each fill, and `comparison.json` with the
difference. Expected result at the default settings:

| fill | fluid particles | captured particles | captured mass |
| --- | --- | --- | --- |
| 19 mm | 29 000 | 242 | 2.178e-4 kg |
| 27 mm | 38 248 | 4 486 | 4.0374e-3 kg |

The command exits with an error if the liquid left plus the liquid captured does not equal the initial liquid.

## Save a long run and go on later

Only for cases with a `scene` block. A saved state lies beside the run record; the last two are kept.

```sh
# Save every 0.05 s of simulated time
target/release/particlesimulation run cases/splash_collector/splash_collector.json --out out/splash.json --save-every 0.05
# After a stop, or to go on to a later end: name the newest state file
target/release/particlesimulation run cases/splash_collector/splash_collector.json --out out/splash.json --save-every 0.05 --resume out/splash.state_NNNNNNNNNN.bin --end-time 0.8
```

On the same card a resumed run gives the same numbers as one that was never stopped. It needs the same case, options and code
revision; only the end time may be later. `--allow-other-revision` lifts the check of the revision, and the record names both.
With `--frames`, use a new folder when you change the end time: the frames are written at quarters of the whole run.

## More

- [The gear-sump case](cases/gear_sump/README.md): geometry, collector definition, plots and other runs. Plotting needs Python 3 with matplotlib.
- [The tank case](cases/tank/README.md): command-line options and tests.
- [Fresh-checkout run](validation/runs/M1-008/NOTES.md): how the steps above were tested.
- [Roadmap](todo.md) and [architecture](architecture.md).
