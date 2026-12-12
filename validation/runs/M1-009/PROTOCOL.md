# M1-009 protocol (declared before any full run)

LLM-built (R25/A6 executor). No expert has reviewed it. It is committed before the first full run and is not changed afterwards;
departures go in NOTES.md. Known when it was written: the 2-revolution records of M1-004 to M1-006, and four 0.12 s timing pilots
(below). No run longer than 2 revolutions with a collector existed. `analyse.py` in the same commit implements these rules.

## Question
Does the capture difference between the 27 mm and 19 mm fills persist once start-up is excluded, as capture per revolution?

## Runs
- Cases: `cases/gear_sump/gear_sump_long_dp1.json` (1 mm) and `gear_sump_long_dp075.json` (0.75 mm). They differ only in `spacing_m`.
  Fill set with `--fill-height 0.019` or `0.027`. FP32, guard readback every 50 steps. No code change.
- c0 = 20 m/s in every run. The guard stops a run at |u| > 2.0 m/s. The largest speed in earlier runs was 1.58 m/s
  (M1-006, 0.5 mm, 27 mm fill), so the margin is 26 %. c0 is not changed after a trip.
- Collector active from t = 0.1 s. One revolution T = 2π/25 = 0.251327 s. End 0.1 s + 24 T = 6.131858 s: 24 revolutions.
- Three members per setting, 12 runs. Members 2 and 3 set `--end-time` to 6.131864 and 6.131870 s, which changes dt by about 1e-6 and
  2e-6 relative. They measure sensitivity to a tiny time-step change, not to geometry or model error.
- Forecast from the pilots (RTX 3090): 0.10, 0.11, 0.35 and 0.45 h per run (1 mm 19/27, 0.75 mm 19/27), 3.0 GPU h in all.

## Quantities
- C_k: mass captured in revolution k (k = 1..24, revolution 1 starts when the collector opens), from the CSV, interpolated linearly at
  0.1 s + kT. Rate = C_k in kg per revolution. The member average of C_k is the series of a setting.
- Liquid left: initial mass − captured mass.

## Start-up exclusion
The window is revolutions E+1 to 24. E is the smallest of 2, 4, 6, 8, 10, 12, 14 for which **both** fills at that spacing are "steady" or
"ceased" by the test below. The window therefore always has at least 10 revolutions, and is the same for both fills at one spacing.
If no E qualifies, there is no steady window at that spacing. Trying seven windows favours finding one; this is accepted and stated.

## Steadiness test (per setting and window, on the member-average series)
- **Ceased:** less than 1 captured particle per revolution per member, on average over the window.
- **Steady:** not ceased, and both hold:
  1. the liquid lost in the window is at most 5 % of the liquid at its start;
  2. the 95 % interval of the linear drift across the window (slope × window length / mean rate) lies inside ±30 %.
- **Not steady:** anything else. This includes a series too noisy to bound the drift.

## Rate and uncertainty
- Rate R = mean of C_k over the window.
- Successive revolutions may be correlated. r = lag-1 autocorrelation with the small-sample correction r1 + (1 + 3 r1)/n, limited to 0..0.8.
  Effective count n_e = n (1 − r)/(1 + r). Standard error SE_rev = sd/√n_e.
- SE_mem = sd of the member rates / √(members). The quoted SE is the larger of SE_rev and SE_mem.
- 95 % interval: Student t with max(n_e − 1, 2) degrees of freedom. For the drift, the least-squares slope error is inflated by
  √((1 + r)/(1 − r)) with r from the residuals of the line.
- Difference D = R27 − R19, with SEs added in quadrature and the smaller of the two degrees of freedom.

## Outcome
Per spacing, in its window:
- **persists:** at least one fill is steady, the other is steady or ceased, and the 95 % interval of D is above 0.
- **absent:** both fills are steady and the 95 % interval of D lies within ±10 % of the larger rate.
- **unresolved:** everything else, including no steady window, and both fills ceased.

The item outcome is persists or absent only if both spacings give it. Otherwise it is unresolved.

Spacing dependence: the ratio R(0.75 mm)/R(1 mm) per fill where both are steady. Two spacings cannot show convergence.

## Failures
- A stopped run is counted and reported. The CSV is written only at the end of a run, so a stopped run gives no curve.
- A setting with fewer than two complete members is unresolved. Members are not replaced.
- The mass balance must be exact (0 particles) in every completed run.

## Exploratory (no verdict)
Always reported, and the main result if there is no steady window:
- C_k against liquid left for both fills, and the rate of the 27 mm run at inventories the 19 mm run also passes through, if they overlap.
- Fit of liquid left from revolution 2 on, M(k) = M_inf + A·exp(−k/τ): does the loss level off at a remaining mass?
