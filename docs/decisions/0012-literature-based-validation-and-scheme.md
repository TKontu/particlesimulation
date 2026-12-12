# Validate and configure from the literature

The operator (TKontu) decided on 2026-12-12, through the loop manager. Basis: the literature research in `docs/research/sph-oil-flow-validation-references.md` (PR #86; LLM-built, not expert-reviewed) and results M1-012 to M1-028.

## Decision

1. **Dam-break scoring.** The raw first-impact peak in single-phase WCSPH is bounded by ρ·c0·U, so it follows c0. It becomes a reported diagnostic, not a pass/fail check. Score instead on:
   - front speed (unchanged);
   - pressure impulse over the impact event against the measured median and band (Lobovský 2014);
   - the filtered or sensor-area (4.2 mm) peak against the 2.5–97.5 % band;
   - the post-impact quasi-steady pressure.

   This supersedes the sensor-1 peak criterion of the M1-012 metric. Finish M1-029, the still-water wall-pressure test, first: a wall-pressure error at rest is fixed before any dynamic tuning.
2. **Scheme defaults.** Move the default WCSPH configuration towards the standard stack used by DualSPHysics, SPHinXsys and GPUSPH:
   - Wendland C2 kernel;
   - the true oil viscosity with a Morris-type operator, and artificial viscosity at most a small stabiliser;
   - δ-SPH density diffusion with a hydrostatic correction;
   - Fickian particle shifting with free-surface treatment;
   - Adami walls with the wall-acceleration term;
   - c0 ≥ 10 × the maximum velocity.

   Introduce one change at a time. Keep a change only when the hydrostatic, Couette and tank regressions still pass, and record each change in the run records.
3. **Drain.** Rebuild the Torricelli case as a sharp-edged orifice with free fall to a sink plane a few h below the opening; no open boundary is needed for a drain to atmosphere. Run 5, 10, 20 and 40 particles across the orifice. Pass when the fitted Cd is 0.60–0.63 and constant as the head falls. Add inflow and outflow checks before head-driven drains are used in housings: the emitter mass flow, set by the emission rate, within 1 % at a downstream plane.
4. **Engineering validation.** Replace the toy gear sump as the engineering reference with the research's ladder, in order:
   - Leprince et al. 2012: single gear or disc, splash flow into a wall collector, plus churning torque per Changenet & Velex;
   - FZG C-PT (Liu et al. 2018): oil distribution and churning loss.

   Keep the gear sump as a regression fixture. Data must be digitised from the papers; record how it was digitised.
