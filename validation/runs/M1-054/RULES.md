# M1-054: rules fixed before the screening (R25/A31)

LLM-built (R25/A31 executor, Claude); no expert has reviewed it. Question: which option set with the Riemann dissipation limiter, if any, passes the nine regression checks of
`validation/metrics/scheme_change`? "None" is a valid answer. A measurement: no solver, default, case, limit or metric changes, and the planner decides what follows.

## Already known: this is not blind

- Limiter and density diffusion (set C of M1-032 step 1) stopped both tanks at steps 600 and 950 and gave 4.6 % torque error. The limiter alone passed in still water.
- The full set LDSNF ran three box-tank cases to the end (M1-045), one with another fill and flow. It stopped in none after the outlet fix.
- The first part of this item was done before these rules. The limiter alone stops both tanks as well (first too-fast particle at steps 931 and 561). In all four runs that
  particle is in the first layers of the jet, 2-6 mm below the emitter, far from wall and pool. The layers swing against each other in growing pressure waves. A host model of the jet alone gives
  the same stops at the same steps; with the density rate taken after the velocity update instead of before it, none of them stops. So sets without an added damping are expected to stop.
- At 160 mL/s a jet in free fall from the emitter reaches 1.55 m/s at the first liquid level (30 mm). The speed limit is 1.5 m/s. A set can therefore stop there without any defect.
  It was seen once: with a quarter of the time step the limiter alone stops there at 0.104 s, at 1.50001 m/s, in the falling jet.
  Such a stop still counts as stopped; its place is reported.

- Smoke runs of 0.02 s per flow (L, LSNF, LDSNF) wrote all records; LSNF and LDSNF missed the still-water acceptance in them, as in M1-032 step 1. They count for nothing.

## Premises

1. The limiter alone, without density diffusion, also stops the tank within a few thousand steps: **true**.
2. `run_set.py` can switch every option: **true** (`--check`, and the written cases state all eight).
3. The state shortly before the stop can be written: **true**, with a small program on the unmodified library (`probe/`), not with the frames of the solver: these hold no density.

## Sets

Limiter on in all. 16 sets: density diffusion 0 or 0.1 (D), shifting 0 or 2.0 (S), non-negative wall pressure off or on (N), tensile floor none or 0.0 Pa (F).
Name: L and the letters that are on. Off in all: Adami wall pressure (the walls stay `pair`), wall-acceleration term, `wall_density_prescribed_velocity`. Every case file states all eight options.

Each set: still water, Couette, tank at 55 and at 160 mL/s, one run each, one at a time, on one RTX A2000. Order: `sets.py`, fewest options first. One binary of f9ea0a3 for all.

**LD is not run again.** It is set C of M1-032 step 1 (d8e4130): same cases, same options. Both its tank stops were found again here at the same step and particle.

## Verdict

The nine checks, limits and code of `scheme_change/compare.py`, unchanged; today's defaults are set A of M1-032 step 1.

- **Kept**: all nine pass. It means one run per case, not a default.
- **Not kept**: a check fails or the solver stopped a run.
- **Cannot be told**: neither, but a run is missing or refused.

A run the solver stops is a result: counted, never repeated, also not with another setting. A run ended from outside (lease, device, kill, memory) is missing; it may be repeated once
with the same case, and that is logged. Speed limit and sound speed are not touched.

Reported without a verdict: for each option, how many of the 8 sets with it and of the 8 without it pass each check; the step, reason and place of each stop, as far as the record has it.

## Dam break

Only sets that are kept, at most two, 3 draws each, 5 mm, c0 80 m/s, 1.2 s (`sets.py`, `dam_break_sets`):

1. the kept set with the fewest options (tie: the order of `sets.py`);
2. the kept set with most of D and S, the two options decision 0012 names; then the fewest others. If this is the first one, only one set runs.

No kept set: no dam break. Scores as in `validation/metrics/dam_break/DEFINITIONS.md`, against set A. They do not change the verdict above.

## Couette torque

The run record holds only the total. `probe/torque.rs` runs the same case and splits the torque on the inner cylinder, at the same samples, into mean pressure, Riemann dissipation and viscosity.
Sets: A, L, LD, LS, LSNF, LDSNF. It counts only if its total agrees with the solver's own wall load within 1e-6 of the analytic torque at every sample, and its error with the run record within 1e-4.

- The change of a term is its mean in the set minus that in A, as a share of the analytic torque.
- **The cause is one term** if that term holds at least two thirds of the change of the total, with the same sign, in every split set with the limiter whose torque fails.
- Otherwise: **cannot be told from the terms**. If no split set fails, the split is reported without a cause.

## Device time

About 4 h for the screening, 1 h for the torque and at most 5 h for the dam breaks; limit 12 h in total.
