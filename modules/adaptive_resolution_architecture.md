# adaptive_resolution — Architecture

| | |
|---|---|
| Layer | Physics core |
| Origin | Borrowed (DualSPHysics variable resolution; Vacondio et al. split/merge; continuous adaptivity from graphics research) |
| Depends on | core_runtime, geometry, fluid_solver |
| Used by | mesh_zone, wall_film, measurement |

## Purpose

Put resolution where the physics needs it — gear mesh zones, collector lips, thin layers near walls, free surfaces — and save particles everywhere else, so industrial-size gearboxes fit on available GPUs.

## Scope

**In scope:** static multi-resolution zones, dynamic particle splitting and merging, refinement criteria, variable smoothing length handling, conservation guarantees.

**Non-goals:** neighbour search internals (core_runtime), film representation (wall_film).

## Prior art

- DualSPHysics variable resolution (VRes): fixed zones coupled through buffer regions.
- Vacondio et al.: conservative particle splitting and merging for SPH.
- Continuous adaptivity work in graphics SPH (smoothly varying particle size).
- PreonLab continuous particle size (commercial reference).

## Design

### Level 1 — Static zones
- Zones defined as regions (scene) with target spacing.
- Buffer layers at interfaces where particles are split or merged when crossing.
- Smoothing length per particle; symmetric interaction using averaged h.

### Level 2 — Dynamic split/merge
- Refinement indicator per particle evaluated at a fixed step cadence:
  - distance to designated surfaces (SDF) — mesh zone, collector lips, drain openings;
  - free-surface proximity and local curvature;
  - local layer thickness near walls (thin sheets and films before handoff to wall_film);
  - user regions.
- **Split:** one parent → N daughters on a stencil optimised to minimise density error; mass and momentum conserved exactly; daughters inherit temperature and provenance.
- **Merge:** nearby same-level particles with low refinement indicator → one particle at mass-weighted centroid; mass, momentum conserved; energy loss tracked.
- Hysteresis between split and merge thresholds to prevent cycling.
- Ratio between neighbouring levels limited (e.g. 2:1) for stability.

### Variable h interactions
- Symmetrised kernel (average h or average kernel) to preserve momentum conservation.
- Neighbour search uses multi-level grids from core_runtime.

### Ledger integration
- Every split/merge recorded in the mass ledger (count changes, zero net mass change).

## Interfaces

- `RefinementIndicator` trait (pluggable criteria).
- `SplitMerge` stage.
- Exposes per-particle level for gauges and output.

## Configuration (case keys)

```toml
[adaptive]
mode = "static"   # static | dynamic
levels = [2.0e-3, 1.0e-3, 0.5e-3]
interval = 10
criteria = ["surface:mesh_zone", "surface:collector_lips", "free_surface", "thin_layer"]
hysteresis = 0.2
```

## Verification and acceptance

- Mass and momentum conserved to round-off across split/merge.
- Hydrostatic tank crossing a refinement interface: no spurious circulation above threshold.
- Dam break with refined zone: matches uniform fine-resolution run within CI on front position and probes.
- Particle-count reduction reported for each reference case versus uniform fine resolution.
- No split/merge cycling (per-particle event rate below threshold).

## Risks and open questions

- Noise at level interfaces, especially for Riemann WCSPH.
- Interaction between merging and thin-film handoff criteria.
- Dynamic refinement with multi-GPU load balancing.
