# M1-026: pressure impulse of the first impact (R25/A9)

All analysis here is LLM-built (R25/A9 executor, Claude); no expert has reviewed it. Offline scoring of the committed M1-021 histories
(binary 062c64d, scheme `lobovsky_h300_limiter_delta_shift_pairnn_tc0`). No new run and no solver, case or metric change.

**The impulse was examined after the raw peak had failed.** Agreement here is not a pass of the accepted metric, which is unchanged until the
operator decides. The definitions were committed first (ab96c92, `DEFINITIONS.md`), before any impulse was computed. Departures: none.

## Reference

Lobovský et al. (2014), sensor 1, H = 300 mm, 100 tests. Median 5.15 mb·s from the text (section 5.1.3).
2.5-97.5 % range read from Fig. 24: **2.12-7.67 mb·s**, reading error 0.016 mb·s (`read_fig24.py`, `reference.json`).

- The figure is vector graphics. The impulse curve has exactly 100 steps, one per test, so the values are read from path vertices.
- Check: the same reading gives medians of 5.138 (text 5.15, -0.2 %) and 4.027 for the triangular approximation (text 4.04, -0.3 %).
- The range itself is loose at the low end because few tests define it: the 2nd, 3rd and 4th values are 0.76, 2.12 and 2.23 mb·s; the
  97th, 98th and 99th are 7.19, 7.67 and 7.74.

## Results

Full-window runs only, the same runs for every column. Median (min-max) in mb·s. The last column is the raw peak of the same runs.

| spacing, c0 | full window / runs | probe | (a) paper's definition | in range | (b) ours, 88 ms from arrival | in range | peak, mb (x 91.44) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 5 mm, 50 | 3 / 7 | line | 3.37 (3.31-3.37) | 3/3 | 10.16 (9.02-10.47) | 0/3 | 1339 (14.6) |
| | | area | 3.27 (2.77-3.49) | 3/3 | 9.36 (9.07-10.22) | 0/3 | 1281 (14.0) |
| 3.33 mm, 50 | 4 / 7 | line | 2.53 (2.26-3.10) | 4/4 | 9.08 (8.99-9.93) | 0/4 | 1122 (12.3) |
| | | area | 1.52 (1.41-2.05) | 0/4 | 8.35 (7.80-9.01) | 0/4 | 1280 (14.0) |
| 2.5 mm, 50 | 1 / 4 | line | 1.67 | 0/1 | 8.11 | 0/1 | 1140 (12.5) |
| | | area | 1.35 | 0/1 | 8.01 | 0/1 | 1268 (13.9) |
| 5 mm, 80 | 7 / 7 | line | 2.61 (1.99-2.93) | 6/7 | 8.18 (6.09-9.09) | 3/7 | 2009 (22.0) |
| | | area | 2.44 (1.95-2.92) | 5/7 | 8.53 (5.95-9.56) | 3/7 | 1973 (21.6) |

Ensemble median over the measured median, line / area: (a) 0.65 / 0.63, 0.49 / 0.30, 0.32 / 0.26, 0.51 / 0.47;
(b) 1.97 / 1.82, 1.76 / 1.62, 1.58 / 1.56, 1.59 / 1.66. Order of the rows above.

Ten of the 25 distinct runs stopped on the speed guard, and none of them covers 88 ms. Definition (a) could still be evaluated for a few of
them (line 2, area 3); those values are in `summary.json` under `a_stopped_runs_mb_s` and are not pooled.

Rise and decay times by definition (a), median (min-max) in ms, and the triangular approximation in mb·s:

| | rt line | st line | rt area | st area | triangular, line / area |
| --- | --- | --- | --- | --- | --- |
| **paper, 100 tests** | **3** | **85** | | | **4.04** |
| 5 mm, 50 (n = 3) | 2.2 (1.7-2.8) | 2.1 (2.0-3.4) | 1.6 (1.6-1.8) | 3.3 (1.9-3.6) | 3.28 / 3.06 |
| 3.33 mm, 50 (n = 4) | 3.3 (0.9-3.9) | 1.0 (0.9-4.0) | 1.0 (1.0-1.0) | 1.2 (0.9-2.9) | 2.59 / 1.46 |
| 2.5 mm, 50 (n = 1) | 1.7 | 1.3 | 1.0 | 1.0 | 1.68 / 1.27 |
| 5 mm, 80 (n = 7) | 1.4 (1.2-1.9) | 1.2 (1.0-1.3) | 1.2 (1.1-1.4) | 1.2 (0.9-1.7) | 2.71 / 2.45 |

