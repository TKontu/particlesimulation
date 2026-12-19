# Decision 0027: State-of-the-art SPH performance items join the backlog (M1-115, M1-116)

- **Date:** 2026-12-17
- **Status:** Accepted by operator/loop-manager ruling `perf-sota-backlog` (supervised round 9)
- **Items:** [M1-115](../../backlog/items/M1-115.md) (near-term GPU kernel work for [M1-036](../../backlog/items/M1-036.md)) and [M1-116](../../backlog/items/M1-116.md) (scaling for the post-M1-036 target casing with real spherical roller bearings)
- **Written down by:** R26/A49 executor (LLM-built, not expert-reviewed)

## Context

[M1-035](../../backlog/items/M1-035.md) (Leprince 2012 splash-collector `3.0 s` flow verdict) is still running. [Decision 0025](0025-next-main-gate.md) names [M1-036](../../backlog/items/M1-036.md) (FZG C-PT) as the next main gate and [decision 0026](0026-target-casing-srb.md) the target casing with real spherical roller bearings after it. The offline cost models of [M1-111](../../backlog/items/M1-111.md) and [M1-113](../../backlog/items/M1-113.md) (LLM-built estimates) put the fine-spacing runs of both at tens to thousands of RTX A2000 hours per simulated second, and the dense wall map of the casing above the 4 GiB bound per body at `1.5 mm` and above a 24 GB card at `1.0 mm`. The ruling below puts the known performance techniques on the backlog; it starts no work and no run.

## Ruling

As posted on the dashboard:

> `RULING [perf-sota-backlog]: Add SOTA perf items to backlog: Verlet/Morton cell traversal+fusion+f16 WallMap (M1-036), DFSPH/IISPH+APR+sparse WallMap (CASING/SRB).`

As relayed in full by the loop manager (2026-12-17T15:58Z): add state-of-the-art SPH performance roadmap items to the backlog: (1) near-term GPU kernel wins for M1-036: Verlet skin / Morton cell-sorted direct traversal (stop per-step neighbour-list rebuilds), kernel fusion, compact `f16` `WallMap`, adaptive `dt`; (2) algorithmic scaling for the target casing and real SRB: DFSPH/IISPH (advective CFL, `5–10x` larger `dt`), Adaptive Particle Refinement (APR / multi-resolution: fine in bearings, coarse in sump), and sparse / narrow-band `WallMap`.

## Decision

1. **Two backlog items are added, as new work that has not started.**
   - [M1-115](../../backlog/items/M1-115.md): neighbour-list reuse (Verlet skin), cell-ordered state (Morton), kernel fusion, half-precision wall map and adaptive time step for the present weakly compressible scheme. Ready; serves M1-036 without gating it.
   - [M1-116](../../backlog/items/M1-116.md): implicit incompressible solver (DFSPH or IISPH), static multi-resolution zones and a sparse wall map for the target casing. Blocked on M1-036; in phases.
2. **The main path does not change.** M1-035 stays the North Star until it reports, M1-036 is the next gate, the target casing follows (decisions 0025 and 0026). Neither item may take a card from a main-path run ([decision 0019](0019-gpu-work-always-queued.md)).
3. **The gains are expectations, not results.** The `5–10x` larger step and every other speed or memory figure in the ruling and in the two items is to be measured on an RTX A2000 against the FP32 baseline, with parity inside tolerances fixed before the comparison. A technique is kept only with a measured gain; one that fails is reverted and recorded as a negative result, as [M1-014](../../backlog/items/M1-014.md) did for sorted traversal.
4. **This record adds backlog scope only. It changes no architecture, scheme or default.** DFSPH, Morton reordering, multi-resolution zones and sparse body-frame grids are already options in [architecture.md](../../architecture.md) and the module plans. What goes beyond them needs its own recorded decision before code depends on it: an implicit solver for the high-speed splash phase (the architecture keeps that phase on Riemann WCSPH), IISPH instead of DFSPH, a larger Courant number, and any option becoming a default. M1-116 phase 0 prepares that decision.

## What the code reading added (LLM-built, at `f0f53a0`)

The items cite `file:line` for each gap. Three findings qualify the ruling's list and are carried into the items' order of work:

- The neighbour list is rebuilt on every step (`crates/particlesimulation/src/wcsph.rs:1697`), but in the only stage profiles in git that use exact wall maps (a 26 688-particle ring case, RTX A2000, one run each) the neighbour stages take `5–13 %` of the wall time. M1-115 therefore starts with a profile of a production-size case.
- A cell-sorted traversal was already measured once and was slower ([M1-014](../../backlog/items/M1-014.md) step 2, RTX 3090, reverted). M1-115 names what differs this time: all solver arrays reordered, and a measurement of whether index order has lost coherence late in a run.
- With a fixed sound speed, a speed-adaptive step can gain at most 10 % (`crates/particlesimulation/src/scene.rs:347`: `1.1 c0` against `c0`). A larger gain is a scheme change and belongs to M1-116.

## Immediate action taken

- R26/A49: both items written and registered in [todo.md](../../todo.md); zero solver code changes, zero GPU runs. The progress summary on the review page is regenerated by the coordinator at reconcile.
