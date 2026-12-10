# bearings — TODO

Acceptance criteria: see [bearings_architecture.md](bearings_architecture.md#verification-and-acceptance).

## Cluster A — Element definition
- [ ] Bearing types and geometry schema
- [ ] Feed and exit region derivation from geometry
- [ ] Speed from mounting body kinematics

## Cluster B — Mass model
- [ ] Absorption into hold-up with ledger entries
- [ ] Through-flow model (gravity, pumping, resistance)
- [ ] Emission with accumulators and exit velocity
- [ ] Saturation handling
- [ ] Conservation tests

## Cluster C — Calibration
- [ ] Literature survey of through-flow and pumping data by family
- [ ] Detailed CFD of one reference bearing (optional)
- [ ] Correlation tables by family
- [ ] Rig test plan (validation E6)

## Cluster D — Pressure-fed operation
- [ ] Network-supplied feed as emitter or direct hold-up input
- [ ] Combined splash + pressure feed case

## Cluster E — Losses and heat
- [ ] Drag torque estimate
- [ ] Heat source to thermal

## Cluster F — Outputs
- [ ] Per-bearing time series and statistics to measurement
- [ ] Provenance tagging of emitted particles

## Done when
- Conservation and trend tests pass; at least one bearing family is calibrated and compared with rig data.
