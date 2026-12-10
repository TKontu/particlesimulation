# fluid_solver — TODO

Acceptance criteria: see [fluid_solver_architecture.md](fluid_solver_architecture.md#verification-and-acceptance).

## Cluster A — Common SPH layer
- [ ] Kernels (Wendland C2, cubic spline) with gradient
- [ ] Density summation with boundary contributions
- [ ] Gradient, divergence, Laplacian operators with corrections
- [ ] Free-surface detection
- [ ] Particle shifting / transport velocity

## Cluster B — Riemann WCSPH
- [ ] Equation of state and sound speed selection
- [ ] Low-dissipation Riemann pair fluxes
- [ ] Mirrored-ghost wall interaction with wall velocity
- [ ] Dual-criteria time stepping
- [ ] Hydrostatic and dam-break verification

## Cluster C — DFSPH
- [ ] Divergence-free solver
- [ ] Constant-density solver
- [ ] Volume-map boundary coupling
- [ ] Convergence diagnostics
- [ ] Hydrostatic and drainage verification

## Cluster D — Viscosity
- [ ] Explicit laminar viscosity
- [ ] Implicit viscosity solver
- [ ] Automatic selection by viscous time-step limit
- [ ] Poiseuille and Couette verification
- [ ] Optional SPS turbulence experiment

## Cluster E — Surface tension and adhesion
- [ ] Cohesion and curvature forces
- [ ] Adhesion with calibrated strength from materials
- [ ] Oscillating droplet verification
- [ ] Sessile-drop support for materials calibration

## Cluster F — Rotating-body verification
- [ ] Rotating cylinder Couette case (velocity profile, torque)
- [ ] Partially submerged rotating disc (torque vs literature data)

## Cluster G — Time control and handoff
- [ ] Per-scheme stability limits to scheduler
- [ ] Scheme handoff with blending window
- [ ] Spike S4: handoff transient study

## Cluster H — Source-term interfaces
- [ ] Mass and momentum source API for mesh_zone, bearings, air_coupling
- [ ] Wall shear and free-surface exports for wall_film and measurement

## Cluster I — Multi-rate stepping
- [ ] Step-level assignment by region
- [ ] Flux-consistent synchronisation
- [ ] Equivalence test vs single-rate

## Done when
- All verification cases pass for both schemes; handoff is transient-free; rotating-body cases meet acceptance.
