# M1-128 — Parametric Mn12 Helical Protuberance Gear Architecture Blueprint & Checkpoint-2 Dossier

**Authorship & status:** LLM-built (R26/A153), not expert-reviewed. 100% offline preparation blueprint (zero GPU, zero `crates/`/`kernels/` edits in this assignment).
**Codebase basis:** `main` at `6b7d4d6ba3b762eb5dc01c865ca82dbeab8efd7a` (`R26` ledger base `7030c945a9627d6b35ba60d44467d86b9af45413`), aligned with `M1-127` churning physics, `M1-125` oil viscosity–temperature library (`validation/runs/M1-125/DESIGN_PLAN.md`), `M1-126` watertight STL intake & SHA-256 provenance (`validation/runs/M1-126/DESIGN_PLAN.md`, `verify_m1_126.py`), and `scripts/export_3d_viewer.py` + `review/viewer3d.js`.
**Backlog item & decisions:** [M1-128](../../../backlog/items/M1-128.md) (Phase B item #6 directly after [M1-126](../../../backlog/items/M1-126.md)), operator rulings `mn12-helical-gear`, `mn12-rack-envelope`, and `mn12-true-protuberance` (`2026-12-26T13:42Z`, proposed Decision 0040 PR #463), operator ruling `realism-targets-carbon` (`2026-12-26T10:38Z`, proposed Decision 0041 PR #465), [Decision 0014](../../../docs/decisions/0014-licence-polyform-noncommercial.md), [Decision 0035](../../../docs/decisions/0035-sub-dp-multibody-pinch-relief.md), [Decision 0036](../../../docs/decisions/0036-burn-down-mode.md), proposed Decision 0037 (Engineering Quality Bar), [M1-075](../../../backlog/items/M1-075.md) (zero copyrighted/proprietary CAD or data), and [validation/RAW_OUTPUTS.md](../../RAW_OUTPUTS.md).

---

## 1. End-to-End Integration Architecture (`M1-127` + `M1-125` + `M1-126` + `viewer3d`)

`M1-128` composes four cleanly separated layers with zero solver-to-CAD coupling and full SHA-256 provenance:

| Layer | Module / File | Role in `M1-128` |
| --- | --- | --- |
| **(a) Parametric Helical Gear & Housing STL Generator** | `scripts/generate_helical_gear_stl.py` + `scripts/test_helical_gear_stl.py` (upgraded in `R26/A153`) | Pure CPU (`stdlib` + `numpy`, `M1-075`-clean exact FP64 DIN 3960 / ISO 21771 kinematic rack-cutter rolling envelope `n · v_rel = 0`). Generates closed, watertight 2-manifold binary/ASCII STLs with **true trochoidal protuberance default** (`protuberance_mm = 0.30`, `α_pr = 10°`, `ρ_a0 = 6.28 mm`) and **ISO 21771 full-radius round-root option** (`--round-root` / `protuberance_mm = 0.0`, `ρ_a0 = 5.82 mm`, `C¹` tangency), plus enclosed sump housing; verifies exact meshing phase `phi_2_0` and 3D inter-gear + housing clearances; emits deterministic `preflight.json` and 3-panel `mn12_geometry_check.png`. |
| **(b) `M1-126` Watertight STL Intake & Sparse `WallMap` SDF** | `crates/particlesimulation/src/intake.rs` + `wall_map/sparse.rs` + `provenance.rs` | Validates `pinion_mn12.stl`, `wheel_mn12.stl`, and `housing_mn12.stl` (`open_edges == 0`, `non_manifold_edges == 0`, `orientation_mismatches == 0`, `signed_volume_m3 > 0`, explicit `--units mm -> m`), builds narrow-band `4×4×4` FP16 sparse `WallMap`s, and binds input STL SHA-256s into the canonical `case_sha256` and `provenance_manifest.json`. |
| **(c) `M1-125` ISO VG 320 Oil Preset & `M1-127` Churning Physics** | `crates/particlesimulation/src/materials.rs` + `wcsph/` (`C1_shift + C3a` / promoted stack) + `wall_map_pinch_relief` | Adds `ISO_VG_320` (`M1-075`-clean ISO 3448 midpoint Walther D341: `nu(40 °C) = 320.0 cSt`, `nu(100 °C) = 24.0 cSt`, `rho(15 °C) = 895.0 kg/m³`, `alpha_rho = 6.5e-4 K^-1`) alongside `ISO_VG_32..100` & `FVA3`; runs overlubricated deep-immersion (`40%–60%` sump fill) GPU churning and sideways helical oil ejection through the `3.0 mm` root gap. |
| **(d) Interactive 3D Viewer & 2D Slice Publication** | `scripts/export_3d_viewer.py` + `review/viewer3d.js` + `scripts/render_2d_slices.py` | Extends `export_3d_viewer.py` & `viewer3d.js` with a generic `kind: "stl_mesh"` body type (loading binary STL or compact indexed `.bin`/GLB triangle mesh from `viewer3d_data/<case_id>/meshes/*.stl` and rotating each body by exact `frame.angles_rad[label]` around `Z`), keeping all binary payloads `> 100 kB` outside git under `/work/particlesimulation-data/review/viewer3d/` with SHA-256 manifest, plus inline `XY`/`XZ`/`YZ` 2D slices in `review/index.html`. |

### Housing STL Convention (`M1-126` Alignment)

`scripts/generate_helical_gear_stl.py` defaults to `housing_wall_thickness_mm = 0.0`, producing an outward-normal 12-triangle closed box representing the **interior fluid cavity** `[0, Lx] × [0, Ly] × [0, Lz]` (`signed_volume_m3 = Lx * Ly * Lz > 0`), matching `M1-126`'s `verify_m1_126.py` and `intake.rs` (`role = "housing"` → `WallShape::Outside`) 1-to-1. Passing `housing_wall_thickness_mm > 0` alternatively generates a 24-triangle hollow solid-wall shell (`V = V_outer - V_inner > 0`, also watertight 2-manifold) for CAD visual assemblies.

---

## 2. Preflight Geometry Verification Summary (`mn12_default`, `R26/A153` Exact Rack-Cutter Rolling Envelope)

Generated via `scripts/generate_helical_gear_stl.py --preset mn12_default --out-dir /work/particlesimulation-data/validation/runs/M1-128/stl --units mm` (`validation/runs/M1-128/preflight.json`, visual check in [mn12_geometry_check.png](mn12_geometry_check.png)) using exact FP64 DIN 3960 / ISO 21771 kinematic rack-cutter rolling envelope (`r_p φ = u - v n_x/n_y`, `|n · v_rel| <= 3.47e-18`):

| Quantity | Pinion (`z_1 = 18`, RH) | Wheel (`z_2 = 68`, LH) | Pair / Housing |
| --- | ---: | ---: | ---: |
| Normal module `m_n` / pressure angle `α_n` / helix `β` | `12.0 mm` / `20.0°` / `6.5°` | `12.0 mm` / `20.0°` / `6.5°` | `m_t = 12.0776 mm`, `α_t = 20.1190°` |
| Pitch / base / tip / root diameter (`d`, `d_b`, `d_a`, `d_f`) | `217.40` / `204.13` / `241.40` / `187.40 mm` | `821.28` / `771.16` / `845.28` / `791.28 mm` | `i = 3.7778`, `a = 519.338 mm` |
| Face width `b` / helix lead `p_z` / axial twist `Δθ` | `280.0 mm` / `5,994.4 mm` / `+16.816°` | `280.0 mm` / `22,645.5 mm` / `-4.451°` | `ε_α = 1.652`, `ε_β = 0.841`, `ε_tot = 2.493` |
| Root mode (default) / `ρ_a0` / `p_r` / `α_pr` | `trochoidal_protuberance` / `6.277 mm` / `0.300 mm` / `10.0°` | `trochoidal_protuberance` / `6.277 mm` / `0.300 mm` / `10.0°` | Root gap `3.000 mm` (`0.25 m_n`) |
| Involute transition `r_int` / trochoid `ρ_min–ρ_max` | `104.281 mm` / `6.925–19.483 mm` (`2.81×`) | `403.427 mm` / `6.458–17.559 mm` (`2.72×`) | `|n · v_rel| <= 3.47e-18` (exact) |
| Round-root option (`--round-root`, `p_r = 0.0`) | `ρ_a0 = 5.820 mm`, `r_int = 102.183 mm`, `ρ = 6.53–15.78 mm`, `C¹ = 4.79e-15` | `ρ_a0 = 5.820 mm`, `r_int = 400.622 mm`, `ρ = 6.02–9.52 mm`, `C¹ = 1.11e-15` | `0.000 mm` undercut, min normal clr `0.1378 mm` |
| Meshing phase `φ_{2,0}` & 3D clearance (`5×12` grid) | `0.000000 rad` | `0.046200 rad` (`2.647°`) | `overlap = false`, min normal clr `0.1405 mm` |
| STL triangles / size / watertightness (`M1-126` validator) | `46,800` tris (`2.34 MB`) — PASS | `176,800` tris (`8.84 MB`) — PASS | `housing_mn12.stl`: `12` tris (`684 B`) — PASS |
| Signed volume vs analytic (`rel_err`) | `10.1910 L` (`8.23e-5`) | `147.7402 L` (`2.61e-6`) | Housing `355.199 L` (`1.09e-8`), `1132.7 × 950.3 × 330.0 mm` |
| SHA-256 (deterministic binary STL, `units = mm`) | `7237e6e906238963…b45c6910` | `5620dd33ac6c2a4f…0ea7bcd44` | `2de898308db109b4…56cb6cbb2` |

---

## 3. Pre-`M1-128` `gemini-4-carbon-high` Checkpoint 2 Technical Dossier (`realism-targets-carbon` §2.2)

Before locking `M1-128` GPU execution parameters and freezing `RULES.md`, an advisory `gemini-4-carbon-high` Checkpoint 2 review (per proposed Decision 0041) must rule on five quantified keystone engineering questions:

### 3.1 3D Helical Protuberance SDF Fidelity vs Sparse `WallMap` Voxel Grid

- **Feature scales vs voxel spacing `dx_map = 0.5 dp` (`NODES_PER_SPACING = 2.0`, `wall_map/mod.rs`):**

| Geometric Feature | Exact Rack-Envelope Scale | Ratio to `dx_map` (`dp = 2.5 / 2.0 / 1.5 / 1.0 mm`) | Resolution Regime |
| --- | ---: | ---: | --- |
| Trochoidal root channel curvature radius `ρ_troch` (protuberance default) | `6.46–19.48 mm` (`ρ_a0 = 6.28 mm`) | `5.2–15.6` / `6.5–19.5` / `8.6–26.0` / `12.9–39.0 dx_map` | **Fully resolved** smooth varying-curvature root channel |
| Trochoidal root channel curvature radius `ρ_troch` (round-root option) | `6.02–15.78 mm` (`ρ_a0 = 5.82 mm`) | `4.8–12.6` / `6.0–15.8` / `8.0–21.0` / `12.0–31.6 dx_map` | **Fully resolved** `C¹` round-root channel |
| Root tip-to-root clearance (`0.25 m_n`) | **`3.000 mm`** | `2.4` / `3.0` / `4.0` / `6.0 dx_map` (`1.2–3.0 dp`) | Resolved axial squeeze-flow channel |
| True hobbed protuberance grinding relief `p_r` (`α_pr = 10°`) | **`0.300 mm`** (`r_b Δψ`) | `0.24` / `0.30` / `0.40` / `0.60 dx_map` | Sub-voxel SDF shift (captured in trilinear `d, G` field) |
| Symmetric half-backlash normal flank gap (`j_t = 0.30 mm`) | **`0.1405 mm`** | `0.11` / `0.14` / `0.19` / `0.28 dx_map` | Strictly sub-`dp` (Decision 0035 `wall_map_pinch_relief`) |

- **Keystone question for Checkpoint 2:**
  - The solver's `WallShape::InvoluteGear` is currently a 2D spur profile extruded along `Z`. For `M1-128`, we have two architectural paths to rasterize the 3D helical rack-envelope gear into `SparseWallData` (`4×4×4` FP16 bricks):
    1. **Path A (General STL triangle-mesh BVH ray-interval integrator in `wall_map/shape.rs`):** Feeds `M1-126`'s validated watertight STL directly into `wall_map::integrate::exact_sample` via BVH ray-triangle parity/intervals. Domain-neutral, handles arbitrary 3D helical twist + exact trochoidal protuberance or round-root profiles + future CAD housings without gear-specific solver code, and preserves the exact `6.46–19.48 mm` trochoidal root channel and `0.30 mm` hobbed relief in the `d` and `G` trilinear interpolation field (`~0.1–0.3 mm` sub-voxel accuracy).
    2. **Path B (Analytic twisted `HelicalInvoluteGear` extension of `InvoluteGearDistance`):** Fast host build (`O(1)` per ray sample) by twisting `(x, y)` by `±z tan(β) / r`, but does not directly exercise `M1-126`'s arbitrary STL-to-`WallMap` intake path and requires special-casing rack-envelope trochoids in Rust.
  - **Recommendation for Checkpoint 2:** Adopt **Path A (BVH-accelerated watertight STL `WallShape::TriangleMesh`)** as part of `M1-126`/`M1-128` so arbitrary CAD STLs flow natively into `SparseWallData`, with a fast narrow-band AABB/BVH build budget benchmarked on `pinion_mn12.stl` (`46.8k` tris) + `wheel_mn12.stl` (`176.8k` tris).

### 3.2 Exact Meshing Phase Clearance & Helical Axial Backlash with `wall_map_pinch_relief`

- Across all `5` axial slices `z ∈ [-140, +140] mm` and `12` rotation steps `θ_1 ∈ [0, 20°)`, `verify_pair_meshing_clearance` confirms **`overlap_detected == false`**, **`min_transverse_clearance = 0.1414 mm`**, and **`min_normal_clearance = 0.1405 mm`** (matching theoretical symmetric half-backlash `0.5 * j_t * cos(α_t) * cos(β) = 0.1399 mm` within `0.6 µm`; round-root option: `0.1378 mm`).
- Because `min_normal_clearance (0.141 mm) << dp (1.5–2.5 mm)`, opposing tooth flanks have overlapping `2h` support halos (`G_1 ≈ -G_2`, `phi_pinch -> 1`), so Decision 0035 `wall_map_pinch_relief` + simultaneous 2-body `wall_map_guard_wedge` are **mandatory** to avoid hydraulic-lock torque spikes and `-10 MPa` trailing-flank suction.
- **Keystone question for Checkpoint 2:** Verify that `wall_map_pinch_relief`'s opposing-wall gate (`w_pinch = clamp((phi_pinch - 0.35)/0.30, 0, 1)`) does **not** over-damp the `3.00 mm` root-gap squeeze flow where `G_pinion_tip` and `G_wheel_root` are antiparallel (`phi_pinch ~ 1`) at `dp = 2.0 mm` (`3.0 mm = 1.5 dp < 2h = 3.0 dp`).

### 3.3 Axial Helical Thrust & Sideways Oil Ejection (`β = 6.5°`)

- For a helical pair with `β = 6.5°`, the tooth flank normal has an axial component `|n_z| = sin(β) cos(α_n) = 0.1064` (`F_z / F_t ≈ tan(β) = 0.1139`). As teeth enter mesh, oil trapped in the `3.0 mm` root pocket and inter-tooth volume is squeezed both radially and **axially along the helix lead (`±z`)**, producing asymmetric sideways oil ejection toward one axial face (`+z` or `-z` depending on rotation direction and hand).
- **Keystone question for Checkpoint 2:** Confirm whether the `M1-127` winner stack (`C1_shift + C3a` + `wall_map_pinch_relief`) preserves axial momentum transport (`Σ m v_z` and axial flux across `z = ±b/2` planes) through the `3.0 mm` root gap at `dp = 2.0 mm` / `2.5 mm` without artificial `wall_map_guard` pinning (`guard_impulse_ratio <= 0.03`).

### 3.4 Particle Count, Sparse `WallMap` Memory, ISO VG 320 `dt` & RTX A2000 (12 GB) vs RTX 3090 (24 GB) Sizing Table

**ISO VG 320 Oil Properties (`M1-075`-clean ISO 3448 midpoint Walther D341: `ν(40 °C) = 320.0 cSt`, `ν(100 °C) = 24.0 cSt`, `ρ(15 °C) = 895.0 kg/m³`, `α_ρ = 6.5×10^-4 K^-1`):**

| Temperature | Kinematic Viscosity `ν` | Density `ρ` | Dynamic Viscosity `μ` | Regime vs `dt_acoustic` (`c_0 = 100 m/s`) |
| --- | ---: | ---: | ---: | --- |
| **`40 °C` (`313.15 K`)** | `320.00 cSt` (`3.200×10^-4 m²/s`) | `880.46 kg/m³` | `0.2817 Pa·s` | Strictly acoustic-limited (`dt_visc / dt_ac > 230×` at `1.5–3.0 mm`) |
| **`60 °C` (`333.15 K`)** | `108.07 cSt` (`1.081×10^-4 m²/s`) | `868.82 kg/m³` | `0.0939 Pa·s` | Strictly acoustic-limited (`dt_visc / dt_ac > 710×` at `1.5–3.0 mm`) |

> **Critical viscous-CFL finding:** Even for heavy `ISO VG 320` at `40 °C` (`320 cSt`), `dt_viscous = 0.125 h² / ν = 3,515.6 µs` (`dp = 2.0 mm`, `h = 3.0 mm`) and `1,977.5 µs` (`dp = 1.5 mm`, `h = 2.25 mm`), vs `dt_acoustic = 0.41 h / (1.1 c_0) = 11.18 µs` (`2.0 mm`, `c_0 = 100 m/s`) and `8.39 µs` (`1.5 mm`). Even under the stricter central-viscosity bound (`MAX_CENTRAL_VISCOUS_CFL = 0.05`, `dt_visc = 1,406 µs` at `2.0 mm`), the simulation remains **`> 125×` acoustic-limited** — zero viscous step-count penalty!

**VRAM & Runtime Sizing Table (Standard housing `1132.7 × 950.3 × 330.0 mm`, `V_box = 355.20 L`, `V_pinion = 10.19 L`, `V_wheel = 147.74 L`; `50%` overlubricated fill → `V_fluid = 101.79 L`; `40%` = `86.78 L`, `60%` = `118.39 L`; FP16 sparse `4×4×4` `WallMap` at `FIELDS = 14`, `1,792 B/brick`, `180 B/particle`, `+250 MiB` CUDA overhead; `c_0 = 100 m/s` for `v_t = 10 m/s`, throughput `28 M ps/s` A2000 / `75 M ps/s` 3090):**

| Spacing `dp` | Fluid Particles (`40%` / `50%` / `60%` fill) | Sparse FP16 `WallMap`s (3 bodies) | Est. Total VRAM (`50%` fill) | `dt_ac` (`c_0=100`) / `dt_v40` | Est. GPU-h/s (A2000 / 3090) | Hardware Policy Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **`3.0 mm`** | `3.22 M` / `3.77 M` / `4.39 M` | `1,677 MiB` | **`2,575 MiB`** | `16.77 µs` / `7,910 µs` | `2.23` / `0.83` | **RTX A2000 12 GB** (`9.5 GiB` headroom) — fast smoke/debug |
| **`2.5 mm`** | `5.56 M` / `6.52 M` / `7.58 M` | `2,418 MiB` | **`3,788 MiB`** | `13.98 µs` / `5,493 µs` | `4.63` / `1.73` | **RTX A2000 12 GB** (`8.3 GiB` headroom) — recommended Stage 1 |
| **`2.0 mm`** | `10.86 M` / `12.74 M` / `14.81 M` | `3,785 MiB` | **`6,222 MiB`** | `11.18 µs` / `3,516 µs` | `11.30` / `4.22` | **RTX A2000 12 GB** (`5.9 GiB` headroom) — **recommended primary run** (resolves `3.0 mm` root gap at `1.5 dp` / `3` map nodes!) |
| **`1.5 mm`** | `25.74 M` / `30.20 M` / `35.11 M` | `6,748 MiB` | **`12,182 MiB`** | `8.39 µs` / `1,978 µs` | `35.72` / `13.34` | **Borderline / Exceeds A2000 12 GB** → triggers **RTX 3090 24 GB** policy (`> 12 GB`), OR fits A2000 (`~10.3 GiB`) only with **compact-clearance housing** (`1093 × 890 × 304 mm`, `72.2 L` fluid → `21.4 M` pts) |
| **`1.0 mm`** | `86.89 M` / `101.91 M` / `118.51 M` | `15,274 MiB` | **`33,018 MiB`** | `5.59 µs` / `879 µs` | `180.8` / `67.5` | **Exceeds single RTX 3090 24 GB** (`32.2 GiB`); infeasible on single card |

> **Operating-speed scaling note:** At a typical industrial Mn12 pitch-line speed of `v_t = 5.0 m/s` (`pinion ≈ 440 rpm`, `c_0 = 50 m/s`), `dt_ac` doubles to `22.36 µs` at `dp = 2.0 mm`, cutting the primary RTX A2000 `2.0 mm` cost in half to **`~5.65 GPU-h/s`** (`~2.8 GPU-h` for a `0.50 s` churning & ejection showcase!).

### 3.5 Parameter Ambiguity & Alternative Configuration Map

1. **Face width `b = 280 mm` (`D280mm` refinement):** Cleanly parameterized via `--face-width-mm 280.0` (1-line CLI/JSON edit). If the operator clarifies that `D280mm` meant pinion tip diameter `d_a1 = 280 mm` (instead of face width `b = 280 mm`), `z_1 = 21` (`d_1 = 253.6 mm`, `d_a1 = 277.6 mm`), `z_2 = 80` (`i = 3.810`) with a separate `--face-width-mm` is a 1-line CLI flag change (`--z1 21 --z2 80 --face-width-mm <b_mm>`).
2. **Pinion `z_1 = 18` (default) vs `z_1 = 17` shifted comparison (verified in `scripts/generate_helical_gear_stl.py`):**

| Variant | `z_1 / z_2` | `x_1 / x_2` | Ratio `i` | `d_1` / `d_a1` / `s_a1` (`mm`) | `d_2` / `d_a2` (`mm`) | Centre Dist `a` (`mm`) | Root Gap (`mm`) |
| --- | --- | --- | ---: | --- | --- | ---: | ---: |
| **Default (`mn12_default`)** | `18 / 68` | `0.00 / 0.00` | `3.7778` | `217.40` / `241.40` / `8.11` | `821.28` / `845.28` | `519.34` | `3.00` |
| **Shifted zero-sum (`z_1=17`)** | `17 / 65` | `+0.30 / -0.30` | `3.8235` | `205.32` / `236.52` / `6.36` | `785.05` / `801.85` | `495.18` | `3.00` |
| **Shifted positive-sum (`z_1=17`)** | `17 / 65` | `+0.35 / 0.00` | `3.8235` | `205.32` / `237.48` / `6.20` | `785.05` / `808.80` | `499.26` | `3.00` |

Default `z_1 = 18, z_2 = 68, x_1 = x_2 = 0` avoids any tooth-tip thinning (`s_a1 = 8.11 mm`), keeps `d_a1 = 241.4 mm ≈ 240 mm` and `i = 3.778 ≈ 3.8`, and requires zero addendum shortening (`k = 0`).
