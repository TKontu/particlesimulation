# mesh_zone — TODO

Acceptance criteria: see [mesh_zone_architecture.md](mesh_zone_architecture.md#verification-and-acceptance). Research item **(R)**.

## Cluster A — Mesh-zone geometry
- [ ] Involute tooth-space geometry from gear data
- [ ] Tooth-space volume history V_k(θ) and exit areas A_k(θ)
- [ ] SDF-based numerical cross-check
- [ ] Helical axial progression
- [ ] Internal (ring–planet) meshes

## Cluster B — Spike S3: resolved references
- [ ] 2D tooth-pair resolved case at fine resolution
- [ ] 3D slice resolved case
- [ ] Independent OpenFOAM global-remeshing reference
- [ ] Parameter sweep design (immersion, speed, viscosity, backlash, face width, helix)
- [ ] Reference dataset archived with provenance

## Cluster C — Sub-grid model
- [ ] Activation criterion from gap threshold (from geometry S1)
- [ ] Fill-fraction estimation per tooth space
- [ ] Expulsion flux and particle sinks
- [ ] Jet emission with accumulators and direction model
- [ ] Refill model
- [ ] Ledger integration

## Cluster D — Losses
- [ ] Pocketing pressure and torque on flanks
- [ ] Heat source to thermal
- [ ] Trend comparison vs published pocketing models

## Cluster E — Calibration
- [ ] Fit discharge coefficients and direction corrections
- [ ] Dimensionless calibration tables
- [ ] Out-of-range detection and warnings

## Cluster F — Validation
- [ ] Coarse + model vs resolved reference (all acceptance metrics)
- [ ] Resolution-independence study
- [ ] Mesh-zone jet experiment comparison (validation E5)

## Cluster G — Extensions
- [ ] Bevel gear geometry
- [ ] Planetary multi-mesh handling (sun–planet and planet–ring)

## Done when
- Spur and helical external meshes meet acceptance against references; internal meshes have a documented reference set.
