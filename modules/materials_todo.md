# materials — TODO

Acceptance criteria: see [materials_architecture.md](materials_architecture.md#verification-and-acceptance).

## Cluster A — Liquid properties and gearbox oil models
- [ ] Constant-property liquid for analytic cases, usable independently of the oil library
- [ ] Walther viscosity fit from two or more points
- [ ] Density, surface tension, thermal property models
- [ ] Device-evaluable property tables
- [ ] Datasheet reproduction tests

## Cluster B — Wall models
- [ ] Wall material classes and properties
- [ ] Contact angle table per (oil, wall)

## Cluster C — Database and provenance
- [ ] File formats and schema for oils, walls, calibrations
- [ ] Provenance fields and validation
- [ ] Python access API
- [ ] Seed entries for common gear oils (mineral, PAO, PAG across VG grades)

## Cluster D — Adhesion calibration workflow
- [ ] Sessile-drop case generator
- [ ] Contact angle extraction from particle state
- [ ] Bisection driver and result storage
- [ ] Calibration keyed by model, kernel and spacing ratio
- [ ] Fallback and warning behaviour

## Cluster E — Measurement support
- [ ] Sessile-drop measurement protocol (surface preparation, temperature) → validation E1
- [ ] Inclined-plate drainage check case → validation E2

## Cluster F — Extensions
- [ ] Shear-thinning (Cross/Carreau) option
- [ ] Grease extension point (Herschel–Bulkley), flagged as unvalidated

## Done when
- At least one oil–wall pair is calibrated with measured data and passes the transfer check.
