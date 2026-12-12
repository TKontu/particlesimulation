# M1-022: pooled neighbour lists on full-length runs (run notes)

Code, runs and analysis are LLM-built (R25/A4 executor); no expert has reviewed them. Start revision 252d4ca. Device for every
figure: RTX 3090, PCI 00000000:06:11.0 (`gpu.3090#1`), f64, under gq leases. Pool size K = 128 entries per particle throughout.

## Result
- **No run exhausted the pool.** The largest demand in any case was 88 of 128 entries per particle.
- **Dam break, Couette and two gears: same output in both layouts.** The only difference is one f64 probe maximum, by 1.6e-16 relative.
- **Tank drain: the two records differ, but the list layout is not the cause.** Two runs of the stored layout differ in the same way.
  With that source of variation removed, the layouts are bit-identical over all 48 400 steps.
- **Flag removal condition: met**, by `records/dam_pooled.json` (full 1.2 s) and `records/tank_pooled.json` (to its flooding stop).
- **Recommendation: make the pool the default (K = 128)** and keep the stored list for cases with `max_neighbours` > 256.

![demand and repeatability](pool_demand.png)

## Cases and largest demand
"Per particle" divides by all particles or slots, walls included, because the pool holds K x that number.

| case | particles | ran to | largest demand, all builds | per particle (of 128) | simulated time of it | longest single list |
| --- | --- | --- | --- | --- | --- | --- |
| dam break `lobovsky_h300_limiter_delta_shift_pairnn_tc0` | 98 880 | 1.2 s, its end | 7 771 109 | 78.6 | 0.2165 s | 124 |
| tank drain `tank_drain_q55` | 33 720 | 2.2 s, flooding stop | 1 584 382 | 47.0 | 2.1996 s | 218 |
| Couette `couette` | 58 812 | 0.3 s, its end | 5 176 344 | 88.0 | 0 (initial build) | 118 |
| two gears `two_gears` | 168 374 | 0.12 s, its end | 6 714 246 | 39.9 | 0 (initial build) | 124 |

- The dam break is the M1-017 case `..._tc0`. It is one of three there that reached 1.2 s; it was chosen because it has the same
  c0 = 50 m/s as the reference case and M1-017 proposes its scheme for runs that must reach the full window.
- Its demand peaks while the column collapses, before the front hits the far wall. The splash needs less.
- The initial build always includes the wall lists. Later builds skip them unless a wall kernel reads them, so the record keeps the
  two apart. Largest over step builds only: Couette 4 920 432 at 0.0325 s, two gears 6 403 066 at 0.0426 s.
- **The margin is smaller than the table suggests for cases with few walls.** Per fluid particle the dam break needs 107.9, and
  the tank 113.1 per active particle. A full lattice at h_ratio 1.5 has 122 neighbours.
- A second pooled tank run peaked at 1 591 896 (47.2 per particle, at 2.199 s).

## Stored against pooled, tolerance 0 (`comparison.json`)
Timing, path, memory and pool fields are excluded. Each pair comes from one binary: 7564190 for the dam break, tank and Couette;
5c01669 for the two gears. The second revision only adds the pool block to scene records; the solver and kernels are the same.

| case | record values compared | differing | probe CSV | frames |
| --- | --- | --- | --- | --- |
| dam break | 140 | 1: sensor 4 maximum, 1.6e-16 relative (atomic f64 sums, M1-021 step 1) | byte-identical | 8 of 8 byte-identical |
| tank drain | 1694 | 189: particle counts, plus the f64 maximum speed in its last digit | none written | 1 of 3 byte-identical |
| Couette | 1016 | 0 | none written | none written |
| two gears | 874 | 0 | none written | none written |

### Why the tank records differ
- **Where:** the first differing ledger sample is at 1.273 s (one particle in a gauge box). The final counts are 14 012 active
  (pooled) and 14 010 (stored). Stored repeats gave 14 009 and 14 010.
