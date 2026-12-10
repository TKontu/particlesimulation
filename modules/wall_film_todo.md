# wall_film — TODO

Acceptance criteria: see [wall_film_architecture.md](wall_film_architecture.md#verification-and-acceptance). Research item **(R)**; integration only after standalone acceptance.

## Cluster A — Spike S2: standalone film solver
- [ ] Surface mesh ingestion and film-quality remeshing
- [ ] Finite-area operators on triangle meshes (gradient, divergence, Laplacian)
- [ ] Mass and lubrication-momentum equations
- [ ] Positivity-preserving thickness update
- [ ] Capillary term (semi-implicit)
- [ ] Nusselt falling-film verification
- [ ] Jeffreys drainage verification
- [ ] Spike report: accuracy, stability limits, mesh requirements

## Cluster B — Particle → film absorption
- [ ] Candidate detection near film-enabled walls
- [ ] Mass, momentum, heat transfer to faces
- [ ] Ledger recording
- [ ] Optional impingement splash rules

## Cluster C — Film → particle emission
- [ ] Thickening / pooling emission
- [ ] Edge detection (dihedral angle) and separation criterion
- [ ] Dripping on overhangs
- [ ] Emission accumulators
- [ ] Optional shear stripping (with air_coupling)

## Cluster D — Stability and consistency
- [ ] Hysteresis thresholds
- [ ] Double-counting prevention (film volume in boundary handling)
- [ ] Cycling detection metrics
- [ ] Long-run mass ledger test

## Cluster E — Coupling
- [ ] Adhesion interplay with fluid_solver
- [ ] Film energy equation with thermal
- [ ] Film flux across region edges for measurement and network_coupling

## Cluster F — Validation
- [ ] Edge separation vs published data
- [ ] Ribbed wall into trough vs fine particle reference
- [ ] Tilted plate with rib experiment (validation E2/E7)

## Cluster G — Rotating-body films (later scope)
- [ ] Body-frame film formulation with centrifugal and Coriolis terms
- [ ] Flinger ring test case

## Done when
- Standalone and coupled acceptance checks pass; ledger conserves to round-off; ribbed-wall case meets acceptance.
