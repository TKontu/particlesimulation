# Decision 0031: No Fable in the round loop unless the operator asks (ruling `no-fable-by-default`)

- **Date:** 2026-12-19
- **Status:** Accepted by operator/loop-manager ruling `no-fable-by-default`; adds to [decision 0028](0028-claude-switch.md)
- **Written down by:** R26 planner (LLM-built)

## Context

The planner and executors of 2026-12-18 inherited the user's default model. The supervised round that followed waited on a usage limit with a reset on 2026-12-25 14:00Z, until the operator stopped it and restarted the loop (seen: `.agent-runs/supervisor/news.jsonl`, 2026-12-19). The loop manager's notes name Fable as the inherited model and its limit as the cause.

## Ruling

As posted on the dashboard:

> `RULING [no-fable-by-default]: No Fable in the loop unless the operator asks. Launch every claude -p lane with --model opus; never pass model fable to a subagent.`

## Decision

1. Every new lane launcher that calls `claude -p` passes `--model opus`.
2. The planner names the model when it starts a subagent, and never `fable`.
3. Fable is used only when the operator asks for it, for the work they name.

## Immediate action taken (supervised round 1, 2026-12-19)

- The executors of R26/A51 and R26/A52 were started with the model `opus`.
- The launcher of the running lane `m1-035-ext5-3mm-2mm` (R26/A50) ends in `claude -p` without a model. It is not edited or restarted: bash has already read the file to its end, so an edit would not reach it, and a restart would interrupt the main-path simulation. Its write-up uses the user's default model at that time, which was Opus on 2026-12-19. If the lane is ever started again, its launcher gets `--model opus` first.

## What does not change

No architecture, scheme, gate or merge rule.
