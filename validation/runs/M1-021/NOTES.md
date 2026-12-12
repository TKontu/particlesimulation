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
