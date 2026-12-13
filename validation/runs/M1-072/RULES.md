# M1-072: rules, fixed before the runs

LLM-built (R26/A1 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
Question: if oil with a wall particle in reach is not shifted, does the 2 mm splash case run to 0.30 s with enough oil on the disk?

## Known when this was written: the test is not blind

- All results of M1-062, M1-064, M1-065, M1-068 and M1-069. At 2 mm every run with suction stopped: 0.162 s (M1-065), 0.165 s (density reset), 0.139 s (M1-068). At 4 mm the run with the no-penetration correction stopped at 0.130 s.
- The forecast below, from stored states. No splash run and no replay with the option has been made.

## Premises, checked

1. **The unchanged start revision (7030c94) repeats the stored M1-065 run `both_off_4mm` byte for byte: true**, all 66 frames and states.
2. **DualSPHysics 5.4, mode NoBound, gives no shift at all to a fluid particle with any boundary particle in its kernel support: true.** `JSphCpu.cpp:943-950` marks the particle at the first boundary neighbour, `JSphShifting.cpp:402` and `:418` set its shift to 0. Moving and floating bodies count too (`JSphCpu.cpp:848`). What differs from ours besides that, and is left as it is:

   | | DualSPHysics | ours |
   | --- | --- | --- |
   | direction | gradient of the particle concentration | the same plus a term against clumps |
   | free surface | shift fades with the divergence of position, if a threshold is set (default: not set) | none below a kernel sum of 0.4; below 0.9 only along the surface |
   | cap | 0.1 spacing for each of x, y, z (`:414-416`) | 0.05 spacing on the length |
   | when | once per step, found at the positions before the move and added to it | once per step, found after the move |
   | reach | 2h | 2h, h = 1.5 spacings |

   Our neighbour lists are those of the step start. Oil that comes within reach during a step is held from the next step on.
3. **Forecast** ([forecast.json](forecast.json), 2 mm, states from 0.12 s to the stop):
   - Fast oil: all 8 particles above 9 m/s at the stop of M1-068 have a wall particle in reach, and 4 of 5 at that of M1-065. In the states before it is all of them but one.
   - Oil on the rim: all of it, by definition (the first layer). All oil: 24 %. Bath: none. Oil in walls: 99 to 100 %.
   - **Expectation:** the option acts where the trouble is. For six of the eight particles of M1-068 shifting was at work, for two it was not. So the growth should get weaker and need not end. The leak may change either way.

## The option

`no_shift_at_walls`, default off. Oil with a fixed or a moving wall particle within 2h gets exactly no shift; all other oil the shift it had. Refused without `particle_shifting`.

## Replay first: a diagnosis without a verdict

- From the older saved 2 mm state of M1-068 (step 19084, 0.130 s), its case and its tool, with the option and without it (the stored replay; its first 100 steps are repeated with this code). Both to step 20359, where that run passed the limit.
- For the eight particles named there: change of u²/2, work of suction, stored speed against the way made.
- "Still gains speed": u²/2 at the last step is higher than at the first. Given as a count, and the sum over the eight beside that without the option.
- It starts from a state that grew with shifting. Its answer does not cancel the runs.

## Runs, one per setting, RTX A2000

Cases of M1-065 with both floors off, new update order, no density reset, `no_suction_below_kernel_sum` off, plus the option:

1. 4 mm, 0.15 s: `noshift_4mm`.
2. 2 mm, 0.30 s: `noshift_2mm`, always.
3. 4 mm, 0.15 s, with `wall_no_penetration` beside it: `noshift_nopen_4mm`, always.
4. 2 mm, 0.30 s, with both: `noshift_nopen_2mm`, only if run 2 reaches 0.30 s and has oil deeper than 0.5 spacings in a wall, and if device time is left (4.5 h in all).

A stopped run counts and is not repeated. No change of speed limit, sound speed, time step, shifting coefficient or reach. If it fails, no other rule is tried.

## Limits: those of M1-064, unchanged, with its code (commit 8f98e28)

| measure | limit |
| --- | --- |
| reaches the end | 0.15 s / 0.30 s |
| filled share of the first layer, mean and last frame | at least 50 % |
| dipped rim: filled share below the level at rest, from 0.10 s, mean and last state | at least 50 % |
| torque, mean from 0.10 s | at least 0.10 N m |
| oil at the window | at least 1 mL |
| deepest oil in a wall | at most 0.5 spacings |
| clumps | less than 5 % |
| spread of the bath, worst state from 0.10 s | at most 2 % |
| false pressure in the bath (mean, scatter) | at most 200 Pa and 881 Pa |

Given beside them, without a limit: clumps among the oil that has a wall particle in reach, where less shifting may cost evenness.
Each spacing is read with the disk centre of its own case (y = 0.1364 m at 4 mm, 0.1384 m at 2 mm). Beside it the stored runs: M1-065 (no option), M1-064 (reset), M1-068, M1-069 (correction without this option).

## What the results mean (2 mm decides; 4 mm is a direction only)

**A. Does the disk hold its oil?** Yes if the 2 mm run reaches 0.30 s and filled share, dipped rim and torque meet their limits. If it stops: "not shown", with the figures to the stop.

**B. Does oil stay out of the walls?** Yes if the deepest is at most 0.5 spacings.

| 2 mm | M1-035 |
| --- | --- |
| A yes, B yes, window, clumps, spread and false pressure met | **can start** with this option |
| A yes, B no, the rest met; the 2 mm run with the correction beside it meets all limits | **can start** with both |
| A yes, B no, the rest met; that run not made | can start as soon as it is made and meets all limits |
| A yes, B no, the rest met; that run fails | does not start; the leak comes first |
| A yes, but window, clumps, spread or false pressure fails | does not start; that one comes first |
| reaches 0.30 s, too little oil | does not start; the oil on the disk comes first |
| stops | does not start; the stop comes first, with the diagnosis below and one proposal |

**C. Does the correction of M1-069 live when shifting is off at the rim?** Yes if run 3 reaches 0.15 s. Then its deepest oil is read against 0.5 spacings. One run against one run: it can show that the pair runs, not why the old one stopped.

## If a run stops: diagnosis, not a verdict

As in M1-068, with its tool. The particles above 9 m/s in the last state, followed from the older of the two saved states; their acceleration split by term on the host; the term with the largest work per mass drives them. With the correction on, what is left over between the terms and the change of velocity is the correction.

## Notes added later
