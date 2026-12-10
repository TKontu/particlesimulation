# air_coupling — TODO (optional module)

Acceptance criteria: see [air_coupling_architecture.md](air_coupling_architecture.md#verification-and-acceptance).

## Cluster A — LBM core
- [ ] Lattice, streaming and collision (cumulant or MRT)
- [ ] LES subgrid model
- [ ] Block refinement (optional)
- [ ] Lid-driven cavity and channel verification

## Cluster B — Moving boundaries
- [ ] SDF-based interpolated bounce-back
- [ ] Body velocities from scene
- [ ] Enclosed rotating-disc torque verification

## Cluster C — Oil occupancy
- [ ] Particle → grid volume-fraction projection
- [ ] Obstacle and porous-drag cell treatment

## Cluster D — Momentum exchange
- [ ] Droplet drag on particles
- [ ] Interfacial shear for bulk surfaces
- [ ] Reaction source on grid
- [ ] Closed-box momentum conservation test

## Cluster E — Coupling modes
- [ ] One-way precomputed field
- [ ] Two-way sub-cycled coupling

## Cluster F — Outputs and integration
- [ ] Windage torque per body to measurement
- [ ] Gas shear on surfaces to wall_film
- [ ] High-speed gearbox comparison study (with vs without air)

## Done when
- Verification cases pass and the high-speed comparison study is documented.
