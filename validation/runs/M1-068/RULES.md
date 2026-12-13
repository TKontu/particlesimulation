# M1-068: rules, fixed before the runs

LLM-built (R25/A47 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
Question: if suction is kept inside the oil and dropped where there is little of it, in every step, does the 2 mm splash case run to 0.30 s with enough oil on the disk?

## Known when this was written: the test is not blind

- All results of M1-062, M1-065 and M1-064. Both floors off, 2 mm: stopped at 0.162 s, with the density reset at 0.165 s. To the stop: torque 0.170 and 0.174 N m, dipped rim 39 and 43 % covered, oil up to 1.0 spacings deep in walls.
- The forecast below, from stored states. No splash run with the option has been made.

## Premises, checked

1. **With the option off the stored M1-065 run `both_off_4mm` is repeated byte for byte: true**, all 66 frames and states, for the start revision 0bbf597 and for the code of this item (68de321). The record differs in revision, run time, memory, saved states and the new keys only.
2. **0.56 is the kernel sum of a particle on a straight edge: true** (0.5626; flat surface 0.7505, free film of one layer 0.5010, corner 0.4214, alone 0.1234; rest lattice, h = 1.5 spacings, over the sum of the full lattice as in M1-064).
3. **Forecast** ([forecast.json](forecast.json), 2 mm, states from 0.10 s to the stop):
   - Both particles that stopped the runs are below the threshold: sums 0.47 and 0.27. But two of the three neighbours of the first, and two of the six of the second, are above it and keep their suction. So such a particle is still pulled, only less.
   - Oil above 9 m/s: 3 of 5 particles below at the stop of M1-065, 4 of 8 at that of M1-064; between 0 and all in the states before.
   - Dipped rim: 1 to 6 % of the first layer is below, and loses at most 3 % of the suction there. Rim above the level: 8 to 19 %.
   - Bath: no particle. Oil in walls: 2 to 19 % of it.
   - **Expectation:** the rim stays about as wet as without the floors. The stop is delayed, not cured, because about half of the fast oil lies above the threshold. The leak stays.

## The option

`no_suction_below_kernel_sum` = **0.56**, fixed by the planner, not changed afterwards.

- The kernel sum is found once per step on the step's neighbour lists, before the forces. Both rate passes of the new update order use the same sums.
- Below the threshold a particle's own pressure counts as at least 0 in the force, on both sides of every pair, so momentum stays balanced. The wall pressure of a pair goes by its oil particle. The density is not changed.
- With wall pressure "adami" (not used here) the mean over the oil at a wall particle sees the pressures as they are; the result is floored pair by pair.
- **A form of our own** (decision 0013, item 4): SPHinXsys resets the density, DualSPHysics switches wall particles off. The reset was tested first and failed.

## Runs, one per setting, RTX A2000

Cases of M1-065 with both floors off, new update order, no density reset, plus the option:

1. 4 mm, 0.15 s: `thin_4mm`.
2. 2 mm, 0.30 s: `thin_2mm`, always.

A stopped run counts and is not repeated. No change of speed limit, sound speed, time step or threshold. If it fails, no other rule is tried.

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
| false pressure in the bath (mean, scatter) | at most 200 Pa and 881 Pa; given, as in M1-064 |

Each spacing is read with the disk centre of its own case (y = 0.1364 m at 4 mm, 0.1384 m at 2 mm). The stored runs without the option (M1-065) and with the reset (M1-064) are read beside it.

## What the results mean (2 mm decides; 4 mm is a direction only)

Two questions are answered apart.

**A. Does the disk hold its oil?** Yes if the 2 mm run reaches 0.30 s and filled share, dipped rim and torque meet their limits. If the run stops, the answer is "not shown", with the figures to the stop.

**B. Does oil stay out of the walls?** Yes if the deepest is at most 0.5 spacings. The option adds nothing against the leak; R25/A48 (M1-069) works on it.

| 2 mm | M1-035 |
| --- | --- |
| A yes, B yes, window, clumps, spread and false pressure met | **can start** with this set |
| A yes, B no, the rest met | **can start as soon as the leak is closed** (M1-069) and one 2 mm run with both together meets all limits |
| A yes, but window, clumps, spread or false pressure fails | does not start; that one comes first |
| reaches 0.30 s, too little oil | does not start; suction inside the oil is not enough to hold it |
| stops | does not start; the stop comes first, with the diagnosis below and one proposal |

## If a run stops: diagnosis, not a verdict

- Particles: the one named by the solver and all others above 9 m/s in the last state (rim 8.43 m/s).
- The run is replayed from the older of its two saved states (5 to 10 ms before the stop). For each of these particles and every step the acceleration is split on the host: pressure from oil and from the wall, each into push and suction, dissipation, viscosity, gravity. The sum must be the change of velocity the device made.
- **What drives it:** the term with the largest work per mass (acceleration times velocity, summed over the steps) from the start of the replay to the limit.

## Notes added later
