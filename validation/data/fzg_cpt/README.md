# FZG C-PT gearbox reference data and readiness spec: Liu et al. 2018 (M1-111 / M1-036)

Readings, calculations, code audits, and judgements here are **LLM-built** (R26/A43 executor); no expert has reviewed them. Nothing was simulated and no GPU was used.

## Can it be simulated from published data alone?

**From Liu et al. 2018 alone: no.** The paper gives the full C-PT gear table (Table 1), lubricant properties (Table 2), operating speeds and immersion depth (Table 3), high-speed oil-distribution images (Fig. 4), and churning power loss (Fig. 7), **but does not print the interior housing dimensions, shaft axis positions inside the housing, or exact root-fillet/shaft-hub geometry.**

**With open-access companion TUM FZG paper Hildebrand et al. 2022 (`doi:10.1007/s10010-021-00523-5`, CC BY 4.0): yes, with five explicit assumptions.** Hildebrand et al. 2022 (Section 2.1) states that it uses the same single-stage FZG test gearbox as Liu et al. 2018, with interior dimensions `260 × 171 × 56 mm` (width × height × axial depth), and confirms FVA3 `ρ(15 °C) = 864 kg/m³`. What remains missing or unverified:

| Gap / assumption | Why it matters | Assumed baseline for M1-036 | Owner / how to resolve |
| --- | --- | --- | --- |
| Shaft axis vertical & horizontal position in the `260 × 171 × 56 mm` housing | Sets sump depth `h_oil` above the floor (`y_axis - 32.2 mm`), bottom clearance under the wheel, and side-wall splash distances | Vertically centred (`y_axis = 85.5 mm → h_oil = 53.3 mm`, `26.3 mm` under wheel tip); gear pair horizontally centred (`x_1, x_2` at `130 ± 45.75 mm`, leaving `35.1 mm` wheel-side and `53.0 mm` pinion-side clearance) and axially centred (`z = 28 mm`, `21 mm` each side) | Check sensitivity to `±5 mm` vertical shift, or request CAD/drawing from TUM FZG |
| Housing interior detail (corner fillets, drain/sensor ports, shafts/hubs) | Rounded corners and shaft stubs alter sump volume and axial splash deflection; Murthy et al. 2025 (`arXiv:2511.00496` Sec. 3.1) uses a simplified `210 × 175 × 56 mm` box | Plain rectangular `260 × 171 × 56 mm` interior box; omit shafts/hubs in first pass | Compare plain box vs cylindrical shaft stubs if axial splash differs |
| Exact C-PT tooth root diameter, fillet radius, and backlash | Liu 2018 Table 1 omits `d_f`, fillet radius, and backlash (Liu's FVM scaled gears to 98% to keep mesh cells in backlash) | Standard DIN 3960 / ISO 21771 involute (`d_f1 = 62.39 mm`, `d_f2 = 98.29 mm`, `x_1 = 0.182`, `x_2 = 0.171`, `a = 91.5 mm`, `d_a1 = 82.5 mm`, `d_a2 = 118.4 mm`; Yu 2025 Table 1 gives `82.46 / 118.36 mm`) | Verify non-overlapping involute clearance at `dp = 1.0–2.0 mm` during M1-036 geometry build |
| Oil density at 40 °C vs 15 °C | Liu 2018 Table 2 prints row label "Density at 40 °C" alongside symbol `ρ (15 °C) = 864 kg/m³`; Hildebrand 2022 Table 2 confirms `864 kg/m³` is at 15 °C (~1.8% higher than ~848 kg/m³ at 40 °C) | Use `864 kg/m³` to match published FVM/SPH tables; note ~1.8% density uncertainty | Negligible vs 16–58% experimental churning-loss SD |
| Raw time series and exact Fig. 7 table values | No raw data published; Fig. 7 is a bar chart with ±1 SD error bars (10 wet minus 10 drained runs) | Pixel-digitised from open-access Fig. 7 PNG (`±0.5 W` reading uncertainty; pinion CFD share matches paper's 13–23% text) | Sufficient for validation against the ±14–31 W experimental SD |

## Recommended first operating points

All 12 Liu et al. 2018 operating points are catalogued in [operating_points.csv](operating_points.csv). Two primary points are recommended for M1-036:

1. **First oil-distribution point — `OP-03`: FVA3 (ISO VG 100), 40 °C, `e_1 = 9.0 mm` (`32.2 mm` below axis), `n_1 = 540 rpm` (`n_2 = 360 rpm`, `v_t = 2.1 m/s`, `v_tip1 = 2.333 m/s`).**
   - Same reference oil (`FVA3`) as the churning-loss points, avoiding a fluid change between stages.
   - Highest of the three low-speed distribution points (`0.9 / 1.4 / 2.1 m/s`), producing clear colliding oil tracks above the meshing zone and top-cover dripping (Liu 2018 Fig. 4) while still keeping a generous acoustic time step (`dt = 14.6 µs` at `dp = 1.0 mm`).
   - Fast enough to run `1.0 s` (9 pinion / 6 wheel revolutions) at `dp = 2.0, 1.5, 1.0 mm` in `0.3–5.2 h` on one RTX A2000.
   - Qualitative comparison against Liu 2018 Fig. 4 (front view, wheel rotating clockwise, pinion counter-clockwise).

2. **First churning-loss point — `OP-11`: FVA3, 40 °C, `e_1 = 9.0 mm`, `n_1 = 4101 rpm` (`n_2 = 2734 rpm`, `v_t = 15.7 m/s`, `v_tip1 = 17.715 m/s`).**
   - Digitised measured churning power loss: **`98.9 ± 21.5 W`** (`±0.5 W` reading error; pinion-equivalent torque `0.2304 ± 0.0501 N·m`; Liu 2018 FVM CFD: `102.2 W`, pinion `13.6 W` [13.3%] + wheel `88.7 W` [86.7%]).
   - Preferred over `OP-10` (`10.5 m/s`, `23.9 ± 14.0 W`) as the primary quantitative gate because `OP-10` has a 58% relative SD (torque meter ±0.01 N·m on a 0.084 N·m signal), whereas `OP-11` has a 22% relative SD while remaining ~27% cheaper per simulated second than `OP-12` (`20.0 m/s`, `201.1 ± 31.4 W`).
   - Run `OP-10` (`10.5 m/s`) as a secondary/cheaper shakedown point (`1.3–5.2 h` at `2.0 / 1.5 mm` for `1.0 s`) to check the speed trend before committing a `1.0 mm` `OP-11` run.
   - Note on physical comparison: Liu 2018 subtracts windage (≤5% of total loss) and drained-sump bearing/seal drag experimentally. Single-phase SPH naturally excludes air windage and bearing/seal drag, so total SPH churning power `P = |T_1 ω_1| + |T_2 ω_2|` compares directly to Fig. 7.

## Codebase readiness audit (read-only)

Audited at base commit `070045d` across `crates/particlesimulation/src/{scene.rs,case.rs,gear_sump.rs,wall_map.rs,kinematics.rs,wcsph.rs}` and `scripts/render_2d_slices.py`.

### Already supported (no solver changes needed)

- **Multi-body counter-rotating kinematics:** `SceneCase` supports up to `MAX_BODIES = 64` bodies (`case.rs:23`), each with its own `label`, `centre_m`, `start_angle_rad` (`case.rs:97-108`), independent `omega_rad_s` (opposite signs for pinion CCW / wheel CW), and linear spin-up `ramp_s` (`kinematics.rs:12-22, 45-100`; `scene.rs:195-197`). Rigid velocity `ω × r` and centripetal + tangential acceleration `α × r + ω × (ω × r)` are computed per body (`kinematics.rs:69-100`).
- **Per-body torque and power reporting:** `scene::run_with` logs per-body force, moment, and axial torque `torque_about(m.origin_m, m.unit_axis())` separately for every body (`scene.rs:513, 643-645, 738-745`; `wcsph.rs:1240`), directly providing separate pinion (`T_1`) and wheel (`T_2`) torques and total churning power `P = |T_1 ω_1| + |T_2 ω_2|`.
- **Closed housing without circulation:** `SceneCase.circulation` is optional (`scene.rs:213-218`); FZG C-PT needs no collector window or return flow.
- **Multi-body `exact_wall_map` infrastructure:** `WallMap` stores per-group rest-frame maps (`wall_map.rs:317-330, 487`) uploaded as a list to `Solver::from_particles_with_maps` (`scene.rs:457-458`; `wcsph.rs:1437-1455`), transforming fluid particles into each rotating body's rest frame without per-step map rebuilds.
- **CFL and validated M1-109/M1-035 `f32` scheme:** `SceneCase::derive` (`scene.rs:336-358`, `wcsph.rs:940-980`) enforces `c0 >= 10 * speed_scale()` (using maximum tip speed `|ω| * r_tip`, `scene.rs:201-204`) and takes `dt = min(dt_acoustic, dt_viscous, dt_body)` with `h_ratio = 1.5`, `cfl = 0.25`, `viscous_cfl = 0.125`. The `validation/runs/M1-035/SCHEME.json` stack (`f32`, `exact_wall_map`, `wall_map_guard`, `wall_map_ksum_lattice`, `density_reset @100 / β=0.02`, `particle_shifting = 2.0`, `riemann_dissipation_limiter`) is ready to reuse.

### Bounded extensions required for M1-036

| # | Area | Exact location | Current limitation | Minimal extension for M1-036 |
| --- | --- | --- | --- | --- |
| 1 | Meshing gear overlap check | `scene.rs:126-132` | `SceneCase::validate()` rejects any two non-box bodies with centre distance `< r_1 + r_2 + support`. For FZG C-PT, `a = 91.5 mm < r_a1 + r_a2 = 100.45 mm` (swept tip circles intentionally overlap by `8.95 mm`). | Allow meshing gear pairs when `z_1 ω_1 + z_2 ω_2 = 0` and true rotated tooth profiles do not overlap at `t = 0` (and over a tooth pitch). |
| 2 | Involute gear profile with profile shift | `gear_sump.rs:29-44, 62-117`; `case.rs:55-59` | `Gear` only generates straight-sided (rectangular) teeth of constant chord `tooth_width_m`; no involute flank or profile shift (`x_1 = 0.182, x_2 = 0.171`). | Add an `InvoluteGear` shape (or involute mode on `Gear`) parameterized by `(m_n, z, alpha_n, x, d_a, d_f, b, centre_m)` with exact 2D point-in-solid and signed-distance queries. (`BodySpec::start_angle_rad` at `case.rs:101-102` already handles meshing phase alignment.) |
| 3 | `exact_wall_map` for gears | `wall_map.rs:31-40`; `scene.rs:256, 312`; `wcsph.rs:1441-1445` | `WallShape` only supports `Outside`, `Box`, `Cylinder`, `OutsideCylinder`. `SceneCase::wall_shapes()` refuses `Shape::Gear` (`scene.rs:256`); `Solver::from_particles_with_maps` forbids mixing maps with wall particles (`wcsph.rs:1444-1445`); wall-particle fallback also lacks gear normals (`scene.rs:312`). | Add an extruded 2D-polygon/SDF `WallShape::Gear` (or general 2D-extruded profile) in `wall_map.rs` so housing, pinion, and wheel all use the validated `exact_wall_map` path in their rest frames. |
| 4 | `WallMap` dense node cap at `dp = 1.0 mm` | `wall_map.rs:24-26, 348-352` | Current `MAX_MAP_NODES = 19,173,961` (`1.07 GB` in `f32`). At `dp = 1.0 mm`, the `260 × 171 × 56 mm` housing map needs `535 × 357 × 127 = 24.26 M` nodes (`1.36 GB`), which is refused today. | Cleared automatically once **M1-110** raises `MAX_MAP_NODES` to `4 GiB` (`76.70 M` nodes); `2.0 mm` (`3.63 M`) and `1.5 mm` (`8.20 M`) already fit `1 GiB`. |
| 5 | 2D particle-slice geometry outlines | `scripts/render_2d_slices.py:158-248, 272-346` | `draw_geometry_xy()` and `draw_geometry_xz()` only render `"cylinder"` and `"box"` bodies; `"gear"` bodies are skipped. | Add a `"gear"` branch drawing rotated tooth outlines in `xy` and face-width rectangles in `xz` (required by operator ruling `review-2d-particle-figures`). |

## Cost and memory estimate (RTX A2000 12 GB)

Generated by `python3 -I validation/data/fzg_cpt/estimate.py` (stdlib only, **estimate, not a measurement**).

- **Sump volume:** gross `0.776 L`, net (minus immersed pinion/wheel pitch-circle segments) `0.755 L` (`0.652 kg` at `864 kg/m³`).
- **Throughput basis:** measured RTX A2000 12 GB `exact_wall_map` `2 mm` runs in git:
  - `2.75 M fluid-particle-steps/s` from `validation/runs/M1-109/summary.json` (`splash_2mm_1s_cand1`, `344,068` fluid particles, `146,667` steps, `18,330.48 s` wall time, `1.0 s` steady splash — conservative bound).
  - `3.59 M fluid-particle-steps/s` from `validation/runs/M1-035/step1_summary.json` (`base_2mm`, `344,068` fluid particles, `44,000` steps, `4,211.28 s` wall time, `0.30 s` start-up leg).
- **Time step:** exact `scene.rs:336-358` formula (`h = 1.5 dp`, `c0 = 10 * v_tip1`, `cfl = 0.25`, `viscous_cfl = 0.125`, FVA3 `ν = 95 mm²/s`). Acoustic CFL binds at every spacing and speed listed.

### WallMap dense grid memory (`exact_wall_map`, `step = dp/2`, 14 `f32` fields/node)

| `dp` (mm) | Fluid particles | Housing map dims | Housing nodes | Housing GB | Pinion + wheel GB | Total maps GB | `1 GiB` cap (current) | `4 GiB` cap (M1-110) | Particles across 14 mm face |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2.0 | 94.4 k | 275 × 186 × 71 | 3.63 M | 0.20 | 0.04 | 0.25 | OK | OK | 7.0 |
| 1.5 | 223.6 k | 364 × 245 × 92 | 8.20 M | 0.46 | 0.09 | 0.55 | OK | OK | 9.3 |
| 1.0 | 754.8 k | 535 × 357 × 127 | 24.26 M | 1.36 | 0.23 | 1.59 | EXCEEDS | OK | 14.0 |

### RTX A2000 wall-time estimate (`T_sim = 1.0 s`)

| Operating point | `dp` (mm) | `c0` (m/s) | `dt` (µs) | Steps (1.0 s) | RTX A2000 time (`M1-035..M1-109` rate) |
| --- | --- | --- | --- | --- | --- |
| `OP-03` (FVA3, `2.1 m/s`, `540 rpm`, 9.0 / 6.0 revs) | 2.0 | 23.3 | 29.23 | 34.2 k | 0.25 .. 0.33 h |
| `OP-03` (FVA3, `2.1 m/s`, `540 rpm`, 9.0 / 6.0 revs) | 1.5 | 23.3 | 21.92 | 45.6 k | 0.79 .. 1.03 h |
| `OP-03` (FVA3, `2.1 m/s`, `540 rpm`, 9.0 / 6.0 revs) | 1.0 | 23.3 | 14.61 | 68.4 k | 3.99 .. 5.21 h |
| `OP-10` (FVA3, `10.5 m/s`, `2734 rpm`, 45.6 / 30.4 revs) | 2.0 | 118.1 | 5.77 | 173.2 k | 1.26 .. 1.65 h |
| `OP-10` (FVA3, `10.5 m/s`, `2734 rpm`, 45.6 / 30.4 revs) | 1.5 | 118.1 | 4.33 | 231.0 k | 3.99 .. 5.21 h |
| `OP-10` (FVA3, `10.5 m/s`, `2734 rpm`, 45.6 / 30.4 revs) | 1.0 | 118.1 | 2.89 | 346.4 k | 20.21 .. 26.38 h |
| `OP-11` (FVA3, `15.7 m/s`, `4101 rpm`, 68.3 / 45.6 revs) | 2.0 | 177.2 | 3.85 | 259.8 k | 1.89 .. 2.47 h |
| `OP-11` (FVA3, `15.7 m/s`, `4101 rpm`, 68.3 / 45.6 revs) | 1.5 | 177.2 | 2.89 | 346.4 k | 5.99 .. 7.82 h |
| `OP-11` (FVA3, `15.7 m/s`, `4101 rpm`, 68.3 / 45.6 revs) | 1.0 | 177.2 | 1.92 | 519.6 k | 30.31 .. 39.58 h |

Because `OP-11` completes 68 pinion / 46 wheel revolutions per second, a `0.3–0.5 s` churning-loss run (20–34 pinion revolutions, comparable to published SPH runs) would cut the `1.0 mm` `OP-11` wall time to ~9–20 h on a single RTX A2000.

## Files and verification

| File | Content |
| --- | --- |
| `rig.csv` | 37 rows of gear geometry, housing interior dimensions, immersion, operating setup, and FVA2/FVA3/FVA4 oil properties with exact source, location, and basis |
| `operating_points.csv` | All 12 Liu et al. 2018 operating points (9 oil-distribution + 3 churning-loss with pixel-digitised Fig. 7 values ± SD) |
| `estimate.py` | Stdlib-only resource, `WallMap` memory, CFL `dt`, and RTX A2000 wall-time estimator |
| `test_data.py` | Stdlib-only self-check verifying CSV schema, involute profile-shift kinematics, Fig. 7 pinion share, and `estimate.py` |

```sh
python3 -I validation/data/fzg_cpt/estimate.py
python3 -I validation/data/fzg_cpt/test_data.py
```

## How Fig. 7 was digitised

- Source image: open-access MDPI HTML figure `lubricants-06-00047-g007.png` (1924 × 1398 px, CC BY 4.0, retrieved 2026-12-16, SHA-256 `3697fab46bd5694019c251a11f011983cefbe193fdab2301a8e78f105918e6ee`; **not stored in the repository** per M1-075).
- Linear fit to the six horizontal gridlines (`0, 50, 100, 150, 200, 250 W`): scale `4.826 px/W`, maximum gridline residual `0.04 W`.
- Bar tops and error-bar caps were located by RGB mask medians; upper/lower error-bar asymmetry was `≤0.3 W` across all three speeds. Conservative reading uncertainty is recorded as `±0.5 W`.
- Cross-check: digitised pinion CFD shares (`23.4%` at `10.5 m/s`, `13.3%` at `15.7 m/s`, `15.0%` at `20.0 m/s`) match Liu et al. 2018 Section 4.2 text ("13–23%").

## Sources, copyright, and licence (M1-075)

| Source | Licence | Used for |
| --- | --- | --- |
| Liu, Jurkschat, Lohner, Stahl (2018), *Lubricants* 6(2):47, `https://doi.org/10.3390/lubricants6020047` | Open access, CC BY 4.0 (`https://creativecommons.org/licenses/by/4.0/`) | C-PT gear geometry (Table 1), FVA2/3/4 properties (Table 2), operating points (Table 3), Fig. 7 churning-loss readings |
| Hildebrand, Dangl, Sedlmair, Lohner, Stahl (2022), *Forschung im Ingenieurwesen* 86:395–408, `https://doi.org/10.1007/s10010-021-00523-5` | Open access, CC BY 4.0 (`https://creativecommons.org/licenses/by/4.0/`) | Housing interior dimensions `260 × 171 × 56 mm` (Sec. 2.1), FVA3 `ρ(15 °C)` confirmation (Table 2), surface tension `0.0305 N/m` (Sec. 2.2) |
| Yu, Wu, Haidn, Hu (2025), `https://arxiv.org/abs/2512.09904` | arXiv non-exclusive licence (open to read) | Cross-check of unrounded C-PT tip diameters (`82.46 / 118.36 mm`) and profile shifts (Table 1) |
| Murthy, Lippert, Beck (2025), `https://arxiv.org/abs/2511.00496` | arXiv non-exclusive licence (open to read) | Cross-check of housing depth (`56 mm`) and note on simplified `210 × 175 × 56 mm` box (Sec. 3.1) |

Per M1-075, **no PDFs, figures, images, or verbatim text passages** from any source are stored in this repository. Only structured numerical tables (`rig.csv`, `operating_points.csv`), derived estimates, and citations are tracked here. All tables, readings, and readiness judgements are **LLM-built** and have not been expert-reviewed.
