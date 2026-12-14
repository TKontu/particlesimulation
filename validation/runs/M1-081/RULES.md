# M1-081: rules, fixed before the 2 mm run

LLM-built (R26/A10 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
Question: if oil that gets too fast is taken out and counted instead of stopping the run, does the 2 mm splash case reach 0.30 s, and what share of the oil is taken out?

**This is not a cure.** What makes the oil too fast (suction, mostly from other oil, M1-068 and M1-073) is not touched.

## Operator ruling, 2026-12-14, word for word

"remove and count runaway particles instead of aborting; fail the run above 1 % of oil excluded. Then run 2 mm splash to 0.30 s."

## Known when this was written: the test is not blind

- All results of M1-073. The same 2 mm settings stopped at 0.150 s, first particle over 10 m/s at step 21948. To the stop: dipped rim 53 % covered, 49 % in the last state, torque 0.152 N m, oil 0.99 spacings deep in a wall, 5 particles above 9 m/s per state.
- Other 2 mm runs stopped between 0.107 and 0.190 s (packet).
- The 4 mm case never reaches the limit.

## Premises, checked before the code

1. **Where to take it out: true.** `ps_wcsph_integrate` (kernels/wcsph.cu:528-554) computes the new velocity before it moves the particle and already sees the limit. A small kernel of its own right after it (`ps_pool_exclude`, kernels/pool.cu) is used: the integrator is not changed at all, so a run without a runaway keeps every bit. The runaway is gone before the particle shift, the window test and the next step. In its own step its neighbours still see it, also its new speed in the density rate.
2. **No slot counts twice: true.** Only slots drained at the window go back on the free stack (pool.rs, `ps_pool_drain`, `ps_pool_push_freed`). An excluded slot is flagged, parked and stays off that stack, like a slot of the collector. Every later kernel skips flagged slots. The return never gives back more than was drained, so it never needs an excluded slot.
3. **Saved state: true.** The count sits in the pool's counters and the ledger, which were saved already (saved_state.rs). New is the list of excluded particles, so the format number goes from 1 to 2.

## The rule in the solver

- Runaway: speed above `speed_guard_fraction` x c0 = 10 m/s. Not changed.
- Share: all oil excluded since the start over the 344 068 initial particles. 3440 are allowed, 3441 fail the run. Checked every 50 steps (0.34 ms), so a few more may be gone when it stops.
- Excluded oil is not captured, not drained and **not brought back**. The return gives back only what the window counted. The bath then holds that much less oil, and the ledger shows it on its own line.
- Each excluded particle is listed with time, place, speed and id, up to 16 384. Beyond that the total stays exact and the rest has no row.

## Runs

1. Check, 4 mm: `both_4mm` of M1-073, 0.15 s. All 66 frames and states and all series must be byte for byte the stored ones.
2. 2 mm: `both_2mm` of M1-073 to 0.30 s: no-slip, floor at -100 kPa, suction everywhere, new update order, shifting as today, no tension control. One run, not repeated. Full state every 0.05 s.
   Up to 0.145 s its states must be those of M1-073, since nothing is taken out before step 21948.

Nothing is tuned. If the run fails the 1 % rule, that is the result.

## Limits: those of M1-064 with its code (commit 8f98e28), clumps near the disk as in M1-077

| measure | limit |
| --- | --- |
| reaches the end | 0.30 s |
| **oil excluded** | at most 1 % |
| filled share of the first layer, mean and last frame | at least 50 % |
| dipped rim: filled share below the level at rest, from 0.10 s, mean and last state | at least 50 % |
| torque, mean from 0.10 s | at least 0.10 N m |
| oil at the window | at least 1 mL |
| deepest oil in a wall | at most 0.5 spacings |
| clumps near the disk, mean from 0.10 s and last state | less than 5 % |
| spread of the bath, worst state from 0.10 s | at most 2 % |
| false pressure in the bath (mean, scatter) | at most 200 Pa and 881 Pa |

Excluded oil is missing from these measures. The fastest speed in the record contains the last speed of excluded oil, so it can be above 10 m/s.

## How the excluded oil is read

- **Where:** in a wall = inside the disk, the tank box or the housing wall; on the disk = outside it, within two spacings of its surface; elsewhere = the rest. Place: at the end of the step in which it passed the limit.
- **Does the rate grow?** Yes if the last 50 ms have at least 1.25 times as many as the 50 ms before; it falls at 0.8 times or less; otherwise steady. Fewer than 20 in both together: cannot be told.
- **A run of 3 to 5 s:** the share at the end plus the rate of the last 50 ms times the time left. If the rate grows, this is a lower bound.
- **Neighbours:** of all excluded particles, how many had another one excluded within 1 ms before and within two kernel radii (6 mm, its place turned with the disk). Many: runaways come in groups or pull each other along; the two are not told apart.
- **Torque:** (a) the angular momentum the excluded oil took along, as a mean torque beside the one on the disk; (b) the change of torque from sample to sample, with and without an exclusion in between.

## What the results mean

| 2 mm | M1-035 |
| --- | --- |
| reaches 0.30 s, all limits met, share forecast for 3 s at most 1 % | can start, with the excluded share in every report |
| reaches 0.30 s, all limits met, forecast for 3 s above 1 % | does not start: a long run would fail the 1 % rule; the cause comes first |
| reaches 0.30 s, a limit missed | does not start; each missed limit is named |
| fails the 1 % rule | does not start; taking the fast oil out does not carry the run, the cause comes first |
| stops for another reason | does not start; that reason comes first |

## Forecast

- **Reaches 0.30 s: likely.** About five particles at a time were above 9 m/s and one crossed at the stop. One or two per millisecond would give 150 to 300 by 0.30 s, 0.04 to 0.09 %. I expect between 0.02 and 0.5 %.
- Mostly on the disk or just inside its surface, on the side going down.
- Missed: oil in walls (about 1 spacing). Close to its limit: the dipped rim. Met: torque, window, clumps, spread, false pressure.
- Torque taken along by 300 particles: about 0.01 N m, small beside 0.15 N m.

## Notes added later