- **Cause:** `ps_pool_drain` (kernels/pool.cu) pushes freed slots with `atomicAdd`. When two particles drain in one step, their order
  on the free stack depends on GPU scheduling. Later emissions then use other slots, which changes the order of the sums.
- **Seen in lockstep** (`records/lockstep_raw.log`): two *stored* solvers first differ at step 2724 (0.1238 s), where slots 185 and 205
  are swapped on the stack. The pooled solver first differs from stored at step 4269 (0.1940 s), also by one swapped pair.
- **Control** (`records/lockstep_canon.log`): the diagnostic sorts the slots freed in each step, in both solvers. Positions,
  velocities, densities, ids and the free stack are then bit-identical after every step up to the flooding stop at 2.2 s.

This affects every case with emitters and drains, in either layout, and was there before this change. It is not fixed here. A fix
would push freed slots in a fixed order, for example by sorting each step's slots. That needs its own item.

## What was added
- `ps_pool_peak` (kernels/neighbours.cu): after each pooled build, one thread compares the demand with the running maximum on the
  device and stores the time of the build. It also counts builds that did not fit.
- Run record, `performance.neighbour_pool`: `max_demand_all_builds`, `max_demand_per_particle`, `initial_build_demand`,
  `max_demand_step_builds`, `max_demand_step_builds_time_s`, `longest_list`. The old fields are unchanged. Scene records had no pool
  block; they now have one.
- **Cost per build:** one single-thread kernel launch, about 0.002 ms. In three interleaved pairs against 252d4ca (`records/bench_*`),
  the list stage went from 5.361 to 5.363 ms (dam break) and from 0.7605 to 0.7625 ms (tank). Wall time changed by less than 0.1 % on
  average. **Memory:** 16 bytes in total, none per particle.
- **Failing check first:** `gpu_record_reports_largest_pool_demand_over_all_builds` failed on the start revision (field missing,
  `left: Null`), and passes now. Its reference sums the lists after every build.

Connections: `NeighbourSearch::pool_peak`, `reset_pool_peak`, `build_time_s` and `longest_list` are used by `wcsph::Solver`
(`from_particles`, `step`). `timing::NeighbourPoolUse` is filled by `Solver::step`; its `report` is called by `StepTimers::report`
(dam break, tank, Couette, gear sump, hydrostatic records) and by `scene::run`.

## Reason for the recommendation
- **For the default:** outputs do not depend on the layout, nothing came near the limit, and the stored list refuses cases above about
  2.8 M particles at 192 neighbours, while decision 0006 targets 1e6-1e7. Tank peak memory fell from 69.2 to 35.7 MB.
- **Cost:** the pooled run took 0.7 % longer on the dam break, 0.1 % on the tank, 0.9 % on Couette and 1.2 % on two gears (one run
  each). M1-014 measured 3 % on the hydrostatic tank and 7 % on the f32 gear case.
- **Not pooled only:** `tank_drain_flood.json` needs 512 neighbours and the pool takes at most 256. In the tank here one particle
  already had 220.
- The default is unchanged in this PR; the decision is the planner's.

## Run facts
- Leases: 54e5385173 (dam, tank, Couette, bench), 25d3a2820f (two gears, lockstep, tank repeats). Commands: `run_all.sh`.
  Analysis: `compare.py`, `plot.py`. Diagnostic source: `lockstep.rs`.
- Frames and the stored probe CSV are not committed; their hashes are in `records/sha256.txt`.

## Residuals
- Full-length evidence covers two cases at K = 128 and about 1e5 particles. No long run above 1e6 particles was made.
- The dam break uses pair walls. A full-length run whose wall kernels read lists on every step (Adami) was not made.
- f32 was not run full length. Timings of the long runs are single runs.
- If a pool is exhausted, the run stops with an error naming the demand, and no run record is written.
- Slot order in the drain is not repeatable (above).
