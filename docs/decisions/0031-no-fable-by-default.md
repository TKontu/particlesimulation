# Decision 0031: Fable is never a default in the round loop, only in two named cases (ruling `no-fable-by-default`)

- **Date:** 2026-12-19
- **Status:** Accepted by operator ruling of 2026-12-19, first posted as `no-fable-by-default`; adds to [decision 0028](0028-claude-switch.md)
- **Authority:** the operator's shared agent instructions, `~/.config/agents/devserver.md`, section "Subagent & consultation model selection" (outside this repository). Where this record and that section differ, that section holds.
- **Written down by:** R26 planner (LLM-built)

## Context

The planner and executors of 2026-12-18 inherited the user's default model. The supervised round that followed waited on a usage limit with a reset on 2026-12-25 14:00Z, until the operator stopped it and restarted the loop (seen: `.agent-runs/supervisor/news.jsonl`, 2026-12-19). The loop manager's notes name Fable as the inherited model and its limit as the cause.

## Ruling

First posted on the dashboard by the loop manager:

> `RULING [no-fable-by-default]: No Fable in the loop unless the operator asks. Launch every claude -p lane with --model opus; never pass model fable to a subagent.`

## Decision

The operator then wrote the rule into the shared instructions. It is a little wider than the posted text, and it is what applies:

1. Fable is never a default and never scheduled. It may be used only when
   - a loop or task is badly stuck and does not know how to proceed, after a normal attempt on the default model to diagnose it has failed; or
   - there is an epistemic question, or a fundamentally critical question or open design decision, whose answer affects much of the project downstream.
2. It is not used for daily or other pre-planned rounds, normal planning, executor lanes, fixers, or routine and high-risk reviews and audits. Those run on the default model (Claude Opus 5.5) or a smaller one.
3. Each use is one bounded call or round, with a one-line reason in the project's record that says which of the two cases it is. If the Fable limit is out, Opus is used; nothing waits for the reset.
4. Every unattended launch names its model: `claude -p --model ...`, supervisor rounds, and subagent calls whose agent type does not pin one. An unnamed model inherits the user's current default.

## Immediate action taken (supervised round 1, 2026-12-19)

- The executors of R26/A51, R26/A52 and R26/A53 were started with the model `opus`. Fable was not used in this round.
- The launcher of the running lane `m1-035-ext5-3mm-2mm` (R26/A50) ends in `claude -p` without a model. It is not edited or restarted: bash has already read the file to its end, so an edit would not reach it, and a restart would interrupt the main-path simulation. Its write-up uses the user's default model at that time, which was Opus on 2026-12-19. If the lane is ever started again, its launcher gets `--model opus` first.

## What does not change

No architecture, scheme, gate or merge rule.
