# M1-064: rules, fixed before the runs

LLM-built (R25/A44 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
Question: with the density reset of SPHinXsys (S), does the 2 mm splash case run to 0.30 s with enough oil on the disk and none in the walls, so that M1-035 can start?

## Known when this was written: the test is not blind

- All results of M1-062 and M1-065. Without the reset the 2 mm run stopped at 0.162 s; to the stop the torque was 0.170 N m, the dipped rim 39 % covered (34 % at the end), oil up to 1.0 spacings deep in walls.
- The forecast below, from stored states. No run with a reset has been made beyond the device tests.

## Premises, checked

1. **S keeps max(kernel sum, rest density), walls included, once per advection step: true.** Commit 64d6069f. Sum over the liquid `density_summation.cpp:8-16`, walls added `:58-78`, the larger of sum and rest `density_summation.hpp:29-32`.
   Its dam breaks use it: 2D `Dambreak.cpp:103`, run at `:175` after the advection step is found (`:174`) and before the acoustic loop (`:181`); 3D `dambreak.cpp:113`. Scaled by the sum on a full lattice (`adaptation.cpp:43-60`).
   Advection step 0.25 h / max(U, u, sqrt(4 h a)), u and a the largest speed and acceleration (`fluid_time_step.cpp:110-121`, `fluid_time_step.h:132`).
2. **With the reset off the stored M1-065 run `both_off_4mm` is repeated byte for byte: true**, all 66 frames and states, for the start revision 41dc8d2 and for the code of this item (72f4955). The record differs in revision, run time and the new keys only.
3. **Forecast** ([forecast.json](forecast.json), one reset at once on stored 2 mm states):
   - The particle named at the stop (id 125077): kernel sum 0.47 of rest, so its -3440 Pa becomes 0; the same for its three neighbours (-2010 to -5330 Pa).
   - First layer on the dipped rim: the sum is below rest for **every** particle (median 0.78). All suction goes (mean of the negative part -3600 to -4200 Pa), and all positive pressure too.
   - Bath: mean false pressure grows from 150 Pa at 0.10 s to 740 Pa at 0.162 s, single particles scatter by 570 to 2000 Pa (now 180 Pa); true mean 403 Pa.
   - Oil in walls: the sum is below rest for **every** particle in a wall. The reset gives it no pressure, so it would not be pushed out.
   - **Expectation:** the stop of M1-065 goes away. Less oil on the dipped rim. The leak is not cured by pressure, but less suction may mean that less goes in. These states grew without a reset; with one the liquid may arrange itself differently.

## The option

`density_reset_interval_steps` = N. At the start of steps 0, N, 2N, .. on the new neighbour lists, before forces and loads. Differences from S: N is fixed, S finds it anew from speed and acceleration, so S would reset more often in violent moments; our neighbour lists are new in every step.
**N = 13** at both spacings: 0.25 h / U over our step = 13.05, U = 8.43 m/s, the rim. Jet: U = 2.8 m/s, 19.6 steps, so 20. Not changed after the first run.

## Runs, one per setting, RTX A2000

1. 4 mm, 0.15 s: `both_off_4mm` of M1-065 plus the reset.
2. 2 mm, 0.30 s: the same, always.
3. If device time is left: the 5 mm jet of M1-055, 0.96 s, M1-047 wall rule, limiter, new order, reset.

Started only if time used plus its forecast stays under 4 h. A stopped run counts and is not repeated. No change of speed limit, sound speed, time step or N. If both spacings fail, the fallback is not tried.

## Limits

From M1-065, unchanged, with its code: reaches the end; filled share at least 50 %, also in the last frame; torque at least 0.10 N m from 0.10 s; at least 1 mL at the window; no oil deeper than half a spacing in a wall; less than 5 % clumps. New:

| measure | limit | why |
| --- | --- | --- |
| **dipped rim**: filled share of the first layer on the rim below the level at rest, from 0.10 s | at least 50 % on average and in the last state | the old share counts oil that rides over the top. This is the same limit for the part that drags on the bath and makes half of the torque of a wet disk (0.143 of 0.277 N m) |
| **false pressure, mean**: mean pressure in the bath minus the hydrostatic mean of the same particles, average of the states from 0.10 s | at most 200 Pa either way | half of the true mean there (403 Pa) |
| **false pressure, scatter**: standard deviation about the hydrostatic value, same states | at most 881 Pa | the pressure drop the friction layer on the rim needs (M1-062 estimate); larger noise hides what holds the oil |
| **spread of the bath**: loss of particles in the fixed bath region against t = 0, worst state from 0.10 s | at most 2 % | 2 % is 1.6 mm of level, less than one spacing at 2 mm. M1-065 lost at most 0.5 % |

Bath region: that of M1-062 (more than 10 spacings from the disk, 3 from the walls, below 60 mm). The stored M1-065 runs are read with the same code beside it.

## What the results mean (2 mm decides; 4 mm is a direction only)

| 2 mm | M1-035 |
| --- | --- |
| all limits met | **can start** with this set, once M1-060 and this item are merged with the same solver code |
| stops | does not start; calls for the **fallback** (floors at 0 only where the kernel sum is small, M1-065) |
| reaches 0.30 s, but filled share, dipped rim or torque too low | does not start; the reset takes away the suction that holds the oil: **fallback** |
| oil stays, but false pressure or spread too large | does not start; the reset costs too much in the bath: **fallback** |
| oil stays, bath good, but oil in walls | does not start; the leak comes first. The fallback does not add anything against a leak, so it is **not** called for by this alone |
| only window or clumps fail | does not start; that one comes first |

Several failures: each is named; the fallback is called for if any of its rows applies.

## Jet

Limits and words of M1-055 (its table and "still a jet"), with its code: liquid in the wall, wall gap, pressure layer, wall force. Beside it the stored runs with the same wall rule and without reset. It decides nothing about M1-035.

## Notes added later

- 2026-12-13, while the 4 mm run was going and before any of its output was read. No limit is changed.
  **The inherited reading is wrong at 4 mm.** The code of M1-062, used by M1-065 too, takes the disk centre of the 2 mm case (y = 0.1384 m) for both spacings. The 4 mm case has it at 0.1364 m, half a spacing lower.
  In the last 4 mm state of M1-065 (both off, new order) the dipped rim is 41 % covered instead of 12 %, and the deepest oil in the disk is 0.30 spacings instead of 0.69.
  Here 4 mm is read with the right centre, for the stored runs as well; the old reading is given beside it. The 2 mm reading is right and unchanged, so the table above is not touched.
