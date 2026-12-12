# M1-030: wall pressure of the dam-break scheme under a steady jet

All analysis here is LLM-built (R25/A13 executor, Claude); no expert has reviewed it. Six runs of `lobovsky_h300_limiter_delta_shift_pairnn_tc0`, jet speed 2.8 m/s, one run per
setting. Code revision: see the PR; the runs used the binary of commit "optional column origin and initial velocity in dam_break" (recorded as e3869c3-dirty, built before the commit, same source).
The rules (`RULES.md`) and the analysis were committed before any full run.

## Answer

- **By the rules no run gets a level.** The wall-force condition failed in all six. For the free jet that is a fault of the condition, not of the flow (below).
- **Free jet, outside the rule for the axis probe:** the pressure on the axis is steady and **high by 14-18 % of stagnation (5.6-7.1 mb)**. Off the axis, where the rules do give a word:
  high or undecided at 15 mm, undecided or right at 30 mm, right at 80 mm.
- **It does not go away at 2.5 mm** (0.16 to 0.14, within the uncertainty) and shows no resolved dependence on c0 (0.16 and 0.18). It sits in the first few particle layers at the wall.
- **Floor jet: not usable.** Without gravity the block is braked by the floor and spreads or lifts off it. No level, and no statement about the corner.
- **Against the 1.5-1.9 to be explained:** a factor of 1.14-1.18 could account for roughly a sixth to a third of the excess (0.14-0.18 of 0.5-0.9), if it carries over to the dam break as a factor.
  That is an assumption. Most of the excess is not explained by this test.

## Levels, 0.15-0.30 s

Stagnation pressure 39.1 mb (free), from the measured core speed 2.799 m/s. Excess = window mean / stagnation minus the ideal value as the gauge reads it; +- half the range of the three 50 ms means.

| free jet, probe | 5 mm, c0 50 | 5 mm, c0 80 | 2.5 mm, c0 50 | word of RULES.md |
| --- | --- | --- | --- | --- |
| axis, mean in mb | 45.4 | 46.1 | 44.6 | |
| axis, ratio | 1.165 | 1.183 | 1.142 | |
| axis, excess | +0.164 +-0.026 | +0.183 +-0.028 | +0.142 +-0.028 | no level (force condition); outside the limit of 0.10 in each run |
| axis, 4.2 mm area probe, excess | +0.168 | +0.184 | +0.143 | as above |
| 15 mm up / down | +0.136 / +0.133 | +0.149 / +0.149 | +0.105 / +0.108 | high, high, undecided |
| 30 mm up / down | +0.097 / +0.097 | +0.105 / +0.105 | +0.070 / +0.069 | undecided, undecided, right |
| 80 mm up / down | +0.021 / +0.020 | +0.018 / +0.018 | +0.010 / +0.011 | right |

The level still falls slowly inside the window (46.7, 44.8, 44.7 mb at 5 mm, c0 50). At 5 mm the pressure of the incoming fluid is within about 0.1 mb of zero after 0.12 s.
At 2.5 mm it is -29 mb at 0.12 s, -4 mb at 0.15 s and zero from 0.18 s, so the first half of that window still receives fluid marked by the impact. The sensitivity against total
head averages this early fluid and is not usable.

| floor jet | 5 mm, c0 50 | 5 mm, c0 80 | 2.5 mm, c0 50 |
| --- | --- | --- | --- |
| s1 mean, mb (stagnation 39) | 26.2 | 27.2 | 31.5 |
| s1 50 ms means, mb | 27.5, 25.6, 25.4 | 29.2, 26.3, 26.0 | 35.0, 35.3, 24.1 |
| failed conditions | speed (1.1 %), force | speed (1.1 %), s1, force | s1, force |
| <u^2> / core u^2 ahead of the wall | 0.87 | 0.87 | 0.91 |
| lowest fluid ahead of the wall at 0.20 s | 25 mm | 26 mm | 6 mm |

These floor numbers are shown, not a level. The lowest fluid ahead of the wall was at 1-3 mm at the start. The probes s1-s3 read low and s4 reads high, as expected when the jet no longer lies on the floor.

## Oscillation in the window, kept apart from the level

| | 5 mm, c0 50 | 5 mm, c0 80 | 2.5 mm, c0 50 |
| --- | --- | --- | --- |
| free, axis: standard deviation raw / 5 ms mean, mb | 1.3 / 1.1 | 1.2 / 1.1 | 1.0 / 1.0 |
| floor, s1 | 1.9 / 1.4 | 2.0 / 1.8 | 5.7 / 5.6 |

Small in the free jet, and mostly the slow fall of the level. No empty samples.

## Why the force condition failed

