# Decision 0036: Switch to burn-down mode (no scope widening)

- **Date:** 2026-12-24
- **Status:** Accepted by operator ruling `burn-down-mode` (`2026-12-24T06:18Z`, supervised round 48)
- **Written down by:** R26 planner (LLM-built, not expert-reviewed)

## Context

By supervised round 48, the backlog had grown to `124` numbered items with `20` still classified as open (`3` running: `M1-036`, `M1-115`, `M1-118`; `2` blocked: `M1-116`, `M1-119`; `5` ready: `M1-035`, `M1-040`, `M1-048`, `M1-049`, `M1-117`; `10` historical partial items from early dam-break, drain, and wall-model work), even though `M1-115` had already closed out `cuda-floor-sprint-030` at `0.226 GPU-h/s`, `M1-118` had cleared the small-case foundation (`39` passing checks, FZG hold lifted), and `M1-036` had just passed its primary `OP-11 1.0 mm` quantitative gate (`PR #415`, `pass_primary_within_2sd`).

## Ruling

Operator instruction via `loop-manager-particlesimulation` (ref `burn-down-mode`, `2026-12-24T06:18Z`):

> "Are we building more backlog on reconcile or burning through it currently? We should switch to burning mode and not widen the project unless necessary."

## Decision

1. **No new backlog items (`M1-123+`) unless a hard, unavoidable blocker stops the active main path.** No speculative follow-ups, nice-to-haves, or scope widening during `/reconcile`.
2. **Close finished, superseded, and non-core items at `/reconcile` without interrupting in-flight GPU runs (`R26/A129`, `R26/A130`):**
   - **Marked `done` (4 items):**
     - [M1-115](../../backlog/items/M1-115.md): speed target (`<= 1.15`) and stretch target (`<= 0.300`) beaten at `0.22601 GPU-h/s` (`39` passing `run.py full` checks, PR #387 `42423b4`).
     - [M1-118](../../backlog/items/M1-118.md): small-case foundation complete (`39` passing checks, `0` new fails, `0` new stops, FZG hold lifted).
     - [M1-080](../../backlog/items/M1-080.md) & [M1-087](../../backlog/items/M1-087.md): exact wall map, wall weight, and counted guard delivered and validated end-to-end through `M1-109` (`8/8` splash gates) and live `M1-036` (`9/9` health gates).
   - **Marked `closed` (13 items — superseded, accepted known bias, or parked):**
     - [M1-119](../../backlog/items/M1-119.md): parked hybrid solver idea; revisit only if a real `1.0 mm` case fails and requires it.
     - Historical `partial` items (`8`): [M1-009](../../backlog/items/M1-009.md) (legacy sump kept as regression fixture per Decision 0012), [M1-011](../../backlog/items/M1-011.md) (pool/ids/ledger delivered; Torricelli dropped & superseded by `M1-033`/`M1-053`), [M1-012](../../backlog/items/M1-012.md), [M1-015](../../backlog/items/M1-015.md), [M1-016](../../backlog/items/M1-016.md), [M1-017](../../backlog/items/M1-017.md) (opt-in terms delivered; dam-break/wall work superseded by `M1-031`, `M1-109`, `M1-118`), [M1-032](../../backlog/items/M1-032.md) (superseded by locked `M1-109` / `cuda-floor-030` opt-in stacks and Decisions 0032–0035), [M1-033](../../backlog/items/M1-033.md) (emitter/ledger delivered; drain bias accepted per `M1-053` and locked as `drain_n10` in `M1-118`).
     - Non-core / superseded `ready` items (`4`): [M1-040](../../backlog/items/M1-040.md) (legacy sump regression fixture per Decision 0012), [M1-048](../../backlog/items/M1-048.md) (superseded by `M1-083`/`M1-095` and disqualified in `M1-101`), [M1-049](../../backlog/items/M1-049.md) (slot drain accepted per `M1-053`), [M1-117](../../backlog/items/M1-117.md) (low-priority edge-read audit folded into `M1-116` only if sparse wall maps are needed; `M1-109` and `M1-036` pass cleanly).
3. **Core delivery burn-down focus (`3` remaining open items, down from `20`):**
   - Finish [M1-036](../../backlog/items/M1-036.md) (`running`, main path: FZG C-PT Stages 2b & 3) → unblock/close [M1-035](../../backlog/items/M1-035.md) (`ready`, via [M1-116](../../backlog/items/M1-116.md) `blocked` only if needed) → target casing + SRB delivery.
