# geometry — TODO

Acceptance criteria: see [geometry_architecture.md](geometry_architecture.md#verification-and-acceptance).

## Cluster A — SDF generation
- [ ] Narrow-band SDF from watertight triangle mesh
- [ ] Sparse brick storage (NanoVDB-style) on device
- [ ] Local refinement near sharp features
- [ ] On-disk cache keyed by mesh hash and resolution
- [ ] Accuracy tests on analytic shapes

## Cluster B — Volume maps
- [ ] Boundary volume integral per SDF sample for the chosen kernel
- [ ] Device interpolation (value and gradient)
- [ ] Hydrostatic verification

## Cluster C — Boundary query
- [ ] World-space body bounds from kinematics
- [ ] Broad-phase culling per cell
- [ ] Body-frame transform and interpolation kernel
- [ ] Multi-contact output (K closest)
- [ ] Wall velocity from scene point-velocity function

## Cluster D — Wall boundary support
- [ ] Mirrored ghost node generation (mDBC-style)
- [ ] Free-slip option
- [ ] Interface tests with fluid_solver

## Cluster E — Research spike S1 (tooth tips and gaps)
- [ ] Involute gear pair test geometry, varying backlash
- [ ] Penetration and leakage measurement over a mesh cycle vs SDF resolution
- [ ] Refinement policy recommendation
- [ ] Gap threshold at which mesh_zone must take over

## Cluster F — Surface meshes
- [ ] Per-body surface mesh retention with face groups
- [ ] Mesh quality metrics for film use

## Cluster G — Particle generation
- [ ] Lattice fill clipped by SDFs and fill level
- [ ] Level-set relaxation
- [ ] Mass assignment
- [ ] Uniformity tests near curved walls

## Done when
- All acceptance checks pass and S1 has produced a documented refinement policy.
