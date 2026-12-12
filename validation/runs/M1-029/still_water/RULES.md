# M1-029 step 1, still water: rules fixed before any full run (R25/A12)

LLM-built (R25/A12 executor, Claude); no expert has reviewed it. Question: is the wall pressure of our dam-break scheme right, high or low in still water, where the answer is known,
and could that account for any of the 1.5-1.9 times excess at sensor 1 (M1-027)? A diagnosis: no scheme, default or metric changes.

## Premises, checked first

1. **Full-width column: true.** `validate` refuses a column only when it is wider than the tank, and `initial_state` fills it wall to wall. Seen in a smoke run of 0.01 s (c0 = 50): 193 200 fluid
   particles = 322 x 60 x 10, exit code 0.
2. **Area probe at several heights: true.** All 7 line and 7 area columns were written in that run.
3. **Base case starts from hydrostatic density without damping: true** (`hydrostatic_init` true, `damping_time_s` 0, `damping_end_s` 0).

Known from the smoke run when this was written: at t = 0 the probes read what `analyse.py` computes for the initial lattice (s1: 2889.46 line, 2889.43 area); after 0.01 s s1 read 2.6 Pa more. Nothing else was run.

## Runs

`make_cases.py`: `lobovsky_h300_limiter_delta_shift_pairnn_tc0` at 5 mm, tank and column 1.61 m wide, column 0.3 m high. Only column width, c0, start, end time, frames and probes differ from the base.

| case | c0, m/s | start | end, s | why this length |
| --- | --- | --- | --- | --- |
| c50_hyd, c80_hyd | 50, 80 | hydrostatic density | 1.0 | twice the time in which the dam-break runs reach and load the wall |
| c50_flat | 50 | rest density everywhere, no pressure | 2.0 | see below |
| c80_flat | 80 | same | 1.25 | same |

A flat start sets off the standing sound wave of the column (period 4H/c0 = 24 and 15 ms) with an amplitude of the whole ρgH. Linear estimate of its decay from the two density terms of the scheme
(Riemann u*: 0.556 c0 h; delta term: 0.1 c0 h; rate = sum x (π/2H)²/2): 3.4 and 5.4 per second. That leaves about 0.3 and 0.5 % of ρgH at the start of the window. It is an estimate, not a result.

## Window, probes, scales

- **Window: the last 0.25 s of each run**, 10 and 17 periods of the slowest vertical sound wave. Level = time mean in it. One window, not moved afterwards.
- **Probes** on x = 1.61 m, line and 4.2 mm area: s1-s4 (y = 3, 15, 30, 80 mm) and y = 120, 160, 200 mm. The highest is 100 mm below the surface.
- **Scale:** ρgH = 2934 Pa = 29.3 mb. **Local reference:** ρg(H - y), H = 0.3 m, ρ = 997; 2905 Pa (29.0 mb) at s1.
- **Reading error:** the probe applied to the exact linear pressure on the initial lattice, minus the local reference. It is -15.4 Pa (-0.5 %) at s1, both probes, and 0 at the other six.
  The raw ratio to the reference is reported beside the deviation from this expected reading. **The word is taken from the deviation from the expected reading.**

## Settled, level, oscillation

- **Settled** at a gauge: the means of the two halves of the window differ by at most 0.5 % of ρgH (14.7 Pa), and the largest excursion in the window after removing a straight line is at most 2 % of ρgH (58.7 Pa).
  Otherwise the word is **not settled** and no level is claimed, although the numbers are shown.
- **Level** (settled gauges): **right** if the deviation is at most 2 % of the local reference (criterion of M1-001, 58 Pa at s1, 20 Pa at 200 mm), else **high** or **low**.
- **Oscillation**, apart from the level: standard deviation and largest excursion after removing the straight line, and the main period. It has no pass mark beyond the one for settled.
- A run that stops early is reported as such and gets no level.

## Bias

- **A bias** at one c0: in at least one run, at least one gauge reads high, or low, on both its line and its area probe. Only one of the two probes off: reported as a probe effect, not as a bias.
- The hydrostatic and flat starts are judged and reported apart. Hydrostatic right alone shows only that the scheme holds rest. Flat settled and right shows that it also finds the level.

## Surface

From the frames (one z layer): mean over the 5 mm columns of the highest particle + 2.5 mm, at the end and at t = 0. The change is given as pressure (ρg x change). If it is more than 0.5 % of ρgH (1.5 mm),
the level is also stated against the changed height. The word stays with H. Fluid pressure per 20 mm band of height, all fluid and the 15 mm next to the wall, is shown as a check that does not use the probes.

## Which result supports which reading

| result | reading |
| --- | --- |
| right everywhere, both starts settled | No static bias in scheme or probe. M1-027's "reads too high in any flow" is not supported for a static load. Still open for moving flow (step 2) |
| hydrostatic right, flat not settled | The scheme holds rest; that it finds the level is not shown |
| high at s1 | Part of the excess may be static. Compared in two ways: as an absolute amount with 20-40 mb, and as a ratio with 1.5-1.9 |
| low at s1 | A static bias would make the excess larger, not explain it |
| off at s1 only, right higher up | Floor or corner effect. High or low everywhere in proportion to depth: gradient or density. Same amount at all heights: offset or surface |
| differs between c0 = 50 and 80 | Linked to compressibility or dissipation |

**Can it account for the excess?** At s1, the larger deviation of the two probes. Below 2 mb (a tenth of the smallest excess) and below 5 % (a tenth of 0.5): it accounts for **no relevant part**. From there: **a part**,
with the amount. At least 20 mb, or a ratio of at least 1.5: **it could account for it**.

## Only if there is a bias

One run each with `particle_shifting` 0, `wall_pressure_non_negative` false and `tensile_pressure_floor_pa` absent, everything else as the run that shows the bias (c0 = 50 and the hydrostatic start if several do).
An option moves the level if s1, or else the worst gauge, changes by more than 1 % of its local reference. Without a bias these are not run.

A correct still-water level does not clear the scheme for moving flow. The failed peak metric stays as it is. These rules are not changed after this commit; a departure is logged in NOTES.md.
