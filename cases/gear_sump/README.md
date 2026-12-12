# Simplified gear in a sump (M1-003)

`gear_sump.json`: one spur gear generated in code (no CAD): tip radius 25 mm, root radius 20 mm,
12 straight-sided teeth 5 mm wide, face width 10 mm, axis along z through (40.5, 35.5) mm at the
mid-plane z = 10 mm. It turns at ω = 25 rad/s (tip speed 0.625 m/s) about +z after a 0.05 s linear
ramp. The stationary housing is a closed box, 81 × 70 × 20 mm inside. Gravity is 9.81 m/s² along −y.
The gear tip clears the floor by 10.5 mm.

Liquid: oil-like, ρ = 900 kg/m³, μ = 0.09 Pa·s (ν = 1e-4 m²/s), c0 = 12 m/s (≥ 10 × max(√(2·g·fill), ω·R_tip)).
Spacing 1 mm (5 particles across a tooth), h = 1.5 dp, 3 wall layers. Liquid lattice points inside the gear,
or closer than 0.5 dp to the gear or housing surface, are left empty. The run fill is 27 mm (gear
immersed 16.5 mm = 0.66 R_tip). `report_fill_heights_m` adds 19 mm (8.5 mm = 0.34 R_tip) for `--init-only`.

Solver block: central (Monaghan) viscosity, mirror no-slip ghost velocity, and the wall-acceleration
pressure term on, because ω²·R_tip/g = 1.59. The reasons are in validation/runs/M1-003/NOTES.md.

Prerequisites and the shortest run are in the [top-level README](../../README.md). The commands below write over the committed records
in `validation/runs/`; give another output path to keep them. Set `CUDA_VISIBLE_DEVICES` to a GPU on your machine (0 if it has one).

```sh
cargo build --release
# Initial state only (host, no device): realised and nominal mass and the geometry check at each report fill height
target/release/particlesimulation run cases/gear_sump/gear_sump.json --init-only --out validation/runs/M1-003/init_only_record.json
# Full GPU run (0.32 s simulated, 1.07 revolutions at full speed after the ramp); frames for the snapshots
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=2 target/release/particlesimulation run cases/gear_sump/gear_sump.json --out validation/runs/M1-003/run_record.json --frames /tmp/gear_frames
python3 -I validation/runs/M1-003/render_frames.py /tmp/gear_frames validation/runs/M1-003
```

`--fill-height <m>` overrides `fill_height_m` (and the report list), `--end-time <s>` overrides `wcsph.end_time_s`.
The command exits non-zero, after writing the record, if a fluid particle is inside a solid initially, or at the end if one is non-finite, inside the housing solid or more than 1 dp inside the gear (shallower gear penetrations are counted in the record)
or a fluid particle became non-finite. Neighbour overflow and |u| > 0.1·c0 stop the run with an error.

## Collector and fill-height comparison (M1-004)

`gear_sump_collector.json` is `gear_sump.json` plus a `"collector"` block, `"start_angle_rad": 0.0`, `end_time_s` = 0.6027 s and
c0 = 15 m/s (at 12 m/s the 19 mm run stopped on |u| > 0.1·c0; see validation/runs/M1-004/NOTES.md).
`gear_sump.json` itself is unchanged, so the M1-003 commands above still reproduce the M1-003 records.

- Opening: the rectangle y = 45 mm, 63.5 mm ≤ x ≤ 80.5 mm, 0 ≤ z ≤ 20 mm (full housing depth), collection direction +y. It sits
  on the rising side (the gear turns about +z, so its teeth move up at x > 40.5 mm), outside the tip circle (x ≤ 62.7 mm at y = 45 mm)
  and 18 mm above the 27 mm fill.
- Capture: a fluid particle whose step segment crosses the plane upward with the crossing point inside the rectangle. It is removed
  once: it is flagged, parked outside the neighbour grid and no longer advanced.
- Window: settling 0.10 s (0.05 s ramp, then 0.05 s at full ω), observation 0.10–0.6027 s = 2.0 revolutions at full ω.
  Before the window the collector is inactive: crossings then are neither removed nor counted.
- CSV `t_s,captured_count,captured_mass_kg`: a row at the window start, then one every 5 ms, and one at the end (102 rows).
- Mass balance: remaining + captured − initial must be 0 particles exactly and within 1e-12 kg.
- `gear_sump_collector_dry.json` is the dry control: the same case with ω = 0 (the gear does not turn). The liquid stays 18 mm below
  the opening, so capture must be exactly 0.
- `start_angle_rad` (default 0, tooth 0 along +x) turns the generated gear before the fill.

```sh
cargo build --release
# Dry control (expects 0 captured); CSV defaults to the --out path with .csv when --csv is omitted
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=2 target/release/particlesimulation run cases/gear_sump/gear_sump_collector_dry.json --out validation/runs/M1-004/dry_control/run_record.json --csv validation/runs/M1-004/dry_control/collected.csv
# Fill pair 19 mm and 27 mm, only the fill changed: run records, curves and comparison.json in --out-dir; frames per fill
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=2 target/release/particlesimulation run cases/gear_sump/gear_sump_collector.json --fill-pair 0.019 0.027 --out-dir validation/runs/M1-004/fill_pair --frames /tmp/collector_frames
python3 -I validation/runs/M1-004/render.py frames /tmp/collector_frames/fill27 validation/runs/M1-004/frames_fill27 cases/gear_sump/gear_sump_collector.json
python3 -I validation/runs/M1-004/render.py curves validation/runs/M1-004/curves.png validation/runs/M1-004/fill_pair/collected_fill19.csv "fill 19 mm" validation/runs/M1-004/fill_pair/collected_fill27.csv "fill 27 mm"
```

A single exercised run is `run cases/gear_sump/gear_sump_collector.json --out <record.json> [--csv <curve.csv>] [--fill-height <m>]`.
The run exits non-zero after writing its record if the M1-003 end checks fail, if the mass balance fails, or if the collector's
counter and its removal flags disagree.

## Third spacing (M1-006)

`gear_sump_collector_dp05.json` is `gear_sump_collector_dp075.json` with `spacing_m` = 0.0005 and `max_particles` = 600 000 (the 27 mm fill needs 591 172).
`gear_sump_collector_dp05_c165.json` also sets c0 = 16.5 m/s: at 15 m/s the 0.5 mm 27 mm run tripped |u| > 0.1·c0. Commands and results are in validation/runs/M1-006/NOTES.md.

## Long runs for a steady capture rate (M1-009)

`gear_sump_long_dp1.json` and `gear_sump_long_dp075.json` are the collector case at 1 mm and 0.75 mm, run for 24 revolutions after the collector opens
(`end_time_s` = 6.131858). They differ only in `spacing_m`. c0 = 20 m/s for both fills, `precision` = `f32`, `guard_interval_steps` = 50, and the CSV has 60 rows per revolution.
The fill comes from `--fill-height`.

```sh
CUDA_DEVICE_ORDER=PCI_BUS_ID target/release/particlesimulation run cases/gear_sump/gear_sump_long_dp1.json --fill-height 0.027 --out <record.json> --csv <curve.csv>
```

- **There is no resupply.** The collector drains the sump, so the capture rate falls with the liquid left. Do not read a steady rate from this case.
- **The run exits 1 after writing its record.** Over 24 revolutions some liquid settles inside the housing side walls, less than one spacing deep, and the end check rejects that.
- **Cost grows with captured liquid.** The 1 mm 27 mm run takes about three times as long as the 19 mm run on an RTX 3090.

Rules, results and limits: validation/runs/M1-009/PROTOCOL.md and NOTES.md.
