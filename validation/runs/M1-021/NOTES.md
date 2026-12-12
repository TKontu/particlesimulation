# M1-021: repeatability and resolution of the first impact (R25/A1)

All analysis here is LLM-built (R25/A1 executor, Claude); no expert has reviewed it. Metric and band are unchanged:
`validation/data/dam_break/README.md` (Lobovský et al. 2014, sensor 1 first peak, 2.5–97.5 % band 75.06–130.98 mb, 100 runs).
Scheme: `lobovsky_h300_limiter_delta_shift_pairnn_tc0`, f64, with the 4.2 mm area probe on s1. Nothing in the solver changed.

## Step 1: repeatability at 5 mm, c0 = 50 (written before step 2 was started)

Binary: release build of the clean base 062c64d (`code_revision` in the records), SHA-256 71b6e27f…
End time 0.56003 s, 16 428 steps, so the full peak window (arrival + 0.087 s) is covered unless a run stops.
dt = end_time_s / steps; every perturbed case keeps 16 428 steps, so the relative change of end_time_s is the relative change of dt.

| question | runs | result |
| --- | --- | --- |
| Exact repeats, RTX 3090 #0 | 3 | **identical**: probe CSVs byte-identical, no differing row in 16 429 |
| Exact repeats, RTX A2000 #4 | 3 | **identical** as above |
| RTX 3090 against RTX A2000, same case | 3 cases (nominal, dt ±1e-6) | **identical** CSVs, including the stop step of the stopped case |
| dt changed by ±1e-6, ±1e-5, ±2e-5 relative, 3090 #0 | 6 | all differ; CSV first differs (front_x_m) at row 30–153 (t = 1.0–5.2 ms), 0.44 s before impact |

- The CSV holds 7 significant digits. The records keep f64 probe maxima: between exact repeats these differ by up to
  2e-16 relative, while the maximum speed over the run is identical in every digit. The probe readout sums with
  floating-point atomics, whose order is free; no other f64 atomic sum is in the kernels this case uses. So the f64 probe
  maxima are not bit-identical, and the recorded solver state shows no difference.
- Spread from dt, 7 distinct dt (nominal + 6):

| sensor-1 peak, mb | min | mean | sd | max | complete windows only (n = 3): min / mean / max |
| --- | --- | --- | --- | --- | --- |
| line probe, raw | 1207 | 1343 | 77 | 1446 | 1299 / 1334 / 1364 |
| 4.2 mm area probe, raw | 1196 | 1304 | 98 | 1491 | 1196 / 1323 / 1491 |
| line, 1 ms mean | 1166 | 1280 | 64 | 1367 | 1237 / 1285 / 1328 |
| area, 1 ms mean | 1121 | 1239 | 89 | 1367 | 1160 / 1247 / 1367 |

  Arrival 0.4418–0.4433 s (n = 7). Front speed 1.623–1.644 √(gH) (n = 4: the runs whose tracked front reached the wall).
- **4 of the 7 stopped** on the speed guard (0.4472–0.4540 s, 4.5–11.2 ms after arrival). Their peaks cover only the
  recorded part of the window and are lower bounds. The stop does not follow the size or sign of the dt change (+1e-6 runs through, −1e-6 stops).

Reading: the solver is deterministic, across these two GPU models too, and the impact is sensitive to perturbations: a
1e-6 relative change of dt moves the peak and decides between a stop and a full run. The size of the change does not
matter visibly in 1e-6 to 2e-5. The M1-019 rerun differences (−20 % to +29 % over nine schemes) are therefore not device
noise for this scheme; the 2e-5 dt change there is enough to change a run's outcome. Code revision was not tested
separately. A peak or stop time from one run is one draw from a spread.

Step 2 ensemble size, set from this: with sd ≈ 77 mb (line), 4 to 7 members give a standard error of the mean of 29–38 mb,
enough to see a shift of about 110 mb (8 %) between two settings. The distance to the band top is about 1200 mb.

## Step 2: spacing and c0 (started after the step 1 commit f77bebb)

The same binary. Slab depth 50 mm at every spacing (10 / 15 / 20 layers), which is 3.3 / 5 / 6.7 kernel supports (2h = 3 dp), so
only spacing changes physically. Each ensemble is the nominal dt plus perturbed dt of ±1e-6, ±1e-5 and ±1.4e-5 relative (at 2.5 mm:
nominal, ±1e-6, +1e-5). `first_impact.png` shows every run; `summary.json` has every number; `histories/` has the gzipped
sensor-1 histories from 20 ms before arrival.

Sensor-1 first peak, mb: mean ± sd (min–max) over all runs of the ensemble. Stopped runs are included with the maximum they recorded.

| spacing, c0 | runs | stopped | line probe | 4.2 mm area probe | line, 1 ms mean |
| --- | --- | --- | --- | --- | --- |
| 5 mm, 50 m/s | 7 | 4 | 1343 ± 77 (1207–1446) | 1304 ± 98 (1196–1491) | 1280 ± 64 |
| 3.33 mm, 50 m/s | 7 | 3 | 1169 ± 95 (1047–1337) | 1307 ± 229 (1087–1746) | 1059 ± 74 |
| 2.5 mm, 50 m/s | 4 | 3 | 1218 ± 53 (1140–1254) | 1212 ± 85 (1087–1268) | 1055 ± 37 |
| 5 mm, 80 m/s | 7 | 0 | 1979 ± 299 (1689–2531) | 1986 ± 353 (1472–2491) | 1721 ± 262 |

