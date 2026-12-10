# particlesimulation — System Architecture

> Project name: **particlesimulation**. A GPU-accelerated particle (SPH) simulator for viscous liquids interacting with static and moving rigid geometry in enclosed or partly enclosed domains. Gearbox oil splash, distribution, collection and drainage is the **first reference application**, not the product's boundary (see [docs/decisions/0001-generic-engine.md](docs/decisions/0001-generic-engine.md)).

---

The [roadmap](todo.md) defines the first release as a CLI-driven, single-GPU sump comparison. The modules and repository layout below describe the longer-term design.

## 1. Purpose

Provide a generic, validated particle-based engine for free-surface liquid flow around static and kinematically driven rigid bodies, with in-kernel measurement and quantified uncertainty. Application-specific models live in application layers on top of a domain-neutral core.

**First reference application — gearbox lubrication.** It drives the initial milestones and validation and must answer, with quantified confidence:

- Where does oil go when gears, flinger rings and carriers rotate?
- How much oil reaches each bearing, trough, collector and drain?
- How does oil drain back after shutdown, and where does it hold up?
- What are the churning (and optionally windage) losses, at least relative between design variants?
- Which design variant (ribs, troughs, collector lips, flinger rings, fill level) performs best?

## 2. Design principles

1. **Generic core, application layers.** The core (runtime, scene, geometry, materials, fluid solver, thermal, measurement) is domain-neutral: no gear-, oil- or housing-specific concepts in its interfaces. Application models (gearbox: mesh zone, bearings, sector phases, gear-data kinematics, oil library presets) are separate modules that plug into the core. Generality is still bounded: liquids plus rigid bodies; elastic solids remain out of scope.
2. **Reuse established implementations.** Start each numerical feature with the relevant upstream implementation and example in §14. Use a compatible library directly when it fits the device and data path. Where a CUDA port is needed, preserve the documented discretisation, boundary conventions and reference case. The reference application motivates work on wall film, mesh zones, bearings, provenance and network coupling. Each extension needs a measurable gap in the baseline.
3. **Validation first.** Every module ships with verification benchmarks with known answers and numeric acceptance criteria before it is integrated.
4. **Measurement first.** Engineering quantities are computed in-kernel, every step, on the GPU. Full particle dumps are optional and subsampled.
5. **Honest uncertainty.** Splash is chaotic. Outputs are time-averaged statistics with confidence intervals, and ensembles where needed.
6. **Python-facing, Rust-hosted, CUDA-executed.** Cases are Python scripts or declarative case files; the host runtime is Rust; physics runs in CUDA kernels.
7. **Reproducible.** Versioned case files, recorded code version, seeded randomness and a deterministic mode.
8. **Clean licensing.** Record the upstream version and applicable notices for dependencies and adapted code, including component-specific terms. MIT/Apache implementations may be reused with attribution. DualSPHysics serves as an external reference solver under project policy.

## 3. Scope

**In scope**
- Weakly compressible (Riemann) and implicit (DFSPH) SPH for viscous liquids (oil first)
- Static and kinematically driven rigid bodies (e.g. gears, flinger rings, shafts, carriers, planets, mixers, tanks)
- Wall adhesion, surface tension, temperature-dependent viscosity, thermal transport
- Wall film (generic)
- Gearbox application sub-models: mesh zone, bearings
- Sector symmetry, multi-phase run scripts (operate → shutdown → drain)
- Coupling to an external hydraulic/lubrication network solver
- Surrogates, calibration and design-loop tooling

**Out of scope (non-goals)**
- Elastic or deformable solids, structural FEA
- Free-stream inflow/outflow boundaries beyond simple emitters and sinks
- Foam and aeration physics (beyond tracking entrained-air indicators)
- Real-time interactive simulation
- General-purpose CFD replacement

## 4. System overview

```
┌──────────────────────────────────────────────────────────────────────┐
│ LEARNING & DESIGN      learning  ·  (run database, calibration,      │
│                        surrogates, design loop)                      │
├──────────────────────────────────────────────────────────────────────┤
│ MEASUREMENT & COUPLING measurement  ·  network_coupling              │
├──────────────────────────────────────────────────────────────────────┤
│ APPLICATION (gearbox)  mesh_zone  ·  bearings  ·  sector_phases      │
├──────────────────────────────────────────────────────────────────────┤
│ PHYSICS CORE           fluid_solver · adaptive_resolution · thermal  │
│                        wall_film · air_coupling (optional)           │
├──────────────────────────────────────────────────────────────────────┤
│ SCENE & GEOMETRY       scene  ·  geometry  ·  materials              │
├──────────────────────────────────────────────────────────────────────┤
│ RUNTIME                core_runtime (Rust host, CUDA, neighbour      │
│                        search, scheduler, multi-GPU, Python API)     │
└──────────────────────────────────────────────────────────────────────┘
  Cross-cutting: validation (verification, validation, regression, performance)
```

