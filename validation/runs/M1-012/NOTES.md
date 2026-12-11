# M1-012 dam break, Lobovský H = 300 mm, quasi-2-D: partial result (R18/A1)

All analysis here is LLM-built (R18/A1 executor). No expert has reviewed it. The metric and tolerances come from
`validation/data/dam_break/README.md`: an LLM-built proposal that the operator accepted on 2026-12-11. The
references are Lobovský et al. 2014, Table 1 (front speed) and Table 2 (sensor 1 and 3 first impact peak,
2.5-97.5 % band of 100 repetitions). The comparison rules were fixed in `compare.py` before any full run was read.

## Outcome per scheme choice

The case is a 2-D x-y slab: 10 periodic z layers, dp = 5 mm, 72 000 fluid particles and 26 880 wall particles,
gate removed instantly. Probes were sampled every step: 29.3 kHz at c0 = 50 m/s and 46.9 kHz at c0 = 80 m/s,
both at or above the experiment's 20 kHz.

| run (case in cases/dam_break/) | scheme | ran to | front v/√gH (pass 1.40-1.72) | sensor 1 first peak (pass 75.06-130.98 mb) | sensor 3 (39.79-49.62 mb) |
| --- | --- | --- | --- | --- | --- |
| `lobovsky_h300` (record) | baseline: full Riemann dissipation β = 1, c0 = 50 | 1.2 s (t* 6.9), complete | **0.29, fail** (front never reaches the far wall) | no impact | no impact |
| `lobovsky_h300_limiter` | + low-dissipation limiter | stopped 0.445 s (t* 2.54), \|u\| > 0.1 c0 at step 13 040 | 1.49 (window cut before the wall; not a full metric) | none (stopped before impact) | none |
| `lobovsky_h300_limiter_c80` | limiter, c0 = 80 | stopped 0.273 s (t* 1.56), step 12 820 | 1.39 (short window) | none | none |
| `lobovsky_h300_limiter_delta` | limiter + δ-SPH density diffusion δ = 0.1, c0 = 50 | stopped 0.515 s (t* 2.94), step 15 100, during run-up | **1.520 (−2.6 %), pass**, full window t* 1.00-2.67 up to the far wall | **476 mb raw, 354 mb with a 1 ms mean: fail (~5x)**; arrival t* 2.65 | 239 mb: fail |
| `lobovsky_h300_limiter_delta_c80` | limiter + δ = 0.1, c0 = 80 | stopped 0.41 s (t* 2.33), step 19 140 | 1.53 (short window) | none | none |

`comparison.json` holds all the numbers, produced by `compare.py` (its command is below). Runs that stopped write
no record: their probe CSVs and logs are committed, and compare.py reads them as `partial:` inputs.

![front x/H and sensor 1 pressure against t*](front_and_pressure.png)

Primary metric: **not met.** The front speed passes only with limiter + δ. That run stopped soon after impact,
and its sensor 1 first peak is about 5x the measured band.

## Diagnosis

- **Baseline (β = 1) is over-damped.** The liquid slumps like a very viscous fluid: max |u| is 0.96 m/s at 0.4 s
  (frame CSV) and the front reaches only 1.27 m by 1.2 s. In the experiment the front reaches the far wall at
  t* ≈ 2.6. The full acoustic Riemann dissipation acts like an artificial viscosity of order c0·h. At c0 = 50 m/s
  and h = 7.5 mm that is about 10⁻² to 10⁻¹ m²/s, against 10⁻⁶ for water, so Re = U·H/ν is O(10).
- **M1-011 question.** The dam break supports M1-011's diagnosis (validation/runs/M1-011/NOTES.md). Under the
  default scheme the numerical dissipation dominates the flow, and here that slows the front to about 19 % of
  the measured speed. With the limiter the inertial front speed comes back (1.49-1.53, against 1.56). So the
  orifice Cd ≈ 0.10 is very likely the same numerical viscosity, not physics. A Torricelli rerun needs a
  scheme that stays stable with the limiter.
- **The limiter alone is unstable.** It stopped at about 13 000 steps at both c0 = 50 and 80, so the failure
  depends on step count, not on the speed reached. At c0 = 80 the stop came before any impact. This is the same
  bulk lattice instability as M1-001/M1-011.
