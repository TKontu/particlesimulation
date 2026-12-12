# M1-041: why the pressure reads high at a wall under a steady jet

All analysis here is LLM-built (R25/A20 executor, Claude); no expert has reviewed it. Four full runs of the 5 mm free jet (c0 = 50 m/s, 2.8 m/s), one per setting; none stopped.
`RULES.md`, cases and analysis were committed (75251d2) before the full runs and before the H1 and H4 numbers were read. `base` gives the raw M1-039 probe file and frames byte for byte (`baseline.json`).

## Answer

**H1 explains the layer: the reading is wrong, the push is right.** Near the wall the particles sit sparser than the density they carry. The pressure is computed from the carried density, so it reads
higher than what the particles push with. The sum of the pair forces has no layer: its head is 0.97-0.98 of stagnation in the first two spacings and 0.99 at 40-60 mm, where the reading gives 1.17, 1.14 and 1.03.

| cause | share of the layer | verdict by the rules |
| --- | --- | --- |
| H1 sparser particles, by the push | 1.09 +-0.12 | **explains at least half**, in fact all of it within the uncertainty |
| H1, density alone (reading x density^2) | 0.95 +-0.02 | beside; how the particles are arranged adds little |
| H2 ghost velocity rule, shepard | -0.52 +-0.24 | not the main cause; the layer **grows** from 0.129 to 0.196 |
| H3 smoothing length, 1.2 spacings | 0.23 +-0.48 | undecided; the change (-0.030 +-0.062) is too small to see |
| H3 smoothing length, 1.8 spacings | -0.68 +-0.25 | not the main cause; the layer **grows** to 0.217 |
| H4 dissipation term | 0.01 +-0.00 | not the main cause; the term is 0.3-0.4 % of stagnation, near the wall and far from it |

Basis: total head within 10 mm of the jet axis, first two spacings minus 40-60 mm, over stagnation (39 mb), 0.15-0.30 s. Uncertainty: half the range of three 50 ms blocks, for H2 and H3 the sum of both runs over
the layer of the baseline. Shares are separate tests and do not add up to 1.

H1 says why the reading is too high. It does **not** say why the particles get sparser there; that stays open.

## The numbers behind H1

| run | layer as read | layer left in the push | density near the wall / at 40-60 mm | share by the push | share by density alone |
| --- | --- | --- | --- | --- | --- |
| base | 0.129 +-0.026 | -0.014 +-0.019 | 0.928 / 0.978 | 1.09 +-0.12 | 0.95 +-0.02 |
| shepard | 0.192 +-0.003 | -0.017 +-0.020 | 0.901 / 0.978 | 1.09 +-0.10 | 0.99 +-0.05 |
| h 1.2 | 0.099 +-0.023 | -0.010 +-0.005 | 0.953 / 0.995 | 1.11 +-0.07 | 0.96 +-0.02 |
| h 1.8 | 0.217 +-0.006 | 0.015 +-0.012 | 0.851 / 0.914 | 0.93 +-0.06 | 0.92 +-0.01 |

The layers here come from the full slab, so they differ slightly from those of the one-layer frames in `summary.json` (h 1.2: 0.099 in both; shepard: 0.196). Density 1 = the particles fill the space as their density says.

- H1 holds in every run, with layers from 0.10 to 0.22. The bigger the gap in density, the bigger the layer.
- The whole jet is sparser than its density says, by 2 % at 5 mm and 9 % at h 1.8. There the reading is 11 % high even at 40-60 mm, the push 9 % low, and the clamped wall force 1.27 of the momentum flux. That setting is not usable here.
- The push on the wall within 10 mm of the axis is 0.97 +-0.01 of stagnation (base). That number is taken on a plane between particles and moves by several % with how they sit, so it is only a rough check.
- Old frames, density alone (`slices.json`): 0.69 +-0.19 in the M1-039 baseline, 0.40-1.23 over its other runs, 1.16 +-0.60 at 2.5 mm. This is noisier than the full state, because a frame holds one layer of ten.
  It points the same way in all eight runs, so also with Adami walls, with shifting off and with density diffusion off.

## How it was tested

