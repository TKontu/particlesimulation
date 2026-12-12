# Hydrostatic tank, 40 particles over the depth (M1-001)

`tank_h40.json`: 0.05 m x 0.05 m base, 0.12 m tank height, H = 0.1 m fill, 0.0025 m spacing
(20 x 20 x 40 = 16 000 fluid particles, 0.25 kg), 1000 kg/m³, plus a `wcsph` block with the solver
and run controls (all keys optional; defaults in `crates/particlesimulation/src/wcsph.rs`).

Why a new case: the bundled `cases/tank/tank.json` has 2 particles over its depth, too few to sample
a pressure profile. This case gives 40, and its sample points are 10 spacings from every side wall.

Acceptance, stated before the run (planner default, not changed): at `end_time_s` the pressure at
depths 0.25H, 0.5H and 0.75H (centre column, Shepard interpolation) is within 2% of ρ0·g·d, and
max |u| ≤ 0.01·sqrt(g·H) = 9.90e-3 m/s.

Prerequisites and the shortest run are in the [top-level README](../../README.md). The command below writes over the committed record
in `validation/runs/`; give another `--out` path to keep it. Set `CUDA_VISIBLE_DEVICES` to a GPU on your machine (0 if it has one).

```sh
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=1 cargo run --release -p particlesimulation -- run cases/hydrostatic/tank_h40.json --out validation/runs/M1-001/run_record.json
```
