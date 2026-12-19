# Decision 0025: Next main gate after M1-035 (FZG C-PT, then 3D housing hold-up)

- **Date:** 2026-12-16
- **Status:** Accepted by operator/loop-manager ruling `next-main-gate` (supervised round 36). The order was changed on 2026-12-19 by [decision 0032](0032-small-cases-and-speed-first.md)
- **Context:** [M1-035](../../backlog/items/M1-035.md) (Leprince 2012 splash-collector 3.0 s flow verdict) is actively running on both usable RTX A2000 GPUs (R26/A41 [M1-110](../../backlog/items/M1-110.md) and R26/A42 M1-035 Step 2). Clarifying the ordered main-path succession lets offline preparation start immediately without disturbing the M1-035 runs.

## Decision

1. Keep **[M1-035](../../backlog/items/M1-035.md)** (3.0 s Leprince 2012 splash-collector flow verdict) as the project's **North Star** until it reports.
2. Once M1-035 reports, promote **[M1-036](../../backlog/items/M1-036.md)** (TUM FZG C-PT dip-lubricated spur gearbox: oil distribution and churning loss, Liu et al. 2018) as the **next main gate**.
3. After M1-036, promote **3D housing hold-up** (fixed-flow supply and head-driven drains per [decision 0006](0006-product-target-housing-flow.md)) as the following main gate.

## Immediate action taken

- Carried out in supervised round 36: completed offline reference data and codebase readiness audit for M1-036 as [M1-111](../../backlog/items/M1-111.md) (R26/A43, PR #251, merge `2b3fc5f`; zero solver changes, zero GPU use) while both M1-035 GPU lanes continue running.