- The M1-039 frames hold x, y, speed and pressure of one particle layer. With shifting the layers mix in z, so the rest of the slab cannot be rebuilt, and the velocity direction is missing. They allow the density test, not H4.
- `dump/` is a small program that links the unmodified library and runs the same start, step and gauges as the command line tool, and also writes the full state. No scheme, kernel, default or probe was changed.
- `state.py` forms the pair forces again from that state. They give the solver's acceleration to 1e-6 m/s2 at all 68 saved times (`push.csv`; that difference is the 1e-6 m/s2 gravity of the case, which the sum leaves out).
  The z direction is periodic, with the nearest image.
- "Push" is the x stress of the pressure part of those forces over the same box as the reading, divided by the value of a full lattice at the same pressure (0.985-1.001).

## Runs

| case | steps | run time, s | device memory, MB | axis gauge minus ideal | clamped force / momentum flux |
| --- | --- | --- | --- | --- | --- |
| base | 9387 | 886 | 136 | 0.164 +-0.026 | 1.03 |
| shepard | 9387 | 870 | 136 | 0.282 +-0.016 | 1.09 |
| h 1.2 | 11734 | 634 | 136 | 0.146 +-0.027 | 1.00 |
| h 1.8 | 7823 | 1127 | 271 | 0.325 +-0.004 | 1.27 |

Run times are not comparable: other jobs shared the card. Memory is the drop in free memory on the card, so it includes changes by those jobs. The table gives the lower of the full and
the smoke run: `base` showed 347 MB in full and 136 in smoke, shepard 136 and 239. No neighbour list overflowed; h 1.8 had 320 slots.

## The dam break

Not tested. M1-021 and M1-027 keep gauge histories only, and a corrected reading needs particle positions. The run that would show it: the M1-021 case `dp5_c50_nom` with the end time moved past 88 ms after the impact, run through
`dump/`, and the push against the reading at sensor 1 for 10-88 ms. In the jet the error is 0.13-0.16 of stagnation. If it were the same size there, it could not cover the 1.5-1.9 excess alone. But the gap in density may
grow differently in the corner after a hard impact, so this is a reason to measure, not a conclusion.

## What it means for M1-032 (proposal, LLM-built; the planner decides)

1. **Put the density drift before the tuning steps.** Decision 0012 wants a wall-pressure error fixed first, and this is one. Suggested item: find what lets the carried density and the spacing drift apart, and test a way to
   bring them together (for example a periodic density reset from the kernel sum). It should be judged on this jet, still water and the dam break.
2. **The order density diffusion, Adami, shifting need not change.** None of the three compares the density with the spacing, and the density gap is there without each of them. Adami takes its wall pressure from the carried pressure, so it inherits the error.
3. **Do not switch `wall_velocity` to shepard and do not raise h for the wall pressure.** Both make the layer larger here.
4. **Until that is fixed, treat gauge levels at a wall as possibly high** and report the wall force beside them. A gauge that measures the push would be a probe change and needs its own item.

## Departures and residuals

- No departure from `RULES.md`. One slip in it: the smoke memory numbers of h18 and shepard are swapped (h18 271 MB, shepard 239 MB). Nothing depends on them.
- One run per setting, one speed, one impact angle. The full-state test is at 5 mm only; at 2.5 mm there is only the noisier density test.
- H3 at 1.2 is undecided: the layer is 0.030 lower, but a change below about 0.06 cannot be seen. Changing h also changes the time step, the shifting and the diffusion.
- What makes the particles sparser is not found. Shifting moves particles without changing their density, but the M1-039 run without shifting has the gap too.
- Full states (about 65 MB per run) are not tracked.

## Reproduce

```
python3 make_cases.py
python3 evaluate.py --check
(cd dump && cargo build --release)
gq run -c gpu.a2000#2:1GB -e 60m -- ./run_jobs.sh <m1041-dump binary> <out_dir> 0.15 full base shepard h12 h18
python3 collect.py slices <M1-039 raw full dir> <M1-030 raw free_dp25_c50 dir>   # slices.csv, premise.json
python3 evaluate.py slices                                                        # slices.json
python3 collect.py runs <out_dir> <M1-039 raw base dir>                           # histories/, incoming.csv, profile.csv, push.csv, runs.json, baseline.json
python3 evaluate.py                                                               # summary.json, from tracked files only, identical on rerun
python3 plot.py                                                                   # cause.png
```
