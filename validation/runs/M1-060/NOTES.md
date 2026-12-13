# M1-060: density rate from the new velocity (R25/A37)

LLM-built (R25/A37 executor, Claude); no expert has reviewed it. Rules (`RULES.md`) were committed before the longer runs (ac3df07). No default, limiter, wall, limit or case was changed.
All tables: [tables.md](tables.md). Plot: `order.png`.

## Answer

- **Yes, the update order is the cause of the stops in the first layers of the jet, in the solver itself.** With the limiter alone and the new order the 55 mL/s tank runs its full 6 s (132 000 steps). With the old order it stops at step 931.
- **No set passes the nine checks yet.** Both fail for the two reasons known before: the Couette torque is 4.6 % low, and the 160 mL/s tank stops.
- **At 160 mL/s the first stop is gone** (step 561), but the limiter alone now stops at step 2287, in the falling jet near free-fall speed.
- **It does not calm still water.** The fastest particle is 8.7 mm/s with the new order and 8.6 with the old one. That motion has another cause.
- **Dam break: not run**, so whether the order also explains its stops at 0.41 s is open.

## The option

`density_rate_from_new_velocity` in the `wcsph` block, default off. Production caller: `Solver::step`, so every flow that reads the block. It is removed, or becomes the only order, when a recorded scheme decision (M1-032) settles the time integration.

| stage | velocity | position, density, pressure, wall pressure | wall velocity |
| --- | --- | --- | --- |
| 1. forces, wall loads, per-body loads | old | step start | step start |
| 2. kick, with velocity damping | old to new | - | - |
| 3. density rate, second pass over the same neighbour lists | **new**, also in the ghost velocities | step start | step start |
| 4. density, drift, speed guard | new | step start to new | - |

Shifting, collector, pool ledger and speed guard run after stage 4, as before. Loads come from stage 1 only. The density rate that stage 1 also computes is not used.

