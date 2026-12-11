# Delegate routine merges to the round planner

The operator (TKontu) authorized the round loop to merge its own reviewed work on 2026-12-11.
Until then every PR waited for the operator, and rounds 1 and 2 stalled for hours on approved PRs.

The planner merges a PR only through `scripts/merge_guard.py`, pinned to the head its review
approved. Executors still never merge their own work. The guard keeps its built-in operator-owned
paths: `.agent/config.toml`, `.claude/*` and `scripts/merge_guard.py`. These control the gate, the
permission rules and the guard itself, so a change to them still needs the operator's merge.

Planners put any change to an operator-owned path in its own small PR, separate from code and
records. The loop then merges the rest and parks only that PR as owed to the operator. Example:
when a lane changes the verification command, the code PR merges and the gate PR waits.

The operator removes this delegation by changing `[policy] merge_authority` back. For the
recommended setup, the operator also denies raw `gh pr merge` in agent settings (see
`.agent/supervisor.md`, "Running unattended").
