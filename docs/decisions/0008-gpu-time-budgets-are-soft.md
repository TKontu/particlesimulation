# GPU time budgets are soft

The operator (TKontu) ruled on 2026-12-11, through the loop manager, after M1-006 exceeded its limits (27 mm run 4.43 h against 4 h; lane about 7.9 GPU h against 7 h).

Per-run and per-lane GPU time limits in assignments are planning estimates, not acceptance criteria. A lane that exceeds one while still advancing a frontier result (a validation, a reference comparison, a new capability or a refinement the plan asks for) carries on. It records forecast against actual time as a residual, not as a failure, and the planner improves later forecasts from that record.

Limits still apply in these cases:

- **Shared GPUs:** use only free devices through the GPU queue, and never take a GPU used by other workloads.
- **Runaway runs:** stop a run that makes no progress (no step advance, no output) or diverges, and report it.
- **Large overruns:** when a run will exceed its forecast by more than about 2×, the lane reports this to the planner, which decides whether to continue, reduce the case or split the work.
