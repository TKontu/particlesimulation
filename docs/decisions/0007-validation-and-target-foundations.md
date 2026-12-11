# Validate against known answers and build the target foundations

The operator (TKontu) accepted on 2026-12-11 the five recommendations of an independent review of the plan. The review was LLM-built (Fable model), not expert. The loop manager relayed it.

## Basis

- **Refinement does not converge.** The 19 mm capture share moved 0.83 % → 0.97 % → 4.24 % of the liquid at 1 → 0.75 → 0.5 mm. About half of the 0.5 mm capture falls in the first 50 ms after the collector starts. The 0.5 mm pair also differs in sound speed, because the 27 mm run tripped the guard at 15 m/s. Source: M1-006 partial run records.
- **Verification so far covers only quasi-static and low-Re flow** (hydrostatic, Couette). The scheme runs at maximum dissipation; numerical viscosity probably exceeds the oil's (LLM-built inference).
- **Code blocks decision 0006:**
  - each case is its own code path, with no boundary interface;
  - only one moving body;
  - a fixed particle population, with no emitter and no slot reuse;
  - the mass is counted at the end of the run, not per step;
  - identity is the buffer index.

## Decision

Take the work in this order. The planner may run independent items in parallel.

1. **Reconcile M1-006 as "not converged; start-up dominated".** Do not quote capture magnitudes or ratios from the gear-sump case until a converged, steady measure exists. Rewrite M1-009: report the steady capture rate per revolution, with start-up excluded, at a fixed sound speed for both fills and in FP32.
2. **Filling and draining tank.** A fixed-flow emitter and an orifice drain, checked against Torricelli: steady head h = (Q/(Cd·A))² / 2g. Building it introduces:
   - a particle pool with slot reuse;
   - an explicit particle id array, separate from the buffer index;
   - a per-step ledger: supply − outflow − captured = change in inventory;
   - head-driven outflow and the flooding flag of decision 0006.
3. **Dam-break validation** against published measurements (SPHERIC Test 2 or Lobovský et al. 2014). Use it to re-decide the Riemann limiter, the density treatment and particle shifting. Source the data and fix the metric first.
4. **General case schema.** A `Boundary` interface and N moving bodies, with `gear_sump` kept as a regression fixture. Land this before more case features.
5. **Performance round 2.** In order: skip wall-particle neighbour lists, cell-sorted state using the id array from item 2, then replace the stored neighbour list. Record a run-time budget for a target-scale case (for example 10^6–10^7 particles over a few seconds simulated).

Also:

- Keep M1-008 (fresh-checkout reproduction) but keep it cheap.
- Fix the M1-007 initial-overflow residual as a small item.
- Make FP32 the default only after a 0.5 mm FP32 check.
