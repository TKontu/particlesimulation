# thermal — TODO

Acceptance criteria: see [thermal_architecture.md](thermal_architecture.md#verification-and-acceptance).

## Cluster A — Energy equation
- [ ] Temperature field in particle store
- [ ] SPH conduction term
- [ ] Viscous dissipation source consistent with viscosity model
- [ ] 1D conduction verification
- [ ] Couette viscous heating verification

## Cluster B — Wall heat transfer
- [ ] Fixed temperature, HTC and network-supplied wall modes
- [ ] Per-body heat flux accumulation

## Cluster C — Heat sources
- [ ] `HeatSource` trait and region/particle attachment
- [ ] Interfaces for mesh_zone and bearings losses

## Cluster D — Coupling with materials
- [ ] ν(T), μ(T) update after thermal step
- [ ] Torque–temperature trend check on churning case

## Cluster E — Time integration
- [ ] Sub-cycling and synchronisation
- [ ] Accelerated thermal mode with output flags

## Cluster F — Energy ledger
- [ ] f64 heat accounting by category
- [ ] Closure check and report

## Done when
- Analytic verifications pass, energy ledger closes, and viscosity feedback behaves as expected on a churning case.
