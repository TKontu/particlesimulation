# M1-015 opt-in particle shifting, Lobovský H = 300 mm dam-break rerun (R22/A1): negative result

All analysis here is LLM-built (R22/A1 executor); no expert has reviewed it. Metric and tolerances:
`validation/data/dam_break/README.md` (LLM-built proposal, operator-accepted 2026-12-11; Lobovský et al. 2014
Tables 1-2). Comparison rules are those of `validation/runs/M1-012/compare.py`, copied unchanged into
`compare.py` here (only reporting added: shifting/guard options, end time reached, a whole-run pressure panel).

## What was added

- `wcsph.particle_shifting` = A (default 0 = off): Lind et al. 2012 shift dr = -A h |u| dt ∇C with the tensile
  term (1 + 0.2 (W/W(dp))⁴), free-surface treatment after Sun et al. 2017 on the kernel completeness Γ
  (Γ < 0.4: no shift; Γ < 0.9: normal component along -∇Γ removed), cap 0.05 dp per step. FP64 kernel
  `ps_particle_shift` + `ps_apply_shift` (kernels/wcsph.cu), run in `Solver::step` after the drift.
  No Taylor correction of ρ/u (residual).
- `wcsph.speed_guard_fraction` (default 0.1 = unchanged): the |u| guard, and the dam break's acoustic dt u_max.
- A run that stops writes its last state as `frames_<case>/at_stop/frame_t*.csv` (one z layer).

## Outcome per scheme (all c0 = 50 m/s, dp = 5 mm, limiter + δ = 0.1)

| case (cases/dam_break/) | shifting A | guard | ran to | front v/√gH (pass 1.40-1.72) | sensor 1 first peak (pass 75.06-130.98 mb) | sensor 3 |
| --- | --- | --- | --- | --- | --- | --- |
| `lobovsky_h300_limiter_delta` (M1-012, d6b75fe) | 0 | 0.1 c0 | 0.515 s (t* 2.94), step 15 100 | 1.520 pass | 476 mb fail | 239 mb fail |
| `lobovsky_h300_limiter_delta_shift` | 2 | 0.1 c0 | 0.519 s (t* 2.97), step 15 220 | **1.601 (+2.6 %) pass** | **1055 mb fail** (1 ms mean 941) | 224 mb fail |
| `lobovsky_h300_limiter_delta_g02` | 0 | 0.2 c0 | 0.514 s (t* 2.94), step 16 440 | 1.495 pass | 294 mb fail | 96 mb fail |
| `lobovsky_h300_limiter_delta_shift_g02` | 2 | 0.2 c0 | 0.629 s (t* 3.60), step 20 120 | 1.601 pass | 1311 mb fail | 150 mb fail |

**No scheme reaches the full 1.2 s window. Primary metric not met** (front passes, impact peak fails in all).
Numbers: `comparison.json`; plot:

![front, sensor 1 at impact, sensor 1 whole run](front_and_pressure.png)

## Diagnosis

- **The M1-012 guard stops are not a legitimate jet.** With the guard raised to 0.2 c0 (10 m/s) the
  no-shift run still stops 1 340 steps later at the same time: max |u| went from 4.65 m/s (t = 0.469 s) to
  10.3 m/s within about 0.05 s. The stop frames show the bulk run-up at 2.5-4 m/s; the fast particle is a single
  particle at the far wall (x = 1.599, y = 0.107) at -49 kPa, i.e. a wall-adjacent tensile/pressure blow-up.
  With shifting + 0.2 c0 the stop particle sits on the left wall (x = 0.0003 m, 8.6 m/s, +132 kPa, next to one at
  -117 kPa) at 0.63 s. These are local single-particle instabilities at walls, not a fast jet. **The 0.1 c0
  guard is right; its default stays.** The option remains for diagnosis (removal condition in wcsph.rs).
- **Shifting does not remove the instability.** It delays the stop only with the raised guard (20 120 vs
  16 440 steps); with the default guard it stops at the same time as without (15 220 vs 15 100). In the
  0.1 c0 run the fast particle is not in the saved z layer (max 2.7 m/s there), so its place is unknown (residual).
- **Shifting doubles the impact peak** (1055-1311 mb vs 294-476 mb) though the post-impact trace rings less
  (smoother 50-150 mb plateau, panel 3). The first-peak spike is a few samples wide at arrival: the shifted
  front arrives more compact (front 1.60 vs 1.50-1.52) and hits the gauge as a near water-hammer (ρ c0 u order).
- Likely next suspects (not tested): the wall model (dummy particles with mirrored velocity and hydrostatic
  pressure extrapolation; negative pressures at wall-adjacent particles with no tensile control), and c0/dp.

## Proposed scheme-default decision (for the operator; not recorded in docs/decisions)

> Proposal (LLM-built, R22/A1): keep `particle_shifting` (A = 2) and `speed_guard_fraction` opt-in with defaults
> 0 and 0.1. Do not change the default scheme. Limiter + δ = 0.1 (with or without shifting) gets the front speed
> within 3 % but no variant survives past t ≈ 0.52-0.63 s, and all fail the impact peak (shifting makes the
> peak worse). The stops are wall-adjacent single-particle blow-ups, not a guard artefact. Next item: wall
> treatment (negative-pressure clamp or Adami-style wall pressure / tensile control at walls) under limiter + δ,
> rerun this case; defer the M1-011 Torricelli rerun until a scheme reaches the full window.

## Run facts

- Device RTX A2000 12 GB, CUDA_DEVICE_ORDER=PCI_BUS_ID, FP64. Binary 14b025b (release). Leases: shift
  45553ec36f (GPU 4), shift_g02 7d4d58a048 (GPU 3), delta_g02 fa5dd413c2 (GPU 2), GPU gate 4fa15d8167 (GPU 4).
- Stopped runs write no record: probe CSVs, logs and frames are committed; compare.py reads them as `partial:`.
- Probe output: one row per step (≤ 38 400 rows, ~3.5 MB/run); frames one z layer (~7 200 rows).
- Command: `python3 compare.py partial:cases/dam_break/lobovsky_h300_limiter_delta.json:validation/runs/M1-012/lobovsky_h300_limiter_delta_probes.csv:d6b75fe partial:cases/dam_break/lobovsky_h300_limiter_delta_shift.json:lobovsky_h300_limiter_delta_shift_probes.csv:14b025b partial:cases/dam_break/lobovsky_h300_limiter_delta_g02.json:lobovsky_h300_limiter_delta_g02_probes.csv:14b025b partial:cases/dam_break/lobovsky_h300_limiter_delta_shift_g02.json:lobovsky_h300_limiter_delta_shift_g02_probes.csv:14b025b`

## Residuals

- No scheme reaches the 1.2 s window; impact metric fails. Shifting coefficient only A = 2 tried; no Taylor
  correction; thresholds Γ 0.4/0.9 fixed, not tuned. Stop-frame shows one z layer only.
- GPU time ~0.7 h wall (3 runs in parallel, ~25 min each), within the soft budget.