Full-window runs only, line / area mean: 5 mm 1334 / 1323 (n = 3); 3.33 mm 1116 / 1281 (n = 4); 2.5 mm 1140 / 1268 (n = 1);
c0 = 80 1979 / 1986 (n = 7).

| spacing, c0 | front speed / √(gH), runs whose front reached the wall | arrival, s | line probe above half peak, ms (runs not stopped) | stops, s |
| --- | --- | --- | --- | --- |
| 5 mm, 50 | 1.623–1.644, mean 1.635 (n = 4) | 0.4418–0.4433 | 2.4–2.9 (n = 3) | 0.4472–0.4540 |
| 3.33 mm, 50 | 1.662–1.667, mean 1.664 (n = 4) | 0.4344–0.4360 | 2.2–2.9 (n = 4) | 0.4386–0.4395 |
| 2.5 mm, 50 | 1.685 (n = 1) | 0.4309–0.4317 | 1.5 (n = 1) | 0.4336–0.4340 |
| 5 mm, 80 | 1.605–1.614, mean 1.612 (n = 7) | 0.4450–0.4459 | 1.1–1.6 (n = 7) | none |

## Findings (LLM-built)

- **Conclusion: the peak is not converging towards the band at the affordable spacings.** No run of the 25 distinct cases is in or near
  it: the lowest peak with either probe is 1047 mb, 8 times the band top (131 mb).
- **Spacing.** The line peak falls by 13 % from 5 to 3.33 mm (174 mb, standard error of the difference 46 mb), then does not
  fall further at 2.5 mm (+49 ± 45 mb). The area probe shows no trend that its spread can resolve (1304, 1307, 1212 mb). So these
  runs show neither convergence to the band nor a converged value.
- **c0.** From 50 to 80 m/s at 5 mm both probes rise by a factor of about 1.5 (c0 ratio 1.6) and the line spread grows
  from 77 to 299 mb. For scale, the water-hammer pressure ρ c0 U with U the measured front speed is 1398 mb at 50 and 2206 mb at 80;
  the line means are 0.96 and 0.90 of it (0.82 and 0.85 at 3.33 and 2.5 mm). This fits an acoustic first-contact pulse set by c0.
  It is an agreement in size, not an isolated cause: c0 also changes dt and, through the guard, the stop speed.
- **Stops.** At c0 = 50, 10 of the 18 runs stopped within 12 ms of arrival (4/7, 3/7, 3/4). Refinement does not remove them. The guard
  is 0.1 c0, so it is 8 m/s at c0 = 80, where no run stopped, although 3 of 7 passed 5 m/s at some time. Zero stops
  at c0 = 80 is therefore not evidence of a calmer flow.
- **Front speed** rises with refinement, 1.635 → 1.664 → 1.685. It stays inside the band (1.40–1.72) but moves away from the
  reference 1.56 and towards the upper limit. The 2.5 mm value is one run.
- **Use of single runs.** With a spread of 4–8 % (c0 = 50, line) to 15 % (c0 = 80) and a stop that a 1e-6 dt change can
  switch, a scheme comparison needs an ensemble.

Proposal for the planner, not a decision: do not refine further to reach this band with the raw first peak. The next question is the
metric or the missing physics of first contact (the raw pulse scales with c0, and no air is modelled), which is the operator's call.

## Bounds and residuals

- Cost measured, RTX 3090, two runs in parallel: 3.33 mm (303 210 particles) 48 min per full run, 2.5 mm (682 800 particles, 1.11 GB)
  138 min. The 2.5 mm ensemble was reduced to 4 for this reason, and only one of them covers the full window.
- Resolving the sensor (2h ≲ 4 mm) needs dp ≲ 1.4 mm. That was not run, so "not converging" holds for 5 to 2.5 mm only.
- Stopped runs give lower bounds, so the ensemble means are lower bounds too, most of all at 2.5 mm.
- Equality between GPU models was shown at 5 mm, c0 = 50, for 3 cases. Two 3.33 mm members and the whole c0 = 80 ensemble ran on
  the A2000 and are combined with 3090 runs on that basis.
- Only one scheme was run. Sensitivity of the other schemes and the effect of the code revision are not tested.
- The binary is base 062c64d. Main moved during the runs (opt-in pooled lists, per-body loads); no run was repeated on the merged head.

## Run facts

- 32 finished runs: step 1, 9 on the 3090 and 5 on the A2000; step 2, 9 on the 3090 and 9 on the A2000. They cover 25 distinct cases.
- Leases: step 1 86393543cc (3090 #0), 69fc3e6a06 (A2000 #4); step 2 0d687b8ca9 (3090 #0), 1b1fa0fdab and bdc70a648e (A2000 #4).
- After the first five A2000 runs showed equality with the 3090, the other four A2000 dt runs were cancelled by this executor as
  redundant (one partly run, three just started). They are not scored and are not counted as stops.
- Full outputs (every CSV, record, log, exit code and the binary): `/work/particlesimulation/.agent-runs/R25/M1-021-runs/`, outside the repo.
- Reproduce: `make_cases.py`, `run_jobs.sh` under a gq lease, `analyse_all.sh <runs dir>`, `plot.py`.
