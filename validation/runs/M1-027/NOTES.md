# M1-027: sensor-1 pressure history against the measured band of Fig. 20 (R25/A10)

All analysis here is LLM-built (R25/A10 executor, Claude); no expert has reviewed it. Offline comparison of the committed M1-021 histories (binary 062c64d,
scheme `lobovsky_h300_limiter_delta_shift_pairnn_tc0`) with Lobovský et al. (2014), Fig. 20: sensor 1, H = 300 mm, 100 tests. No new run; no solver, case or metric change.

**The accepted peak metric has failed (M1-021) and stays as it is. Agreement of the later part would not have been a pass of it.** The later part does not agree either.

The rules (`RULES.md`) and the figure reading were committed first (1562f36), before any history was compared with the curve. Departures from the rules: none.

## Answer

- **First pulse: disagrees, at every spacing and c0.** The highest pressure is 1047-2531 mb in the 25 runs; single tests peak at 75-131 mb.
  From 5 to 10 ms the 15 full-window runs swing above and below the band and are inside it for 0-37 % of the time.
- **Later part, 10-88 ms: disagrees, always on the high side.** At 5 and 3.33 mm (14 runs, both probes) a run is inside the band for 0-12 % of the time and its mean is 1.5-1.9
  times the measured median. The one 2.5 mm run is inside for 30 % (line) and 32 % (area), at 1.36 and 1.37 times.
- **The gap closes with time.** The ratio is 1.8-3.1 at 10-20 ms and 1.0-1.4 at 80-88 ms.
- **Spacing:** no change resolved from 5 to 3.33 mm in the later part. The 2.5 mm run is lower than every other run there, but one run supports no trend.
- **c0:** no change resolved in the mean of the later part from 50 to 80 m/s. In the first 10 ms the mean falls to 0.4 times (line), because negative pressure follows the higher peak.

## Later part, 10-88 ms after arrival

Full-window runs. Median (min-max). Share of time in %; mean pressure over the mean of the measured median curve (46.0 mb).

| spacing, c0 | runs | probe | inside | above | below | inside, 5 ms mean | mean / measured | word of RULES.md |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 mm, 50 | 3 of 7 | line | 0 (0-4) | 100 (96-100) | 0 | 0 (0-2) | 1.67 (1.58-1.76) | disagrees |
| | | area | 0 (0-0) | 100 (100-100) | 0 | 0 (0-0) | 1.77 (1.64-1.79) | disagrees |
| 3.33 mm, 50 | 4 of 7 | line | 3 (0-8) | 97 (92-100) | 0 | 2 (0-7) | 1.59 (1.56-1.63) | disagrees |
| | | area | 1 (0-12) | 99 (88-100) | 0 | 0 (0-11) | 1.58 (1.54-1.65) | disagrees |
| 2.5 mm, 50 | 1 of 4 | line | 30 | 70 | 0 | 31 | 1.36 | disagrees, one run |
| | | area | 32 | 68 | 0 | 31 | 1.37 | disagrees, one run |
| 5 mm, 80 | 7 of 7 | line | 0 (0-1) | 100 (97-100) | 0 (0-2) | 0 (0-0) | 1.79 (1.68-1.87) | disagrees |
| | | area | 1 (0-2) | 98 (97-100) | 0 (0-2) | 0 (0-1) | 1.78 (1.60-1.82) | disagrees |

Smoothing changes nothing, so the level is wrong and not only the oscillation. `history.png` shows a second broad hump (up to 160-400 mb) until about 25-30 ms, then a smooth decay above the band.

## First pulse

| spacing, c0 | runs | probe | highest pressure, mb | 0-5 ms: above | 5-10 ms: inside / above / below | 0-10 ms: mean / measured |
| --- | --- | --- | --- | --- | --- | --- |
| 5 mm, 50 | 3 of 7 | line | 1339 (1299-1364) | 79 (78-88) | 28 / 51 / 25 | 5.6 (4.9-6.5) |
| | | area | 1281 (1196-1491) | 79 (59-90) | 14 / 27 / 40 | 4.6 (4.4-5.5) |
| 3.33 mm, 50 | 4 of 7 | line | 1122 (1047-1173) | 76 (68-82) | 6 / 90 / 4 | 5.0 (4.8-5.9) |
| | | area | 1280 (1155-1408) | 60 (52-64) | 9 / 81 / 8 | 3.9 (3.3-4.5) |
| 2.5 mm, 50 | 1 of 4 | line | 1140 | 94 | 0 / 100 / 0 | 4.7 |
| | | area | 1268 | 84 | 0 / 100 / 0 | 4.5 |
| 5 mm, 80 | 7 of 7 | line | 2008 (1689-2531) | 51 (48-85) | 9 / 43 / 51 | 2.3 (-0.6-4.5) |
| | | area | 1973 (1472-2491) | 53 (43-89) | 8 / 40 / 51 | 3.6 (-0.9-4.4) |

