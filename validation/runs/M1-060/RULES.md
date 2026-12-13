# M1-060: rules fixed before the longer runs (R25/A37)

LLM-built (R25/A37 executor, Claude); no expert has reviewed it. Question: is the update order the cause of the stops of runs with the limiter, in the solver itself, and what still fails?
Option `density_rate_from_new_velocity` (below: **new order**). A measurement: no default, case, limit or metric changes; the planner decides what follows.

## Already known: this is not blind

- M1-054: with the old order the limiter alone stops the tank at steps 931 (55 mL/s) and 561 (160 mL/s). A host model of the jet alone stops at the same steps and not with the new order. Rerun here: same output, byte for byte.
- The tests of this item were run before these rules. The solver with the new order passes 1000 steps at 55 mL/s in both precisions. A small pressure wave in a thin periodic block grows with the old order only.
- The Couette torque is 4.6 % low with the limiter for another reason (the real viscosity gives 95.4 %), and at 160 mL/s free fall alone reaches the speed limit. Neither is expected to change. So **"not kept" is the expected answer for both sets**, and it says nothing about the update order by itself.
- LDSNF passes the 55 mL/s tank with the old order already.

## Sets

| set | limiter | density diffusion | shifting | non-negative wall pressure | tensile floor |
| --- | --- | --- | --- | --- | --- |
| L | on | 0 | 0 | off | none |
| LDSNF | on | 0.1 | 2.0 | on | 0 Pa |

Both with the old and the new order: still water, Couette, tank at 55 and at 160 mL/s, one run each, one at a time, on one RTX A2000, one release binary for all. Cases from `scheme_change/run_set.py`, unchanged.

**The sides with the old order** are on record in `validation/runs/M1-054/sets`, from an older revision. They are run again here with the option off. If every field of the record is the same, apart from time, memory, device, revision and the new field
itself, the M1-054 records count and the M1-054 and M1-032 records of other sets may be used as a comparison too. If not, the new runs count and the difference is reported.

## Verdict

The nine checks, limits and code of `scheme_change/compare.py`, unchanged.

- **Kept**: all nine pass. **Not kept**: a check fails or the solver stopped a run. **Cannot be told**: neither, but a run is missing or refused.
- A record whose own parameters do not show the intended update order is refused.
- A run the solver stops is a result: counted, never repeated, also not with another setting. A run ended from outside (lease, device, kill, memory) is missing; it may be repeated once with the same case, and that is logged.
  Speed limit and sound speed are not touched.

## Is the update order the cause?

Asked for each run that stops with the limiter and the old order (L at 55 and at 160 mL/s, LDSNF at 160 mL/s, the dam break below):

- **Yes**: the same run with the new order is not stopped.
- **Yes for that stop, another one follows**: it is stopped later, and the first too-fast particle is not in the first three layers below the emitter (tank), or the stop has another place and kind (dam break).
- **No**: it stops again at the same place within 10 % of the old step count.
- Otherwise: **cannot be told**.

For each stop with the new order the place is looked up by a replay of the same case with the probe of M1-054 (a diagnosis; the verdict comes from the first run). "Free fall" needs: in the falling jet, straight down, speed within 1 % of free fall from the emitter.

## Dam break

One set, only if the runs above took at most 6 h: **LD with the new order**, 3 draws, 5 mm, c0 80 m/s, 1.2 s, as set C of M1-032 step 1. Chosen because C differs from it in the update order only, and all three runs of C stopped at 0.41 s.
Scores as in `validation/metrics/dam_break/DEFINITIONS.md`, beside C and today's defaults. They do not change the verdicts above.

## Reported without a verdict

Time per step with and without the option (short runs in turns, and the runs above; the card is shared, so this is no clean measurement), device memory, how far the 55 mL/s run gets, and the fastest particle in still water.

## Device time

About 4 h without the dam breaks (limit 6 h), 10 h with them.
