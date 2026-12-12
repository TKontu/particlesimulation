# M1-026: definitions, fixed before any impulse was computed (R25/A9)

LLM-built (R25/A9 executor, Claude); no expert has reviewed it. Reference: Lobovský et al. 2014, arXiv:1308.0115, sections 5.1.2 and 5.1.3.

**Why now.** The raw first peak, which is the accepted metric, had already failed (M1-021: 1047 mb or more against a band of 75-131 mb).
The impulse is examined after that failure. Agreement here would not be a pass of the accepted metric, which stays as it is.

**What was known when this was written.** The M1-021 notes and summary (peaks, arrival, stops, line-probe time above half peak of 1.1-2.9 ms),
the paper's text, and a check of the histories limited to columns, row counts, time coverage, time step and the number of empty
samples. No integral of any history had been computed and no pressure history had been plotted or looked at. The vector paths of Fig. 24 were
found to exist; no quantile had been read. The rules below are not changed after this commit. Any departure is logged in NOTES.md.

## Data

- `validation/runs/M1-021/histories/*_s1.csv.gz`, columns `t_s`, `p_s1_pa` (line probe), `pa_s1_pa` (4.2 mm area probe), raw, no filter.
  1 mb = 100 Pa. Both probes are scored; the line probe is the first one named in every statement, because M1-021 used it for arrival.
- Runs: the `members` of the four ensembles in `validation/runs/M1-021/summary.json` (25 distinct cases; exact repeats count once).
- Arrival: M1-021's rule, the first line-probe sample above 500 Pa. It is used for both probes.
- Peak: M1-021's rule, the maximum of the probe in [arrival, arrival + 0.5 sqrt(H/g)] = 0.0874 s.
- Empty samples: the probe found no fluid. They count as zero pressure (gauge), for integrals and for half-peak crossings. The number of
  empty samples inside the interval is reported. Sensitivity: the same integral with the gap filled by linear interpolation.
- Negative pressure: kept with its sign, since the paper's integral is of P. Sensitivity: the integral of max(P, 0).
- Integration: trapezoid on the samples, with linearly interpolated values at interval ends that fall between samples.

## Definition (a), the paper's own

- rt = 2 x (t_peak - t_up), st = 2 x (t_down - t_peak). Interval: [t_peak - rt, t_peak + st], as drawn in Fig. 21.
  Impulse = integral of P over that interval. It may start before arrival.
- Signal that oscillates through half peak: t_up is the last upward crossing of half peak before the peak, and t_down the first downward
  crossing after it, both linearly interpolated. The paper does not say how it treats this; this is the plain reading of the text.
- Sensitivity, "outermost": t_up is the first upward crossing in the history and t_down the last downward crossing up to arrival + 0.0874 s.
  Reported beside (a), never in place of it. The number of downward crossings is reported too.
- Also reported: the triangular approximation, peak x (rt + st) / 2, next to the paper's 4.04 mb·s.
- Our pulses last a few ms, so (a) covers a much shorter time here than in the experiment (0.088 s).

## Definition (b), ours, not the paper's

- Integral of P over [arrival, arrival + 0.088 s]. 0.088 s is the sum of the paper's median rt (0.003 s) and st (0.085 s).
- Why it is needed: it gives every run the same time span, about that of the experiment, whatever the pulse shape.
- The paper gives no number for this definition. The comparison with 5.15 mb·s is therefore with the nearest measured quantity.

Both definitions are reported. Neither is preferred, and neither is chosen by how well it agrees.

## Stopped runs

- (b) is computed only if the record reaches arrival + 0.088 s. Runs that do not are counted and left out.
- (a) main result: the same full-window runs, so that (a), (b) and the peak are compared on the same runs.
- (a) for a stopped run is computed if the record reaches t_peak + st, and listed separately with its count. Its peak may not be the peak of the full
  window. It is not pooled into the main result.

## Reference

- Median from the text: 5.15 mb·s (impulse), 4.04 mb·s (triangular approximation); 100 tests.
- 2.5-97.5 % range: from the vector path of the impulse ecdf in Fig. 24. Page coordinates are converted with the axis ticks (least squares over all
  ticks), then to mb·s with the axis label taken literally, rho g^(1/2) H^(1/3), rho = 997 kg/m3, g = 9.81 m/s2, H = 0.3 m. The label's
  units are not those of an impulse; only its numerical factor is used.
- Quantiles of 100 step positions: 2.5 % = 3rd value, 97.5 % = 98th value, median = mean of the 50th and 51st.
- Check: the two text medians must be recovered. If either differs by more than 1 %, the factor is instead set from 5.15 mb·s and
  4.04 mb·s is the check; that would be logged as a departure. The reading error is the larger of the median misfit and the coordinate error.

## How the comparison is stated

- Per ensemble, definition and probe: n, min, median, mean, sd, max; the ratio of the ensemble median to 5.15 mb·s; the number of runs inside the
  2.5-97.5 % range. The raw peak of the same runs stands next to it with its own ratio to 91.44 mb.
- Dependence on spacing (5 to 3.33 mm at c0 = 50) and on c0 (50 to 80 m/s at 5 mm): difference and ratio of ensemble means, with the Welch 95 %
  interval of the difference. An interval that contains zero is stated as "not resolved", not as "no dependence". The same is done for
  the peak of the same runs.
- 2.5 mm: only one run covers the window, so it has no spread. Its value is given and no trend to 2.5 mm is claimed from it.
- No pass or fail is declared.
