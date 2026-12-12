# M1-031: dam-break runs scored by decision 0012 (R25/A14)

All analysis here is LLM-built (R25/A14 executor, Claude); no expert has reviewed it. Offline scoring of committed histories; no new run, no solver or case change.
Reference: Lobovský et al. 2014, H = 300 mm, sensor 1, 100 tests. Rules: `validation/metrics/dam_break/DEFINITIONS.md`, committed with the script (92a8589) before any score was
computed. Departures: none. The choice was not blind: most values were known from earlier items, and DEFINITIONS.md lists them.

## Answer

**No run set passes.** In our scheme (M1-021) the front speed passes and the other three scores fail at every spacing and c0 tried:

- **Front speed: passes.** Only the M1-012 baseline fails (0.29).
- **Pressure impulse: fails.** At 5 mm the paper's definition is inside the measured range, but by cancellation: over 88 ms the impulse is too high. At 3.33 and 2.5 mm it is outside as well.
- **Sensor-area peak: fails** by 8 to 19 times the top of the band in every run (1087-2491 mb against 131).
- **Pressure after the impact: fails**, 1.4 to 1.8 times the measured median; the limit is 1.13.

## Scores

Median (min-max) over scored runs, then runs inside / runs scored. Probe for the pressure scores: the 4.2 mm area probe. Limits in the first row.

| run set | runs, stopped | 1 front speed | 2 impulse (a), mb s | 2 impulse (b), 88 ms, mb s | 3 area peak, mb | 4 pressure 10-88 ms / measured | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **limits** | | 1.40-1.72 | 2.12-7.67 | same, proposed | 75-131 | 0.92-1.13, proposed | |
| M1-021, 5 mm, c0 50 | 7, 4 | 1.637 (1.623-1.644) 4/4 **pass** | 3.27 (2.77-3.49) 3/3 | 9.36 (9.07-10.22) 0/3 **fail**, cancellation | 1281 (1196-1491) 0/3 **fail** | 1.77 (1.64-1.79) 0/3 **fail** | fail |
| M1-021, 3.33 mm, c0 50 | 7, 3 | 1.663 (1.662-1.667) 4/4 **pass** | 1.52 (1.41-2.05) 0/4 | 8.35 (7.80-9.01) 0/4 **fail** | 1280 (1155-1408) 0/4 **fail** | 1.58 (1.54-1.65) 0/4 **fail** | fail |
| M1-021, 2.5 mm, c0 50 | 4, 3 | 1.685 1/1 **pass**, n < 3 | 1.35 0/1 | 8.01 0/1 **fail**, n < 3 | 1268 0/1 **fail**, n < 3 | 1.37 0/1 **fail**, n < 3 | fail |
| M1-021, 5 mm, c0 80 | 7, 0 | 1.613 (1.605-1.614) 7/7 **pass** | 2.44 (1.95-2.92) 5/7 | 8.53 (5.95-9.56) 3/7 **fail**, cancellation | 1973 (1472-2491) 0/7 **fail** | 1.78 (1.60-1.82) 0/7 **fail** | fail |
| M1-012, baseline, 5 mm, c0 50 | 1, 0 | 0.293 0/1 **fail** | not scored | not scored: no impact in 1.2 s | not scored | not scored | fail |
| M1-012, limiter, 5 mm, c0 50 | 1, 1 | not scored | not scored | not scored: stopped before impact | not scored | not scored | not decided |
| M1-012, limiter, 5 mm, c0 80 | 1, 1 | not scored | not scored | not scored: stopped before impact | not scored | not scored | not decided |
| M1-012, limiter + delta, 5 mm, c0 50 | 1, 1 | 1.520 1/1 **pass**, n < 3 | not scored | not scored: ends 51 ms after arrival | not scored: no area probe | not scored | not decided |
| M1-012, limiter + delta, 5 mm, c0 80 | 1, 1 | not scored | not scored | not scored: stopped before impact | not scored | not scored | not decided |
| M1-020, DualSPHysics, 5 mm, c0 34 | 1, 0 | 1.695 1/1 **pass**, n < 3 | 0.18 (0.17-0.38) 0/7 gauges | 2.18 (1.89-2.80) 5/7 gauges **fail** | not scored: point gauges only | 0.80 (0.77-0.83) 0/7 gauges **fail** | fail |

- **M1-021 stopped runs (10 of 25 distinct):** none covers 88 ms, so impulse and later pressure rest on 3, 4, 1 and 7 runs. Their area peaks are lower bounds, all above the band already (4, 3, 3 runs). One stopped run
  still has a front speed.
- **M1-020** is one run; its ranges are over the 7 gauge distances counted in M1-028, not over repeats. Its impulse fails on (a) at all 7.
- The line-probe values and every run are in `summary.json`. With the line probe first, every verdict stays the same; the cancellation flag is then also set at 3.33 mm (a 2.53 in 4/4, b 9.08 in 0/4).

![Scores per run, and the dependence of the peak on a running mean](scores.png)

## Raw peak: diagnostic only

