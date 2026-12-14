# Wall model without wall particles: a map of the true wall

Proposed by the planner on 2026-12-13 (LLM-built, supervised round 56). Confirmed by the operator (TKontu), who merged it as PR #178 on 2026-12-14. It fills the choice that [decision 0016](0016-order-of-wall-and-suction-work.md) item 4 leaves open.

## Context

Oil gets into walls in the 2 mm splash runs. The study M1-079 (PR #177) compared the candidates with a converged integral over the true wall. The worst error of the wall's push, half a spacing or more off the surface, is 36 % of a full push for today's wall particles at the disk rim, 0.3 % for semi-analytic walls, and 4 % for a map of the true wall. Density maps and volume maps as published miss every limit with our kernel.

## Decision

1. The wall model without wall particles is the exact-wall map: for each body the wall's part of the kernel sum and its gradient are computed once and looked up at each oil particle. SPHinXsys has this form ("static confinement").
2. It is built as an option, default off (M1-080). Wall particles stay the default until a separate decision.
3. Before any splash run it has to pass still water, the ring drag and the jet, with limits the project already has.
4. Second choice, if still water or the jet fails for a reason the formulas do not explain: semi-analytic walls. They are more exact, but every triangle in reach is visited.
5. The order of decision 0016 stays: the tension control of delta-plus SPH (M1-078) is tested first. A guard stays a backstop only.

## Not known

Whether the map keeps oil out of walls without a guard, and whether the uneven push of today's walls causes the stop at 2 mm. No source we could read compares this form with a measurement.
