# learned_solver — TODO (optional accelerator)

Acceptance criteria: see [learned_solver_architecture.md](learned_solver_architecture.md#verification-and-acceptance). Research item **(R)**; never on by default until acceptance passes per target.

## Cluster A — Problem formulations
- [ ] `ImplicitProblem` trait with matrix-free apply, energy, residual, tolerance
- [ ] Implicit viscosity energy formulation
- [ ] Establish feasibility of an equivalent constrained pressure formulation for the implemented DFSPH operator
- [ ] Film capillary semi-implicit energy
- [ ] Optional implicit conduction formulation
- [ ] Energy/gradient consistency tests (finite-difference checks)

## Cluster B — Classical baselines and benchmark harness
- [ ] Baseline solvers per target (Jacobi, CG, block-Jacobi)
- [ ] Harness: iterations, time per solve, residual history, energy history
- [ ] Reference state sets from validation cases (boxes, walls, free surface, rotating bodies, gearbox)
- [ ] Cost-per-iteration measurement: classical vs network forward pass
- [ ] Go/no-go report per target before learned work starts

## Cluster C — Strategy S-a: warm start
- [ ] Network predicting initial iterate
- [ ] Integration with classical completion
- [ ] Iteration-count reduction measurement

## Cluster D — Strategy S-b: learned preconditioner / directions
- [ ] Network producing preconditioned residuals or search directions
- [ ] CG integration with energy-decrease check and classical fallback
- [ ] Comparison vs classical preconditioners

## Cluster E — Strategy S-c: NeDO-style learned iteration
- [ ] Shared-weight message-passing iteration with iteration-index feature
- [ ] Interleaving schedule with classical steps
- [ ] Energy line search on learned steps
- [ ] Study of learned_iters / interleave settings

## Cluster F — Training pipeline (unsupervised)
- [ ] State sampler from run database and synthetic perturbations
- [ ] Domain randomisation (spacing, viscosity, Δt, boundaries, free-surface fraction)
- [ ] Unrolled energy loss through Warp operators
- [ ] Curriculum: periodic boxes → walls → free surface → rotating bodies → gearboxes
- [ ] Model checkpoint provenance (data hashes, code version, hyperparameters)
- [ ] Review NeDO training code (Apache-2.0) for reusable components; record attribution

## Cluster G — Inference integration
- [ ] Weight export format
- [ ] Fused CUDA kernels for message passing on neighbour graph and film mesh
- [ ] Mixed-precision inference with f32 energy/residual
- [ ] Reuse of neighbour lists and boundary contacts
- [ ] Deterministic inference mode

## Cluster H — Safeguards and telemetry
- [ ] Stagnation detection and switch to classical
- [ ] Out-of-distribution guard on feature statistics
- [ ] Per-solve telemetry in run record (iterations, fallbacks, time)

## Cluster I — Evaluation and acceptance
- [ ] Equivalence tests vs classical on all reference cases
- [ ] Full-run gauge statistics comparison within CI
- [ ] Speed-up measurement per target and strategy
- [ ] Generalisation tests (spacing, viscosity range, unseen geometries, refinement interfaces)
- [ ] Decision record: which strategy, if any, is enabled per target

## Cluster J — Upstream tracking
- [ ] Follow `SolverNeDO` integration in Newton for reusable components and results
- [ ] Re-evaluate strategies when upstream publishes fluid or particle extensions

## Done when
- Record the decision for each investigated target, including an all-classical outcome. Enable a learned strategy only where equivalence, robustness and speed criteria pass.
