# M1-027: rules, fixed before any history was compared with the curve (R25/A10)

LLM-built (R25/A10 executor, Claude); no expert has reviewed it. Reference: Lobovský et al. 2014, arXiv:1308.0115, Fig. 20 (sensor 1, H = 300 mm, 100 tests).

**The accepted peak metric has failed** (M1-021: 1047 mb or more against a band of 75-131 mb). Agreement of the later part would not be a pass of it.

## What was known when this was written

- M1-021: peaks, arrival times, stops, pulse length (line probe above half peak for 1.1-2.9 ms).
- M1-026: the 88 ms impulse of every full-window run (5.95-10.47 mb·s), its build-up plot (2-4 mb·s in the first 5 ms, then a steady rise to 88 ms), and
  negative pressure after the pulse at c0 = 80. From these the later part is **expected to lie above the measured median** at c0 = 50.
- Fig. 20 was digitised first (`read_fig20.py`, `fig20_curves.csv`, `reference.json`, same commit). The integral of its median over 88 ms from median arrival is
  4.28 mb·s. So the ratio of our known impulses to it was already implied. The windows below were chosen knowing the measured curves.
- Of the histories, only the header, the first three rows and the last row of two files were printed. No history was compared with the curves.

## Data

- The 25 distinct runs of M1-026 (`members` in `validation/runs/M1-021/summary.json`), line probe `p_s1_pa` and 4.2 mm area probe `pa_s1_pa`, raw.
- Empty samples count as zero, as in M1-026; their share is reported. Negative pressure keeps its sign and counts as below the band; its share is reported.
- Full-window run: the record reaches arrival + 88 ms.

## Time alignment

- Time zero differs: the gate signal in the experiment (the gate takes 0.06-0.10 s to open), instant release in our runs.
- Main alignment: our arrival (first line-probe sample above 500 Pa, M1-021's rule, for both probes) is put on the instant where the measured median curve
  crosses 500 Pa, 427.75 ms after the gate signal. All times below are after arrival.
- Sensitivity: our runs moved by -4.9 and +4.8 ms, the arrival of the earliest and latest 2.5 % of the tests; and no alignment at all (release = gate signal).
  In each case the windows stay fixed to our own arrival.

## Windows

| window | after arrival | why |
| --- | --- | --- |
| first pulse | 0-10 ms, also split at 5 ms | the measured upper curve has its crest here; our pulse is over within 5 ms (M1-021) |
| later part | 10-88 ms | 88 ms is the span of M1-026 definition (b) |

- In Fig. 20 the lower curve is zero until 4.8 ms, because the latest tests have not been hit yet. Shifting 100 copies of the paper's typical test (Fig. 17) by the read
  arrival spread gives 85 % or more of the band width up to 4 ms, 53-62 % from 5 to 12 ms and 21-64 % later. So timing sets the band before 5 ms, and
  pressure differences are the larger part (in squared width) from 5 ms on. 10 ms leaves a margin and is after the upper crest.
- Sensitivity: the later part starting at 5 or 15 ms.

## Quantities, per run, probe and window

- Share of time inside, above and below the band (2.5-97.5 % curves), on the run's own samples. Raw pressure is the main result.
- Smoothing, later part only, beside the raw result: a centred 5 ms running mean, cut at arrival and at the end of the record. It separates a wrong level from oscillation.
- Sensitivity: the band widened by half the drawn line width (0.67 mb) on both sides.
- Mean pressure in the window over the mean of the measured median in the window.
- Integral over 0-88 ms (M1-026 definition b) next to the integral of the measured median. The integral of a pointwise median or percentile curve is not the median or a
  percentile of the tests' integrals, so no "inside the range" is claimed for integrals.
- Our median over the measured median against time: run means in bins with edges 0, 1, 2, 5, 10, 20, 30, 40, 50, 60, 70, 80, 88 ms, median over the runs covering the whole bin.

## Stopped runs

- Window shares and means: full-window runs are the main result. Stopped runs are listed separately for the first 5 ms and 5-10 ms if their record covers the part.
- Against time: every run up to its stop, with the count in each bin, and the full-window runs alone beside it.
- Full-window runs at c0 = 50 are few (3, 4, 1) and selected by the speed guard.

## What counts as agreement

- Later part, per ensemble and probe, from the median over full-window runs of the share inside: **agrees** at 95 % or more (a measured test is inside 95 % of
  the time on average), **partly** from 50 to 95 %, **disagrees** below 50 %. With one run the same words are used with "one run" beside them.
- First pulse: the same words for 5-10 ms. For 0-5 ms the band is a timing band: being inside it is not evidence of agreement, since zero is inside it. There only time
  above the upper curve counts, and the pulse is judged by its highest pressure against the single-test peaks of Table 2 (75.06-130.98 mb).
- Dependence on spacing (5 to 3.33 mm at c0 = 50) and on c0 (50 to 80 m/s at 5 mm): ratio of ensemble means with the Welch 95 % interval of the difference, for the window means
  and for the share inside. An interval containing zero is "not resolved", not "no dependence". At 2.5 mm one run covers the later part: value only, no trend.

Nothing here is a pass or fail. These rules are not changed after this commit; a departure is logged in NOTES.md.