Shares in % of time, medians (so a row need not add to 100). The share inside for 0-5 ms is not used: the band there comes from timing and contains zero (see below).
A ratio near 1 for the mean at c0 = 80 is not agreement. It averages a peak that is about 20 times too high with negative pressure.
Stopped runs (10 of 25): two at 5 mm cover 0-5 ms and one of them 0-10 ms, with the same excess above the band (`summary.json`, `stopped_runs`). The others stop within 5 ms.

## Our median over the measured median against time

Bin means, median over every run that covers the bin, with the run count. In 1-2 ms at 5 mm, for example, all 7 runs count.

| ms after arrival | 5 mm, 50: line / area (n) | 3.33 mm, 50 | 2.5 mm, 50 | 5 mm, 80 |
| --- | --- | --- | --- | --- |
| 0-1 | 2.1 / 1.1 (7) | 7.3 / 0.9 (7) | 8.6 / 2.4 (4) | 3.0 / 3.6 (7) |
| 1-2 | 9.1 / 7.6 (7) | 11.5 / 10.9 (7) | 13.4 / 12.3 (4) | 16.7 / 15.5 (7) |
| 2-5 | 11.2 / 11.1 (5) | 6.1 / 5.1 (4) | 3.1 / 2.8 (1) | 0.9 / 3.3 (7) |
| 5-10 | 0.8 / 0.4 (4) | 2.7 / 2.7 (4) | 3.4 / 3.7 (1) | 0.3 / 0.7 (7) |
| 10-20 | 2.75 / 2.78 (3) | 2.44 / 2.39 (4) | 1.82 / 1.88 (1) | 3.10 / 3.02 (7) |
| 20-30 | 2.06 / 2.23 (3) | 1.64 / 1.61 (4) | 1.47 / 1.48 (1) | 1.87 / 1.88 (7) |
| 30-40 | 1.36 / 1.42 (3) | 1.52 / 1.51 (4) | 1.38 / 1.40 (1) | 1.55 / 1.54 (7) |
| 40-50 | 1.38 / 1.41 (3) | 1.43 / 1.41 (4) | 1.33 / 1.31 (1) | 1.48 / 1.53 (7) |
| 50-60 | 1.31 / 1.35 (3) | 1.37 / 1.36 (4) | 1.24 / 1.23 (1) | 1.46 / 1.48 (7) |
| 60-70 | 1.28 / 1.28 (3) | 1.29 / 1.27 (4) | 1.13 / 1.12 (1) | 1.40 / 1.42 (7) |
| 70-80 | 1.24 / 1.28 (3) | 1.23 / 1.22 (4) | 1.06 / 1.04 (1) | 1.38 / 1.37 (7) |
| 80-88 | 1.26 / 1.27 (3) | 1.18 / 1.19 (4) | 1.03 / 1.07 (1) | 1.40 / 1.40 (7) |

For scale, the upper curve is 1.1-1.2 times the measured median in the later part. The same table for the full-window runs alone is in `summary.json`.

## Dependence on spacing and c0

Mean pressure, ratio of ensemble means with the Welch 95 % interval of the difference in mb, full-window runs.

| change | probe | 0-10 ms | 10-88 ms |
| --- | --- | --- | --- |
| spacing 5 to 3.33 mm (n = 3, 4) | line | 0.92 [-144, 78] not resolved | 0.95 [-13.1, 5.9] not resolved |
| | area | 0.81 [-146, 17] not resolved | 0.91 [-14.2, 0.6] not resolved |
| c0 50 to 80 (n = 3, 7) | line | 0.38 [-377, -107] | 1.06 [-3.6, 13.4] not resolved |
| | area | 0.45 [-344, -22] | 1.01 [-5.9, 8.2] not resolved |