### Module index

| Module | Layer | Origin | Architecture | TODO |
|---|---|---|---|---|
| core_runtime | Runtime | Borrowed patterns (DualSPHysics, SPlisHSPlasH, Warp) | [link](modules/core_runtime_architecture.md) | [link](modules/core_runtime_todo.md) |
| scene | Scene & geometry | Borrowed + new (gear-data kinematics) | [link](modules/scene_architecture.md) | [link](modules/scene_todo.md) |
| geometry | Scene & geometry | Borrowed (volume maps, level-set generation) | [link](modules/geometry_architecture.md) | [link](modules/geometry_todo.md) |
| materials | Scene & geometry | New | [link](modules/materials_architecture.md) | [link](modules/materials_todo.md) |
| fluid_solver | Physics core | Borrowed (Riemann WCSPH, DFSPH, implicit viscosity) | [link](modules/fluid_solver_architecture.md) | [link](modules/fluid_solver_todo.md) |
| adaptive_resolution | Physics core | Borrowed (VRes, split/merge) | [link](modules/adaptive_resolution_architecture.md) | [link](modules/adaptive_resolution_todo.md) |
| thermal | Physics core | Borrowed + new (viscous heating, heat sources) | [link](modules/thermal_architecture.md) | [link](modules/thermal_todo.md) |
| wall_film | Physics core | **New (research)** | [link](modules/wall_film_architecture.md) | [link](modules/wall_film_todo.md) |
| air_coupling | Physics core | Borrowed concept, optional | [link](modules/air_coupling_architecture.md) | [link](modules/air_coupling_todo.md) |
| mesh_zone | Gearbox models | **New (research)** | [link](modules/mesh_zone_architecture.md) | [link](modules/mesh_zone_todo.md) |
| bearings | Gearbox models | New | [link](modules/bearings_architecture.md) | [link](modules/bearings_todo.md) |
| sector_phases | Gearbox models | New | [link](modules/sector_phases_architecture.md) | [link](modules/sector_phases_todo.md) |
| measurement | Measurement & coupling | Borrowed + new (provenance) | [link](modules/measurement_architecture.md) | [link](modules/measurement_todo.md) |
| network_coupling | Measurement & coupling | New | [link](modules/network_coupling_architecture.md) | [link](modules/network_coupling_todo.md) |
| learning | Learning & design | New | [link](modules/learning_architecture.md) | [link](modules/learning_todo.md) |
| learned_solver | Optional research | Learned acceleration of classical implicit solves | [link](modules/learned_solver_architecture.md) | [link](modules/learned_solver_todo.md) |
| validation | Cross-cutting | New | [link](modules/validation_architecture.md) | [link](modules/validation_todo.md) |

## 5. Core data model

### 5.1 Units and frames
- SI units throughout (m, kg, s, K, Pa).
- **World frame**: inertial frame chosen by the case; gravity vector defined here.
- **Body frames**: one per rigid body; signed distance fields, volume maps and surface meshes live in body frames and never move. Each step only the body transform changes.

### 5.2 Particle store (structure of arrays, on device)

| Field | Type | Notes |
|---|---|---|
| `x` | f32×3 | Position (world) |
| `v` | f32×3 | Velocity |
| `m` | f32 | Mass |
| `h` | f32 | Smoothing length (variable with adaptive resolution) |
| `rho` | f32 | Density |
| `p` | f32 | Pressure |
| `T` | f32 | Temperature |
| `mat` | u16 | Material id |
| `tag_src` | u16 | Provenance: last body or emitter that imparted significant momentum |
| `age` | f32 | Optional time since crossing a named region or emission |
| `flags` | u32 | Solver state such as free surface or near wall. Extensions register their own state. |
| solver scratch | various | DFSPH factors, Riemann intermediates, density derivative |

Accumulations that need high precision (gauge totals, mass ledgers, energy balance) use f64.

### 5.3 Bodies and kinematics
- `Body { id, parent, joint, labels, wall_material, sdf, volume_map, surface_mesh }`
- Labels are optional case metadata. The gearbox application interprets labels such as gear or housing and supplies joint motion to the core.
- `KinematicTree` evaluates world transform, angular velocity and point velocity `v(x) = v_o + ω × (x − x_o)` for each body at time t.

