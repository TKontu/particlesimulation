# Rotating-cylinder Couette (M1-002, validation V-COU)

`couette.json`: inner cylinder R1 = 10 mm rotating at ω = 1 rad/s (linear spin-up over 0.02 s) inside
a stationary outer cylinder R2 = 20 mm, axis z, periodic over 6 mm (12 layers), gravity off.
Spacing 0.5 mm: 20 particle rings across the gap, 45 240 fluid + 13 572 wall particles. ρ0 = 1000 kg/m³,
μ = 1 Pa·s, Re = ω·R1·(R2−R1)/ν = 0.1. c0 = 0.5 m/s (wall speed 0.01 m/s = 0.02 c0).

Stated before the run: steady state is averaged over t ∈ [0.2, 0.3] s (the viscous time (R2−R1)²/ν is
0.1 s; the slowest mode decays with (R2−R1)²/(π²ν) ≈ 0.01 s). u_θ is compared at r = 12…18 mm
(7 radii, each ≥ 2h = 1.5 mm from both walls). Tolerance: 3% of ω·R1 per radius, and 3% for the inner
torque per unit length against 4π·μ·ω·R1²·R2²/(R2²−R1²).

Solver choices in the `wcsph` block (record in the run record): `viscosity_form: monaghan_central`,
`wall_velocity: extrapolated`, `viscous_cfl: 0.05`, Riemann dissipation β = 1 (limiter off). The
reasons are in validation/runs/M1-002/NOTES.md.

Prerequisites and the shortest run are in the [top-level README](../../README.md). The command below writes over the committed record
in `validation/runs/`; give another `--out` path to keep it. Set `CUDA_VISIBLE_DEVICES` to a GPU on your machine (0 if it has one).

```sh
cargo build --release
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=2 target/release/particlesimulation run cases/couette/couette.json --out validation/runs/M1-002/run_record.json
```

`--end-time`, `--average-from` and `--spacing` override `wcsph.end_time_s`, `average_from_s` and `spacing_m`.
The command exits non-zero, after writing the record, when an acceptance check fails.

## `film_roll.json`, `film_thin.json` (M1-118)

A thin film of oil on the outside of a turning cylinder, 0.5 mm and 4 mm spacing: the block `film` takes the place of the outer cylinder,
and gravity acts across the axis. LLM-built, not expert-reviewed. Reference, limits and definitions: [CASES.md](../../validation/metrics/small_set/CASES.md),
sections 9 and 10. How to run them: [README.md](../../validation/metrics/small_set/README.md#thin-film-on-a-turning-wall).