The share inside gives the same reading for the later part: no change larger than about 3 points. For c0 and the area probe it goes from 0.0 to 0.9 %, which the
interval formally resolves, but the first ensemble has no spread and both values mean "outside".
In 0-10 ms the share inside falls on the line probe, from 24 to 12 % with spacing and from 24 to 11 % with c0 (both resolved); on the area probe neither change is resolved.

## Integral over 88 ms from arrival (M1-026 definition b)

| | mb·s | over 4.28 | excess in 0-10 ms | excess in 10-88 ms |
| --- | --- | --- | --- | --- |
| measured median curve of Fig. 20 | 4.28 | 1 | | |
| 5 mm, 50 (n = 3), line / area | 10.16 / 9.36 | 2.4 / 2.2 | 3.2 / 2.6 | 2.4 / 2.6 |
| 3.33 mm, 50 (n = 4) | 9.08 / 8.35 | 2.1 / 2.0 | 2.9 / 2.0 | 2.1 / 2.1 |
| 2.5 mm, 50 (n = 1) | 8.11 / 8.01 | 1.9 / 1.9 | 2.5 / 2.4 | 1.3 / 1.3 |
| 5 mm, 80 (n = 7) | 8.18 / 8.53 | 1.9 / 2.0 | 0.8 / 0.8 | 2.8 / 2.7 |

Impulses are ensemble medians, excesses are ensemble means, so they do not add exactly. The integral of a pointwise median curve is not the median of the tests' integrals, so nothing is called inside or outside here.

- **M1-026 said most of the excess comes after the first pulse. Against this curve that holds only at c0 = 80.** At c0 = 50 about half or more of it is in the first 10 ms.
- **4.28 against the paper's 5.15 mb·s is not explained by timing.** Shifting copies of the paper's typical test (Fig. 17) changes the integral of the pointwise median by 0.6 % only (4.24 to 4.21).
  The typical test itself gives 4.19 mb·s with the paper's own definition (its st, 84.8 ms, is the paper's median). Even the upper curve of Fig. 20 gives 5.02, and the
  median curve needs 118 ms to reach 5.15. The triangular value, 4.04, does fit the figures. So the text value 5.15 (and Fig. 24, which M1-026 read) seems to use a longer interval or
  another processing than section 5.1.3 describes. The paper does not settle this. Against 4.28 our excess is larger than M1-026 reported (1.9-2.4 times instead of 1.6-2.0).

## The reading of Fig. 20, and the known trap

`read_fig20.py`: ticks fitted by least squares (largest misfit 0.0002 in t*, 0.002 in P*); the three curves are the only pure black lines, and their centre line is read per pixel column (per row on the steep rise).
Gaps between dashes are interpolated. One pixel is 0.076 ms and 0.14 mb.

- **Reading error:** about 1 px (0.15 mb) on the smooth part, at most half a line (0.67 mb). At the crest, where the line doubles back on itself, up to 1.3 mb for the median and 4.8 mb for the upper curve.
- **Check that does not depend on timing:** the three highest single traces read 6.176, 5.339 and 4.448 P*; the three highest single-test peaks in Fig. 19 (vector, 100 points) are 6.177, 5.341 and 4.451.
  The pressure axis is therefore right to 0.1 mb.
- **Table 2:** the crest of the median curve is 77.0 mb against 91.44, of the lower curve 61.4 against 75.06 and of the upper curve 105.8 against 130.98.
- **Is that timing?** Yes, as far as the figure can tell. The curves place the arrival of 95 % of the tests within 9.7 ms (422.9 to 432.6 ms after the gate signal, median 427.75). 100 copies of the typical
  test (peak 89.3 mb) shifted by that spread give a median curve with a crest of 73.0 mb, or 73.9 mb when the peaks of Fig. 19 are used as amplitudes. Spread in amplitude without
  shift leaves it at 89.3 mb. So timing lowers the crest by 17-18 %; the observed drop is 16 %. Limits: one pulse shape, and arrival and peak taken as independent.
- **Meaning for the first pulse:** the band cannot judge it before about 5 ms after median arrival. Until 4.8 ms the lower curve is zero. Equal, shifted tests alone give 85 % or more of the band width up to
  4 ms, 53-62 % from 5 to 12 ms and 21-64 % later. Pressure differences are the larger part (in squared width) from about 5 ms on. Before that only Table 2 can judge the pulse.

