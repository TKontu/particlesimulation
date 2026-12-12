# M1-033 rules: sharp-edged slot drain

LLM-built (R25/A16 executor), not expert-reviewed. Committed with the cases and the analysis before any full run.
Nothing here changes afterwards; departures are logged in NOTES.md.

## Question

Does the solver discharge the right flow through a sharp-edged orifice, and from how many particles across it?

## Geometry (`make_cases.py`, `cases/`)

A slot in a tank floor instead of a round or square hole: two-dimensional, z periodic and 10 spacings deep (the
neighbour search needs more than 9). Only then is 40 across within reach.

| | |
| --- | --- |
| slot width a | 20 mm, exactly 5, 10, 20 or 40 lattice columns; the area in Cd is this lattice width |
| tank | 5 a wide (a/W = 0.2), side walls, open top, filled to 12 a = 240 mm |
| floor | 12 mm thick at every spacing; below its top layer it is cut back at 45 degrees |
| sink plane | 40 mm below the floor's top face, 28 mm below its underside (7 spacings at 5 across) |
| release | slot open at t = 0, liquid at rest with hydrostatic density; no emitter, no open boundary |

The 45 degree back bevel (as on orifice plates) keeps the edge sharp: it is always one layer thick and the plate is the same body at every
spacing. The edge itself is blunt by about one spacing, which is the resolution effect under test. A plain floor of 3 layers would be
0.6 a thick at 5 across (a short tube) and 0.075 a at 40.

## Liquid and scheme

Water: 997 kg/m3, 0.89 mPa s. At heads of 10 a to 6 a the jet speed sqrt(2 g h) is 2.0 to 1.5 m/s, so Re = u a / nu is 4.4e4 to 3.4e4.

One scheme for all levels: `cases/dam_break/lobovsky_h300_limiter_delta_shift_pairnn_tc0.json` (dissipation limiter, density diffusion 0.1,
shifting 2, pair wall pressure without suction, no tension). Sound speed 28 m/s (at least 10 x the fall speed to the sink, 2.43 m/s).
FP32 pair arithmetic at every level, because FP64 is slow on this device; `drain_n10_f64` repeats 10 across in FP64 to show
what that changes. The dam-break case runs in FP64, so this is the one difference from it besides run controls.

Estimate of the numerical viscosity (LLM-built, order of magnitude only): the limited Riemann dissipation acts like an artificial viscosity
of about beta c0 h / 10 with beta c0 = 3 du and du about (u/a) h, so nu_num / (u a) is about 0.3 (h/a)^2, h = 1.5 spacings. That gives an
effective Reynolds number of about 40, 150, 600 and 2400 at 5, 10, 20 and 40 across. With full dissipation (M1-011) it would be below 10 at 5 across.

## Reference

Two-dimensional free-streamline theory for a slot in a flat wall across a channel (Kirchhoff; von Mises 1917): contraction
pi/(pi + 2) = 0.611 for a small slot, about 0.612 at a/W = 0.1 and 0.616 at 0.2 (this tank). Values recalled from the
standard tables, not re-read from the paper. The theory leaves out gravity in the jet, viscosity and surface tension.

Pass range of the item: 0.60 to 0.63.

## Cd

1. Head h(t) = (particles above the floor's top face) x particle volume / tank cross-section. This is the head that the mass in the tank
   exerts, independent of small density changes.
2. sqrt(h) falls linearly in time when Cd is constant. Least-squares line through sqrt(h)(t): slope -k sqrt(g/2), where the liquid in the
   tank sinks at V = k sqrt(2 g h). Cd is defined by Q = Cd a sqrt(2 (g + k^2 g) h + V^2) per unit depth: it corrects for the approach
   speed V and for the slowing of the falling column, which adds k^2 g to gravity. So Cd = (W/a) k / sqrt(1 + 2 k^2). The two
   corrections together lower Cd by about 1.5 %.
3. Fit window: from the first sample with h <= 10 a to the first with h < 6 a. The first 2 a of fall (about 0.16 s, some fifteen times a/u) is left
   out as start-up.

**Constant:** the window is split into four equal head bands, with a Cd fitted in each. Constant when (largest - smallest) / fitted Cd <= 5 %.

**Pass, per resolution:** the whole band was crossed, Cd in 0.60-0.63, constant, and the run is complete: every step taken,
ledger residual 0 particles at every step, no lost or non-finite particle.

**No Cd:** the run stopped early or failed an integrity check, or the head ended above 8 a. If it ended between 8 a and 6 a, Cd is
reported from the part that was covered, and the level fails.

**Answer to the question:** the coarsest level from which this and every finer level that ran passes. If only the finest passes, that is
stated as a single level, not as convergence.

## Emitter check

A 10 mm sheet emitted at 1 m/s, 100 mm above the floor of the empty tank, falls through the slot to the sink (10 and 20 across). Flow from
0.3 s to 1.3 s through three planes: 20 mm above the floor and at the floor (emitted particles minus the change in the number above the
plane), and the sink (drained particles). Pass: each within 1 % of the prescribed flow. One layer is 0.2 % of the window's flow at 10 across.
No solver code is needed for this.

## Cost

| across | spacing | liquid | wall | steps | memory, about | run time, about |
| --- | --- | --- | --- | --- | --- | --- |
| 5 | 4 mm | 15 000 | 4 620 | 12 321 | 0.1 GB | 0.0 h |
| 10 | 2 mm | 60 000 | 10 260 | 24 641 | 0.1 GB | 0.2 h |
| 20 | 1 mm | 240 000 | 24 600 | 49 281 | 0.3 GB | 1.3 h |
| 40 | 0.5 mm | 960 000 | 65 520 | 98 561 | 1.3 GB | 11.2 h |

Device: one RTX A2000 12 GB, shared with other leased runs, lease 4 GB. Speed from the smoke runs: 2.5e6 to 2.8e6 particle-steps/s in FP32
(shared device, not a clean measurement) and 0.9e6 in FP64, so `drain_n10_f64` takes about 0.6 h. Memory: 1.3 kB per particle, from the smoke run at 40.

40 across runs only if the speed measured at 20 across predicts at most 12 h. Otherwise it is not run and the need is reported.
Order: emitter check, then 5, 10, 10 in FP64, 20, 40.

## Smoke runs before this file (at most 2000 steps each)

Same cases, but with the tank 7 a wide. 5, 10, 20 and 40 across, FP64 at 10 and 20, emitter at 10. All finished with the ledger closed at every step and
no lost particle. The opt-in scheme was stable in the drain, and liquid reached the sink at 5 and 10 across. No Cd was
computed. They showed that 40 across would take about 21 h in that tank, so the tank was narrowed from 7 a to 5 a and the simulated time
cut from 0.9 to 0.6 s. A slot with Cd of about 0.53 or more still crosses the whole head band in that time.
