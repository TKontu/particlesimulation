# M1-126 — Offline Architecture Blueprint & Precision Boundary Contract

**Authorship & status:** LLM-built (R26/A138), not expert-reviewed. 100% offline preparation blueprint (zero GPU, zero `crates/`/`kernels/` edits in this assignment).
**Codebase basis:** `main` at `de2ef8efb72b4a07e6c4226f549405b58e4139f9`, aligned with `crates/particlesimulation/src/{main.rs,case.rs,scene.rs,saved_state.rs}`, `scripts/render_2d_slices.py`, `M1-123` `wcsph/` & `wall_map/` ([validation/runs/M1-123/ARCHITECTURE_PLAN.md](../M1-123/ARCHITECTURE_PLAN.md)), `M1-124` `source_id`/`birth_time_s` ([validation/runs/M1-124/DESIGN_PLAN.md](../M1-124/DESIGN_PLAN.md)), and `M1-125` `material_realized`/`bearings` ([validation/runs/M1-125/DESIGN_PLAN.md](../M1-125/DESIGN_PLAN.md)).
**Backlog item & decisions:** [M1-126](../../../backlog/items/M1-126.md) (Phase B item #4 of 4 — final item of the bounded Phase B delivery milestone), [architecture.md](../../../architecture.md) (§2.1, §2.7, §5.1, §11), [modules/scene_architecture.md](../../../modules/scene_architecture.md), [modules/geometry_architecture.md](../../../modules/geometry_architecture.md), [modules/measurement_architecture.md](../../../modules/measurement_architecture.md), [Decision 0006](../../../docs/decisions/0006-target-system-design-constraints.md), [Decision 0014](../../../docs/decisions/0014-polyform-noncommercial-licence.md), [M1-075](../../../backlog/items/M1-075.md) (zero copyrighted/proprietary CAD or data), [validation/RAW_OUTPUTS.md](../../RAW_OUTPUTS.md), proposed Decision 0037 (Engineering Quality Bar), proposed Decision 0036 (burn-down mode).

---

## 1. Modular Separation of Concerns (`architecture.md` §2.1, §2.7, §5.1, §11)

Per Decision 0006 ("cases are data, not code paths") and Decision 0037 (Engineering Quality Bar), `M1-126` enforces strict boundaries between four cleanly separated components with explicit versioned schemas (`schema_version = "1.0"`) and zero ad-hoc glue scripts:

| Component | Module / File | Owns | Must NOT Contain |
| --- | --- | --- | --- |
| **(a) Domain-neutral STL/Mesh Intake & Validation** | `crates/particlesimulation/src/intake.rs` + CLI `particlesimulation intake` | Binary & ASCII STL parsing (pure Rust, zero LGPL/copyleft deps under `deny.toml`), mandatory `--units m\|mm\|cm\|in` normalization to SI metres, watertight 2-manifold & outward-normal validation (`MeshDiagnostics`), inter-body clearance checks, and deterministic versioned case JSON generation (`schema_version = "1.0"`). | Silent unit guessing, solver kernel launches, gearbox-specific CAD heuristics, or ad-hoc mesh repair without explicit `--fix-winding`. |
| **(b) Cryptographic Provenance Chain & Audit** | `crates/particlesimulation/src/provenance.rs` + CLI `particlesimulation audit` | Canonical JSON serialization & SHA-256 hashing (retaining `saved_state::fnv1a64` for backward-compatible `PSSTATE\0` checkpoint headers), `provenance` block in `run_record.json` and `provenance_manifest.json` (`code`, `case`, `solver_manifest` + `precision_boundaries`, `hardware`, `determinism`, `outputs`), and automated SHA-256 chain & path-leak audit. | Non-deterministic timestamps inside hashed case configs, absolute/worktree paths in manifests, or silent pass on missing/tampered artifacts. |
| **(c) ParaView VTK XML & Deterministic Summary Export** | `crates/particlesimulation/src/export_vtk.rs` / `scripts/export_paraview.py` + CLI `particlesimulation export` | Reading `state_*.bin` (`16 B` `<2f8` header + `N×7` `<f4`), `saved_state.rs` checkpoints (`PSSTATE\0` `f64`), and `--frames` CSVs plus `record.json`; writing standard VTK XML `.vtu` (`UnstructuredGrid`), `.vtp` (`PolyData` at `KinematicTransform(t)`), and `.pvd` (`Collection`); rendering deterministic `report.md` (and optional static `report.html`) with 2D slices via `scripts/render_2d_slices.py`. | Unspecified units, implicit precision truncation without `FieldData` metadata, or proprietary third-party post-processing dependencies. |
| **(d) User-Facing Workflow Guide & Smoke Fixture** | `docs/cad-to-case-workflow.md` (linked from top-level `README.md`) + bundled/generated `M1-075`-clean STL smoke fixture | Step-by-step fresh-checkout instructions from STL intake → hashed case → RTX A2000 GPU run → VTU/VTP/PVD export → summary report → automated provenance audit + repeat-run hash reproduction check. | Proprietary or copyrighted CAD assets (`M1-075` violation) or undocumented manual steps. |

---

## 2. Symbol-Level Blueprint

### 2.1 CAD/STL Geometry Intake & Validation (`crates/particlesimulation/src/intake.rs`)

#### CLI Contract (`main.rs` subcommand dispatch alongside `run`)

```text
particlesimulation intake \
  --housing <housing.stl> \
  [--body <label>:<mesh.stl>[:<omega_rad_s>]]... \
  --units <m|mm|cm|in> \
  --spacing <m> \
  --out-case <case.json> \
  [--fix-winding]
```

- **Zero new LGPL/copyleft dependencies (Decision 0014):** STL parsing (80-byte header + `u32` triangle count + 50-byte LE records for binary; `solid`/`facet normal`/`outer loop`/`vertex`/`endfacet`/`endsolid` for ASCII) is implemented in pure Rust (~180 LOC), requiring zero external crates and keeping `cargo deny --locked check licenses` clean.
- **Mandatory explicit unit flag:** `--units` accepts strictly `m` (`1.0`), `mm` (`1e-3`), `cm` (`1e-2`), or `in` (`0.0254`). Omitting `--units` or passing any other token returns `IntakeError::InvalidUnits` loudly before touching the mesh — zero silent unit guessing.

#### Core Types & Exact Geometric/Topological Diagnostics (`MeshDiagnostics`)

```rust
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LengthUnit { M, Mm, Cm, In }

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum StlFormat { Binary, Ascii }

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MeshDiagnostics {
    pub format: StlFormat,
    pub units_source: LengthUnit,
    pub scale_to_m: f64,
    pub triangle_count: u64,
    pub unique_vertex_count: u64,
    pub degenerate_triangles: u64,
    pub open_edges: u64,
    pub non_manifold_edges: u64,
    pub orientation_mismatches: u64,
    pub watertight: bool,
    pub signed_volume_m3: f64,
    pub volume_m3: f64,
    pub area_m2: f64,
    pub min_m: [f64; 3],
    pub max_m: [f64; 3],
    pub extents_m: [f64; 3],
    pub winding_fixed: bool,
}
```

**Mandatory Validation Rules (`validate_mesh`, all coordinates scaled to FP64 SI metres):**
1. **Finite & non-empty:** Every vertex coordinate `(x, y, z)` must satisfy `is_finite()`; `triangle_count > 0`. Rejects `NaN`/`Inf` or empty files with `IntakeError::NonFiniteVertex` / `IntakeError::EmptyMesh`.
2. **Degenerate triangle rejection:** For each triangle $(\mathbf{v}_0, \mathbf{v}_1, \mathbf{v}_2)$, compute $A_t = \frac{1}{2}\|(\mathbf{v}_1 - \mathbf{v}_0) \times (\mathbf{v}_2 - \mathbf{v}_0)\|_2$ in FP64. Any triangle with $A_t \le 10^{-18}\text{ m}^2$ increments `degenerate_triangles` and fails loudly (`IntakeError::DegenerateTriangle`).
3. **Watertight 2-manifold check:** Quantize each vertex coordinate in SI metres to an integer grid (`round(coord_m * 1e9)` — `1 nm` snapping tolerance) to weld duplicate vertices deterministically. For every undirected edge `(min(u, v), max(u, v))`:
   - `count == 1` → `open_edges += 1` (hole / boundary crack).
   - `count > 2` → `non_manifold_edges += 1` (T-junction / pinched edge).
   - For every edge with `count == 2`, verify the two incident triangles traverse the edge in **opposing directed half-edge order** (`(u -> v)` and `(v -> u)`); otherwise increment `orientation_mismatches`.
   - Watertight requires `open_edges == 0 && non_manifold_edges == 0 && orientation_mismatches == 0`. Any violation fails loudly (`IntakeError::NotWatertight`).
4. **Consistent outward normal check:** Compute closed signed volume in FP64:
   $$V = \frac{1}{6}\sum_{t} \mathbf{v}_{0,t} \cdot (\mathbf{v}_{1,t} \times \mathbf{v}_{2,t})$$
   - If $V \le 0$ and `--fix-winding` is NOT set: fail loudly (`IntakeError::InvertedNormals`).
   - If $V < 0$ and `--fix-winding` IS explicitly set: swap $(\mathbf{v}_1, \mathbf{v}_2)$ on every triangle, negate face normals, recompute $V > 0$, and record `winding_fixed: true` in `MeshDiagnostics` and the provenance manifest.
5. **Bounding box & optional inter-body clearance check:** Record `min_m`, `max_m`, `extents_m`, `area_m2`, and `volume_m3 = |V|`. When `--spacing` is supplied alongside a housing + one or more bodies, verify each body's swept bounding box fits inside the housing interior with clearance $\ge \text{spacing\_m}$ (failing loudly on overlap or protrusion).
6. **Deterministic versioned case config generation (`schema_version = "1.0"`):** Serializes the normalized case JSON with sorted keys (canonical JSON) embedding `schema_version: "1.0"`, input STL `sha256`, `units_source`, `scale_to_m`, `mesh_diagnostics`, and canonical `case_sha256` (computed over the canonical case payload excluding volatile output paths).

---

### 2.2 Full Cryptographic Provenance & Reproducibility Manifest (`crates/particlesimulation/src/provenance.rs`)

Current `saved_state.rs` uses non-cryptographic `fnv1a64` for fast checkpoint corruption checks and `case_fnv1a64` resume matching. `M1-126` **keeps `fnv1a64` intact** for backward-compatible `PSSTATE\0` headers while introducing a cryptographic SHA-256 provenance chain (pure Rust SHA-256 or MIT/Apache `sha2` crate checked by `cargo deny --locked check licenses`) emitted both inside `run_record.json["provenance"]` and as a standalone `provenance_manifest.json` (`schema_version = "1.0"`):

```json
{
  "schema_version": "1.0",
  "code": {
    "git_sha": "<40-char commit SHA from build.rs CODE_REVISION>",
    "git_dirty": false,
    "crate_version": "0.1.0",
    "rustc_version": "<rustc --version>",
    "cuda_toolkit_version": "<nvcc --version>"
  },
  "case": {
    "schema_version": "1.0",
    "canonical_json_sha256": "<64-hex SHA-256 of canonical case JSON>",
    "case_fnv1a64": "<16-hex legacy saved_state::case_hash>",
    "input_geometries": [
      {
        "role": "housing",
        "relative_path": "cases/stl_smoke/housing.stl",
        "sha256": "<64-hex SHA-256>",
        "size_bytes": 684,
        "units_source": "mm",
        "winding_fixed": false
      }
    ]
  },
  "solver_manifest": {
    "promoted_default_stack": "listless_slim_f32 + wall_map_fast_sparse_half_f16 + reorder_every=32",
    "active_options": {
      "precision": "f32",
      "cfl": 0.41,
      "h_ratio": 1.5,
      "reorder_every": 32,
      "guard_interval_steps": 64
    },
    "precision_boundaries": {
      "state_pos_vel_rho": "f64",
      "mass_ledger_and_bearings": "f64",
      "kinematics": "f64",
      "fluid_wall_rates": "f32",
      "sparse_wall_map_storage": "f16"
    }
  },
  "hardware": {
    "device_name": "NVIDIA RTX A2000 12GB",
    "pci_bus_id": "0000:xx:00.0",
    "compute_capability": "sm_86",
    "driver_version": "<driver>",
    "peak_vram_mib": 340.0,
    "gq_lease_id": "<optional $GQ_LEASE_ID>"
  },
  "determinism": {
    "deterministic_mode": true,
    "rng_seed": 0,
    "reorder_every": 32,
    "parallel_reduction_notes": "FP64 MassLedger & host reductions; GPU atomicAdd float32 rates documented"
  },
  "outputs": [
    {
      "relative_path": "record.json",
      "artifact_kind": "run_record",
      "size_bytes": 4096,
      "sha256": "<64-hex SHA-256>"
    }
  ]
}
```

#### Automated Verifier (`particlesimulation audit <manifest.json> [--root <dir>]`)

1. Validates `schema_version == "1.0"` and presence of all required top-level blocks (`code`, `case`, `solver_manifest`, `hardware`, `determinism`, `outputs`).
2. Rejects any absolute path, `..` traversal, or `/work/` / `worktree` path leak in `input_geometries[*].relative_path` or `outputs[*].relative_path`.
3. Recomputes SHA-256 for every listed input geometry and output artifact from disk and compares byte-for-byte against the manifest digest.
4. Fails loudly (non-zero exit code + itemized mismatch list) on any missing file, size mismatch, 1-byte tamper, or path leak.

---

### 2.3 ParaView VTK XML (`.vtu` / `.vtp` / `.pvd`) & Deterministic Summary Report Exporter

Implemented cleanly as `crates/particlesimulation/src/export_vtk.rs` (CLI `particlesimulation export`) with a matching pure-stdlib Python exporter/validator (`scripts/export_paraview.py` / `verify_m1_126.py`) for offline verification and report assembly.

#### Supported Snapshot Inputs (Aligned with `de2ef8e`, `M1-124`, `M1-125`)
- `state_*.bin` (from `scripts/render_2d_slices.py` format: 16-byte LE `<2f8` header `(N, time_s)` + `N × 7` LE `<f4` `(x, y, z, vx, vy, vz, p)`).
- `saved_state.rs` checkpoints (`PSSTATE\0` format, FP64 canonical state + `M1-124` `source_id`/`birth_time_s` + `M1-125` `BearingState`).
- `--frames` CSV snapshots (`x,y,z,vx,vy,vz,rho,p,...`).

#### ParaView VTK XML Formats (ASCII or Base64 Appended, Standard ParaView 5.x Compatible)

1. **Particles — `.vtu` (`<VTKFile type="UnstructuredGrid" version="0.1" byte_order="LittleEndian">`):**
   - `<FieldData>`: `time_s` (`Float64`, SI `s`), `units` (`String` = `"SI"`), `git_sha` (`String`), `case_sha256` (`String`), `precision_encoding` (`String` = `"Float64"` lossless or `"Float32"` documented).
   - `<Piece NumberOfPoints="N" NumberOfCells="N">`:
     - `<Points>`: `<DataArray type="Float64|Float32" Name="Points" NumberOfComponents="3" format="ascii">` (`x y z` in `m`).
     - `<PointData>`:
       - `velocity` (`Float64|Float32`, `NumberOfComponents="3"`, `m/s`)
       - `speed` (`Float64|Float32`, `NumberOfComponents="1"`, `m/s`, $\|\mathbf{v}\|_2$)
       - `density` (`Float64|Float32`, `NumberOfComponents="1"`, `kg/m^3`)
       - `pressure` (`Float64|Float32`, `NumberOfComponents="1"`, `Pa`)
       - `source_id` (`UInt8` or `Int32`, `NumberOfComponents="1"`, `M1-124` provenance tag; `0` if single-source)
       - `body_tag` (`Int32`, `NumberOfComponents="1"`, `0` for fluid, `1..K` for wall groups)
     - `<Cells>`: `connectivity` (`0..N-1`), `offsets` (`1..N`), `types` (`1` = `VTK_VERTEX` for every particle).
2. **Rigid Bodies — `.vtp` (`<VTKFile type="PolyData" version="0.1" byte_order="LittleEndian">`):**
   - `<FieldData>`: `body_label` (`String`), `time_s` (`Float64`, `s`), `omega_rad_s` (`Float64`, `rad/s`), `units` (`String` = `"SI"`).
   - `<Piece NumberOfPoints="V" NumberOfVerts="0" NumberOfLines="0" NumberOfStrips="0" NumberOfPolys="T">`:
     - `<Points>`: triangulated STL / analytic rigid-body vertices transformed to exact snapshot pose `KinematicTransform(t)` in SI metres (`Float64`).
     - `<Polys>`: `connectivity` (3 vertex indices per triangle) and `offsets` (`3, 6, ..., 3T`).
3. **Time Series — `.pvd` (`<VTKFile type="Collection" version="0.1" byte_order="LittleEndian">`):**
   - `<Collection>` containing `<DataSet timestep="{t:.6f}" group="" part="{part_idx}" file="{relative_path}"/>` linking all particle `.vtu` frames (`part="0"`) and rigid-body `.vtp` frames (`part="1..K"`) using strictly repo-relative paths.

#### Deterministic Summary Report (`report.md` / optional static `report.html`)

Generated deterministically from `record.json` + `provenance_manifest.json` + 2D slice PNGs (`scripts/render_2d_slices.py`):
1. Case & geometry metadata (STL `MeshDiagnostics`, units normalization, `material_realized` from `M1-125` when present).
2. Key engineering metrics (particle counts, flow/torque/hold-up summary, peak velocity, runtime & GPU-h/s).
3. Ledger & health gate verification table (`acceptance.pass`, `ledger_closes_every_step`, `housing_inside`, `runaways_pct`, `peak_vram_mib`).
4. Embedded 2D spatial particle slices (`![...](slices_*.png)`).
5. Complete cryptographic provenance block (`git_sha`, `case_sha256`, input STL SHA-256s, solver `precision_boundaries`, and output artifact SHA-256s).

---

### 2.4 End-to-End Smoke Fixture & User Documentation (`docs/cad-to-case-workflow.md`)

- **Fixture (`M1-075`-clean, zero proprietary CAD):** A deterministically generated watertight STL pair — an enclosed rectangular housing (`120 × 100 × 60 mm`, 12 triangles) and a rotating cylindrical rotor (`r = 25 mm`, `L = 40 mm`, 64-facet watertight triangulated cylinder) — stored or generated reproducibly in `mm` to exercise unit normalization (`--units mm`), watertightness validation, case generation, RTX A2000 GPU run (`dp = 2.0 mm`, `t_end = 0.30 s`), VTU/VTP/PVD export, summary report generation, and `particlesimulation audit`.
- **Documentation (`docs/cad-to-case-workflow.md`, linked from top-level `README.md`):** Documents prerequisites, exact CLI commands, ParaView loading instructions (`.pvd`), provenance audit workflow, and repeat-run verification on a fresh checkout.

---

## 3. Explicit Precision Boundary Table (Decision 0037 Precision Bar, SI Units)

| Data / Computation Domain | Precision | Module / File | SI Units & Invariant |
| --- | --- | --- | --- |
| STL vertex parsing, unit scaling (`mm`/`cm`/`in` → `m`), signed volume $V$, area $A$, bounds | **FP64 (`f64`)** | `intake.rs` | `m`, `m^2`, `m^3`; quantized vertex welding at `1 nm` (`1e-9 m`), degenerate threshold `1e-18 m^2`, volume accuracy `< 1e-12` rel. |
| Canonical JSON & cryptographic artifact hashing | **Exact byte-stream (`SHA-256`)** | `provenance.rs` | 64-hex lowercase digest; sorted keys, zero non-deterministic timestamps in case config; legacy `fnv1a64` kept for `PSSTATE\0` headers. |
| Canonical particle state (`x, y, z, vx, vy, vz, rho`) & checkpoints | **FP64 (`f64`)** | `DeviceParticles`, `saved_state.rs` | `m`, `m/s`, `kg/m^3`; bit-exact `f64::to_bits()` checkpoint serialization. |
| `MassLedger`, bearing hold-up (`M1-125`), rigid-body `KinematicTransform(t)` | **FP64 (`f64`) + `u64`** | `pool.rs`, `bearings.rs`, `kinematics.rs` | `kg`, `m`, `rad/s`; `<= 1e-12 kg` & `0`-particle closure; exact rigid-body pose transforms. |
| Fluid-fluid & wall-map viscous/pressure rates | **FP32 (`float`)** | `kernels/listless_slim.cu`, `kernels/wall_map_fast.cu` | `m/s^2`, `kg/(m^3 s)`; promoted default stack (`M1-115`, `M1-122`). |
| Narrow-band `4×4×4` sparse `WallMap` tables | **FP16 (`__half` / `u16`)** | `wall_map/sparse.rs`, `wall_map_fast_sparse_half.ptx` | Decoded to FP32 in registers before trilinear interpolation (`0 B` spill). |
| ParaView `.vtu` particle export (`Points`, `velocity`, `speed`, `density`, `pressure`) | **FP64 (`Float64`, lossless) or documented FP32 (`Float32`)** | `export_vtk.rs` / `scripts/export_paraview.py` | `m`, `m/s`, `kg/m^3`, `Pa`; `precision_encoding` & `units = "SI"` recorded in `<FieldData>`; `0` diff (FP64) or `<= 1e-6` rel (FP32) round-trip. |
| ParaView `.vtp` rigid-body surface export | **FP64 (`Float64`)** | `export_vtk.rs` / `scripts/export_paraview.py` | `m`, `s`, `rad/s`; transformed via FP64 `KinematicTransform(t)`. |

---

## 4. Recommended 3-Stage Atomic Execution Plan for `M1-126`

1. **Stage 1 — STL Intake, Watertight/Unit Validator & Canonical Case Hashing (CPU-Only):**
   - Implement `crates/particlesimulation/src/intake.rs` (binary & ASCII STL parser, mandatory `--units`, `MeshDiagnostics`, watertight 2-manifold + outward-normal check, `--fix-winding`, clearance check, canonical JSON `schema_version = "1.0"`).
   - Wire `particlesimulation intake` subcommand into `crates/particlesimulation/src/main.rs`.
   - Host unit tests covering binary/ASCII watertight fixtures, unit conversions (`m`/`mm`/`cm`/`in`), and loud rejection of open-edge, non-manifold, degenerate, inverted-normal, `NaN`/`Inf`, and missing/unknown-unit inputs; verify `cargo test --workspace` and `cargo deny --locked check licenses`.
2. **Stage 2 — Cryptographic SHA-256 Provenance, `audit` Verifier & VTK/Report Exporter (CPU-Only):**
   - Implement `crates/particlesimulation/src/provenance.rs` (SHA-256 chain, `provenance` block in `run_record.json` & `provenance_manifest.json`, `particlesimulation audit` verifier with 1-byte tamper & path-leak rejection).
   - Implement `crates/particlesimulation/src/export_vtk.rs` (and/or `scripts/export_paraview.py` + `particlesimulation export`) emitting `.vtu`, `.vtp`, `.pvd`, and deterministic `report.md`.
   - Host round-trip tests verifying VTK XML parsing, exact particle counts, field bounds (`<= 1e-6` rel FP32 / `0` FP64), SI `FieldData`, tamper detection, and repeatability.
3. **Stage 3 — End-to-End Fresh-Checkout RTX A2000 GPU Smoke Run, Repeatability & Docs:**
   - Freeze `validation/runs/M1-126/RULES.md` (after `M1-125` closes).
   - Run the generated `M1-075`-clean STL smoke fixture end-to-end on RTX A2000 (`gq run -c gpu.a2000`): `intake -> hashed case -> GPU run -> VTU/VTP/PVD export -> report -> audit`, plus repeat-run hash/chain reproduction check.
   - Write `docs/cad-to-case-workflow.md` and link it from top-level `README.md`.
   - Render inline 2D particle slices via `scripts/render_2d_slices.py`, evaluate all 8 gates via `verify_m1_126.py --evaluate`, and publish `SUMMARY.md`, `result.json`, SHA-256 manifest, and `review/index.html` entry.