### 5.4 Other core entities
- `Material` (liquid and wall properties, calibrated adhesion) — see materials.
- `Region` (named volumes, planes, surfaces used by gauges, emitters, sinks, sub-models).
- `Emitter` / `Sink` (particle sources and removals: nozzles, network inlets, bearing outflows, drains).
- `Phase` (a segment of a run script with its own solver settings, motion profiles and outputs).
- `Case` (complete, versioned description: scene, materials, phases, outputs, seeds).

## 6. Simulation step pipeline

Executed per step by the scheduler in `core_runtime`. Stages are pluggable; disabled modules are skipped. The sequence below has a validity constraint. If a stage inserts, deletes, reorders or moves particles beyond the search margin, refresh affected indices, neighbours and contacts before the next consumer. Include a same-step source/sink case in scheduler verification.

1. **Kinematics update** — body transforms and velocities at t (scene).
2. **Reorder and neighbour search** — periodic Morton sort, cell lists (core_runtime), including periodic/sector halos (sector_phases).
3. **Boundary query** — per particle, candidate bodies by broad phase, then body-frame SDF / volume-map lookup (geometry).
4. **Sub-model sources and sinks** — mesh-zone sinks and jets, bearing absorption and emission, network inlets and drains (mesh_zone, bearings, network_coupling).
5. **Density and pressure** — Riemann WCSPH or DFSPH (fluid_solver).
6. **Viscosity, surface tension, adhesion** — explicit or implicit (fluid_solver, materials).
7. **Wall-film exchange and film update** — particle↔film transitions and film solve (wall_film).
8. **Air coupling** — drag and momentum exchange (air_coupling, optional).
9. **Integration and particle shifting** (fluid_solver).
10. **Thermal update** — possibly sub-cycled (thermal).
11. **Adaptive resolution** — split/merge at its own cadence (adaptive_resolution).
12. **Provenance update and gauge accumulation** (measurement).
13. **Output, checkpoints, phase transitions, steady-state checks** (measurement, sector_phases).

## 7. Time stepping strategy

- **Riemann WCSPH**: dual-criteria stepping — an advective step for neighbour and boundary updates, with acoustic sub-steps for pressure relaxation.
- **DFSPH**: advective CFL plus implicit viscosity; larger steps suited to drainage and high-viscosity oils.
- **Phase-level switching**: high-speed splash phases default to Riemann WCSPH; drain phases default to DFSPH. State handoff happens through a checkpoint.
- **Multi-rate stepping** (advanced): regions near fast-moving teeth take smaller steps than the bulk sump.
- **Thermal and film sub-cycling**: these advance on their own stable steps, synchronised at coupling points.

## 8. Module interfaces (Rust sketch)

```rust
/// A pipeline stage executed once per (sub)step.
pub trait Stage {
    fn name(&self) -> &str;
    fn prepare(&mut self, ctx: &mut SimContext) -> Result<()>;   // allocate, upload
    fn execute(&mut self, ctx: &mut SimContext, dt: f64) -> Result<()>;
    fn max_stable_dt(&self, ctx: &SimContext) -> Option<f64>;     // contributes to dt control
}

/// Boundary representation used by the solver.
pub trait Boundary {
    fn query(&self, ctx: &SimContext, out: &mut BoundaryContacts) -> Result<()>;
}

/// Source/sink providers (mesh zone, bearings, network inlets, drains).
pub trait MassExchange {
    fn exchange(&mut self, ctx: &mut SimContext, dt: f64, ledger: &mut MassLedger) -> Result<()>;
}

/// Gauge contract for measurement.
pub trait Gauge {
    fn accumulate(&mut self, ctx: &SimContext, dt: f64) -> Result<()>;
    fn flush(&mut self, sink: &mut dyn OutputSink) -> Result<()>;
}
```

All mass-changing operations go through a global `MassLedger` so conservation can be checked every step.

## 9. Technology stack

| Concern | Choice | Notes |
|---|---|---|
| Host runtime | Rust | Scheduling, memory, I/O, coupling, safety |
| Kernels | CUDA C++ loaded via `cudarc` | Optional prototype path in NVIDIA Warp |
| Python API | PyO3 + maturin | Cases as scripts; zero-copy via DLPack |
| Multi-GPU | NCCL / CUDA peer copies | Spatial domain decomposition |
| Geometry | OpenCascade (STEP), gmsh/FreeCAD (meshing), NanoVDB-style sparse grids | |
| Output | Zarr or HDF5; VTK on demand | |
| Surfaces | splashsurf | Particle-to-mesh reconstruction |
| Post-processing | xarray, numpy, pyvista, ParaView | |
| Coupling | In-process Python API; optional preCICE adapter | |
| Learning | scikit-learn / GPyTorch / BoTorch; PyTorch for learned simulators | |
| CI | GPU runner; fast and long-running benchmark tiers | |

