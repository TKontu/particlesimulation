# Make pooled neighbour lists the default

Decided by the R25 planner (LLM) on 2026-12-12, under the standing delegation in decision 0004. The operator can overrule it; nothing is changed until M1-024 merges.

## Basis

- The option's removal condition is met: a full-length dam break and a tank drain ran at 128 entries per particle without exhausting the pool ([M1-022](../../backlog/items/M1-022.md), PR #69).
- Where runs repeat exactly, both layouts give the same output, apart from one probe maximum at round-off.
- The stored list refuses cases above about 2.8 million particles at 192 neighbours. Decision 0006 targets 1e6-1e7.
- Cost: about 1 % longer run time in M1-022 (single runs), up to 7 % on an f32 gear case in M1-014.

## Decision

1. The pooled layout becomes the default for cases with `max_neighbours` <= 256.
2. The stored list stays for cases above 256, and stays selectable. This replaces the earlier plan to remove it.
3. The change is made in [M1-024](../../backlog/items/M1-024.md), after the drain order is repeatable ([M1-023](../../backlog/items/M1-023.md)).

## Not covered

No full-length run above 1e6 particles has been made with the pool. An exhausted pool stops the run with an error; it does not truncate.