- **Density diffusion (δ = 0.1) delays but does not remove it.** The runs lasted 15 100 steps at c0 = 50 and
  19 140 at c0 = 80, against about 13 000 without δ. At c0 = 50 the run got through the impact and stopped on
  the 0.1 c0 = 5 m/s guard during the run-up, which may be a legitimate jet speed. At c0 = 80 it stopped at
  0.41 s, before the impact, so it is still unstable.
- **The impact peak is acoustic.** The sensor 1 trace rings between about −170 and +480 mb for about 50 ms after
  arrival, at the weakly compressible c0 (the water-hammer scale is ρ·c0·u). After that it settles at 50-140 mb,
  which is inside or near the band. A raw first peak at 5 mm with c0 = 50 is not comparable with a 20 kHz
  transducer in real water. The fixed rule (raw maximum within t* + 0.5 of arrival) gates it as a fail. A
  filtered-peak rule would be a change to the accepted metric, so it is not adopted here.

## Proposed scheme decision (for the planner and operator; not recorded in docs/decisions)

> Proposal (LLM-built, R18/A1): keep `riemann_dissipation_limiter` and `density_diffusion_delta` opt-in. Do not
> change the default scheme yet. β = 1 is shown to be wrong for free-surface flow (front speed 0.29 against
> 1.56). Limiter + δ = 0.1 gets the front speed within 3 %. It is not stable beyond about 15-19 k steps,
> though, and it does not pass the impact metric. The next item should add particle shifting (Lind et al.
> 2012 / δ+-SPH, opt-in). Then rerun limiter + δ + shifting on this case and on the M1-011 Torricelli cases.
> Switch the default only if both pass, through a decision record.

Particle shifting, the third option named in the item, was **not tried**. It needs a new kernel (concentration
gradient and free-surface treatment) and its own runs, which did not fit the ~3 h GPU bound of this
assignment. It is a residual.

## Flags

- `wcsph.density_diffusion_delta` (new, default 0, so existing records are unchanged; the GPU gate passes).
  Removal condition: a recorded scheme decision either makes δ-SPH the default (option removed) or drops it.
- The `dam_break` case block is case-specific until the general case schema (M1-013) replaces it.

## Run facts

- Device: RTX A2000 12 GB, GPU 2 (CUDA_DEVICE_ORDER=PCI_BUS_ID), FP64. Leases: smoke ef2c5dbdad,
  baseline+limiter fc1aa6546c, limiter c80 7adafc8c59, limiter+δ bef114064b, limiter+δ c80 2c46082b70, GPU gate
  99c3a81a99 (GPU 3). Total GPU time about 1.6 h.
- Binaries: baseline and limiter at bb3885d. Limiter c80 at e58751e. Limiter+δ at d6b75fe. Limiter+δ c80 at
  18ece1a. Each δ-free case and kernel path is identical across these revisions: δ = 0 skips the new term.
- Baseline wall time 1551 s for 35 200 steps (about 4.6 M particle-steps/s at 72 k fluid).
- Probe output bound: one CSV row of 6 numbers per step (about 100 B), about 3.5 MB at 35 k steps. Frames hold
  one z layer only (7 200 rows).
- Comparison command:
  `python3 compare.py lobovsky_h300.json partial:cases/dam_break/lobovsky_h300_limiter.json:lobovsky_h300_limiter_probes.csv:bb3885d partial:cases/dam_break/lobovsky_h300_limiter_c80.json:lobovsky_h300_limiter_c80_probes.csv:e58751e partial:cases/dam_break/lobovsky_h300_limiter_delta.json:lobovsky_h300_limiter_delta_probes.csv:d6b75fe partial:cases/dam_break/lobovsky_h300_limiter_delta_c80.json:lobovsky_h300_limiter_delta_c80_probes.csv:18ece1a`

## Residuals

- Particle shifting not tried (above). No scheme stays stable through the whole 1.2 s run with low dissipation.
- The impact-peak metric fails. Whether to compare a filtered peak, or to raise c0 or resolution, is the
  operator's call on the metric. A convergence study (dp = 2.5 mm) was not run.
- The guard |u| ≤ 0.1 c0 may be stopping legitimate run-up jets (limiter+δ at c0 = 50). Raising c0 instead
  showed the instability earlier.
- Instant gate removal (known bias: it makes the simulated front early compared with the experiment).
  Quasi-2-D slab, with no side-wall friction from the 150 mm tank width.
- Wall gauges are a Shepard mean over the fluid side only, within 2h = 15 mm. Sensor 1 sits at y = 3 mm, below one
  particle spacing.
