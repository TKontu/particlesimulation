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
