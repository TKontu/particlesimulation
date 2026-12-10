# measurement — TODO

Acceptance criteria: see [measurement_architecture.md](measurement_architecture.md#verification-and-acceptance).

## Cluster A — Gauge framework
- [ ] `Gauge` trait, registry and case syntax
- [ ] Device-side f64 accumulation
- [ ] Online statistics (Welford, batch means, rotation-locked bins)
- [ ] Multi-GPU reductions

## Cluster B — Core gauges
- [ ] Region mass/volume
- [ ] Flux surface
- [ ] Body load (pressure and viscous split)
- [ ] Point and level probes
- [ ] Flux-vs-region conservation test
- [ ] Couette torque test

## Cluster C — Wetted maps
- [ ] Per-face accumulation on body surface meshes
- [ ] Contact factor metric
- [ ] Consistency with wall_film faces

## Cluster D — Provenance
- [ ] Tag update rule with momentum threshold
- [ ] Emitter tagging (mesh_zone, bearings, network, film)
- [ ] Age and residence time
- [ ] Source→sink matrix accumulation
- [ ] Synthetic labelled-source test
- [ ] Threshold sensitivity study

## Cluster E — Storage and export
- [ ] Zarr/HDF5 writer with schema
- [ ] Subsampled compressed snapshots
- [ ] VTK/VTU export
- [ ] splashsurf integration

## Cluster F — Reports and analysis
- [ ] Run report generator (quantities with CI, provenance, ledgers, warnings)
- [ ] xarray analysis API and cross-run comparison helpers
- [ ] ParaView state templates

## Done when
- All acceptance checks pass and every reference case produces a complete run report.
