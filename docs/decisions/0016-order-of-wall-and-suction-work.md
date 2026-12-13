# Order of the work on walls and suction

The operator (TKontu) decided on 2026-12-13, through the loop manager (rulings with the references M1-072 and "walls"). Written down by the planner (LLM-built, supervised round 50).

## Context

Five items in a row (M1-062, M1-064, M1-065, M1-068, M1-069) each changed one thing about the splash case. Every 2 mm run with suction still stopped on the speed limit before 0.30 s. [M1-072](../../backlog/items/M1-072.md) is the last item of that kind.

## Decision

1. After M1-072 no more single opt-in fixes for this stop.
2. First: viscous no-slip at moving walls together with a cavitation floor on suction ([M1-073](../../backlog/items/M1-073.md)).
3. Then: a whole profile like DualSPHysics (its viscosity, diffusion and walls, no shifting) on the splash case at 4 and 2 mm ([M1-074](../../backlog/items/M1-074.md)).
4. Order of wall work in general: no-slip with cavitation floor; then the tension control of delta-plus SPH; semi-analytic walls later.
5. A geometric guard that puts oil back out of a wall is allowed only as a backstop. It counts every use and books the momentum to the wall force.

The validation limits stay as they are ([decision 0012](0012-literature-based-validation-and-scheme.md)). Terms still come from references ([decision 0013](0013-reference-guided-scheme.md)).