## Sensitivity to the declared choices

- **Alignment.** Moving our runs to the earliest or latest 2.5 % of the tests, or using no alignment, leaves the later part above the band for 92-100 % of the time (ensemble medians, 5 and 3.33 mm; 61-77 % for the 2.5 mm run). No word changes.
- Our arrival is 431-446 ms after release, the measured one 428 ms after the gate signal. We arrive 3 to 18 ms later although our gate opens at once. This is reported, not explained.
- Later part from 5 or 15 ms: share inside changes by about 2 points or less. Band widened by half a line: by about 5 points or less.
- Negative pressure: none in the later part at c0 = 50 and at most 1.3 % of the time at c0 = 80. Empty samples: none in the later part; up to 13 % of 0-5 ms for the area probe.

## Candidate causes of the high later part (untested hypotheses, LLM-built)

None was run. Runs at c0 = 50 need an ensemble, since 10 of 18 stopped.

| hypothesis | what would separate it |
| --- | --- |
| Spacing: the jet along the wall is under-resolved, and the level falls with refinement (the single 2.5 mm run is lowest) | 2.5 mm ensemble with at least 4 runs reaching 88 ms. The hypothesis holds if the ensemble stays near 1.36 times, clear of the 1.5-1.7 of 3.33 mm |
| Our scheme or wall pressure reads too high in any flow | Still water and a steady jet on a plate with known pressure, same probe, spacing and scheme. A bias shows there without any impact |
| Common to this kind of SPH model, not our code | Score the stored DualSPHysics probes of M1-020 with these scripts. If it lies above the band in the same way, the cause is shared |
| Incoming flow is too fast or too deep (no bed friction loss, front speed 1.61-1.69 against 1.56) | Compare water height and depth-averaged speed ahead of the wall with the measured levels (Fig. 16) and Table 1. Speed alone would give about (1.64/1.56)² = 1.1, too little for 1.6 |
| Instant release instead of a gate that takes 0.06-0.10 s | One ensemble with a moving gate, all else equal |
| Slab of 50 mm depth without side walls, so no sideways loss at the wall | One ensemble with the full 150 mm width and side walls |
| No air: the second hump at 10-30 ms is a cavity or splash that closes without a cushion | Frames of the 10-30 ms period first. Then a two-phase run of an external solver. This would not explain the excess after 40 ms |

The speed guard is not a likely cause at 5 mm: all 7 runs at c0 = 80 completed and are as high as the 3 selected at c0 = 50.

Proposal for the planner and the operator, not a decision (LLM-built): the later part (10-88 ms, mean over the measured median) is a useful secondary quantity. It does not follow c0, has little run-to-run spread
(1.5-1.9) and has a measured band. It should stand beside the peak metric, not replace it. The DualSPHysics scoring is the cheapest next step, since it needs no new run.

## Residuals

- Full-window runs at c0 = 50 are few (3, 4, 1) and selected by the speed guard. The intervals are not corrected for testing several quantities.
- The band is pointwise in absolute time. A band aligned on each test's own arrival would be narrower early on, but needs the raw data, which are not public.
- The time axis was checked against the ticks and the typical test (arrival 427.4 ms, inside the band from 437.5 ms to the end), not against an independent table.
- One scheme, spacings of 2.5 mm and above; the 4.2 mm sensor stays unresolved.

## Reproduce

`fig20_curves.csv` is no longer tracked: it holds whole curves of a figure we may not redistribute ([M1-075](../../../backlog/items/M1-075.md)). The first command makes it from the preprint, byte for byte as used here (checked 2026-12-13). SHA-256: cb80008fcdd86d20a0e082966598da5e2b5f80f33cd7b43c867ebeafcfa036f4.

```
python3 validation/runs/M1-027/read_fig20.py validation/data/dam_break/raw/lobovsky2014_arxiv1308.0115.pdf   # after fetch.sh; needs pymupdf; fig20_curves.csv, reference.json
python3 validation/runs/M1-027/compare.py --check   # synthetic histories with known answers
python3 validation/runs/M1-027/compare.py           # summary.json, byte-identical on rerun
python3 validation/runs/M1-027/plot.py              # history.png
```