The condition sums gauges every 10 mm up to 0.4 m. In the thin sheets far from the axis the fluid density has drifted low and the gauges read large negative pressures. The scheme
applies no negative wall pressure (`wall_pressure_non_negative`, tension cut at 0), so these readings are not a force on the wall. I did not foresee this; the smoke runs showed negative pressure, but only near the first impact.

Chosen after the results (`posthoc.py`, changes no word above): with negative readings set to zero the free-jet force is steady and **1.02-1.03 (5 mm) and 1.01 (2.5 mm) times the incoming momentum flux**,
where 1.00 is expected. So the total push on the wall is right to about 3 %, while the reading at the axis is 14-18 % high. For the floor jet the same sum gives 1.2-1.4; it is not explained.

## Where the excess sits (chosen after the results)

Total head (pressure plus 0.5 rho u^2) along the free-jet axis over stagnation. It should be 1.00 everywhere.

| distance from the wall | 5 mm, c0 50 | 5 mm, c0 80 | 2.5 mm, c0 50 |
| --- | --- | --- | --- |
| first layer (2.5 / 2.5 / 1.25 mm) | 1.17 | 1.20 | 1.14 |
| second layer (7.5 / 7.5 / 3.75 mm) | 1.14 | 1.16 | 1.13 |
| third layer (12.5 / 12.5 / 6.25 mm) | 1.08 | 1.09 | 1.09 |
| about 4.5 spacings (22.5 / 22.5 / 11.25 mm) | 1.05 | 1.05 | 1.05 |
| 50 mm (45 mm at 2.5 mm spacing) | 1.03 | 1.03 | 1.015 |

The layer gets thinner with the spacing (about four spacings) but its height hardly changes. The gauge averages over three spacings from the wall, so it always reads inside it. Refinement alone should therefore not remove the
excess on the axis; that is a reading of two spacings, not a convergence result.

## Seen but not judged

- The first impact reads up to about 1.4-2.1 bar on the axis and is cut off in `jet.png`.
- After the impact the pressure takes 100 ms or more to come down to the steady level; it is around 60-70 mb at 50 ms. There is no reference for this phase here, so it says nothing about right or wrong.
  It covers the same time after impact (10-88 ms) as the excess in the dam break, which makes it worth a reference.

## Next test (proposal, LLM-built, not a decision)

1. The free jet at 5 mm, c0 = 50 takes about 6 minutes. Change one thing at a time: wall pressure Adami instead of pair, shifting off, density diffusion off, tension cut off. The option that removes the wall layer names the cause.
   Any change of the scheme needs a decision (0010 item 1).
2. For the phase before the steady state: the same free jet in an independent solver (DualSPHysics, or a two-phase or potential-flow calculation), compared from 10 to 100 ms.
3. The corner needs a flow that stays on the floor, so gravity on. That needs its own rules and reference.
4. If the force is used again: clamp negative readings, fixed in the rules beforehand.

## Departures

- None from `RULES.md`. The numbers for the axis probe of the free jet are given outside its "no level" and marked so.
- From the assignment, before the rules: guard 0.2 c0 at c0 = 50 with the time step kept, block 1.2 m, walls 2.4 m away (reasons in `RULES.md`). At c0 = 50 fluid passed 0.1 c0 in the first impact (up to 7.3 m/s).

## Existing cases are unchanged

`lobovsky_h300_limiter_delta_shift_pairnn_tc0`, same device, binary before and after the change: to 0.1 s the probe file, the frame and every value of the run record agree except timings, the output path and the
code revision. With an end time of 0.5 s both stop on the speed guard at the same step (13120, 0.447 s, after the impact) with identical probe files and stop frames.

## Residuals

- One run per setting, so no run-to-run spread; two spacings, one speed.
- The 2.5 mm free jet may not be fully rid of the first impact in the window (negative pressure ahead of the wall until 0.17 s).
- The GPU lease of the 0.5 s identity run lapsed for about two minutes (no heartbeat reached the broker); it was renewed on the same device. The jet runs were leased throughout.
- Frames hold one particle layer of the slab.

## Reproduce

```
python3 make_cases.py
python3 analyse.py --check          # synthetic histories with known answers
gq run -c gpu.a2000#2:1GB -e 3h45m -- ./run_jobs.sh <binary> <out_dir> full floor_dp5_c50 free_dp5_c50 floor_dp5_c80 free_dp5_c80 floor_dp25_c50 free_dp25_c50
python3 compact.py <out_dir>        # histories/, incoming.csv, runs.json
python3 analyse.py                  # summary.json, from tracked files only, byte-identical on rerun
python3 posthoc.py <out_dir>        # posthoc.json
python3 plot.py                     # jet.png
```
