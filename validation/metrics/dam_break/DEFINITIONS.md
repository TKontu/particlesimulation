# Dam-break scores: definitions (M1-031, R25/A14)

LLM-built (R25/A14 executor, Claude); no expert has reviewed it. Basis: decision 0012 item 1. Committed with the script and its synthetic check, before the script read any
history. Not changed afterwards; a departure is logged in `validation/runs/M1-031/NOTES.md`.

Case: Lobovský et al. 2014 (arXiv:1308.0115), H = 300 mm, sensor 1 (4.2 mm diameter, 3 mm above the bed), 100 tests. The references hold for this case only.

## What was already known: this choice is not blind

The notes and summaries of M1-012, M1-019, M1-020, M1-021, M1-026, M1-027 and M1-028 had been read. So these outcomes were known when the rules were written:

- Front speed: 1.61-1.69 in the M1-021 runs that reached the wall, 1.520 and 0.29 in M1-012, 1.695 in M1-020. All but 0.29 are inside the band.
- Impulse (a): inside the range for both probes at 5 mm, c0 = 50; at 3.33 mm inside on the line probe (4 of 4) and outside on the area probe (0 of 4).
- Impulse (b): 5.95-10.47 mb s; only 3 of 7 runs at c0 = 80 are inside the range of (a).
- Sensor-area peak: 1087 mb or more in every M1-021 run. A 1 ms mean leaves it at about 1000 mb or more. No moderate filter can change the verdict.
- Later part, 10-88 ms: 1.36-1.87 times the measured median in our runs, 0.77-0.83 in the DualSPHysics run.

Only coverage was looked at for this item: columns, time ranges, arrival times, stops. The (a), (b) and later-part values of M1-012, the dependence of the peak on filter
width beyond 1 ms, and the impulses of M1-020 were not known.

## Common rules

- Arrival: first line-probe sample above 500 Pa (M1-012, M1-021). Where a run has only point gauges, one arrival for all: the median of their arrivals (M1-028).
- Empty samples count as zero, negative pressure keeps its sign (M1-026). Raw samples, no filter, unless stated.
- Probe for a verdict: the 4.2 mm area probe where it was recorded, because the measurement is a 4.2 mm sensor; otherwise the line probe. The other probe is always shown.
  *Proposal. Alternative, line probe first: turns impulse (a) at 3.33 mm from outside to inside; see the known values.*
- Verdict per score and run: **pass**, **fail** or **not scored** (with the reason). Not scored is never counted as a pass or a fail.

## Score 1, front speed (unchanged, M1-012)

Slope of the front position over t* = t sqrt(g/H) > 1 until x >= Lx - spacing, over sqrt(gH). **Pass: 1.40-1.72** (measured 1.56, +/- 10 %).
- Not scored if the record ends before the front reaches the wall. Exception: no arrival by t* = 5, about twice the measured arrival (2.6), is scored on the fit and fails if outside the band.
- M1-021 committed its histories from 20 ms before arrival only, so the fit cannot be repeated from them. The value recorded in its `summary.json` is used and marked "recorded".
- DualSPHysics run: reach at Lx - 2 spacings, as recorded in M1-020.

## Score 2, pressure impulse

- **(a) The paper's definition**, as fixed in M1-026: integral over [t_peak - rt, t_peak + st], rt and st from the half-peak crossings. Range 2.124-7.672 mb s (Fig. 24, read in M1-026), median 5.15.
- **(b) Fixed window**: integral over 88 ms from arrival (M1-026). 88 ms is the paper's median rt + st, so in the experiment (a) and (b) cover nearly the same time.
- **Pass: (a) and (b) both inside 2.124-7.672 mb s.** The range is measured for (a) only. *Holding (b) to it is a proposal: no band was measured for the 88 ms window.* It is
  needed because (a) can be right by cancellation, a peak far too high times a duration far too short.
- *Alternative for (b): the integrals of the Fig. 20 curves, 3.58-5.02 mb s. Not used, because the integral of a pointwise percentile curve is not a percentile of the integrals; the number of
  runs inside it is shown. Alternative without (b): also shown, as "(a) alone"; it is never a pass.*
- **Cancellation flag**: (a) inside its range while (b) or score 4 fails.
- Not scored unless the record covers 88 ms. (a) alone is still listed for a shorter record that covers its interval.
- No hydrostatic part is subtracted, since the paper does not subtract one.

## Score 3, sensor-area peak

Maximum of the raw 4.2 mm area probe in [arrival, arrival + 0.5 sqrt(H/g)] (87.4 ms). **Pass: 75.06-130.98 mb** (Table 2).
- No area probe: not scored. A line probe or point gauge does not stand in for it.
- A record that stops inside the window gives a lower bound: above 130.98 mb it is a fail, otherwise not scored.
- **No time filter. No cut-off could be justified without our own results:**
  - Sampling: the experiment's 20 kHz allows averaging over 0.05 ms. That is shorter than any pulse here (M1-019: changes the peak by less than 0.2 %), so it decides nothing.
  - Sensor size: the area probe already represents it. Turning 4.2 mm into a time through the front speed (1.6 ms) would count it twice.
  - Published choice: Lobovský states no filter. Jančík & Hyhlík 2021 (doi:10.24132/acm.2021.643) filter this case with a Gaussian in time but give no smoothing period; they say it
    "depends on the solved problem". Meringolo et al. 2017 (wavelet filter) could not be opened.
  - The measured band is unfiltered and the measured rise takes 1.5-4.5 ms, so a mean over about 1.5 ms or more would lower the measured peak too and the band would no longer apply.
- Shown beside it: the peak after a centred running mean of 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10 and 20 ms. This is a dependence, not a score.
- Limit (M1-019): with a kernel support of 15 mm at 5 mm spacing the area probe does not resolve the sensor. It acts as a point probe at mid-slab.

## Score 4, pressure after the impact

Mean pressure from 10 to 88 ms after arrival over the mean of the measured median curve (46.0 mb, Fig. 20, M1-027). **Pass: between the means of the 2.5 and 97.5 % curves over the same
window, 0.917-1.135.**
- *Proposal.* The mean of a pointwise percentile curve is at or outside the matching percentile of the tests' means if the tests do not all keep their rank, so this band is lenient.
- *Alternative, M1-027's share of time inside the band, 95 % or more: stricter. Shown beside it. It also catches a signal that swings through the band with the right mean, which the mean does not.*
- *Alternative window 30-88 ms: shown beside it.*
- Not scored unless the record covers 88 ms.

## Diagnostic, not a score

Raw first peak of the line probe (or gauge) and of the area probe, over the measured median 91.44 mb and over rho c0 U with U the measured front speed, 2.68 m/s.

## A run and a run set

- Run: **pass** only if all four scores pass; **fail** if any fails; otherwise **not decided**.
- Run set (same spacing, c0 and scheme): the verdict of a score is that of the median over the scored runs, with the number of runs inside beside it. Stopped runs enter only where they cover
  the score; lower bounds of score 3 are counted beside the median, not in it, and give the verdict only if no run covers the window. Fewer than 3 scored runs: marked "n < 3".
  *Proposal. Alternative, every scored run inside: the counts show it.*
- For impulse (a) and (b) the medians are judged separately and both must be inside.
- Run set passes only if all four scores pass and no run stopped.
- DualSPHysics run: scored at each of the 7 gauge distances counted in M1-028 (7.5-15 mm). A score has a verdict only if all 7 agree, otherwise **undecided by gauge distance**. One run, 2-D.
