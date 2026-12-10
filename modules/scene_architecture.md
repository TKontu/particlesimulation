# scene — Architecture

| | |
|---|---|
| Layer | Scene & geometry |
| Origin | Borrowed (DualSPHysics motion definitions) + new (kinematics derived from gear data) |
| Depends on | core_runtime |
| Used by | geometry, fluid_solver, mesh_zone, bearings, sector_phases, measurement, learning |

## Purpose

Describe rigid bodies, prescribed motions, fluid fill and observation regions. A tank or rotating cylinder can use the core case schema directly. The gearbox application translates gear data into this same representation.

## Scope

**In scope:** CAD import and conversion, optional body labels, kinematic tree, gearbox adapter for gear-train speed derivation, motion profiles, named regions, oil fill specification, case schema and Python case API, case validation.

**Non-goals:** SDF generation (geometry), material properties (materials), run phase logic (sector_phases).

## Prior art

- DualSPHysics XML motion definitions (rotation, acceleration, file-driven motion, nested motion).
- Gear-train kinematics: Willis equation for planetary stages, mesh-pair pitch-line velocity constraints.

## Design

### CAD pipeline
1. Input: STEP assemblies (preferred) or per-body STL/OBJ.
2. STEP → triangulated surface per body via OpenCascade (tessellation tolerance tied to particle spacing).
3. Mesh checks: watertightness, orientation, self-intersections; repair where possible, otherwise report.
4. Body tagging by assembly name patterns or explicit mapping in the case file.

### Kinematic tree
- Nodes: bodies; edges: joints (`fixed`, `revolute{axis, origin}`).
- Body speeds defined by joint profiles. The optional gearbox adapter derives those profiles from gear data:
  - Each gear declares `z`, module, helix angle, pressure angle, and the shaft or carrier it sits on.
  - Mesh pairs and fixed members (e.g. ring gear) define constraints.
  - A linear solver computes all angular velocities from one or more input speeds (Willis equation for planetary stages).
- Planets are children of the carrier: world transform = carrier rotation ∘ planet spin.
- Consistency check: pitch-line velocities of each mesh pair match within tolerance.

### Motion profiles
- `constant`, `ramp{from, to, duration}`, `stop{deceleration}`, `table{t, rpm}` (from measured run-down curves), `script` (Python callable evaluated at phase boundaries into a table).
- Profiles are per phase and attached to input shafts; derived speeds follow automatically.

### Regions
- Named geometric regions: boxes, cylinders, planes, surface patches (by body and face group), SDF-defined volumes.
- Used by gauges (measurement), emitters/sinks (network_coupling, bearings), refinement zones (adaptive_resolution), sub-model zones (mesh_zone).

### Oil fill
- By static oil level (height in world frame), by volume (solved for level by bisection on the SDF-clipped volume), or by explicit region.
- Optional initial settling phase to remove lattice artefacts.

### Case schema
- Declarative TOML/YAML case file, versioned, plus an equivalent Python API (`particlesimulation.Case`).
- Case hash computed from normalized content for the run database.
- Validation pass: references resolve, kinematics consistent, units sane, regions inside the domain.

## Interfaces

- `Scene::bodies()` → body list with optional labels, wall material, surface mesh (body frame).
- `KinematicTree::state(t)` → transforms, angular velocities, point-velocity function per body.
- `Scene::regions()` → named region objects.
- `Scene::fill()` → fill specification for geometry particle generation.

## Configuration (gearbox application input, translated before core validation)

```toml
[[body]]
name = "pinion"
labels = ["gear"]
mesh = "cad/pinion.stl"
wall = "steel_ground"
gear = { z = 23, module = 8.0e-3, helix_deg = 12.0, pressure_angle_deg = 20.0 }
parent = "input_shaft"

[[mesh_pair]]
a = "pinion"
b = "wheel"

[[input]]
body = "input_shaft"
profile = { type = "constant", rpm = 1480 }

[fill]
mode = "level"
z = 0.215
```

## Verification and acceptance

- Planetary and multi-stage ratio tests vs analytical results (exact to round-off).
- Mesh-pair pitch-line velocity consistency on all reference cases.
- Transform continuity across profile segments (no jumps in angle; velocity continuous for ramps).
- Fill-by-volume reproduces target volume within 0.5%.
- Case file round-trip (file → API → file) is lossless; hash stable.

## Risks and open questions

- STEP tessellation of large castings can produce very large meshes; may need decimation tied to spacing.
- Helical and bevel gear data model must be rich enough for mesh_zone without becoming a gear-design tool.
- Measured run-down curves vary; profile tables need smoothing.
