# particlesimulation agent contract

Workflow: Reconcile-loop (see SPEC.md, .agent/commands/). Licence: PolyForm Noncommercial 1.0.0 (LICENSE.md, NOTICE, COMMERCIAL.md; decision 0014).


Architecture and the sole backlog registry are named in `.agent/config.toml`; read complete linked
item details and the architecture sections needed for the assignment. Handoffs are advisory.

The planner owns selection, dependencies, assignment, shared resources and reconciliation. Executors
own only assigned code/records and work in isolated checkouts at the pinned base. Preserve unrelated
work; never force-push. Return target/scope conflicts to planning; make routine authorized choices.

For behavior changes show the intended failing test, implement the smallest fix and run targeted
checks. Use the configured local gate and assigned integration/live checks in their permitted
safe environments. A skipped check is not a pass. Review relevant callers, data boundaries and scale.

- **Local gate first:** run the configured gate locally before every PR. CI is a minimal backstop
  (for example offline unit tests and a whitespace check), never the verification; green CI does not
  show that a live, private-data or model path was exercised.
- **Done means seen:** a behavior is done only with `seen: <run id or artifact path>`. Merged but
  never exercised (flag off, stage not run against real input) stays partial and names the run that
  will show it.
- **Connections:** a new public symbol names its production caller, or is "unwired by design" with
  the item that wires it.
- **Scale:** loops over large inputs bound memory, batch, transaction and concurrency sizes and any
  paid usage, or record the untested bound as a residual.
- **GPU choice** (operator ruling 2026-12-12): lease an RTX A2000 12 GB (`gq` claim `gpu.a2000`) by
  default. Use an RTX 3090 only when the case needs more than 12 GB of device memory, and say so in
  the lease note. The 3090s host language models for other projects. Operator ruling 2026-12-13: run
  independent trials in parallel, one per usable A2000 (not a paused card). A short overflow run may
  use a 3090 only when both usable A2000s are busy and `gq status` shows the 3090 free right now:
  never queue for one, write "overflow" in the lease note, release at once, and if a language-model
  lease waits for the card, stop and requeue on an A2000.
  Operator ruling 2026-12-14 ([decision 0019](docs/decisions/0019-gpu-work-always-queued.md)): keep GPU
  work queued in `gq` and let the queue pick what runs next, but only runs that move the main path or
  an open question forward. No filler or repeat runs; an empty queue is fine when nothing useful is
  ready. Lanes submit their next runs with `gq run` instead of waiting for a free card.
- **Absent data is reported:** private data, databases and `.env` are absent from fresh checkouts.
  An assignment names where each comes from; a check skipped for lack of them, or of network or a
  service, is reported as skipped.
- **Raw outputs:** summaries stay in git; raw run outputs above 100 kB go to the data folder outside git, named
  with their SHA-256 in the run's record ([how](validation/RAW_OUTPUTS.md)).
- **Who judged what:** call a judgment "expert" only when a named expert made it; anything a model
  produced is "LLM-built". Quote a figure only with its basis: population, metric, reference and
  who built it.
- **Flags have a lifecycle:** each flag names the condition that removes it; a shortcut is recorded
  as debt with its follow-up item.
- **No silent design changes:** an architecture or policy change needs a recorded decision in the
  configured decisions record; never smuggle one through implementation.

Before publication inspect the diff for defects, secrets and private material. PRs record assignment
identity, head, actual verification and residuals. The designated reviewer checks the current head and
merge authority; executors do not self-merge. Existing user authorization remains valid within scope.

Keep the [project review page](https://particlesimulation.review.lan.tuomovendelin.fi/)
current as soon as a significant increment is available, including partial runs and findings that
change direction. Add a short newest-first entry in `review/index.html` with a stable anchor,
what changed since the previous result, and what feedback or next check matters. For a run,
identify the revision or run ID. Embed pictures, plots and short clips inline in the entry
text (`<img>`/`<video>`, sensible max-width); link JSON, CSV and run records (operator ruling
2026-12-11). Every simulation entry in `review/index.html` must include inline 2D particle figures
(spatial slices of oil + geometry, e.g. via `scripts/render_2d_slices.py`), not only charts
(operator ruling `review-2d-particle-figures`). Keep the compact `#progress-summary` section and
`review/progress_summary.png` at the top of `review/index.html` current via
`scripts/render_progress_summary.py`, tracking the project North Star metric (checks passed in the
small-case set and GPU-hours per simulated second of mixed oil, decisions [0032](docs/decisions/0032-small-cases-and-speed-first.md) and [0033](docs/decisions/0033-cost-of-a-trusted-second.md)) alongside numbered backlog scope and burn-down (total, added, burned down,
remaining open), with no CI, PR, or commit metrics (operator rulings `review-progress-summary` and
`review-progress-metrics`). **No walls of text (operator ruling `review-log-concise`, 2026-12-23):**
keep `#progress-summary` as a current-state snapshot of **at most 4–6 short bullets** (~1–2 lines
each, ~500–800 chars total) and **update/replace bullets in place** on future rounds instead of
appending history clauses; keep every new `<article>` entry scannable with a short plain-language
`<h2>` title (target ≤ 100 chars, no multi-metric run-on sentences) and 3–5 short bullets for what
changed, key numbers, and next check (put deep technical details in linked `NOTES.md`/`table.md`/PRs),
keeping inline 2D particle figures and compact tables. Keep earlier entries and their artifacts accessible.
Verify the served entry and its links, then share its URL in the project conversation.
The coordinator maintains the stable project page; worktree previews follow the shared hub naming convention.

After integration, verify combined state, reconcile observed outcomes into canonical records and
write a bounded handoff. Start the next round with fresh context only after reconciliation closes the
previous one. Use SPEC.md and `.agent/commands/` for phase contracts. No conversation is project memory.
