# M1-023: repeatable slot order in the tank drain (run notes)

Code, runs and analysis are LLM-built (R25/A5 executor); no expert has reviewed them. Start revision 937c83d, runs at 350867f.
Device for every figure: RTX 3090, `gpu.3090#1`, f64, under gq leases.

## Result
- **The tank drain now repeats exactly.** Two stored-list runs and one pooled run (K = 128) of `tank_drain_q55` to its flooding stop
  at 2.2 s agree in all 1694 compared record values, and their 3 frames are byte-identical (`comparison.json`, tolerance 0).
  Timing, path, memory and pool fields are excluded. Before the change, 189 values differed between the layouts (M1-022).
- **No difference was found at any step.** Two stored solvers and one pooled solver, compared after each of the 48 400 steps, have the same
  free stack, ids, positions, velocities and densities (`records/lockstep_raw.log`). In 1232 of these steps two or more particles
  drained. On the old code the same check failed at step 2724.
- **Ledger:** largest residual 0 in all three runs.
- **No drain, no change:** Couette (no pool) at 937c83d and at 350867f agrees in every compared value except the revision itself.

![active particles in repeated runs, before and now](tank_repeats.png)

## Chosen order
Slots freed in one step go on the free stack together in **descending slot index**, whichever outlet freed them. The lowest index
is on top and is reused first. This is how the initial stack is already ordered, and it keeps reused slots at low indices.

## How it works (kernels/pool.cu)
1. `ps_pool_drain` marks a freed slot in a bitmap (one bit per slot) and counts it in its group of 8192 slots. It no longer
   writes the stack. Which particles drain is unchanged.
2. `ps_pool_push_freed` runs once per step, after the last drain. For each marked slot it counts the marked slots below it, which
   gives its place on the stack. Bits and integer sums do not depend on thread order.

There is no sort, no host readback and no limit on how many slots drain in one step. A group without freed slots returns after one
read. Solvers without outlets skip the new work.

Premises checked: the old kernel took its stack position with `atomicAdd`; the launch loop runs one drain per outlet per step; the
collector frees no slots (a captured particle's slot is never reused, as before), so the drain was the only path to fix.

## Failing test first
`slots_freed_in_one_step_are_stacked_in_descending_order` (tests/gpu_pool.rs), on the old kernel (`records/failing_test_old_kernel.log`)
and now:

| case | wrong order, old kernel | wrong order, now |
| --- | --- | --- |
| 2 slots in one thread block | 32 of 200 | 0 of 200 |
| 2 slots far apart | 0 of 200 | 0 of 200 |
| 8 slots, two outlets | 100 of 100 | 0 of 100 |
| every third of 100 003 slots | 20 of 20 | 0 of 20 |
| all of 2 457 605 slots | 3 of 3 | 0 of 3 |

The "far apart" case passed on the old kernel too; it does not show the fault. An empty step and a one-slot pool are also covered.

## Cost
- **Tank case to 1.6 s**, three alternating pairs: 81.23 s before and 81.33 s now (means). That is 0.1 %, or 3 µs per step.
- **Drain and ledger call alone** (`drain_bench.rs`; median of 21 calls, both rounds shown):

| slots | drained in the step | before [ms] | now [ms] |
| --- | --- | --- | --- |
| 18 000 | 2 | 0.018 / 0.017 | 0.025 / 0.022 |
| 18 000 | 18 000 | 0.020 / 0.019 | 0.044 / 0.043 |
| 1 000 000 | 2 | 0.158 / 0.157 | 0.167 / 0.167 |
| 1 000 000 | 1 000 000 | 0.327 / 0.297 | 0.682 / 0.683 |
| 10 000 000 | 2 | 1.360 / 1.253 | 1.370 / 1.273 |
| 10 000 000 | 100 000 | 1.882 / 1.781 | 2.004 / 1.843 |
| 10 000 000 | 10 000 000 | 2.643 / 2.660 | 6.483 / 6.314 |

- **Memory:** 1 bit per slot plus 4 bytes per 8192 slots, 0.126 bytes per slot in total. Peak memory of the stored tank run is 69.2 MB,
  as in M1-022.

## Connections
No new public symbol and no new record field. `ps_pool_push_freed` is launched by `DevicePool::drain_and_ledger`, called by
`wcsph::Solver::step`, which `tank_drain::run` drives. Two text fields of the tank record (`pool_model`, the memory note) state the order and the bitmap.

## Run facts
- Leases: c90f51a490 (failing test), 7abadda0b4 (test and drain timing), 63d64307a3 (`run_all.sh`: all live runs).
- `lockstep` is ../M1-022/lockstep.rs, mode `raw`, built at 350867f. Frames are not committed; their hashes are in `comparison.json`.

## Residuals
- Repeats were made on one device and one binary. Another GPU model or build may still give different results.
- The only full case was one emitter, one outlet and 18 000 slots. Several outlets and large pools are covered only by the direct test.
- Tank results differ from earlier records because other slots are reused, by a few particles of 14 000 at the stop, as earlier repeats did.
