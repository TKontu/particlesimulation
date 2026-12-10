# adaptive_resolution — TODO

Acceptance criteria: see [adaptive_resolution_architecture.md](adaptive_resolution_architecture.md#verification-and-acceptance).

## Cluster A — Variable smoothing length
- [ ] Per-particle h with symmetrised interactions
- [ ] Multi-level neighbour grid integration
- [ ] Conservation tests with mixed h

## Cluster B — Static zones (Level 1)
- [ ] Zone definition from scene regions
- [ ] Buffer layers and crossing logic
- [ ] Hydrostatic interface test
- [ ] Dam-break comparison vs uniform fine

## Cluster C — Split and merge operators
- [ ] Optimised split stencil (minimum density error)
- [ ] Conservative merge
- [ ] Inheritance of temperature, provenance, age
- [ ] Ledger recording

## Cluster D — Refinement criteria
- [ ] Surface-distance criterion (SDF)
- [ ] Free-surface and curvature criterion
- [ ] Thin-layer criterion
- [ ] User region criterion
- [ ] Hysteresis and level-ratio limits

## Cluster E — Dynamic mode (Level 2)
- [ ] Split/merge stage at fixed cadence
- [ ] Cycling detection metrics
- [ ] Reference gearbox case with particle-count reduction report

## Cluster F — Multi-GPU interplay
- [ ] Load-balancing signals after refinement events
- [ ] Equivalence test single vs multi-GPU

## Done when
- Static and dynamic modes pass all acceptance checks on reference cases.
