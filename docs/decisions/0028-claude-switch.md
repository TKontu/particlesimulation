# Decision 0028: The round loop and its lanes run on Claude Code (ruling `claude-switch`)

- **Date:** 2026-12-18
- **Status:** Accepted by operator/loop-manager ruling `claude-switch` (supervised round 1 after the Claude switch); supersedes ruling `agy-switch` (2026-12-14, recorded in [the R26 reconcile record](../reconcile/R26.md))
- **Written down by:** R26 planner (LLM-built)

## Context

The headless executor of lane `m1-035-step2-3mm-2mm` (R26/A42) ended with `RESOURCE_EXHAUSTED (code 429): Individual quota reached` on 2026-12-17T16:19Z, at the moment its second simulation finished (seen: `.agent-runs/lanes/m1-035-step2-3mm-2mm/runner.log`, `runner.rc` = 3). The notices name resets between 2026-12-21T19:53Z and 2026-12-24. Both simulations of A42 were complete on disk; only the write-up was missing. Supervised rounds 9 to 12 then made no outward progress. The executor of lane `m1-035-step2-15mm` (R26/A46) is in the same position: its simulation runs on, but the agent that waits for it cannot call its model.

## Ruling

As posted on the dashboard:

> `RULING [claude-switch]: Planner and lanes run on Claude Code (agy quota out to ~Dec 24); codex/opencode only as fallback on a Claude limit. Supersedes agy-switch.`

## Decision

1. The planner and every new lane run on Claude Code: `lanes.py start <lane> --cwd <worktree> --agent claude`, or a `--cmd` launcher that calls `claude -p --permission-mode auto`. Nothing new is started with `agy`. Old launchers that call `agy -p` are not re-run; a new launcher is written instead.
2. `codex` or `opencode` are allowed only as a fallback when Claude hits a usage limit. The harness of each carried lane is named in the handoff.
3. Lanes started before the ruling are not stopped or relaunched because of it ([decision 0029](0029-m1-035-a46-past-cap.md) for A46).

## Immediate action taken (supervised round 1, 2026-12-18)

- A42 was taken over on Claude: records, review entry and PR #263 (merge `106c33f`).
- A49 (ruling `perf-sota-backlog`, [decision 0027](0027-perf-sota-backlog.md)) was executed on Claude: PR #264.
- A50 (M1-035 Step 2 extension to 5.0 s) was started as lane `m1-035-ext5-3mm-2mm`. Planner choice inside this ruling, not part of it: the launcher runs the simulations in plain shell under `gq run` and starts Claude only for the write-up, so a long run no longer depends on an agent session staying alive. If the write-up cannot start, the lane ends non-zero with all outputs on disk and the planner takes over.

## What does not change

No architecture, scheme, gate or merge rule. `.agent/config.toml` and `.agent/supervisor.md` are not edited by this record.
