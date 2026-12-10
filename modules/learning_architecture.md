# learning — Architecture

| | |
|---|---|
| Layer | Learning & design |
| Origin | New. Methods borrowed (Bayesian optimisation, Gaussian processes, active learning; GNS, Neural SPH, JAX-SPH for research track) |
| Depends on | scene, measurement, sector_phases, validation; all physics modules indirectly |
| Used by | engineering design studies |

## Purpose

Turn the simulator into a design tool: calibrate uncertain parameters against experiments, build fast surrogates for "what-if" questions, and drive automated design exploration — with honest uncertainty.

## Scope

**In scope:** run database, inverse calibration, scalar surrogates, active learning, parametric design loop, ensembles for uncertainty, learned field previews (research track), differentiable short-window calibration (research track).

**Non-goals:** replacing the physics solver with a learned model for engineering decisions.

## Prior art

- Bayesian optimisation and Gaussian-process surrogates (BoTorch / GPyTorch, scikit-learn).
- Graph Network Simulators, LagrangeBench, Neural SPH for learned particle dynamics.
- JAX-SPH and Warp for differentiable particle simulation.
- SPH + Taguchi design of experiments for rail gearboxes (published).

## Design

### Run database
- Every run recorded: case hash, normalized parameters, code version, hardware, phase summaries, gauge statistics with CI, provenance matrices, warnings, validation status.
- Storage: lightweight database (e.g. SQLite/DuckDB) + references to Zarr outputs.
- Query API for building training sets and comparisons.

### Inverse calibration
- Parameters: adhesion strength, effective viscosity multiplier, mesh-zone discharge coefficients, bearing correlation factors.
- Losses:
  - **video silhouettes:** IoU between simulated free-surface projection and segmented high-speed video frames at matching angles/times;
  - **gauges:** torque, collected mass, flows vs measured values.
- Method: gradient-free Bayesian optimisation (few parameters, expensive runs).
- Research track: gradients from differentiable short windows (Warp/JAX-style kernels) for higher-dimensional calibration.

### Surrogates
- Targets: low-dimensional engineering outputs — bearing flows, collector fill, churning torque, drain-down time.
- Inputs: speed, fill level, temperature, oil grade, and parametric geometry variables.
- Models: Gaussian processes (default) with calibrated predictive intervals; small neural networks for larger datasets.
- **Active learning:** next runs chosen where surrogate uncertainty (or expected improvement) is highest.

### Design loop
- Parametric CAD (CadQuery or FreeCAD scripting) for ribs, troughs, collector lips, flinger rings.
- Pipeline: parameters → CAD → case → batch runs (ensembles where needed) → surrogate update → optimiser.
- Optimisers: single-objective BO; multi-objective (e.g. qNEHVI or NSGA-II) for trade-offs such as minimum bearing flow ≥ requirement vs churning loss.
- Constraints from manufacturing (wall thickness, casting draft) as feasibility checks.

### Ensembles and uncertainty
- Jittered initial conditions produce run-to-run variance; combined with surrogate uncertainty in reported predictions.

### Learned field previews (research track)
- GNS / Neural SPH trained on own validated runs to give fast qualitative previews of new variants; never used for final numbers.

## Interfaces

- `RunDB` (record, query).
- `Calibrator` (parameters, loss, optimiser).
- `Surrogate` (fit, predict with intervals, acquisition).
- `DesignStudy` (parametrisation, objectives, constraints, runner).

## Configuration (study file excerpt)

```toml
[study]
name = "trough_lip_height"
parameters = { lip_height = [0.005, 0.030], rib_count = [0, 4] }
objectives = ["max:B3_output_TRB.outflow.mean", "min:churning_torque.mean"]
constraints = ["B3_output_TRB.outflow.mean >= 0.12e-3"]
budget_runs = 40
ensemble = 3
```

## Verification and acceptance

- Calibration recovers known parameters on synthetic data (generated with known values) within stated tolerance.
- Surrogate predictive intervals achieve nominal coverage on held-out runs (e.g. 90% intervals cover 85–95%).
- Design loop finds the known optimum of an analytic toy problem and of a simple simulated case.
- Run database reproduces any recorded run from its case hash and code version.

## Risks and open questions

- Expensive runs limit dataset size; surrogate scope must stay low-dimensional.
- Video segmentation quality for silhouette losses.
- Learned simulators may drift on long rollouts; strictly preview use.
