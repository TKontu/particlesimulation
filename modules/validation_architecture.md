# validation — Architecture

| | |
|---|---|
| Layer | Cross-cutting |
| Origin | New. Framework follows ASME V&V 20 practice; benchmark culture borrowed from SPHinXsys regression tests and SPHERIC benchmarks |
| Depends on | all modules |
| Used by | all modules (gates integration), learning (validation status in run database) |

## Purpose

Make every result defensible: verify that the code solves its models correctly, validate that the models match reality, quantify uncertainty, and stop regressions — especially when much of the code is written by agents.

## Scope

**In scope:** benchmark catalogue, verification suite, validation suite, regression suite, performance suite, resolution-convergence procedure, experiment ladder and data management, CI tiers, validation reports, module spec template.

**Non-goals:** the benchmarks' physics implementations (owned by modules).

## Prior art

- ASME V&V 20 (verification and validation in CFD and heat transfer).
- SPHERIC benchmark test cases (e.g. dam break).
- SPHinXsys regression-test practice with statistical tolerances.
- Published gearbox validations: FZG C-PT churning torque, high-speed camera oil distribution, spiral-bevel churning studies.

## Design

### Suites
| Suite | Purpose | Trigger |
|---|---|---|
| Unit | Kernel- and function-level correctness | Every commit |
| Verification | Analytic / manufactured solutions per module | Every commit (fast subset), full set on long-running tier |
| Regression | Golden results with statistical tolerances | Every commit (fast), full on long-running tier |
| Validation | Experimental comparisons | Long-running tier and release gates |
| Performance | Throughput, memory, scaling | Long-running tier; thresholds fail CI |

### Benchmark catalogue (excerpt)
| Id | Case | Module(s) | Reference | Acceptance |
|---|---|---|---|---|
| V-HYD | Hydrostatic tank | geometry, fluid_solver | ρgh | ±2% pressure |
| V-DAM | Dam break | fluid_solver | SPHERIC data | Within experimental band |
| V-COU | Rotating cylinder Couette | fluid_solver, measurement | Analytic | ±3% profile and torque |
| V-POI | Poiseuille / plane Couette | fluid_solver | Analytic | ±2% |
| V-TGV | Taylor–Green vortex | fluid_solver | Analytic decay | ±5% |
| V-DRP | Oscillating droplet | fluid_solver | Rayleigh | ±5% frequency |
| V-SES | Sessile drop | materials | Measured angle | ±5° |
| V-NUS | Nusselt falling film | wall_film | Analytic | ±3% |
| V-JEF | Jeffreys drainage | wall_film | Analytic | ±5% |
| V-CHT | Couette viscous heating | thermal | Analytic | ±3% |
| V-RAT | Planetary ratios | scene | Analytic | Exact |
| V-LOOP | Closed coupling loop | network_coupling | Analytic | ±2% |
| V-MZ | Mesh zone coarse vs resolved | mesh_zone | Resolved reference | See module |
| V-SEC | Sector vs full | sector_phases | Full model | Gauge difference interval within agreed margin |
| X-FZG | FZG C-PT churning torque | all core | Literature data | Within experimental uncertainty band |

### Comparing results

Record the case version, reference provenance and units, sensor locations, sampling window, error norm and acceptance band before tuning. Identify the smallest discrepancy that matters for the intended use. Keep calibration cases and held-out comparisons distinct. A dam-break comparison uses experimental observations. One available reference includes the geometry and measurements for [SPHERIC Test 02](https://www.spheric-sph.org/tests/test-02).

For stochastic gauge comparisons, report an interval for the difference against a predeclared equivalence margin. Account for autocorrelation using independent runs or sufficiently long batches. An interval crossing the margin is inconclusive. Keep measurement uncertainty, sampling variability and resolution sensitivity visible separately.

### Resolution convergence
- At least three particle spacings with constant refinement ratio; repeat at smaller time steps to separate temporal and spatial error. Report the observed trend and sampling variability. Use a convergence index only where a credible asymptotic trend exists.

### Experiment ladder
| Id | Experiment | Supports |
|---|---|---|
| E1 | Sessile-drop contact angles (oil × wall, temperatures) | materials |
| E2 | Inclined plate drainage (with and without rib) | materials, wall_film |
| E3 | Partially submerged rotating disc: torque and video | fluid_solver, measurement |
| E4 | Single gear in transparent box: torque, video, collector catch-pots | fluid_solver, measurement, provenance |
| E5 | Gear pair mesh-zone jets: high-speed video | mesh_zone |
| E6 | Bearing through-flow rig | bearings |
| E7 | Partial housing with troughs and drains: flows, levels, video | wall_film, network_coupling, end-to-end |

- Each experiment: protocol, instrumentation, uncertainty estimate, raw data archive with provenance, processed reference dataset.

### Module spec template
Every module document must state: physics assumptions, inputs/outputs, verification cases with references, validation experiments, numeric acceptance criteria. Agent-written tasks link to the test that defines "done".

### Reports
- Automated validation report: per benchmark status, error vs acceptance, convergence results, trend over code versions.

## Interfaces

- `Benchmark` definition (case, reference data, metrics, acceptance).
- Runner CLI and Python API.
- Report generator.

## Verification and acceptance (of the framework itself)

- Every module has at least one verification benchmark registered before integration.
- CI fails on acceptance violations and on performance regressions beyond thresholds.
- Validation report regenerates reproducibly from stored results.

## Risks and open questions

- Experimental capacity: E4–E7 require rig access and high-speed imaging.
- Statistical tolerances for chaotic splash outputs must be set from ensembles, not single runs.
- GPU CI infrastructure availability.
