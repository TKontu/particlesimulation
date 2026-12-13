# M1-051: rules, fixed before any run

LLM-built (R25/A32 executor), not expert-reviewed. A later change needs a dated note at the end.
Known when this was written: the results of M1-050 (no oil at the window at 4 mm; default scheme stopped at 0.097 s; opt-in scheme reached 1.9 m/s).
No flow is compared with the measured one.

## What is measured

- **Oil is thrown** in a run: at least **1 mL** (16 particles at 4 mm, 125 at 2 mm) is counted at the window, or is above the axis and more than two
  spacings from the disk surface in the last frame. Why 1 mL: over the 0.05 s at full speed it is 20 mL/s, about the smallest flow the
  uncertainty of M1-035 (14 mL/s) could tell from zero. Oil above the axis but nearer to the disk is "carried", not thrown.
- **Torque on the disk**: mean of the recorded torque about the axis from 0.10 s (full speed) to the end. A run that stops before 0.11 s gives the mean of its
  last 10 ms, marked as such.
- Also reported: fastest oil, oil above the axis, count at the window. A stopped run is a result. No speed limit or sound speed is changed.

## Drag with a known answer

The oil passes the disk in 14 ms (wetted arc 116 mm at 8.4 m/s). Friction reaches sqrt(nu t) = 1.3 mm into the oil in that time: 0.3 spacings at 4 mm, 0.6 at 2 mm.
The test is the same start-up in a closed ring: `couette` case, inner cylinder of the disk's radius (80.5 mm) set to 104.7 rad/s at t = 0, same oil, sound speed,
viscous form and wall rule as the splash case; gap 8 spacings, at least 12 mm. The exact answer is the laminar start-up solved on a fine radial grid.

- **D = (angular impulse from the cylinder to the oil over the first 14 ms) / (exact value).**
- **Right: 0.75 to 1.25.** Below: the disk slips. Above: the oil is dragged too hard. The 25 % is our choice: the thrown volume can be no better than the drag.
- Settings: all of the 4 mm runs, at 4 and 2 mm. Opt-in and default also at 1.5, 1 and 0.5 mm.
- The steady Couette case cannot hold fewer than 6 particles across (its sampling rule). The committed case with 6 across runs for both schemes as a
  second check; torque and profile error are reported, without a role in the verdict.

## Runs of the splash case

- 4 mm, 0.15 s, 11 runs. From the opt-in side: opt-in; without limiter; without density diffusion; without shifting; without the wall pressure floor;
  without the tensile floor; in FP64; with `wall_density_prescribed_velocity`. From the default side: default; with the limiter; with the tensile floor.
- 2 mm, 0.3 s, one run with the opt-in scheme. Another setting replaces it only if it ran to the end at 4 mm and threw oil there, and its D at 2 mm is right
  while that of the opt-in scheme is not.
- Device time of all runs together: at most 4 h. If less than needed is left, the 2 mm run is shortened, but not below 0.2 s.

## The answer

S = a single change from the opt-in scheme makes the 4 mm run throw oil, the run reaches its end, and its D at 4 mm is right.
X = the 2 mm run throws oil with the scheme that does not at 4 mm.

| S | X | answer |
| --- | --- | --- |
| yes | no | the named setting |
| no | yes | spacing |
| yes | yes | both |
| no | no | cannot be told |

Added to it, whatever the row: a setting that throws oil with D above 1.25 is named as "throws by excess drag", and is no fix. If D of the opt-in scheme is
outside the band at 2 mm too, spacing is not shown to be enough.

## Proposal for M1-035

**Start** only if the 2 mm run counts at least 1 mL at the window and D of its scheme is right at 2 and 1.5 mm. Otherwise **do not start**, and name what must come first.

## Notes added later

- 2026-12-13, after the 4 mm splash runs and the 4 mm ring runs, before the 2 mm splash run. No rule above is changed.
  - **Order.** The FP64 runs on the shared card are slower than planned. To stay within 4 h the 2 mm splash run goes before the ring runs at 1 and 0.5 mm.
    These follow in the order opt-in 1 mm, default 1 mm, opt-in 0.5 mm, default 0.5 mm as far as the time goes; what is left out is listed as not run.
  - **Choice for the 2 mm run by the rule above:** the opt-in scheme, 0.3 s. The only other setting that ran to its end and threw oil (default with tensile
    floor) drags 38 times too hard in the ring at 4 mm, so it cannot replace it unless its D at 2 mm is right; that result is checked before the start.
  - **A prediction, an extra check without a role in the verdict.** With the limiter the oil at 4 mm ends 6.8 mm (1.7 spacings) from the disk, with nothing in between. `wall_push.py`
    gives a cause: for a sliding wall the limited term acts only on approaching pairs, so it also pushes the oil away from the wall. The push is fixed in spacings.
    At 2 mm the nearest oil should then end 1.5 to 2 spacings (3 to 4 mm) from the disk. Nearer than 1 spacing would refute this.
- 2026-12-13, after all runs: the ring at 0.5 mm was not finished (opt-in) and not started (default), for lack of device time. No rule is changed.
