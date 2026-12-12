# M1-028: the stored DualSPHysics sensor-1 history against the measured band (R25/A11)

All analysis here is LLM-built (R25/A11 executor, Claude); no expert has reviewed it. Offline scoring of `validation/runs/M1-020/probes_raw.csv.gz` with the curves, windows and
quantities of M1-027. No new run; no solver, scheme, case or metric change.

**Basis: one DualSPHysics run at one resolution (5 mm), without spread, 2-D, against our thin periodic slab.** Reference: Lobovský et al. 2014, Fig. 20, sensor 1, H = 300 mm, 100 tests.
The accepted peak metric has failed for both codes. Agreement of the later part would not have been a pass of it.

The rules (`RULES.md`) were committed first (cc01191), before any pressure level was compared. Additions made afterwards are listed under Departures.

## Answer

**Undecided. From 10 to 88 ms the reference is neither inside, above nor below the band in a way that its probes agree on.** The reason is ringing first, probe offset second.

- **It is not inside.** It is in the band for 6-10 % of the time (7 counted offsets; "disagrees, one run"). It swings through the band: 41-51 % above, 44-49 % below.
- **The ringing does not end after 25 ms.** From 30 to 88 ms the signal still swings by 39-63 mb (standard deviation about the measured median, trend removed), several times the width of the band.
  Our 10 runs swing by 2-3 mb there. "Settles at 0-150 mb, inside or near the band" (M1-020) holds for the average at most, not for the signal. A 5 ms mean does not settle it.
- **10-30 ms: below** at all counted offsets, raw and smoothed, with negative pressure 43-48 % of the time. Ours is above the band there. Our second hump has no counterpart in the reference.
- **30-88 ms: undecided.** The mean is 1.03-1.27 times the measured median. It is 1.03 at 15 mm and rises steadily towards the wall.
- **The mean is lower than in our runs at every counted offset**, in both parts. After 30 ms the margin closes towards the wall: 1.27 at 7.5 mm against 1.28 in our lowest run.

By the rules an undecided result strengthens and weakens no cause in M1-027's table. It is not evidence that the later excess is ours alone, nor that it is shared.

## Windows

Mean pressure over the mean of the measured median. Reference: median (min-max) over the 7 counted offsets, **a dependence on probe position, not an uncertainty**. Ours: median (min-max) over runs.

| window | reference, one run | position | ours, c0 = 50 (3 runs): line / area | ours, c0 = 80 (7 runs): line / area | band curves |
| --- | --- | --- | --- | --- | --- |
| **10-88 ms** | 0.80 (0.77-0.83) | undecided: ringing, offset, alignment | 1.67 (1.58-1.76) / 1.77 (1.64-1.79) | 1.79 (1.68-1.87) / 1.78 (1.60-1.82) | 0.92-1.13 |
| 10-30 ms | 0.22 (-0.21-0.42) | below | 2.46 (2.10-2.48) / 2.52 (2.27-2.65) | 2.45 (2.30-2.63) / 2.42 (2.21-2.53) | 0.92-1.12 |
| 30-88 ms | 1.09 (1.03-1.27) | undecided: ringing, offset, alignment | 1.32 (1.28-1.40) / 1.33 (1.33-1.43) | 1.44 (1.33-1.58) / 1.49 (1.30-1.56) | 0.92-1.14 |

- The 0.80 for 10-88 ms is an average of a low part and a later part near or above the median. It is not a level that the signal holds.
- "Alignment" is a small effect: shares close to 50 % cross the limit. From 30 to 88 ms only the 10 mm probe changes position (above for 50.4 % of the time, 48.8 % with the earliest tests); from 10 to 88 ms five counted offsets do. No share at a counted offset changes by more than 3 points.
- First pulse: highest pressure 524-664 mb at the counted offsets (single tests 75-131 mb, ours 1299-2531 on the line probe). From 5 to 10 ms it is below the band 64-65 % of the time.

## All 17 offsets

Counted offsets are marked *. Shares of time in % as inside / above / below. Mean over the measured median with empty samples as zero, and with them left out.

