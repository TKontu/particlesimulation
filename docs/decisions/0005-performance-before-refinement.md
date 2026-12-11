# Performance before further refinement

The operator (TKontu) ruled on 2026-12-11, through the loop manager, after M1-005 showed the fill-height direction survives refinement but the magnitude is not converged.

Let M1-006 (0.5 mm spacing) finish and reconcile it. Do not start further spacing refinement after it. Take the next items in this order:

1. **M1-007 performance** on the 1 mm gear_sump collector case.
   - Add per-stage timers and a particle-steps-per-second figure to every run record, then profile.
   - Move particle maths from double to float where accuracy allows. `kernels/wcsph.cu` uses double throughout, and the consumer GPUs here (RTX 3090, RTX A2000) run FP64 at about 1/64 of the FP32 rate. Keep double for accumulations and mass totals where needed.
   - Read guard values (non-finite flag, maximum speed) back every N steps instead of every step.
   - Acceptance: the hydrostatic, Couette and collector regressions still pass; results agree with the FP64 runs within declared tolerances; the speed-up is reported.
2. **Fresh-checkout reproduction** of the MVP comparison. This is part of the release acceptance and has not been shown yet.
3. **Longer observation window** at 1 mm, about 10 or more revolutions or until the capture rate is steady, to test whether the fill-height effect is a start-up transient.

Basis for the speed concern: M1-003 ran about 2e6 particle-steps per second (38 248 particles, 11 264 steps, 204 s). The comparison with published GPU SPH throughput is an LLM-built estimate, not a measurement here. The planner adds the items to `todo.md` and `backlog/items/`.
