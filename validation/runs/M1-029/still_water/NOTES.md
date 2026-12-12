# M1-029 step 1: wall pressure of the dam-break scheme in still water (R25/A12)

All analysis here is LLM-built (R25/A12 executor, Claude); no expert has reviewed it. Four runs of the scheme of `lobovsky_h300_limiter_delta_shift_pairnn_tc0` at 5 mm in a tank filled wall to wall, 0.3 m deep;
one run per setting. The rules (`RULES.md`), cases and analysis were committed before any full run (33e7c73). `still_water.png` shows the histories and levels.

## Answer

- **The wall pressure is right in still water.** At sensor 1 it is 0.06-0.23 % above the known value (1.8-6.6 Pa, 0.02-0.07 mb). Over all 7 heights, both probes and all 4 runs the deviation is between
  -0.08 and +0.31 %, against a tolerance of 2 %.
- **The scheme also finds this level by itself.** Started without any pressure, both runs settle on it.
- **It accounts for no relevant part of the dam-break excess.** The excess is 20-40 mb, or a factor of 1.5-1.9. Here it is at most 0.07 mb, or a factor of 1.002.
- No bias, so the runs with shifting, non-negative wall pressure and the tensile floor switched off were not made, as the packet says.

**A correct still-water level does not clear the scheme for moving flow.** The peak metric has failed and stays failed.

## Level, last 0.25 s

Deviation from what the probe reads for the exact pressure. All 28 line and 28 area readings are settled and "right". The two probes differ by 0.07 Pa or less, so the table shows the line probe.

| height, mm | known ρg(H - y), Pa (mb) | hydrostatic, c0 50 | hydrostatic, c0 80 | no-pressure start, c0 50 | no-pressure start, c0 80 |
| --- | --- | --- | --- | --- | --- |
| 3 (s1) | 2904.8 (29.0) | +2.9 Pa, +0.10 % | +1.8, +0.06 % | +6.5, +0.23 % | +3.3, +0.11 % |
| 15 (s2) | 2787.5 (27.9) | +5.6, +0.20 % | +4.9, +0.18 % | +1.6, +0.06 % | -0.2, -0.01 % |
| 30 (s3) | 2640.8 (26.4) | +5.7, +0.22 % | +1.0, +0.04 % | +3.9, +0.15 % | -0.7, -0.03 % |
| 80 (s4) | 2151.7 (21.5) | +4.9, +0.23 % | +2.0, +0.09 % | +1.6, +0.08 % | +5.5, +0.26 % |
| 120 | 1760.5 (17.6) | +2.4, +0.14 % | -0.3, -0.02 % | -1.3, -0.07 % | +5.4, +0.31 % |
| 160 | 1369.3 (13.7) | +1.0, +0.07 % | +0.4, +0.03 % | +0.6, +0.04 % | +1.9, +0.14 % |
| 200 | 978.1 (9.8) | +1.0, +0.10 % | -0.1, -0.01 % | -0.7, -0.07 % | +1.5, +0.15 % |

**Reading error, kept apart.** Near the floor the probe sees fluid that lies on average higher than the probe. For the exact pressure it therefore reads 15.4 Pa (0.5 %) low at s1, and correctly at the other heights.
The raw reading at s1 is 0.995-0.997 times ρg(H - y): low by 8.8-13.7 Pa, all of it this offset. It would be inside the tolerance too. The calculation gives the solver's first sample to all printed digits.

No trend with c0 or height is claimed: the differences are as large as the slow drifts below.

## Oscillation and drift in the same window

| | hydrostatic, c0 50 | hydrostatic, c0 80 | no-pressure start, c0 50 | no-pressure start, c0 80 |
| --- | --- | --- | --- | --- |
| s1, standard deviation / largest excursion, Pa | 3.3 / 5.8 | 2.2 / 4.2 | 6.9 / 14.2 | 2.0 / 4.1 |
| largest excursion at any height, Pa | 8.5 | 8.8 | 14.6 | 7.6 |
| largest drift between the window halves, Pa (limit 14.7) | 13.4 (s2) | 5.8 (s4) | 3.4 (120 mm) | 8.1 (s2) |
| character | slower than the window | slower than the window | sound wave, 25 ms | slower than the window |

- At most 0.5 % of ρgH (limit 2 %). Only the no-pressure run at c0 = 50 still shows the sound wave of the column (expected period 24 ms).
- The s2 drift of 13.4 Pa passes the limit of 14.7 Pa narrowly. It is 0.5 % of the level there.
- The no-pressure start swings by the full 29 mb at first. At s1 it falls below 1 mb after about 0.9 s (c0 50) and 0.3 s (c0 80); the second is faster than the estimate in RULES.md.

## Surface and fluid

- Mean surface at the end: lower by 0.02 mm (hydrostatic, both c0), 0.40 mm (no pressure, c0 50) and 0.13 mm (no pressure, c0 80). That is at most 3.9 Pa, below the 1.5 mm at which a second level was due.
  At the wall it is 0.3-1.1 mm lower.
- Without the probes: in the last frames the fluid pressure per 20 mm of height is within 8 Pa of ρg(H - y) over the whole tank and within 14 Pa next to the wall.

## Seen in addition, not covered by the rules

**The water does not come fully to rest.** In the last frames the rms speed is 6-9 mm/s and the fastest particle moves at 26-38 mm/s, in the bulk and not at the surface. From 0.5 to 1.0 s the hydrostatic runs
got faster (rms 3 to 6 mm/s). M1-001 used a limit of 0.01 √(gH) = 17 mm/s for the maximum, with the full dissipation that this scheme does not have; all four runs are above it. As pressure, ½ρu² at 38 mm/s is 0.7 Pa.
So it does not matter for this question, but the architecture's second hydrostatic criterion (spurious speed below a threshold) is not shown for this scheme. The cause was not looked for.

## What it means for the excess

- M1-027's hypothesis "our scheme or wall pressure reads too high in any flow" is not supported for a static load: the probe, the equation of state, the wall and the corner give the right level at rest.
- M1-030 and M1-041, merged while these runs were going, find a reading that is 14-18 % too high on the axis of a steady jet, because carried density and particle spacing drift apart at the wall. No such error shows here.
  So it needs flow, or time under flow, and is not a fixed offset of the probe.

Proposal for the planner, not a decision (LLM-built): nothing to repair for still water. Keep these four cases as a check for any later change of the density treatment (M1-043): it must not spoil this level.
If someone works on the dissipation, the residual motion deserves its own look.

## Departures from the rules and limits

- Rules: none. `analyse.py` was fixed once after the commit: a numpy boolean could not be written as JSON. No number or word depends on it.
- The residual speed was looked at after the results. The figure script was written after the rules commit and before any run had finished.
- One run per setting, one spacing (5 mm), one depth, at most 2 s. No statement about slower drift.
- The runs used a release build of b1d3d40. Main has changed since; they were not repeated on it.

## Run facts

RTX A2000 (device 3) under a lease of 2 GB, four runs at once, 5.5-9.2 h each, 9.3 h in total. 193 200 fluid and 26 880 wall particles. All ended with exit code 0.
`histories/` holds every 4th sample of all gauges, `runs/` the run facts and frame summaries. Raw output stays outside the repository.

```
python3 make_cases.py                  # cases/
run_jobs.sh <binary> <raw dir> 4 cases/*.json   # under a gq lease; refuses to start without one
python3 analyse.py --check             # synthetic signals with known answers
python3 analyse.py --reduce <raw dir>  # histories/, runs/
python3 analyse.py                     # summary.json, byte-identical on rerun
python3 plot.py                        # still_water.png
```