| offset, mm | empty, 10-88 | 10-88: shares | 10-88: mean, zero / left out | 10-30: mean | 30-88: shares | 30-88: mean, zero / left out |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 100 % | no fluid | - | - | no fluid | - |
| 1.25 | 100 % | no fluid | - | - | no fluid | - |
| 2.5 | 92.0 % | 0 / 4 / 95 | 0.08 / 0.95 | 0.01 | 0 / 4 / 96 | 0.12 / 1.97 |
| 3.75 | 62.7 % | 2 / 25 / 74 | 0.55 / 1.48 | -0.06 | 2 / 31 / 67 | 0.85 / 2.21 |
| 5 | 28.3 % | 4 / 42 / 54 | 0.53 / 0.74 | -0.79 | 5 / 49 / 46 | 1.18 / 1.67 |
| 6.25 | 5.6 % | 5 / 51 / 44 | 0.80 / 0.84 | -0.27 | 6 / 58 / 36 | 1.33 / 1.40 |
| 7.5 * | 0.9 % | 6 / 51 / 44 | 0.77 / 0.78 | -0.21 | 7 / 56 / 37 | 1.27 / 1.27 |
| 8.75 * | 0.0 % | 7 / 50 / 44 | 0.78 / 0.78 | -0.05 | 8 / 53 / 39 | 1.20 / 1.20 |
| 10 * | 0.0 % | 7 / 47 / 46 | 0.78 / 0.78 | 0.08 | 9 / 50 / 41 | 1.13 / 1.13 |
| 11.25 * | 0.0 % | 7 / 45 / 48 | 0.80 / 0.80 | 0.22 | 9 / 48 / 43 | 1.09 / 1.09 |
| 12.5 * | 0.0 % | 8 / 43 / 49 | 0.81 / 0.81 | 0.33 | 10 / 46 / 44 | 1.06 / 1.06 |
| 13.75 * | 0.0 % | 10 / 42 / 49 | 0.83 / 0.83 | 0.40 | 12 / 45 / 43 | 1.04 / 1.04 |
| 15 * | 0.0 % | 10 / 41 / 49 | 0.83 / 0.83 | 0.42 | 13 / 43 / 43 | 1.03 / 1.03 |
| 16.25 | 0.0 % | 11 / 39 / 50 | 0.82 / 0.81 | 0.40 | 14 / 41 / 45 | 1.02 / 1.02 |
| 17.5 | 0.0 % | 11 / 38 / 51 | 0.80 / 0.80 | 0.37 | 14 / 40 / 45 | 1.01 / 1.01 |
| 18.75 | 0.0 % | 12 / 37 / 51 | 0.77 / 0.77 | 0.35 | 15 / 41 / 45 | 0.99 / 0.99 |
| 20 | 0.0 % | 14 / 35 / 52 | 0.76 / 0.76 | 0.36 | 16 / 39 / 45 | 0.95 / 0.95 |

At 0 and 1.25 mm there is never any fluid. At 2.5-5 mm the two means differ by 0.2 to 1.8: the zero version makes an often empty probe look low or even right (5 mm, 30-88 ms: 1.18 as zero, 1.67 left out).
Neither number is a wall pressure. At the counted offsets the two agree within 0.01.

## Against time

Bin mean over the measured median. Reference: median (min-max) over counted offsets. Ours: line probe, median over runs.

| ms after arrival | reference | ours, c0 = 50 | ours, c0 = 80 | band |
| --- | --- | --- | --- | --- |
| 0-1 | 1.02 (0.06 to 1.38) | 2.26 | 3.00 | not used |
| 1-2 | 2.04 (0.45 to 5.24) | 9.43 | 16.71 | not used |
| 2-5 | -2.19 (-3.90 to -0.43) | 11.22 | 0.92 | not used |
| 5-10 | -1.08 (-1.10 to -0.58) | 1.38 | 0.29 | 0.83-1.30 |
| 10-20 | -0.17 (-1.35 to 0.62) | 2.75 | 3.10 | 0.91-1.13 |
| 20-30 | 0.63 (0.20 to 1.03) | 2.06 | 1.87 | 0.93-1.10 |
| 30-40 | 1.02 (0.99 to 1.09) | 1.36 | 1.55 | 0.92-1.13 |
| 40-50 | 1.37 (1.14 to 1.57) | 1.38 | 1.48 | 0.92-1.14 |
| 50-60 | 0.93 (0.84 to 1.08) | 1.31 | 1.46 | 0.92-1.16 |
| 60-70 | 1.12 (1.08 to 1.26) | 1.28 | 1.40 | 0.93-1.14 |
| 70-80 | 0.99 (0.94 to 1.17) | 1.24 | 1.38 | 0.91-1.14 |
| 80-88 | 1.13 (1.06 to 1.53) | 1.26 | 1.40 | 0.89-1.16 |

In 0-1 ms and 1-2 ms the bins depend mostly on timing; the band is not used before 5 ms (M1-027).

## What the offset dependence shows about the wall gap

- DBC keeps the fluid about 1.8 dp (9 mm) off the wall line, so the reference probe reads fluid a little away from the wall, and ours reads at the wall.
- In the 10-88 ms mean the offset hardly matters (0.77-0.83, range 0.05 against a half band width of 0.11). **This is a cancellation.** Towards the wall the 10-30 ms mean falls from 0.42 to -0.21
  while the 30-88 ms mean rises from 1.03 to 1.27. Both ranges (0.63 and 0.23) exceed the half width (0.10 and 0.11).
