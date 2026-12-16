# Dipped-rim cover limit: report, not a gate for M1-035

Proposed by the R26 planner (LLM-built, supervised round 2 after `agy` switch, 2026-12-14), awaiting operator approval.

## Context

- The provisional check "dipped rim at least 50 % covered" blocks [M1-035](../../backlog/items/M1-035.md) (our 2 mm run averaged 41 % over 0.165 to 0.30 s in [M1-081](../../backlog/items/M1-081.md) / [M1-086](../../backlog/items/M1-086.md)).
- That 50 % threshold has no external or literature source ([M1-089](../../backlog/items/M1-089.md)).
- [M1-091](../../backlog/items/M1-091.md) (PR #205) ran DualSPHysics v5.4.0 with `NoPenetration` to 0.30 s at 4 and 2 mm to see whether the reference solver could supply a source. `NoPenetration` removed oil from the disk and walls (0.0 mL deep), but left 53–62 % of oil near the disk in clumps and produced 17.0 mL (2 mm) / 72 mL (4 mm) of fast oil and 6.2 % / 17.7 % excluded oil. By the pre-committed rules ([RULES.md](../../validation/runs/M1-091/RULES.md)), DualSPHysics is not clean enough to judge the limit, and cover, gap and sinking are all *cannot be told*.

## Decision

1. **Drop the 50 % dipped-rim cover limit as a blocking gate for M1-035; keep dipped-rim cover as a reported diagnostic.**
2. **Basis:** the limit has no source outside this project and DualSPHysics cannot supply one — **not** a finding that our 41 % cover is proven right.
3. **No further DualSPHysics runs** are planned for this question.
4. **Other M1-035 gates stay in place:** M1-035 remains blocked on oil in walls ([M1-092](../../backlog/items/M1-092.md)) and spread of the bath ([M1-083](../../backlog/items/M1-083.md), [M1-093](../../backlog/items/M1-093.md)).
