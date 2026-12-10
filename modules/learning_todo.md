# learning — TODO

Acceptance criteria: see [learning_architecture.md](learning_architecture.md#verification-and-acceptance).

## Cluster A — Run database
- [ ] Schema (case hash, parameters, code version, gauge statistics, provenance, warnings)
- [ ] Recording hook at run end
- [ ] Query API
- [ ] Reproduce-from-hash test

## Cluster B — Inverse calibration
- [ ] Parameter registry (adhesion, viscosity multiplier, mesh-zone, bearing factors)
- [ ] Gauge-mismatch loss
- [ ] Video silhouette pipeline (segmentation, camera calibration, projection, IoU)
- [ ] Bayesian optimisation driver
- [ ] Synthetic recovery test
- [ ] Research track: differentiable short-window calibration **(R)**

## Cluster C — Surrogates
- [ ] GP surrogate with calibrated intervals
- [ ] Small NN surrogate for larger datasets
- [ ] Acquisition functions (uncertainty, expected improvement)
- [ ] Held-out coverage test

## Cluster D — Design loop
- [ ] Parametric CAD templates (ribs, troughs, lips, flinger rings)
- [ ] Parameters → CAD → case pipeline
- [ ] Batch runner with ensembles
- [ ] Single- and multi-objective optimisers with constraints
- [ ] Toy-problem and simple-case optimum tests

## Cluster E — Uncertainty
- [ ] Ensemble variance estimation
- [ ] Combined reporting (run variance + surrogate uncertainty)

## Cluster F — Learned field previews **(R)**
- [ ] Dataset export from validated runs
- [ ] GNS / Neural SPH training pipeline
- [ ] Rollout drift evaluation
- [ ] Preview tool clearly labelled as qualitative

## Done when
- Calibration, surrogate and design-loop acceptance checks pass; run database supports full reproduction.
