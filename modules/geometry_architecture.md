# geometry — Architecture

| | |
|---|---|
| Layer | Scene & geometry |
| Origin | Borrowed (SPlisHSPlasH volume maps; SPHinXsys level-set particle generation; DualSPHysics mDBC concept) |
| Depends on | core_runtime, scene |
| Used by | fluid_solver, wall_film, mesh_zone, bearings, measurement, adaptive_resolution |

## Purpose

Represent every solid body as a precomputed field in its own frame so that particles can query distance, normal, boundary volume and wall velocity cheaply each step — within the resolved gap and time-step range. Generate the initial liquid particle distribution.

## Scope

**In scope:** body-frame SDFs, volume maps, boundary query kernels, broad-phase body culling, wall boundary condition support data (mirror points), surface meshes for film and wetted maps, initial particle generation and relaxation.

**Non-goals:** the pressure/viscosity formulations that consume boundary data (fluid_solver).

## Prior art

- Bender et al., volume maps for SPH boundary handling (SPlisHSPlasH).
- SPHinXsys level-set geometry and particle relaxation for body-fitted distributions.
- DualSPHysics modified dynamic boundary conditions (mDBC): ghost nodes mirrored across the wall.

## Design

### Body-frame fields
- For each body: narrow-band SDF φ (negative inside solid) on a sparse grid (NanoVDB-style bricks), plus a **volume map** V_b(φ) giving the boundary's kernel-weighted volume contribution at each sample.
- Grid spacing ≤ 0.5 × particle spacing near surfaces; finer near sharp features (tooth tips, edges) by local refinement.
- Fields are computed once at setup and cached on disk keyed by mesh hash and resolution.

### Query per step
1. **Broad phase:** world-space bounding volumes of bodies (updated from kinematics) → candidate bodies per cell.
2. **Narrow phase:** transform particle position to body frame (inverse transform), interpolate φ, ∇φ, V_b.
3. Output per particle: up to K closest boundary contacts `{body, φ, n, V_b, v_wall}` where `v_wall = ω × r + v_o` from scene.
4. Meshing gears and close bodies: both bodies contribute; contacts are not merged.

### Wall boundary support
- **Volume-map boundaries** (default for DFSPH): boundary contribution to density and pressure from V_b.
- **SDF-mirrored ghost nodes** (mDBC-style, for Riemann WCSPH): with distance positive in fluid and the normal pointing into fluid, reflecting a fluid point across a planar wall places its ghost in solid. Reconstruct the ghost state from fluid-side samples and the prescribed wall velocity. Check the sign, sample side and no-slip velocity on a translating plane before testing curved walls.
- **Free-slip** option for symmetry planes.

### Surface meshes
- Retained per body in body frame for wetted-area maps (measurement) and as the film domain (wall_film).
- Face groups preserved from CAD for region definitions.

### Particle generation
1. Lattice fill of the oil region (below fill level, outside all solids by SDF).
2. Optional level-set relaxation (SPHinXsys-style) to obtain body-fitted, uniform distributions near curved walls.
3. Mass assignment from rest density and particle volume.
4. Settling phase handled by sector_phases.

## Interfaces

- `BodyField::build(mesh, resolution)` → cached field.
- `BoundaryQuery::execute(ctx) -> BoundaryContacts` (implements `Boundary`).
- `ParticleGenerator::fill(scene.fill, spacing) -> ParticleSet`.
- `SurfaceMesh` access per body.

## Configuration (case keys)

```toml
[geometry]
sdf_spacing_ratio = 0.5          # SDF cell / particle spacing
feature_refinement = true
boundary_model = "volume_map"    # or "mirrored_ghost"
max_contacts_per_particle = 4
relax_initial_fill = true
```

## Verification and acceptance

- SDF accuracy: |φ − exact distance| < 0.05 × spacing in the narrow band on analytic shapes (sphere, cylinder, involute tooth).
- Hydrostatic tank: particles at rest, max velocity below threshold, pressure within 2% of ρgh.
- Rotating cylinder in fluid: no particle penetration; wall velocity correctly imposed.
- Meshing gear pair at fine resolution: zero particles inside solids over a full mesh cycle.
- Relaxed fill: density deviation below 1% near curved walls.

## Risks and open questions

- **S1 spike:** fidelity at involute tooth tips and in backlash gaps narrower than one spacing — determines the refinement policy and when mesh_zone must take over.
- Memory of high-resolution SDFs for large castings; brick sparsity must be effective.
- Choice of default boundary model per solver scheme may need revisiting after fluid_solver benchmarks.