**Reference:** SPHinXsys (Apache-2.0, commit 64d6069f, `fluid_integration.hpp`), dual-criteria paper [arXiv 1905.12302](https://arxiv.org/abs/1905.12302), eqs. 13-15. Written independently. Differences that stay:

- It moves position and density by half a step before the forces and by the other half after the kick. We take whole steps, the smallest change that removes the forward Euler step. Its pressures are therefore those of the half step, ours those of the step start.
- It also resets the density and limits the other side of a pair; both are outside this item (M1-059, M1-064).

## Tests (tests/update_order.rs)

| test | old order | new order |
| --- | --- | --- |
| pressure wave in a thin block, periodic along z, limiter on: largest pressure in steps 1-50, then 151-200; host and device, FP64 and FP32 | 94 Pa, then 4818 Pa | 27 Pa, then 8.7 Pa |
| device against the host oracle after 100 steps | 8e-14 (FP64), 8e-7 (FP32) | 3e-15, 1.3e-6 |
| 55 mL/s tank, limiter alone, 1000 steps, both precisions | stops at step 931 | passes |

A fourth test takes one step with moving walls of two bodies and checks that velocities, wall loads and per-body loads are unchanged, and that only the density rate sees the new velocity. It covers all ghost velocity rules, both wall pressures, damping, shifting and both precisions.
With the field present but without effect the device tests failed, as intended. The block must be thin: a wave along z in a thick block is damped by the pressure-jump term in either order.

## The nine checks

| check | limit | L, old | L, new | LDSNF, old | LDSNF, new |
| --- | --- | --- | --- | --- | --- |
| still water, pressure error | 2 % | 0.76 % | 0.76 % | 0.80 % | 0.80 % |
| still water, fastest particle | 9.9 mm/s | 8.6 | 8.7 | 6.8 | 6.8 |
| Couette, profile error | 3 % | 0.23 % | 0.23 % | 0.23 % | 0.23 % |
| Couette, torque error | 3 % | **4.6 %** | **4.6 %** | **4.6 %** | **4.6 %** |
| tank, 55 mL/s | bookkeeping | **stopped, step 931** | **passes** | passes | passes |
| tank, 160 mL/s | bookkeeping, floods | **stopped, 561** | **stopped, 2287** | **stopped, 2177** | **stopped, 2178** |

L: limiter alone. LDSNF: with density diffusion, shifting, non-negative wall pressure and tensile floor. No particle was lost in still water or Couette. One run per case.

For information: at 55 mL/s L with the new order ends as "not steady" (the liquid still rises slowly at 6 s), LDSNF as "steady" in both orders.

### What still stops at 160 mL/s

- **LDSNF:** free fall, 51 mm below the emitter, straight down at 1.500 m/s (free fall 1.496). Same place and, within one step, same time as with the old order. **The rule's formal answer ("yes for that stop, another one follows") is wrong here:** I wrote it without a least delay, so one step counts as later.
  Read plainly, the update order is not the cause of this stop.
- **L, new order:** 54 mm below the emitter at 1.500 m/s, 1 % below free fall (1.515), density 1000 kg/m3, pressure near zero. It drifts sideways at 0.018 m/s, just over the 0.015 that the script takes as "straight down", so by the rule it is not called free fall. Its pressure stayed below 30 Pa in the 400 steps before (18 kPa in the old-order stop of M1-054).
- Both need a sound speed that covers emitter speed plus fall (M1-061), not a change of the scheme.

## Option off

- The eight old-order runs give the M1-054 records again in every field except time, memory and revision (8233 fields). So the M1-054 records can be used as the side without the option.
- Short runs with the binary from before the change and the new one, in FP32 and with moving walls (two gears, gear sump) in both precisions: 12 of 12 the same (8212 fields).

## Cost

Short runs in turns on a shared card, so no clean measurement. Still water: 16.6 instead of 11.7 ms per step (+43 %). Tank at 160 mL/s: 10.8 instead of 8.3 (+30 %). The force part alone takes 60 to 76 % longer. No extra device memory was measured: no buffer was added.
Not done: leaving the unused density rate out of stage 1.

## Proposals (LLM-built, not decisions)

1. Use the new order in every further test of a set with the limiter. Without it, results with the limiter mix the fault with the option under test.
2. Run the three dam breaks of `RULES.md` (LD, new order) first: the records with the old order exist and all three stopped at 0.41 s. `run.py dam_break` is ready.
3. Judge sets at 160 mL/s only after the sound speed of that case is corrected.
4. The option is not yet in the list of `scheme_change/run_set.py` (outside this item), so `compare.py` does not check it; `analyse.py` here does.

## Departures and limits

- **GPU change.** The broker paused device 3 for overheating after the nine-check and cost runs. By a planner ruling the GPU gate, the replays and the option-off comparison ran on device 4, and the dam breaks were not run, to keep the main path free.
- The option-off comparison was cut to fit the hour allowed: FP64 with fixed walls is covered by the eight full runs instead. Two earlier attempts were stopped by me, the first because it overlapped with the nine-check runs for about a minute. Nothing of them is used.
- The long runs used the binary of ac3df07. Main was merged afterwards (M1-055, M1-056, saved states). The GPU gate, with the tests above, ran on the merged code; the long runs were not repeated on it.
- The combination with the options of M1-055 and M1-056 was not tested.

- Added by the planner at the merge: M1-061 has raised the 160 mL/s case to 18 m/s. These runs used 15 m/s; the analysis reads that case from `tank_flood_15ms.json`. `run.py` would now run the case at 18 m/s. With the files as committed the analysis still gives identical output.

## Run facts

Release binary of ac3df07, SHA-256 fb0796ab..., for all runs. RTX A2000, about 3.1 h on device 3 and 0.6 h on device 4, shared, leases of 2 GB, below 1 GB used. No RTX 3090.
Seen: `sets/` (run and stop records unchanged), `identity.json`, `cost.json`, `stops.json`, `jet_pressure.csv`, [summary.json](summary.json).

```sh
# under a gq lease; RAW is a folder outside the repository
python3 run.py checks BINARY RAW && python3 run.py cost BINARY RAW
python3 replay.py M1054_PROBE RAW && python3 run.py identity OLD_BINARY BINARY RAW
# no device
python3 analyse.py --check && python3 analyse.py --collect RAW && python3 analyse.py && python3 picture.py --collect RAW && python3 picture.py   # identical on rerun
```
