# M1-042: rules, fixed before any full run (R25/A22)

LLM-built (R25/A22 executor, Claude); no expert has reviewed it. Question: in the dam break (5 mm, c0 = 50 m/s) sensor 1 reads 1.5-1.9 times the measured median from 10 to 88 ms after arrival (M1-027).
In the steady jet the reading is too high because the particles sit sparser than the density they carry, while their pair forces push correctly (M1-041). How much of the dam-break excess is that error?

The accepted peak metric has failed and stays failed. Nothing here is a pass of any metric.

## Known when this was written

- All results of M1-021, M1-027 and M1-041. The committed sensor-1 histories of the three runs, so also their reading. No push or density near sensor 1 has been computed by anyone.
- Premise 1, first part: the nominal case with `frame_times_s` added, run to 0.05 s through the unmodified `../M1-041/dump`, has the same time step and gives the first 1468 rows of the raw M1-021 probe file byte for byte.
  The part up to 0.56 s is checked on the full run. If it differs, stop and report.
- Premise 3: from four smoke states (water column standing in the left corner, 5 to 30 ms) the pair sums of `corner.py` give the solver's accelerations to 1e-12 m/s2 of up to 14 m/s2.
  There reading and push agree to 0.3 %, density 0.999. The wall patch agrees to about 2 %. Its blurred edges (below) were introduced after the sharp ones gave 5-10 % on these states.
- Smoke: 1467 steps took 168 s on the shared card, 103 MB device memory. A full run should take about 31 minutes.

## Runs, at most four

The M1-021 cases `dp5_c50_nom`, then `p1e-6` and `m2e-5` (time step changed by +1e-6 and -2e-5). These are the members that did not stop, so they are a selection by the speed guard: 4 of the 7 members stopped.
Full state at 0.440, 0.441 ... 0.534 s. A run that stops here is counted as stopped and not replaced.

## Regions (d = distance from the side wall, y = height above the floor, full slab depth)

Sensor 1 is 4.2 mm wide, centred 3 mm above the floor, smaller than a particle. The line probe averages over 15 mm around it. So the main region is two spacings each way:

- **Main box:** 0 < d < 10 mm, 0 < y < 10 mm. Also 5 and 15 mm high, same 10 mm in d.
- **Reading** = mean carried pressure c0^2 (rho - rho0) of the fluid particles in the box, sign kept (as the probes do). An empty box reads 0.
- **Push** = stress normal to the side wall of the pressure part of all pair forces, volume mean over the same box. Pairs with floor and side-wall particles are included, with the solver's hydrostatic term in the wall pressure.
- **Wall patch** = pressure part of the fluid-wall pairs that cross the plane d = 0 between y = 0 and 10 mm, per area. Both edges are blurred by half a spacing. It is compared with the reading of the main box.
- **Corner pairs:** a pair between fluid and the wall particles behind the corner belongs to the wall its line crosses first. Near the corner line (half a spacing) the blur shares it between both walls.
- Every push is divided by its value on a full lattice at uniform pressure: 0.991, 0.996, 0.997 for the boxes, 0.934 for the patch (the corner takes the rest).
- Beside these: the line and area probe, the dissipation and viscous part, the stress along y, the density (kernel sum of particle volumes, floor and wall included; 1 = as full as the density says) and the empty part of the box.

## Time

Arrival: line probe above 500 Pa, as M1-021. Window 10-88 ms after arrival, side result 0-10 ms. Box values: one state per ms, trapezoid. Probe values: every step. Measured median M: the M1-027 curve, its arrival on ours, 46.0 mb in 10-88 ms.
All shares use window means, not means of ratios.

## Share, uncertainty, verdict

share = (reading - push) / (reading - M), main box, mean over the runs that cover the window. 1 = with the reading error removed the excess is gone. 0 = the push is as high as the reading.

Uncertainty = plain sum of four parts:

1. between runs: half the range of the members' shares;
2. between definitions: largest distance from the main share of the share by the 5 mm box, 15 mm box, wall patch, main box with the dissipation part added to the push, and the line and area probe
   (there the probe's level is lowered by the ratio push / reading of the main box);
3. frame sampling: half the difference between even and odd frames, largest of the runs;
4. alignment with the tests: half the difference between aligning on the earliest and the latest 2.5 % of the tests, largest of the runs.

| verdict | condition, s = share, u = uncertainty |
| --- | --- |
| the reading error explains at least half | s - u >= 0.5 |
| less than half | s + u < 0.5 |
| undecided | otherwise, or fewer than two runs cover the window |

It cannot be told (named reason) if the pair sums miss the solver's accelerations by more than 0.1 % of the largest one, or if the reading in the box is not above M. In 0-10 ms the share is reported without a verdict.

## Momentum balance

Two fixed boxes at the wall, 40 mm long, 10 and 40 mm high. Over the window: push on the wall = change of the momentum in the box + what the other faces (far, top, floor) pass by pair forces and by flow.
The flow through a face is the mean over a 10 mm band. This is compared with the force of the fluid-wall pairs (sharp edges, all parts). It tells whether the pushed or the read level is what the fluid's momentum calls for,
and where the difference is carried. It decides no verdict. What does not close is reported.

## Synthetic checks (`evaluate.py --check`)

Still water in the corner: reading and push = rho g depth within 0.5 %, density 1. Particles 10 % further apart: push falls with density squared. Disordered moving particles: face forces add up to the accelerations, left and right corner agree.
Made-up series with shares of 0.5 and either side give the right share and words.

These rules are not changed after this commit; a departure is logged in NOTES.md.
