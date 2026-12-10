# gearflow — High-Level TODO

Organised by **milestones** (capability levels, ordered by dependency) and **cross-cutting task clusters**. Detailed tasks live in each module's `*_todo.md`. No milestone is complete until its exit criteria pass in the validation suite.

Legend: `[ ]` open · `[~]` in progress · `[x]` done · **(R)** research item with uncertain outcome

---

## Milestones

### M0 — Foundations
Goal: an empty but working pipeline with tests, CI and a case format.
- [ ] Repository skeleton, crate layout, Python package, licensing and attribution file → core_runtime
- [ ] Particle store, kernel launch path, scheduler with pluggable stages → core_runtime
- [ ] Uniform-grid neighbour search verified against brute force → core_runtime
- [ ] Case schema v0 and Python case API → scene
- [ ] Validation harness, benchmark runner, GPU CI runner → validation
- [ ] Mass ledger and run record → core_runtime, measurement

**Exit criteria:** neighbour search correct; empty case runs end-to-end; CI runs on GPU; run record written.

### M1 — Minimal splash
Goal: oil splashed by a rotating body in a static housing, measured.
- [ ] Body-frame SDF generation and query from STL → geometry
- [ ] Initial fill by level with relaxation → geometry
- [ ] Kinematic tree with constant-speed revolute joints → scene
- [ ] Riemann WCSPH with SDF no-slip walls → fluid_solver
- [ ] Basic gauges: region mass, flux plane, body torque → measurement
- [ ] Zarr output and VTK export → measurement

**Exit criteria:** hydrostatic tank at rest; dam break within acceptance; rotating cylinder Couette profile and torque within acceptance; single gear in sump runs stably.

### M2 — Engineering core
Goal: credible oil physics and first gearbox validation.
- [ ] DFSPH + implicit viscosity → fluid_solver
- [ ] Surface tension and adhesion → fluid_solver, materials
- [ ] Oil library with viscosity–temperature model; contact-angle calibration workflow → materials
- [ ] Thermal transport with viscous heating → thermal
- [ ] Provenance tags and source→sink matrix → measurement
- [ ] Gear-data kinematics (ratios, planetary) → scene
- [ ] FZG C-PT churning torque comparison → validation

**Exit criteria:** Couette viscous heating analytic; droplet contact angle calibrated; FZG C-PT within the module acceptance band; provenance matrix rows sum to 100%.

### M3 — Gearbox models
Goal: the gearbox-specific capabilities that make results usable in design.
- [ ] Bearing sink elements with hold-up and pumping → bearings
- [ ] Run phases (operate → shutdown → drain) with checkpoint handoff → sector_phases
- [ ] Steady-state detection and confidence intervals → sector_phases, measurement
- [ ] Sector symmetry with validity checks → sector_phases
- [ ] Network coupling one-way, then two-way → network_coupling
- [ ] Mesh-zone sub-model v1 **(R)** → mesh_zone

**Exit criteria:** closed-loop network test converges to analytic steady state; sector vs full model agree within CI; mesh-zone v1 meets acceptance against resolved reference for spur gears.

### M4 — Scale
Goal: industrial-size cases.
- [ ] Static multi-resolution zones → adaptive_resolution
- [ ] Dynamic split/merge → adaptive_resolution
- [ ] Multi-GPU domain decomposition → core_runtime
- [ ] Multi-rate time stepping → fluid_solver
- [ ] Large planetary stage reference case → validation

**Exit criteria:** refinement interfaces pass hydrostatic and dam-break checks; multi-GPU statistically equivalent to single GPU; reference planetary case runs within memory and throughput targets.

### M5 — Wall film **(R)**
Goal: believable drainage on housing walls, ribs and troughs.
- [ ] Standalone film solver on surface meshes → wall_film
- [ ] Particle → film and film → particle transitions → wall_film
- [ ] Integration with adhesion and measurement → wall_film, measurement

**Exit criteria:** Nusselt and Jeffreys benchmarks within acceptance; ribbed-wall drainage matches fine-particle reference and tilted-plate experiment; mass ledger error at round-off level.

### M6 — Air coupling (optional)
- [ ] One-way precomputed air field → air_coupling
- [ ] Two-way coarse LBM coupling → air_coupling

**Exit criteria:** enclosed rotating-disc windage torque within acceptance; measurable effect on high-speed oil distribution documented.

### M7 — Learning and design
- [ ] Run database → learning
- [ ] Bayesian inverse calibration against video and gauges → learning
- [ ] Scalar surrogates with active learning → learning
- [ ] Parametric design loop → learning
- [ ] Learned field previews **(R)** → learning

**Exit criteria:** calibration recovers known parameters on synthetic data; surrogate interval coverage matches nominal; design loop finds known optimum on a toy problem.

---

## Research spikes (run alongside milestones, integrated only when passing)

- [ ] **S1 — SDF fidelity at tooth tips and backlash gaps** → geometry. Determines SDF resolution policy before M1 exit.
- [ ] **S2 — Standalone wall film** → wall_film. De-risks M5 early.
- [ ] **S3 — Resolved mesh-zone references** → mesh_zone. Produces calibration data for M3.
- [ ] **S4 — Scheme handoff WCSPH ↔ DFSPH** → fluid_solver. Confirms phase switching without transients.

---

## Cross-cutting task clusters

### C1 — Verification and validation
- [ ] Benchmark catalogue with references and acceptance criteria → validation
- [ ] Experiment ladder E1–E7 planned, instrumented and archived → validation
- [ ] Resolution-convergence procedure for particle spacing → validation
- [ ] Automated validation report → validation

### C2 — Performance
- [ ] Throughput benchmarks per stage (particles·steps per second) → core_runtime
- [ ] Memory model per particle and per body → core_runtime
- [ ] Profiling hooks and regression thresholds in CI → validation

### C3 — Usability
- [ ] Python case API and examples library → scene
- [ ] CAD-to-case workflow documented end-to-end → scene, geometry
- [ ] Run reports and ParaView templates → measurement

### C4 — Reproducibility and data management
- [ ] Deterministic mode → core_runtime
- [ ] Case hashing and run database → learning
- [ ] Checkpoint/restart → sector_phases, core_runtime

### C5 — Agentic development workflow
- [ ] Module spec template (physics assumptions, benchmark, acceptance) applied to all modules
- [ ] Each task linked to a test that defines "done"
- [ ] Human review gates for physics model choices and benchmark selection
- [ ] Golden-result regression suite guarding agent-written changes

### C6 — Licensing and attribution
- [ ] Attribution file for adapted MIT/Apache code
- [ ] Rule: no code copied from LGPL sources; reference-solver use only

---

## Dependency overview

```
core_runtime ─┬─> scene ──> geometry ──> fluid_solver ──┬─> thermal
              │                 │                        ├─> adaptive_resolution
              │             materials ───────────────────┤
              │                                          ├─> wall_film (R)
              │                                          ├─> air_coupling (opt)
              │                                          ├─> mesh_zone (R)
              │                                          ├─> bearings
              │                                          └─> sector_phases
              └─> measurement ──> network_coupling ──> learning
validation: depends on all, gates all
```