- So by the rules the wall value cannot be read from these probes in either part. From 30 ms on, position alone could explain the difference to our runs: the point at the same distance from the
  fluid as our wall probe is near 6.5 mm, and 6.25 mm (not counted, 5 % empty) gives 1.33 (zero) or 1.40 (left out), inside the range of our runs (1.28-1.58). This is an observation, not an extrapolation.
- From 10 to 30 ms position does not explain the difference. The reference is at 0.42 or less at every offset and ours is at 2.1 or more.
- A rise towards the wall is what a flow that is stopped and turned by the wall would give. Nothing here separates that from an effect of the DBC repulsion.

## Sensitivities

| choice | 10-88 ms, counted offsets |
| --- | --- |
| runs moved to the earliest / latest 2.5 % of tests, or release = gate signal | above 38-49 / 43-52 / 41-50 % of the time |
| arrival per offset instead of once (426.63-427.72 ms, common value 426.71) | above 41-50 % of the time |
| later part from 5 / 15 ms | inside 5-10 / 6-11 % |
| 5 ms running mean | inside 15-22 %, mixed at every counted offset |

None of them makes the reference agree with the band, and none makes the counted offsets agree on one position.

## Settings that differ and could affect the later part (untested hypotheses, LLM-built)

From the M1-020 table, plus three settings of our M1-021 scheme that the table does not list (marked +).

| difference | reference / ours | how it could act after 10 ms |
| --- | --- | --- |
| walls | DBC, one line, gap of 1.8 dp / 3 wall layers, pair wall pressure | Moves the probe into the fluid; a repulsive wall that gives way may also feed the ringing |
| dissipation | artificial viscosity α = 0.02, no Riemann term / Riemann with limiter, plus laminar viscosity | Fits the long ringing of the reference and the smooth signal of ours |
| negative pressure + | kept (43-48 % of 10-30 ms) / wall pressure clipped at zero, tensile floor 0 Pa | Clipping removes suction but not pushes, so it could raise our mean from 10 to 30 ms. Our probes read no negative pressure after 10 ms at c0 = 50, so after 30 ms it is unlikely to act |
| shifting + | none / 2.0 | Changes the jet and any cavity at the wall |
| sound speed, equation of state | 34 m/s, Tait / 50 or 80 m/s, linear | Changes period and size of the ringing. Our later mean shows no resolved change from 50 to 80 m/s (M1-027) |
| dimension | 2-D / slab with 10 periodic layers | Breakup of the splash and closing of a cavity |
| kernel and h, density diffusion form, time integration, precision | see M1-020 | No specific expectation |

Both setups share the instant release, the missing side walls, the missing air and the 5 mm spacing. This result tests none of them.

## What would decide it (proposal for the planner, LLM-built, nothing was run)

The packet asks for one difference to test first only if the reference agrees and ours does not. That is not the case, so no cause in our solver is named. What blocks the answer is the reference itself:

- Repeat the M1-020 case in DualSPHysics with its modified boundary (mDBC), which is meant to close the gap, all else equal, scored with this script. **3 runs** (nominal and two with slightly different time
  steps), since one run has no spread. If fluid then reaches the wall, the offset question goes away.
- If it still rings like this, the pressure level has to come from a quantity that averages the ringing, for example the force on the wall over a fixed height. That needs a definition fixed in advance.
- Until then the still-water and steady-jet check of M1-027 tests our wall pressure without needing a reference code.

## Departures from the rules and limits

- Departures: none. All words above follow RULES.md.
- Added after the results were seen: the size of the oscillation from 30 to 88 ms (`oscillation_30_88` in `summary.json`), because the rules assumed that the ringing ends at about 25 ms. It changes no position or word.
- RULES.md expected the reference near the band late on. That expectation came from M1-020 and is only partly borne out.
- The position rule needs half the time on one side. A signal that swings far past a narrow band on both sides is "mixed" almost by construction. The means are therefore given beside it, and they are not a verdict.
- The closeness of 1.27 and 1.28 compares one run with the lowest of ten and one position with another. It is no test of equality.
- The pointwise band and the reading of Fig. 20 carry the limits given in M1-027.

## Reproduce

```
python3 validation/runs/M1-028/coverage.py          # empty samples per offset, no pressure level
python3 validation/runs/M1-028/compare.py --check   # synthetic histories with known answers
python3 validation/runs/M1-028/compare.py           # summary.json, byte-identical on rerun
python3 validation/runs/M1-028/plot.py              # history.png
```

![pressure against time, offset dependence and ratio against time](history.png)
