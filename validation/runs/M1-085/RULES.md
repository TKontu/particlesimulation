# M1-085: rules, fixed before the run to 1.0 s

LLM-built (R26/A13 executor), not expert-reviewed. A later change needs a dated note at the end.
Question: does the rate at which too fast oil is taken out stay steady, grow or fall up to 1.0 s, and what share would a run of 3 and 5 s reach?

**Not a cure and not a validation.** What makes the oil too fast is not touched. No flow is compared with the measured one.

## What is run

- The 2 mm splash run of M1-081 goes on from its last full state (step 43999, 0.29999 s) to 1.0 s. Same case, settings, step size and library (376c090). One run, nothing tuned.
- The runner is a copy with a resume option (`make_watch.py`). States every 5 ms, a full state every 0.05 s, frames at 0.50, 0.75 and 1.0 s.
- The new record is joined to the one of M1-081 at step 43999.
- The 1 % rule stays (3440 of 344 068 particles). If the run fails it or stops, that is the result.
- The run ends at a full state when its device hours are used up (8 h for everything).

## Checked first

`run.sh` starts the long run only if all of this holds (`resume_check.json`):

1. The full state is accepted: same case, same revision, checksum right.
2. After the restore the state is read back from the device and has the bytes of the file: oil, pool counters, ledger, return flow, excluded list. This is the same restore as in the ordinary program.
3. From step 36670 to 0.30 s the resumed run repeats M1-081 bit for bit: ledger, excluded list, 5 ms states, last frame, series, last full state.

## Known when this was written: the test is not blind

From the raw record of M1-081, not reviewed: 18 particles taken out up to 0.30 s, first at 0.150 s; 9 from 0.1 to 0.2 s and 9 from 0.2 to 0.3 s. 17 of 18 on the side going down; 8 inside the surface of the disk. 4022 particles counted at the window, 2592 returned.
Limits missed there: oil in walls (1.0 spacing) and the dipped rim (44 % covered, last state 41 %). Torque 0.129 N m.

## The rate

- Counted per 0.1 s, with the 90 % range of a count (exact, Poisson). Seven intervals from 0.3 to 1.0 s; the earlier two are shown beside them.
- **Trend:** a rate that changes as exp(b t) is fitted to the times of all exclusions from 0.30 s to the end (maximum likelihood). The 90 % range of b is b ± 1.645 errors.
  Exclusions can come in groups. So the error is multiplied by the root of chi²/(n - 2) of the 50 ms counts about the fit, if that is above 1.
- **F** = rate at the end over rate at 0.30 s, by the fit.

| called | when |
| --- | --- |
| growing | the whole range of F is above 1 |
| falling | the whole range of F is below 1 |
| steady | the range of F contains 1 and lies within 1/3 to 3 |
| cannot be told | anything else, fewer than 20 exclusions after 0.30 s, or less than 0.2 s run |

"Steady" therefore means: no change seen, and one by more than a factor of 3 over the 0.7 s is unlikely. At the old rate about 63 particles are expected; then F is known to a factor of 2 only. A finer answer is not possible with one run.

## The forecast for 3 and 5 s

Share at the end plus the time left times a rate:

- **Middle:** the mean rate from 0.30 s to the end.
- **If the rate stays:** the 90 % range of that mean (same factor for groups).
- **Range reported:** also lets the trend go on, as a straight line through the mean rate at the middle of the interval, with the lower and upper end of b, never below zero. The low end uses the low mean rate, the high end the high one. If the rate really grew exponentially, the high end would be too low.
- Beside it: how many times higher than now the mean rate would have to be for 1 % at 3 and 5 s.

The range covers counting error and a straight trend. It does not cover a new kind of failure later on.

## Where, and beside it

- Place as in M1-081: in a wall, on the disk (outside it, within two spacings), elsewhere; side going down or up. Per 0.1 s.
- Oil counted at the window and returned per 0.1 s, in kg (one particle 7.08 mg).
- **Flow settled:** each of the last three intervals of 0.1 s within 20 % of their mean, and counted and returned oil over these three within 20 % of each other.
- **Level settled:** the two gauges of the case (near the wall, behind the tank), as oil volume over floor area, averaged per 0.1 s: last and last-but-one interval differ by less than 0.5 mm, and last and third-last by less than 1 mm.
- Device hours per simulated second.

## Limits of M1-081 over the later part

Same code and same numbers, with "from 0.10 s" read as "from 0.30 s", and the frames at 0.50, 0.75 and 1.0 s for the filled share. The spread of the bath still counts from the start at 0 s.

| measure | limit |
| --- | --- |
| reaches the end | 1.0 s |
| oil excluded since 0 s | at most 1 % |
| filled share of the first layer, mean and last frame | at least 50 % |
| dipped rim, mean and last state | at least 50 % |
| torque, mean | at least 0.10 N m |
| oil at the window, counted after 0.30 s | at least 1 mL |
| deepest oil in a wall | at most 0.5 spacings |
| clumps near the disk, mean and last state | less than 5 % |
| spread of the bath, worst state | at most 2 % |
| false pressure in the bath (mean, scatter) | at most 200 Pa and 881 Pa |

## What the results mean

| result | for M1-035 |
| --- | --- |
| fails the 1 % rule or stops | taking the fast oil out does not carry the run even to 1.0 s; the cause comes first |
| 1.0 s, whole forecast range for 5 s at most 1 % | the excluded oil is no reason against a run of 3 to 5 s; missed limits stay reasons of their own |
| 1.0 s, range for 3 s at most 1 %, for 5 s across it | no reason against 3 s; 5 s is open |
| 1.0 s, range for 3 s across 1 % | open; a longer look is needed before a run of 3 s |
| 1.0 s, whole range for 3 s above 1 % | a long run would fail the rule; the cause comes first |

This item does not start M1-035; the planner decides.

## Forecast

Reaches 1.0 s: likely. 40 to 90 particles taken out after 0.30 s, rate "steady" or "cannot be told", share below 0.05 % at 1.0 s and below 0.3 % at 5 s. Missed again: oil in walls, dipped rim. The level falls, because the return follows the count late.

## Notes added later
