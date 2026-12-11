# M1-016 opt-in wall pressure treatment, Lobovský H = 300 mm dam-break rerun (R23/A1): negative result

All analysis here is LLM-built (R23/A1 executor); no expert has reviewed it. Metric and tolerances:
`validation/data/dam_break/README.md` (LLM-built proposal, operator-accepted 2026-12-11; Lobovský et al. 2014
Tables 1-2). `compare.py` is the M1-015 copy with the rules unchanged (only the wall options added to the report).

## What was added (defaults off: earlier cases unchanged)

- `wcsph.wall_pressure` = `pair` (default) | `adami`. `adami`: per wall particle pressure after Adami, Hu & Adams
  2012 eq. 27 (generalised wall boundary; the same Shepard extrapolation SPHinXsys and DualSPHysics mDBC use):
  p_w = (Σ p_f W + (g − a_w)·Σ ρ_f (r_w − r_f) W) / Σ W, ρ_w = ρ0 + p_w/c0². Kernel `ps_wall_pressure`
  (kernels/wcsph.cu, FP64), run in `Solver::step` before the rates; host oracle `adami_wall_pressure`.
- `wcsph.wall_pressure_non_negative` (default false): wall pressure floored at 0 (no wall suction / tensile
  control at walls), the DualSPHysics mDBC rule that boundary density stays ≥ ρ0 (English et al. 2022). Applies to
  both modes (`pair_wall_pressure` oracle).
- Stop diagnosis: a stopped run writes `at_stop/stop_box_t*.csv`: the fastest fluid particle over **all z
  layers** and every fluid particle within ±12 dp in x and y of it (all z, ≤ ~6 000 rows); the summary line is
  in the log. Caveat: the guard reads back every 20 steps, so the stop state is up to 19 steps after the first
  exceedance; the fastest particle in it is the same one only when its |u| is still above 0.1 c0 (true for
  `adami_nn`, `shift_adami_nn`; not for the others, whose fastest particle at the snapshot is 3.3-4.7 m/s).

## Outcome per scheme (c0 = 50 m/s, dp = 5 mm, limiter + δ = 0.1, guard 0.1 c0; binary 3e84b76 release)

| case (cases/dam_break/) | shift A | wall p | ≥ 0 | ran to | front v/√gH (1.40-1.72) | sensor 1 first peak (75.06-130.98 mb) | sensor 3 | fastest particle at stop |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `…_delta` (M1-012, ref) | 0 | pair | no | 0.515 s | 1.520 pass | 476 fail | 239 | far wall (M1-015) |
| `…_delta_shift` (M1-015, ref) | 2 | pair | no | 0.519 s | 1.601 pass | 1055 fail | 224 | unknown (M1-015) |
| `…_delta_adami` | 0 | adami | no | **0.327 s** | 1.511 pass | none (stopped before impact) | – | front tip on floor x 1.19, y 0.024, −13 kPa |
| `…_delta_adami_nn` | 0 | adami | yes | 0.505 s | 1.571 pass | 816 fail | 83 | far-wall run-up x 1.591, y 0.12, 5.1 m/s up, +83 kPa |
| `…_delta_pairnn` | 0 | pair | yes | 0.449 s | 1.550 pass | none (< 5 mb arrival before stop) | – | far-wall corner x 1.581, y 0.010 |
| `…_delta_shift_adami` | 2 | adami | no | 0.396 s | 1.538 pass | none | – | front tip on floor x 1.42, y 0.017, −9 kPa |
| `…_delta_shift_adami_nn` | 2 | adami | yes | 0.449 s | 1.628 pass | 1034 fail | – | far-wall corner x 1.6025, y 0.018, 5.9 m/s, −51 kPa |
| `…_delta_shift_pairnn` | 2 | pair | yes | **0.740 s** (longest so far) | 1.625 pass | 1080 fail | 193 | bulk run-up sheet x 1.53, y 0.29 (7.7 cm from any wall), −107 kPa |

**No scheme reaches the 1.2 s window; primary metric not met** (front passes in all, impact peak fails in all
that reach impact). Numbers: `comparison.json`; plot `front_and_pressure.png`; command in `cmd.txt`.

## Diagnosis (LLM-built)

- **Adami wall pressure without a floor is worse** (stops at 0.33/0.40 s, before impact). The stop particle is at
  the thin advancing front on the floor at −9 to −13 kPa: the Shepard mean over a thin, partly empty front
  sheet gives the floor walls strong negative pressure (suction), which pulls front particles. Adami's model
  assumes a filled kernel; with the free surface on the wall it needs tensile control.
- **The non-negative floor removes the early floor suction**, but stops move to the far-wall impact corner
  (0.45-0.50 s) unless shifting is also on. With shifting + pair + floor the run reaches 0.74 s and the stop
  particle is no longer wall-adjacent: it is in the falling run-up sheet in the bulk at −107 kPa. So in that
  variant the wall-adjacent blow-up is removed and the next failure is a **bulk tensile instability** in the
  post-impact sheet (no tensile control for fluid-fluid pairs).
- The impact peak is unchanged in character (816-1080 mb vs 75-131): the wall treatment does not touch the
  impact overshoot; it is a front/compressibility (c0 = 50 m/s, ρ c0 u water hammer) problem, not a wall one.

## Proposed scheme-default decision (for the operator; not recorded in docs/decisions)

> Proposal (LLM-built, R23/A1): keep `wall_pressure` = `pair` and `wall_pressure_non_negative` = false as defaults.
> Do not adopt Adami wall pressure without tensile control (it stops earlier). Wall pressure floored at 0 with
> shifting A = 2 (pair mode) is the most stable variant (0.74 s vs 0.52 s) but still fails the window and the
> impact peak, so no scheme default changes. Next item: bulk tensile control (e.g. negative-pressure handling /
> tensile correction for fluid pairs, or a higher c0 such as 80 m/s with this treatment) and the impact-peak
> overshoot; keep the M1-011 Torricelli rerun deferred.

## Run facts

- Device RTX A2000 12 GB ×2 (GPUs 3, 4), CUDA_DEVICE_ORDER=PCI_BUS_ID, FP64, 3 runs per GPU in parallel,
  ~20 min each. Leases: adami 67e87b3343, adami_nn 18b71cc0c3, pairnn 7e00e101f6, shift_adami 88571595d0,
  shift_adami_nn 425c1e843e, shift_pairnn 0ffc60ca5f; GPU gate f346d63175 (GPU 4).
- Stopped runs write no record; probe CSVs (one row per step), logs, frames (one z layer) and stop boxes are committed.

## Residuals

- No scheme reaches 1.2 s; impact metric fails. Only the floor at 0 was tried (no partial tensile clamp, no
  mDBC normal-projection ghost nodes). Stop box is up to 19 steps late (guard interval 20).
