# Decision 0032: Small test cases and solver speed first; when FZG may start

- **Date:** 2026-12-19
- **Status:** The order is ruled by the operator (`small-cases-first`, `performance-first`) and is carried out. **Proposed, for the operator to accept or change: the exit target (point 4), the new North Star measure (point 5) and the defaults in point 3.**
- **Changed by:** [decision 0033](0033-cost-of-a-trusted-second.md), accepted on 2026-12-20: the target of point 4 and the speed half of point 6. The rest stands.
- **Written down by:** R26 planner (LLM-built, not expert-reviewed)
- **Changes:** the order in [decision 0025](0025-next-main-gate.md) and [decision 0026](0026-target-casing-srb.md), and the North Star measure of [decision 0024](0024-review-progress-summary.md). Their content otherwise stands.

## Rulings

The operator, 2026-12-19:

> "Instead of building big systems which take tens of hours to solve. I think we should rather build smaller test cases which we use to improve the system in different conditions and to improve the performance of the system. We should not switch to these massive real life reference simulations, yet."

> "Please also prioritize performance before we proceed to fzg and other more compute demanding topics."

## Decision

1. **Main path:** solver speed ([M1-115](../../backlog/items/M1-115.md)), judged on a set of small test cases ([M1-118](../../backlog/items/M1-118.md)). Order: (a) stage profile and the few-minute speed cases, one of them from mixed oil; (b) the memory-order test, then cell-ordered state if it confirms the cause; (c) fewer wall-map passes, neighbour-list reuse, half-precision map. A step is kept only with a measured gain and parity on the small cases. Which of (c) is built follows from the profile and the table in the [bounds study](../../validation/runs/M1-115/step_bounds/NOTES.md). The adaptive time step is dropped: at most 1.5 % on mixed oil, nothing for FZG.
2. **On hold, not cancelled:** M1-035 Steps 3 and 4 (about 170 to 345 card hours, forecast), [M1-036](../../backlog/items/M1-036.md) (FZG C-PT), the 3D housing, the target casing with roller bearings, [M1-116](../../backlog/items/M1-116.md). None is started, queued or extended. The two M1-035 runs already on the cards go on until the operator decides; nothing starts from their results.
3. **The set** is the [proposal](../../validation/metrics/small_set/PROPOSAL.md): a quick part of about 6 minutes for every solver change and a full set of about 1.8 hours (estimates), with known failures kept as failures. It is built with the proposal's defaults, which the operator can change at any time: at most 30 minutes per case; `base_2mm` to 0.30 s (70 minutes) once before a speed step becomes the default; drain and emitter run with wall particles for now; the Couette case enters as a known failure if it fails; no small case judges the amount of oil thrown.
4. **Since 2026-12-20 only the first milestone, part of the foundation; the target is at most 1.15 GPU-hours per simulated second of mixed oil (decision 0033). It does not release FZG.** The text as accepted on 2026-12-19: exit target, "fast enough to start FZG": at least **2.8 million fluid-particle-steps per second on mixed oil**, with the parity checks passed. Measured from the 3.0 s state of `base_2mm`, 2000 steps on one RTX A2000 with nothing else on the card, clock logged, two repeats within 2 %, sorting included. That is about 4 minutes per run. Today it is about 1.28 million (from the long run; to be measured once in the small set).

   | hours on one A2000 (estimate) | today, 1.28 M/s | looser, 2.0 M/s | **proposed, 2.8 M/s** | stricter, 3.6 M/s |
   | --- | ---: | ---: | ---: | ---: |
   | first churning-loss point (OP-11, 1.0 mm, 0.5 s) | 51 | 33 | **23** | 18 |
   | that point and the first oil-distribution point (OP-03, 1 s), each at 2.0, 1.5 and 1.0 mm | 79 | 50 | **36** | 28 |

   Why 2.8: the dearest first run then fits in one day on one card, and cell order alone could reach it (bound 3.79 million) if memory order is the cause of the slow-down. That is not shown yet; the test is queued. The stricter target needs an almost perfect cure.
5. **The work has an end.** If every step of point 1 has a record (kept, rejected, or not worth building) and the target is missed, no new step is opened. The planner reports the rate reached with the hours it means, and the operator chooses between FZG without 1.0 mm (14 hours at today's mixed rate), FZG at the higher cost, or more speed work.
6. **North Star measure** (speed half since 2026-12-20: GPU-hours per simulated second of mixed oil, decision 0033)**:** checks passed out of all checks of the full set with the known failures named, and the speed on mixed oil against the first accepted revision. It replaces "2 mm splash gate clearance toward M1-035" in AGENTS.md (changed in this pull request) and on the review page. Until the set has run, the page shows the M1-109 gates as the last accepted state and says that the new measure has no value.

## If unanswered

The planner carries on with points 1 to 3 and measures against the target of point 4. **FZG is not started on the planner's word:** reaching the target is reported to the operator, who lifts the hold.

## Basis

Hours: particles and steps from the [M1-111 cost model](../../validation/data/fzg_cpt/README.md), rates from the M1-035 run `base_2mm` (one run, one A2000), a size penalty of 1.20 at 1.0 mm. How fast FZG oil mixes is unknown; the hours assume the mixed rate throughout. The spacings and the 0.5 s are those of the M1-111 notes; M1-036 names none. Figures and limits: [NOTES.md](../../validation/runs/M1-115/step_bounds/NOTES.md), PR #275.