| run set | raw line peak, mb (x 91.44) | over rho c0 U, line / area |
| --- | --- | --- |
| M1-021, 5 mm, c0 50 (3 runs) | 1339 (14.6) | 1.00 / 0.96 |
| M1-021, 3.33 mm, c0 50 (4) | 1122 (12.3) | 0.84 / 0.96 |
| M1-021, 2.5 mm, c0 50 (1) | 1140 (12.5) | 0.85 / 0.95 |
| M1-021, 5 mm, c0 80 (7) | 2008 (22.0) | 0.94 / 0.92 |
| M1-020, DualSPHysics, 7 gauges | 524-664 (5.7-7.3) | 0.58-0.73, point gauges |
| M1-012, limiter + delta, record stops in the window | at least 476 (5.2) | at least 0.36, line |

Runs that cover the peak window; medians. U is the measured front speed, 2.68 m/s.

## Time filter: none is used

No cut-off could be justified without looking at our results. The experiment's 20 kHz sampling allows 0.05 ms, which changes the median peak by 0.1 % or less. Lobovský states no filter. Jančík & Hyhlík 2021
filter this very case but give no smoothing period (the article text was searched). Meringolo et al. 2017 could not be opened (access refused). So score 3 is the sensor-area peak alone.

Median area peak, mb, after a centred running mean:

| width, ms | raw | 0.05 | 0.2 | 0.5 | 1 | 2 | 5 | 10 | 20 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 mm, c0 50 | 1281 | 1281 | 1279 | 1259 | 1218 | 1131 | 762 | 653 | 318 |
| 3.33 mm, c0 50 | 1280 | 1279 | 1266 | 1203 | 1040 | 758 | 481 | 346 | 268 |
| 2.5 mm, c0 50 (one run) | 1268 | 1267 | 1256 | 1192 | 1015 | 689 | 539 | 358 | 308 |
| 5 mm, c0 80 | 1973 | 1972 | 1964 | 1919 | 1781 | 1260 | 834 | 447 | 249 |

- No width up to 20 ms brings any M1-021 area peak into the band (lowest single run: 145 mb). The measured rise time is 1.5-4.5 ms, so widths from about 1.5 ms would lower the measured peak too.
- **Why the width must not be picked from results:** a 20 ms mean puts the M1-012 limiter + delta line peak at 91.46 mb, the measured median, and a 10 ms mean puts 4 of the 7 DualSPHysics gauges in the band. Neither is agreement.

## Effect of the open definitions (all proposals)

| choice | alternative | effect on the verdicts today |
| --- | --- | --- |
| Impulse (b) must lie in the range of (a) | (a) alone | 5 mm at both c0 would pass the impulse, by cancellation |
| | (b) against the integrals of the Fig. 20 curves, 3.58-5.02 | none: 0 runs inside |
| Later pressure by its mean | 95 % of the time inside the band (M1-027) | none: at most 32 % in any run |
| Window 10-88 ms | 30-88 ms (limits 0.92-1.14) | ours still fail (1.22-1.58). DualSPHysics becomes undecided by gauge distance (1.03-1.27, 5 of 7 inside) |
| Verdict from the median run | every scored run inside | none |
| Area probe first | line probe first | none |

## Checks

- Rerun: `summary.json` byte-identical.
- `crosscheck.py` against the recorded values: all 25 M1-021 runs, both probes. Impulses (a) and (b), rise and decay times, peaks (M1-026), later mean and share (M1-027) and the DualSPHysics later mean (M1-028)
  are equal in all recorded digits. M1-012 and M1-020 front speeds and the M1-012 peak agree to rounding. **No difference to explain.** The script reuses the functions of M1-026 and M1-027,
  so this shows correct wiring, not an independent calculation.
- The M1-021 histories in the repository start 20 ms before arrival, so their front speed is taken from the M1-021 summary. It was fitted again from the full CSVs, which are outside the repository: 25 of 25 equal.
- `--check`: synthetic histories with known answers, including a pulse that is right only by cancellation, stopped runs and disagreeing gauges.

## Residuals

- The 88 ms impulse and the later pressure have no published limits; both limits are proposals for the operator to confirm before M1-032 uses them.
- The paper's impulse (5.15 mb s) and the integral of its Fig. 20 median curve (4.28) disagree, cause open (M1-027). Our 88 ms values exceed both.
- Few full-window runs at c0 = 50 (3, 4, 1), selected by the speed guard. Scores at 2.5 mm rest on one run.
- The area probe does not resolve the 4.2 mm sensor at these spacings (M1-019).
- M1-032 needs runs with the area probe, a record to 88 ms after arrival and at least 3 complete runs per setting, or its scores will read "not scored" or "n < 3".

## Reproduce

```
python3 validation/metrics/dam_break/dam_break_scores.py --check
python3 validation/metrics/dam_break/dam_break_scores.py --manifest validation/runs/M1-031/manifest.json --out validation/runs/M1-031/summary.json
python3 validation/runs/M1-031/crosscheck.py
python3 validation/runs/M1-031/plot.py
```
