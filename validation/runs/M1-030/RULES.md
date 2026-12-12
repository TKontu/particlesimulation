# M1-030: rules, fixed before any full run (R25/A13)

LLM-built (R25/A13 executor, Claude); no expert has reviewed it. Question: is the wall pressure of `lobovsky_h300_limiter_delta_shift_pairnn_tc0` right, high or low
under a steady jet of known speed, and could that explain the 1.5-1.9 times excess over a measured median of 46 mb (M1-027, 10-88 ms)?

## Runs

`make_cases.py`: a block 1.2 m long at 2.8 m/s, front 20 mm ahead of the wall x = 1.61 m, gravity 1e-6 m/s2, slab 50 mm deep. Six runs, one each:
floor jet (50 mm thick, on the floor) and free jet (100 mm thick, 2.4 m from floor and ceiling), at 5 mm with c0 = 50 and 80 m/s and at 2.5 mm with c0 = 50 m/s.

Known when this was written: smoke runs of 0.02 s only.

- At c0 = 50 all four runs stopped at 7 ms on the 0.1 c0 guard: the side jets of the first impact reach 5.1-6.0 m/s. So the guard is 0.2 c0 there, and `cfl` is scaled by
  1.2 / 1.1 to keep the time step. The guard fraction enters only the stop and the time step, so no step changes. With it all six pass 0.02 s; fastest particle 7.3 m/s.
- Block 1.2 m instead of about 1 m, for a longer window. Walls 2.4 m away, so that even the splash tip (7.3 m/s) does not reach them before 0.30 s.
- Floor jet: the floor brakes the lowest fluid along the whole block, also far from the wall; the mean speed falls to 2.59 m/s in 20 ms. So the incoming speed is not uniform over the thickness.
- The first impact leaves strongly negative pressure (down to about -1800 mb as a mean) in the fluid that was near the wall. It must have left before the window starts.

## Steady window

- **0.15-0.30 s** (impact at 7 ms). The fluid arriving then started 0.4-0.8 m from the wall. At 0.15 s, four jet widths of 100 mm have passed since the impact. At 0.30 s the tail is
  still about 0.38 m away. The window is not moved afterwards.
- **Steady** if all hold; otherwise the run gets **no level**:
  1. the record reaches 0.30 s and the tail is at least 350 mm from the wall then;
  2. the core speed of the incoming block varies by at most 1 % over its frames;
  3. each of the three 50 ms means of the main probe is within 5 % of the stagnation pressure of the window mean, and the same for the wall force (5 % of its reference).
- Other probes need 1, 2 and their own 3.

## References

- **Speed u:** median speed of the fluid 250-350 mm ahead of the wall (the core of the jet), mean over the frames from 0.05 to 0.20 s, which is the fluid that arrives in the window.
  In the ideal jet the pressure there is at most 0.7 % of stagnation. Mean pressure of that fluid: reported, with the excess against total head as a sensitivity.
- **Stagnation pressure** 0.5 rho u^2, rho = 997 kg/m3 (39 mb at 2.8 m/s).
- **Off-centre:** free-streamline theory of a planar jet on a normal plate, derived and checked in `ideal.py` (force = rho u^2 H, strain rate pi/4 u/H). The floor jet is its upper half.
- **Force per width:** sum of gauges every 10 mm up to 0.4 m from the axis, against the measured momentum flux rho <u^2> b of the same fluid (equal to rho u^2 b for a uniform jet) times the share
  the ideal jet has within 0.4 m.
- **Probe reading error:** the gauge applied to the ideal field on the particle lattice. It is at most 0.2 % of stagnation here. It is reported apart and removed: the excess is
  measured mean / stagnation minus the ideal value as the gauge reads it.

## Probes

Main probe: s1 (floor), c (free), line gauge. Beside it: s2-s4, u3, u15, u30, u80, d15, d30, d80, and the 4.2 mm area probe at s1 and c. Empty samples count as zero, share reported.

## Level

- Level = window mean. Uncertainty = half the range of the three 50 ms means. One run each, so no run-to-run spread.
- **right:** excess with its uncertainty inside +-0.10 of stagnation. **high / low:** wholly outside. **undecided:** across the limit.
- Scale: 0.10 is about 4 mb, a fifth of the smallest excess to be explained (0.5).

## Oscillation

Kept apart: standard deviation and 5-95 % range in the window, raw, and the standard deviation of the 5 ms running mean. It never changes the word for the level.

## Which result supports which reading

| result | reading |
| --- | --- |
| free and floor right | the scheme's wall pressure under steady flow does not explain the excess; look at the incoming flow and the transient |
| free high by e | the wall pressure reads high by itself; e against 0.5-0.9 is the share it could account for |
| free right, floor high or low | an effect of floor or corner. A low floor level with a braked lowest layer is lost head, not a pressure reading error; the force separates them |
| off at 5 mm, right at 2.5 mm | too few particles across the jet |
| the same error at 5 and 2.5 mm | a bias that this refinement does not remove |
| c0 = 50 and 80 differ by more than both uncertainties and 0.05 | depends on the sound speed |
| low | the opposite sign; it cannot account for the excess |
| no level | no statement; it does not count as right |

The first impact is shown, not judged. The failed peak metric is unchanged. If a bias shows, no option is tested here; the next test is proposed in NOTES.md.
These rules are not changed after this commit; a departure is logged in NOTES.md.
