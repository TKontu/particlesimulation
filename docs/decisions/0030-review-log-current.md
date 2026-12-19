# Decision 0030: The review-page log is kept current as things progress (ruling `review-log-current`)

- **Date:** 2026-12-18
- **Status:** Accepted by operator ruling `review-log-current`, relayed by the loop manager (supervised round 1 after the Claude switch)
- **Written down by:** R26 planner (LLM-built)

## Context

AGENTS.md already asks that the [project review page](https://particlesimulation.review.lan.tuomovendelin.fi/) is kept current "as soon as a significant increment is available, including partial runs". On 2026-12-18 the newest entry was of 2026-12-16 (`#r26-m1-110-base-1.5mm-look-030s`), although both M1-035 runs at 3 mm and 2 mm had reached 3.0 s on 2026-12-17: the entry was part of an assignment whose executor had stopped, and the rounds after it produced nothing.

## Ruling

As posted on the dashboard:

> `RULING [review-log-current]: Operator: keep the review-page log current as things progress: add the Step 2 3.0 s result now, then an entry per significant increment.`

As relayed in full by the loop manager (2026-12-18): keep `review/index.html` up to date as things progress. Owed at once: the entry for the M1-035 Step 2 `base_3mm` / `base_2mm` 3.0 s result (not steady, extension to 5 s queued) with inline 2D slices and the refreshed progress summary; then an entry for each significant increment (extension started or finished, `base_1.5mm` at 3.0 s, verdict), without waiting for a round to end. Verify the served entry after each update.

## Decision

1. A review entry is published when its increment exists, not when its round ends. The planner merges a reviewed entry through `merge_guard.py` as its own step, refreshes `#progress-summary`, and checks the served page and its links each time.
2. Significant increments of the current main path that each get an entry: the 3 mm / 2 mm result at 3.0 s, the start and the end of the extension to 5.0 s, `base_1.5mm` at 3.0 s, and the verdict.
3. An entry for a run names its revision or run, carries inline 2D particle figures ([decision 0023](0023-review-2d-particle-figures.md)), and says plainly when figures are provisional.
4. When an executor stops before its entry exists, the planner writes the entry at takeover instead of leaving it to the next assignment.

## Immediate action taken (supervised round 1, 2026-12-18)

- Entry `#r26-m1-035-step2-3mm-2mm` merged with PR #263 (`106c33f`) and checked on the served page: entry on top, seven links and both figures return 200.
- Progress summary refreshed and the start of the extension noted in the reconcile records of the same round.

## What does not change

AGENTS.md already states the rule; this record sharpens when an entry is due. No contract text is edited here.
