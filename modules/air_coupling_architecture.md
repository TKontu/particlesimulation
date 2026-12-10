# air_coupling — Architecture (optional module)

| | |
|---|---|
| Layer | Physics core |
| Origin | Borrowed concept (commercial hybrid FVM-air + particle-oil); lattice Boltzmann methods (OpenLB, waLBerla, FluidX3D as conceptual references — no code use from FluidX3D) |
| Depends on | core_runtime, geometry, fluid_solver |
| Used by | wall_film (gas shear), measurement (windage torque) |

## Purpose

Add the air phase where it matters — high tip speeds, windage losses, droplet drag, mist transport — without paying for full two-phase particle simulation.

## Scope

**In scope:** coarse Eulerian air solver (lattice Boltzmann), moving solid boundaries from SDFs, oil occupancy projection, two-way momentum exchange, windage torque, one-way precomputed air fields.

**Non-goals:** foam, compressible effects, air entrainment physics inside the oil.

## When to enable

- Pitch-line velocities above about 20 m/s, or
- Windage losses are a required output, or
- Fine droplet/mist distribution matters.

## Prior art

- Hybrid FVM air + MPS oil coupling (commercial practice, turbo gearbox studies).
- LBM with immersed moving boundaries (interpolated bounce-back) and LES (Smagorinsky); cumulant/MRT collision operators for stability.
- Enclosed rotating-disc torque regimes (Daily & Nece) for verification.

## Design

### Air solver
- D3Q19 or D3Q27 lattice on a coarse uniform or block-refined grid over the gearbox interior.
- Collision: cumulant or MRT; LES subgrid viscosity.
- Moving boundaries: SDF-based interpolated bounce-back with body velocities from scene.

### Oil occupancy
- Particles projected to grid as volume fraction α.
- Cells with α above threshold treated as moving obstacles (oil velocity as boundary velocity); partial cells as porous drag.

### Momentum exchange
- Air → oil: drag on particles near the free surface or isolated (droplet correlation, e.g. Schiller–Naumann; interfacial shear for bulk surfaces).
- Oil → air: equal and opposite momentum source in cells.
- Gas shear on films exported to wall_film.

### Coupling modes
1. **One-way precomputed:** steady air field computed with oil frozen (or absent) and applied as drag.
2. **Two-way:** air and oil advance together with sub-cycling (LBM step ≠ SPH step).

## Interfaces

- `AirStage` (implements `Stage`).
- Exports: air velocity at particle positions, gas shear on surfaces, windage torque per body.

## Configuration (case keys)

```toml
[air]
enabled = false
mode = "one_way"     # one_way | two_way
lattice = "D3Q27"
spacing = 4.0e-3
les_cs = 0.1
```

## Verification and acceptance

- Enclosed rotating-disc torque coefficient within 10% of correlations in the relevant regime.
- Single droplet in uniform air flow: drag and trajectory within 5% of reference.
- Momentum conservation of the coupled system to round-off in a closed box.
- High-speed gearbox case: documented difference in oil distribution and torque with vs without air.

## Risks and open questions

- Stability of LBM with fast-moving, closely spaced boundaries.
- Projection noise from particles to grid.
- Cost/benefit: only worthwhile above the speed threshold.