## 10. Repository layout at full scope

```
particlesimulation/
  crates/
    runtime/          # core_runtime
    scene/            # scene + kinematics
    geometry/         # SDF, volume maps, particle generation
    materials/
    solver/           # fluid_solver
    adaptive/         # adaptive_resolution
    thermal/
    film/             # wall_film
    air/              # air_coupling
    meshzone/
    bearings/
    sector/           # sector_phases
    measure/          # measurement
    coupling/         # network_coupling
  kernels/            # CUDA sources per module
  python/particlesimulation/    # Python package: case API, post-processing, learning
  validation/         # benchmark cases, references, experiment data
  docs/
```

## 11. Data and outputs

- **Run record**: case file, code version, hardware, seeds, solver logs, mass/energy ledgers.
- **Gauge time series**: Zarr/HDF5, one group per gauge, with online statistics.
- **Provenance matrix**: source tag → receiving gauge flux shares.
- **Wetted-surface maps**: per body, per surface element.
- **Snapshots**: subsampled particle states; optional surface meshes.
- **Run report**: auto-generated summary (key quantities with confidence intervals, plots, ledger checks).

## 12. Verification and validation

The `validation` module owns the benchmark catalogue, the experiment ladder and the CI tiers. Each module document lists its own verification cases and acceptance criteria; validation aggregates them into a single report. The framework follows ASME V&V 20 practice: verification (code solves the model), validation (model matches reality), and uncertainty statements including resolution convergence. Reference data, metrics, uncertainty, and operating conditions are specified per benchmark. The first independent gearbox comparison and the open resource decisions are tracked in [the roadmap](todo.md).

## 13. Key technical risks

| Risk | Module | Mitigation |
|---|---|---|
| Particle ↔ film transitions unstable or non-conservative on cast housings | wall_film | Standalone spike with analytic benchmarks; mass ledger; hysteresis |
| Mesh-zone sub-model not resolution-independent | mesh_zone | Calibrate against resolved references; parametric sweeps |
| SDF accuracy near tooth tips and narrow backlash gaps | geometry | Early spike; adaptive SDF resolution near sharp features |
| Acoustic time-step cost at high tip speeds | fluid_solver | DFSPH for slow phases; dual-criteria; multi-rate stepping |
| Adhesion calibration depends on resolution | materials | Calibrations keyed by model and spacing ratio |
| Noisy particle fluxes destabilise network coupling | network_coupling | Filtering, under-relaxation, implicit iteration option |
| Sector symmetry misused when gravity breaks symmetry | sector_phases | Automatic validity checks and warnings |

## 14. Prior-art map

| Idea | Source lineage | Used in |
|---|---|---|
| Low-dissipation Riemann WCSPH, dual-criteria time stepping | SPHinXsys (Zhang, Hu, Adams) | fluid_solver |
| Level-set particle generation and relaxation | SPHinXsys | geometry |
| Contact factor wetting metric | SPHinXsys gearbox study | measurement |
| DFSPH, implicit viscosity, surface tension and adhesion models | SPlisHSPlasH (Bender, Koschier, Weiler, Akinci) | fluid_solver, materials |
| Volume-map boundaries | SPlisHSPlasH (Bender et al.) | geometry |
| mDBC-style no-slip walls, variable resolution, gauges, motion definitions | DualSPHysics | geometry, adaptive_resolution, measurement, scene |
| Multi-GPU decomposition | DualSPHysics v6, Chrono | core_runtime |
| Thin-film equations on surface meshes | Mesh-based CFD wall-film models (e.g. OpenFOAM finite-area) | wall_film |
| Gear pocketing models | Seetharaman & Kahraman; Diab, Ville & Velex | mesh_zone |
| Hybrid air (grid) + oil (particles) | Commercial practice (FVM air + MPS oil) | air_coupling |
| Learned particle simulators, differentiable SPH | GNS, LagrangeBench, Neural SPH, JAX-SPH | learning |

## 15. Glossary

- **SDF** — signed distance field; negative inside solids by convention used here.
- **Volume map** — precomputed boundary volume contribution per SDF sample, used for density and pressure near walls.
- **WCSPH** — weakly compressible SPH; explicit, acoustic time-step limit.
- **DFSPH** — divergence-free SPH; implicit pressure solve enforcing density and divergence constraints.
- **Provenance tag** — per-particle label of the last body or emitter that drove it.
- **Phase** — one segment of a scripted run (e.g. operate, shutdown, drain).
- **Mass ledger** — global accounting of every mass creation, removal and transfer between representations.
