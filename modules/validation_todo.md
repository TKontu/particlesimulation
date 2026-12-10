# validation — TODO

Acceptance criteria: see [validation_architecture.md](validation_architecture.md#verification-and-acceptance-of-the-framework-itself).

## Cluster A — Framework
- [ ] `Benchmark` definition format (case, reference, metrics, acceptance)
- [ ] Runner CLI and Python API
- [ ] Statistical tolerance support (ensembles)
- [ ] Module spec template and review checklist

## Cluster B — CI infrastructure
- [ ] GPU CI runner
- [ ] Fast tier (unit, fast verification, fast regression)
- [ ] Long-running tier (full verification, regression, validation, performance)
- [ ] Performance thresholds and alerts

## Cluster C — Verification catalogue
- [ ] V-HYD, V-DAM, V-COU, V-POI, V-TGV, V-DRP
- [ ] V-SES, V-NUS, V-JEF, V-CHT
- [ ] V-RAT, V-LOOP, V-MZ, V-SEC
- [ ] Reference data archived with provenance

## Cluster D — Resolution convergence
- [ ] Procedure and GCI adaptation for particle spacing
- [ ] Convergence studies on V-DAM, V-COU and X-FZG

## Cluster E — Literature validation
- [ ] FZG C-PT geometry and operating points reconstructed
- [ ] Churning torque comparison (X-FZG)
- [ ] Oil distribution comparison against published high-speed images

## Cluster F — Experiment ladder
- [ ] E1 sessile drop protocol and measurements
- [ ] E2 inclined plate drainage rig
- [ ] E3 rotating disc rig
- [ ] E4 single gear transparent box
- [ ] E5 mesh-zone jet imaging
- [ ] E6 bearing through-flow rig
- [ ] E7 partial housing with troughs
- [ ] Data management: raw archive, processing scripts, uncertainty estimates

## Cluster G — Reporting
- [ ] Validation report generator
- [ ] Trend tracking across code versions

## Done when
- Every module's acceptance criteria are encoded as benchmarks and reported automatically; X-FZG passes.
