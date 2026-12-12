# M1-042: dam break, the push on sensor 1 against the pressure we read

All analysis here is LLM-built (R25/A22 executor, Claude); no expert has reviewed it. Three full runs of the 5 mm, c0 = 50 m/s dam break (the M1-021 members that do not stop); none stopped here.
`RULES.md`, cases, analysis and synthetic check were committed (a1e1edf) before the full runs. All three give the raw M1-021 probe files byte for byte (`premise.json`).

**The accepted peak metric has failed and stays failed. Nothing here is a pass, and a corrected reading would not be one.**

## Answer

**Verdict by the rules: undecided. Share 1.98 +-2.76.** The uncertainty comes almost entirely from one of the seven definitions, the 5 mm high box (share 4.4), and it points upwards. I chose that definition badly, see below.

**What the numbers say all the same (read after the fact, not the verdict):** in every run and by every definition the share is 1.7 or more. The reading error is larger than the whole excess. Without the 5 mm box the result is 1.98 +-0.60, which would be "at least half".

A share above 1 means: take the reading error away and the pressure is not right, but **too low**.

| 10-88 ms after arrival, over the measured median (46.0 mb) | mean of 3 runs (range) |
| --- | --- |
| line probe | 1.67 (1.58-1.76) |
| 4.2 mm area probe | 1.73 (1.64-1.79) |
| reading, 10 mm corner box | 1.61 (1.52-1.69) |
| **push, same box** | **0.41 (0.40-0.42)** |
| force on the wall patch, 0-10 mm high | 0.40 (0.39-0.41) |

So the simulated water presses on the sensor corner with about 19 mb, where the tests measured 46 and our probes read 77-80. The excess in the reading hides a push that is too small.

| definition | share of the excess, mean (range over runs) |
| --- | --- |
| 10 mm box (decides) | 1.98 (1.85-2.16) |
| 15 mm high box | 2.04 (1.92-2.12) |
| wall patch | 2.00 (1.86-2.18) |
| 10 mm box, dissipation added to the push | 1.96 (1.83-2.13) |
| line probe, scaled | 1.87 (1.75-2.01) |
| area probe, scaled | 1.77 (1.71-1.88) |
| 5 mm high box | 4.36 (3.43-5.71) |

Parts of the uncertainty: definitions 2.38, alignment with the tests 0.20, between runs 0.15, frame sampling 0.03.

## Why the rules give "undecided"

The share divides by the excess of the reading. The 5 mm box holds at most 12 particles, and none in 5-10 % of the frames, all early. It then reads 0 by the rules, so its mean reading is only 1.24 times the median.
The excess is small, and the ratio large. My rule takes the largest distance from the main share as a two-sided uncertainty, so a definition that says "even more" also widens the range downwards. The rule was not changed.

Checks chosen after the nominal run was read (`posthoc.py`, `posthoc.json`):

- Without the 5 mm box: 1.98 +-0.60.
- From 30 to 88 ms, when no part of the corner is empty, with all seven definitions: share 2.82 +-1.32. The reading is 1.31 times the median and the push 0.45 times.

## Why the reading is so far off

- The particles fill the corner box to 0.62-0.64 of what their density says (0.66-0.68 after 30 ms). In the jet it was 0.93.
- The tongue that hits the wall is only 3-5 particles thick, and the first row sits about 5 mm from the wall and 5-6 mm from the floor, not the 2.5 mm of a full lattice. The pressure is computed from the carried density and does not see these gaps.
- Reading x density^2 is 0.58 of the median (27 mb). That covers most of the step from 74 to 19 mb. The rest is how the particles are arranged; it was not split further.
- The reading is a mean over particles, the push a mean over space. In the early frames part of the box is empty (up to 81 %), which lowers the push but not the reading. That is right for the load on a wall, but it is not the same
  error as in the jet. After 30 ms it plays no part, and the picture is the same.

## Momentum: the push is what the fluid can deliver

Fixed box at the wall, 40 mm long, window mean in mb on the wall patch, three runs:

| box height | push on the wall from the pairs | push the momentum calls for | far face, pairs / flow | floor | top, pairs / flow | change of the content |
| --- | --- | --- | --- | --- | --- | --- |
| 10 mm | 17.3-18.2 | 16.8-17.9 | 11.6-12.0 / 8.8-9.3 | -3.1 to -3.0 | -0.3 to 0.1 / -3.8 to -3.4 | 3.0-3.6 |
| 40 mm | 18.6-19.0 | 18.6-18.8 | 6.1-6.4 / 18.1-18.3 | -0.8 | -0.7 / -3.9 to -3.5 | -0.7 to -0.4 |

Positive = towards the wall for the faces; the change of the content counts momentum away from the wall. The balance closes to 0.5 mb. If the wall carried the 70-78 mb we read, 50 mb or more would be missing.
These are raw wall forces; the table at the top divides by the lattice value (0.934), because the corner itself takes a part.

## First 10 ms (side result, no verdict)

Reading 4.8 (3.9-6.2) times the measured median, push 0.18 (0.14-0.23) times; share 1.23 +-1.44. The spread is again the 5 mm box, which is nearly always empty then. One state per ms is coarse for a pulse of 2-3 ms, and most of the box is empty.

## What it means for M1-032 (proposal, LLM-built; the planner decides)

1. **The density gap comes before the tuning steps here too**, and it is much larger than in the jet. M1-043 looks at its cause.
2. **Do not judge a scheme change by the sensor-1 level alone.** Reading and push are wrong in opposite directions. A change that only lowers the reading could look better while the load stays at 0.4 of the measured one.
   Report the push (or the wall force) beside the probe, before and after each change.
3. **Closing the gap will probably not make the dam break right.** At 5 mm the push is too small, and the fluid that arrives does not carry more. Whether this is the sparse, thin tongue, the spacing or the incoming flow is not known. A finer run with the same analysis would test the spacing.
4. A probe that measures the push would lower the level below the band. It is a probe change, needs its own item, and is not a pass.

## Runs

| case | M1-021 member | arrival, s | run time, s | states |
| --- | --- | --- | --- | --- |
| nom | dp5_c50_nom | 0.4418 | 2309 | 95 |
| p1e-6 | dp5_c50_p1e-6 | 0.4433 | 2440 | 95 |
| m2e-5 | dp5_c50_m2e-5 | 0.4429 | 2508 | 95 |

- Three of at most four full runs, one smoke run of 0.05 s. 16 428 steps each, 103 MB device memory, RTX A2000 shared with two other jobs, so run times are not comparable.
- Raw states: 547 MB per run, 1.6 GB for all three, not tracked. They are read one at a time.
- The pair sums give the solver's accelerations to 2e-10 m/s2 of up to 3500 m/s2 at all 285 states (`runs.json`).
- `../M1-041/dump` was used unmodified. No solver, kernel, default, probe or metric was changed.

## Departures and residuals

- No departure from `RULES.md`. Its weak point is named above.
- The three runs are selected by the speed guard: 4 of the 7 M1-021 members stopped within 12 ms of arrival. 5 mm and 50 m/s only.
- The sensor is smaller than a particle. The smallest region with a steady reading is the 10 mm box; the push on exactly 4.2 mm is not known.
- Close to the corner line it is partly a choice which wall a pair loads. The wall patch and the box stress agree to 3 %.
- The measured median is the M1-027 reading of Fig. 20, LLM-built.

## Reproduce

```
python3 make_cases.py
python3 evaluate.py --check
(cd ../M1-041/dump && cargo build --release --locked)
gq run -c gpu.a2000#2:1GB -e 130m -- ./run_jobs.sh <m1041-dump binary> <out_dir> full nom p1e-6 m2e-5
python3 collect.py <out_dir> <M1-021 raw 3090_0 dir>   # histories/, push.csv, balance.csv, runs.json, premise.json
python3 evaluate.py                                    # summary.json, from tracked files only, identical on rerun
python3 posthoc.py                                     # posthoc.json
python3 plot.py                                        # push.png
```
