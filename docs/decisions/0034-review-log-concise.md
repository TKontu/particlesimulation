# Decision 0034: Keep the review-page log concise — no walls of text (ruling `review-log-concise`)

- **Date:** 2026-12-23
- **Status:** Accepted by operator ruling `review-log-concise`, relayed by the loop manager (supervised round 38)
- **Written down by:** R26 planner (LLM-built)

## Context

Over rounds 1–37, `<section id="progress-summary">` in `review/index.html` grew into a ~14 kB single-paragraph run-on history, and `<article>` headings and paragraphs grew dense with inline metrics, making the [project review page](https://particlesimulation.review.lan.tuomovendelin.fi/) harder to scan.

## Ruling

As posted on the dashboard (`2026-12-23T18:15Z`):

> `RULING [review-log-concise]: Operator: no text walls on review/index.html; make #progress-summary 4-6 bullets (replace, not append). See ruling-review-log-concise.md`

Operator instruction: *"Please align that such walls of text do not end up on the reviewserver log"*.

## Decision

1. **`#progress-summary` is a current-state snapshot, never an append-only history paragraph:**
   - Keep **at most 4–6 short bullets** (~1–2 lines each, ~500–800 chars total) covering Speed (North Star), Small-case foundation, Active main path, and On hold / next, alongside the compact stat strip, 2 mm splash gate table, and `review/progress_summary.png`.
   - On every future round, **update/replace** the relevant bullet in place instead of appending `→` history clauses. History belongs in the dated `<article>` entries below.
2. **Every `<article>` entry stays scannable:**
   - Use a short plain-language `<h2>` title (target ≤ 100 chars, no multi-metric run-on sentences).
   - Use 3–5 short bullets for what changed, key numbers, and next check; put deep technical details in linked `NOTES.md` / `table.md` / PRs.
   - Keep inline 2D particle figures (`<img>`) and compact tables as required by decisions [0023](0023-review-2d-particle-figures.md) and [0024](0024-review-progress-summary.md).
3. **Contract persistence:** `AGENTS.md` records this conciseness rule alongside the existing `review/index.html` instructions so every future planner enforces it automatically.

## Immediate action taken (supervised round 38, 2026-12-23)

- Rewrote `#progress-summary` in `review/index.html` to 4 concise bullets (770 visible chars), tightened the newest entry (`#r26-m1-036-stage1-2a-start-angle-bug`) to an 87-char `<h2>` and 4 bullets, and updated `AGENTS.md` in [PR #396](https://github.com/TKontu/particlesimulation/pull/396).
- Opened this operator-owned decision record in its own small non-blocking PR.
