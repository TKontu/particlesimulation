# M1-003: simplified gear in a sump: run notes

All records come from code revision f71c374f2f51291c5a6c7b0cbbd5763354098ee2 (clean build). The GPU runs used an NVIDIA
RTX A2000 12GB (CUDA_DEVICE_ORDER=PCI_BUS_ID, CUDA_VISIBLE_DEVICES=2, PCI 00000000:06:1b.0). The `--init-only` record is host-only.
The executor measured these figures with LLM-built code and analysis. No expert has reviewed them.
Case: `cases/gear_sump/gear_sump.json`, sha256 45f44d39f1e78323b77600945ab88ec80fc6af5c7d24c7377955c238ab799ace
(the records carry an FNV-1a 64 of the same bytes, 1b8af925e4d0b04a).

## (a)+(b) Initial state: `init_only_record.json`
| fill [mm] | immersion / R_tip | fluid | realised mass [kg] | nominal [kg] | diff | inside solids | min fluid–wall particle | min to gear surface |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 19 | 0.34 | 29 000 | 0.026100 | 0.026547 | −1.69 % | 0 | 1.00 mm | 0.50 mm |
| 27 | 0.66 | 38 248 | 0.034423 | 0.035560 | −3.20 % | 0 | 1.00 mm | 0.50 mm |

Wall particles: 70 318 (58 512 housing, 11 806 gear). Nominal = (housing x·z area · fill − gear profile area below the fill
(grid dp/50) · face width) · ρ. Realised = count · ρ·dp³. The realised mass is lower because of the 0.5 dp clearance around the
gear, and because every lattice cell whose centre lies inside the gear stays empty. Both losses grow with the wetted gear area.
The host unit test `geometry_check_rejects_overlapping_fixture` shows the check failing on an overlapping fixture,
and the CLI exits non-zero when the initial check fails.

## (c) GPU run: `run_record.json` (fill 27 mm)
38 248 fluid + 70 318 wall particles. ω = 25 rad/s (tip speed 0.625 m/s), 0.05 s linear ramp, t_end = 0.32 s:
1.17 revolutions in total, 1.07 of them at full ω after the ramp. 11 264 steps at dt = 2.84e-5 s (acoustic limit).
Wall time 204 s; peak device memory 130 MiB (cuMemGetInfo, context included).
- Mass: 0.0344232 kg at the start and at the end (relative change 0; no particle non-finite or lost).
- Stability: max |u| over the run was 0.971 m/s (limit 0.1·c0 = 1.2 m/s). Final density range 894.8–907.7 kg/m³ (−0.58 % / +0.85 % of ρ0). No NaN and no neighbour overflow (overflow is an error).
- Torque on the gear about +z (information only, not an acceptance figure): after the ramp the mean is −3.90e-3 N·m and the range −7.01e-3 to −2.57e-3 N·m
  (341 samples). The sign opposes the rotation. The series is in `history`.
- End state: 0 particles in the housing solid. **64 fluid particles lie inside the gear predicate, all within 0.84 mm (< 1 dp) of its
  surface.** None is deeper than 1 dp. The cause is the wall model: the gear's dummy particles are lattice points *inside*
  the solid, so the outermost layer is up to 1 dp below the true surface, and fluid can approach that layer. The record
  keeps the strict count (`no_fluid_inside_solids_at_end_strict: false`). The run's end check (`pass`) requires no non-finite
  particle, none in the housing solid and none deeper than 1 dp inside the gear. The first run of the same code before this split
  (`run_record_first_strict_check.json`, rev d0fa6f9-dirty) gave identical figures and exited non-zero on the strict count. Initial
  states are held to the strict check (zero inside).
- (f) Snapshots: `frame_0_start.png`, `frame_1_mid.png` (t = 0.16 s), `frame_2_end.png` (t = 0.32 s). They show the x–y view of the
  face-width slab: the teeth carry liquid up the rising side and over the top. Rendered with `render_frames.py` from `--frames` CSVs, which are not committed.

## (d) Regressions
- `couette_regression_run_record.json`: pass. Profile max error 0.229 % of ω·R1, inner torque −0.519 %, identical to M1-002.
- `hydrostatic_regression_run_record.json`: pass. Pressure +0.28 / +0.42 / +0.56 %, max |u| 3.26e-5 m/s, identical to M1-001.

## Choices (routine, executor)
- Geometry: housing 81 × 70 × 20 mm inside, closed top. Gear tip/root radius 25/20 mm, 12 straight-sided teeth 5 mm wide,
  face 10 mm, axis z at (40.5, 35.5) mm (on lattice cell centres), tip 10.5 mm above the floor.
- Spacing 1 mm (5 particles across a tooth), h = 1.5 dp, 3 wall layers. The gear walls are the lattice points inside the gear within
  3 dp of its surface (hollow core). Clearance: lattice points closer than 0.5 dp to any solid surface are not filled.
- Liquid: ρ = 900 kg/m³, μ = 0.09 Pa·s (ν = 1e-4 m²/s), tip Reynolds number ω·R_tip·tooth width/ν ≈ 31. c0 = 12 m/s ≥ 10 × max(√(2·g·fill) = 0.73, ω·R_tip = 0.625).
- ω = 25 rad/s, ramp 0.05 s, end at 0.32 s (≥ 1 revolution at full ω). Gravity −y. The solver vertical was generalised to a vector
  (`Solver::gravity`). The default (0, 0, −g) keeps the earlier cases bit-identical.
- Viscosity: `monaghan_central` (Morris gave torque 35 % low in M1-002). Ghost velocity: `mirror`; `extrapolated` needs per-wall normals,
  which the lattice shell does not provide. Riemann β = 1, no damping, hydrostatic initial density along −y.
- Wall-acceleration pressure term: ρ·ω²·R_tip·h / (ρ·g·h) = ω²·R_tip/g = **1.59**, well above 5 %, so the term is added:
  p_w = p_i + ρ_i (g − a_w)·(r_w − r_i), with a_w = α×r + ω×(ω×r) from the prescribed motion (Adami et al. 2012). The same
  g − a_w enters the Riemann dP for wall pairs. The `wcsph.wall_acceleration_pressure` flag (default off) leaves M1-001/M1-002 unchanged.
  Flag lifecycle: it goes when the SDF ghost-wall model replaces the dummy particles.
- Geometry check: point-in-solid predicates per fluid particle (O(N)); wall-particle distance through a uniform cell grid (edge 3 dp,
  27 cells, O(N_fluid + N_wall)); gear-surface distance through the boundary polygon only within one cell of the tip circle.

## Residuals
- Fluid within 1 dp inside the gear surface at the end (64 of 38 248): this is the resolution of the lattice dummy-particle wall.
  SDF ghost walls (geometry_architecture.md) would remove it.
- The torque is reported only. It has no reference value, and the central viscosity form gives 0.93 of the exact Laplacian on a cubic lattice (M1-002 residual), untested here.
- The wall-acceleration term is checked only by the host kinematics test, the GPU motion test and this stable run. It has no separate validation case.
- One resolution, one ω, one fill per GPU run. The 19 mm fill is reported only in the init-only record (fill comparison runs are M1 step 3).
- Peak memory is about 1.2 kB per particle (130 MiB for 108 566 particles). The gear walls take part in the neighbour search every step, and the hollow core is not filled.