Dependence, ratio of ensemble means with the Welch 95 % interval of the difference in brackets (mb for the peak, mb·s for the impulses):

| change | probe | peak | (a) | (b) |
| --- | --- | --- | --- | --- |
| spacing 5 to 3.33 mm (n = 3, 4) | line | 0.84 [-309, -128] | 0.78 [-1.32, -0.17] | 0.94 [-2.17, 0.95] not resolved |
| | area | 0.97 [-347, 263] not resolved | 0.51 [-2.28, -0.82] | 0.88 [-2.36, 0.01] not resolved |
| c0 50 to 80 (n = 3, 7) | line | 1.48 [369, 922] | 0.77 [-1.11, -0.44] | 0.79 [-3.54, -0.53] |
| | area | 1.50 [294, 1032] | 0.77 [-1.46, -0.02] | 0.82 [-3.32, -0.17] |

`impulse.png` shows every run and how the impulse builds up over the 88 ms.

## Findings (LLM-built)

- **Neither definition reproduces the measured impulse.** (a) is below the measured median in every run, by 0.26 to 0.65 times at ensemble level.
  (b) is above it in every run, by 1.6 to 2.0 times. The peak of the same runs is 12 to 22 times too high.
- **The values of (a) inside the measured range are not agreement in the physics.** Our decay time is 1-4 ms against 85 ms, so (a) multiplies a peak
  that is more than ten times too high by a total time (rt + st) that is 17 to 47 times too short. The two errors cancel in part.
- **The impulse does not follow c0 as the peak does.** From 50 to 80 m/s the peak rises 1.5 times while both impulses fall, by about 23 % for (a) and
  18-21 % for (b). So the impulse is less sensitive to c0 but not independent of it.
- **Most of the fall of (b) with c0 is negative pressure after the pulse.** At c0 = 80 the negative part removes 0.03 to 3.7 mb·s per run (line). The
  positive part alone has a mean of 9.55 at c0 = 80 and 9.92 at c0 = 50. Whether water would hold such tension at the wall is not examined here.
- **Spacing.** (a) falls with refinement on both probes, as the pulse gets shorter. For (b) the runs cannot resolve a change from 5 to 3.33 mm. The
  single 2.5 mm run is lower in both definitions, but one run supports no trend. No converged value is shown.
- **Where the excess of (b) comes from.** In the cumulative curves the first pulse gives about 2-4 mb·s in the first 5 ms, and the rest builds up steadily until
  88 ms. The excess is therefore not only a first-contact artefact.

Proposal for the planner and the operator, not a decision (LLM-built): do not replace the peak with (a), because it can land in the range for the wrong
reason. (b) is the more useful secondary quantity, since its time span is fixed, but the paper gives no value for it. Before using it, a
matching reference should be derived, for example by integrating the median curve of Fig. 20 over the same 88 ms if that figure can be read.

## Sensitivity to the declared choices

- Empty samples as zero or filled linearly: no change at the digits shown (0 empty samples inside (b) for the line probe, up to 26 of about 3900 for area).
- Negative pressure dropped: (a) changes by 0.12 mb·s or less at ensemble mean; (b) changes by 0.16 or less at c0 = 50 and by 1.6-1.7 at c0 = 80.
- Outermost half-peak crossings instead of the nearest: line mean 3.50 instead of 3.35 at 5 mm, 2.62 instead of 2.61 at 3.33 mm, no change elsewhere.
  No run falls through half peak more than once after the peak in the window, so the oscillation rule matters only on the rising side.

## Residuals

- Full-window runs at c0 = 50 are few (3, 4, 1) and are the ones the speed guard let through, so they may be a biased sample. The intervals are not
  corrected for testing several quantities.
- (b) is compared with a median defined over each test's own impact time. The paper does not give the spread of that difference.
- The paper does not say how it treats negative pressure or a signal that crosses half peak several times.
- One scheme, a 50 mm deep slab, no air, spacings of 2.5 mm and above. The 4.2 mm sensor stays unresolved.

## Reproduce

```
python3 validation/runs/M1-026/score.py --check   # synthetic pulses with known answers
python3 validation/runs/M1-026/score.py           # summary.json, byte-identical on rerun
python3 validation/runs/M1-026/plot.py            # impulse.png
python3 validation/runs/M1-026/read_fig24.py validation/data/dam_break/raw/lobovsky2014_arxiv1308.0115.pdf   # after fetch.sh; needs pymupdf
```
