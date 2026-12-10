# learned_solver — Architecture (optional accelerator)

| | |
|---|---|
| Layer | Physics core (optional accelerator) |
| Origin | **New (research).** Inspired by NeDO — Neural Deformable Optimizer (Zhou, Zhou, Cao, Macklin, Chen; Apache-2.0; PyTorch + Warp; being integrated into Newton as `SolverNeDO`) |
| Depends on | core_runtime, fluid_solver (DFSPH, implicit viscosity), wall_film (capillary solve), thermal (optional implicit conduction), learning (run database for training states) |
| Used by | fluid_solver, wall_film, thermal |

## Purpose

Investigate acceleration only after profiling a validated classical solver. Training uses sampled simulation states and an energy loss. A small residual measures how closely an iterate satisfies the discrete equations. The error in the solution also depends on conditioning. Check constraints, solution differences and downstream gauges against a classical reference on held-out cases. [Iterative solver stopping criteria](https://www.netlib.org/linalg/html_templates/node84.html)

## What NeDO contributes (and what it does not)

| NeDO idea | Transfer to particlesimulation |
|---|---|
| Learned iterative optimiser minimising the implicit-Euler incremental potential | Learned iterations for quadratic energies behind our implicit solves |
| Unsupervised training: the energy is the loss, no teacher solver, no dataset of solutions | Train on particle/film states sampled from runs; no solved references needed |
| Classical steps (e.g. penetration truncation) interleaved with learned iterations | Classical Jacobi/CG steps and residual checks interleaved with learned steps |
| Small graph network (~10⁵ parameters) on a single GPU | Same scale target; must run on 10⁶–10⁷ particles |
| Deformable solids, fracture of solid meshes (e.g. shattering glass demos) | **Not transferable:** NeDO does not simulate fluids; oil splash physics stays in fluid_solver |

## Scope

**In scope (targets, in priority order):**
1. **Implicit viscosity** (fluid_solver, DFSPH path) — a quadratic energy; closest analogue to NeDO's formulation.
2. **DFSPH pressure solves** (divergence-free and constant-density) — posed as quadratic minimisation of the pressure system.
3. **Film capillary solve** (wall_film) — fixed surface mesh, structurally closest to NeDO's cloth meshes.
4. **Implicit thermal conduction** (thermal, if an implicit mode is used).

**Non-goals:** replacing explicit Riemann WCSPH (no system to solve); learning the flow itself (that is learning's research track); any use where the residual cannot be checked.

## Prior art

- NeDO: learned iterative optimiser for implicit dynamics, unsupervised, interleaved with classical steps.
- Learned pressure projection for grid fluids (Tompson et al., 2017) — data-driven, without residual guarantees.
- Learned search directions and preconditioners for Krylov solvers (e.g. deep conjugate direction methods).
- Classical baselines: Jacobi (DFSPH default), conjugate gradient, block-Jacobi, multigrid where applicable.

## Design

### Problem abstraction
Every target is expressed as an `ImplicitProblem`:
- `apply(x)` — operator application (matrix-free, on neighbour graph or surface mesh);
- `rhs` — right-hand side;
- `energy(x) = ½ xᵀAx − bᵀx` (or the target's own energy, e.g. kinetic + dt·viscous dissipation);
- `residual(x)` and the classical tolerance from the owning module;
- graph: particle neighbour graph (from core_runtime) or surface mesh (from geometry/wall_film).

Formulations:
- **Implicit viscosity:** E(v) = ½ Σᵢ mᵢ |vᵢ − vᵢ*|² + Δt · D(v), with D the discrete viscous dissipation (quadratic, SPD).
- **DFSPH pressure:** first establish the actual discrete operator, null space, constraints and boundary terms. Demonstrate that any energy formulation has the same admissible solutions as the classical update before using it.
- **Film capillary:** semi-implicit discretisation of −σ∇ₛ²h on the film mesh as a quadratic energy in the thickness update.

### Three acceleration strategies (increasing ambition)
| Strategy | What the network does | Convergence check |
|---|---|---|
| **S-a Warm start** | Predicts the initial iterate from state features | Classical solver runs to tolerance from the predicted start |
| **S-b Learned preconditioner / directions** | Produces preconditioned residuals or search directions inside CG | Krylov method with energy-decrease check; classical preconditioner as fallback |
| **S-c NeDO-style learned iteration** | Produces the update directly, iterated K times, interleaved with classical steps | Energy line search on every learned step; residual check; classical completion |

Start with the least expensive strategy to evaluate. Further strategies depend on the measured benefit and correctness of this target.

### Network
- Message-passing graph network on the neighbour graph or film mesh; ~10⁵ parameters (NeDO scale).
- Node features: current iterate, residual (or energy gradient), mass/volume, boundary and free-surface flags, local h, viscosity, Δt (non-dimensionalised).
- Edge features: relative position / h, kernel weight and gradient, contact-type flags.
- Resolution-invariant inputs (everything scaled by local h and characteristic values) to support adaptive resolution.
- Shared weights across iterations (as in NeDO); iteration index as an input feature.

### Training (unsupervised)
- **States, not solutions:** sample particle and film configurations from validation and production runs (run database), plus synthetic perturbations (domain randomisation over spacing, viscosity, Δt, boundary configurations, free-surface fraction).
- **Loss:** energy after K unrolled learned iterations (optionally weighted residual norm), differentiated through the matrix-free operator (PyTorch + Warp, as in NeDO).
- **Curriculum:** small periodic boxes → boxes with walls → free surfaces → rotating bodies → gearbox geometries.
- **Checkpoint provenance:** training data hashes, code version and hyperparameters stored with each model.

### Inference integration
- Training stack: PyTorch + Warp (Python).
- Runtime: weights exported to a compact format and evaluated by custom fused CUDA kernels inside the Rust runtime (no PyTorch dependency in production); optional PyTorch path for experiments.
- Mixed precision for message passing; f32 for energy and residual evaluation.
- Reuses neighbour lists and boundary contacts already computed for the step.

### Safeguards (always on)
1. **Energy line search:** a learned step is accepted only if it decreases the energy.
2. **Stagnation detection:** if the residual reduction per iteration falls below the classical rate, switch to classical iterations.
3. **Classical completion:** apply the owning solver’s tolerance and iteration cap. Record failure if classical fallback exhausts the cap.
4. **Out-of-distribution guard:** feature statistics outside the training envelope → classical solver, with a logged warning.
5. **Telemetry:** iterations, fallbacks, time per solve recorded in the run record for every solve type.

## Interfaces

```rust
pub trait ImplicitProblem {
    fn apply(&self, ctx: &SimContext, x: &DeviceVec, out: &mut DeviceVec);
    fn rhs(&self) -> &DeviceVec;
    fn energy(&self, ctx: &SimContext, x: &DeviceVec) -> f64;
    fn residual_norm(&self, ctx: &SimContext, x: &DeviceVec) -> f64;
    fn tolerance(&self) -> f64;
}

pub enum SolveStrategy {
    Classical,
    WarmStart { model: ModelHandle },
    LearnedPreconditioner { model: ModelHandle },
    LearnedIteration { model: ModelHandle, learned_iters: u32, interleave: u32 },
}
```

The owning modules (fluid_solver, wall_film, thermal) construct problems; learned_solver provides strategies. Default is `Classical`.

## Configuration (case keys)

```toml
[learned_solver]
enabled = false
viscosity = { strategy = "learned_iteration", model = "models/visc_v1.gfm", learned_iters = 4, interleave = 1 }
pressure  = { strategy = "warm_start", model = "models/ppe_ws_v1.gfm" }
film      = { strategy = "classical" }
ood_guard = true
```

## Verification and acceptance

- **Equivalence:** solutions match the classical solver within the owning module's tolerance on every reference case; the interval on each full-run gauge difference lies within its predeclared equivalence margin.
- **Speed:** wall-clock time per solve at least 1.5× lower than the classical baseline on reference cases before a strategy is enabled by default for a target.
- **Robustness:** no failed solves (all terminate at tolerance); fallback rate below 5% on in-distribution cases, reported for out-of-distribution cases.
- **Generalisation tests:** spacing ×0.5 and ×2, viscosity across ISO VG 68–460 at relevant temperatures, unseen gearbox geometries, adaptive-resolution interfaces.
- **Determinism:** in deterministic mode, learned inference is bitwise reproducible.

## Risks and open questions

- **Cost per iteration:** a Jacobi iteration is extremely cheap; the learned iteration must cut iteration counts by more than its cost ratio. Measured first, on classical baselines.
- **Changing graphs:** unlike NeDO's fixed cloth meshes, particle neighbour graphs change every step; network must be graph-agnostic (message passing on current neighbours).
- **Scale:** NeDO's showcase is ~45k triangles; particlesimulation targets millions of particles. Memory for activations during inference must stay small.
- **Pressure system conditioning:** free surfaces and moving boundaries make the PPE harder than elastic energies; clamping/projection complicates the quadratic form.
- **Upstream evolution:** `SolverNeDO` in Newton may provide reusable components; track, but do not depend on it.
