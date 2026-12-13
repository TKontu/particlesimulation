# M1-056: rules, fixed before any run

LLM-built (R25/A34 executor), not expert-reviewed. A later change needs a dated note at the end.
Known when this was written: the results of M1-051, and [wall_push.json](wall_push.json) (pair formulas only, no run). No flow is compared with the measured one.

## The rule under test

`wall_dissipation_normal_only`, off by default. For a wall pair the dissipation part of the Riemann pressure uses du = ((u_i - u_ghost).n)(n.e) instead of
(u_i - u_ghost).e; n is the wall particle's normal into the oil, e points from the oil to the wall particle. This is the form the planner proposed, kept as it is.

- **Flat wall:** sliding gives exactly no push and no Riemann drag. Motion along the normal gives the same force as today.
- **Curved wall, a known error:** oil that turns with the disk sees a small approach. At half a spacing that is a push of 29 m/s2 at 4 mm and 14 at 2 mm, where turning with
  the rim needs 883 m/s2. Today's rule gives 0 there, but 9800 for oil at rest. We accept it: 3 % at most, and it halves with the spacing.
- **Normals at edges:** a wall particle takes the normal of the nearest face of its body; faces equally near share it. Housing particles beside an edge or corner point along the
  diagonal to the oil. A box face on the housing wall does not count. The number of particles concerned is reported. For the turning disk it makes no difference: both of its
  normals are at right angles to the motion.
- **Only with the limiter.** Without it a sliding wall does not push, and the option would hide that the oil itself is far too viscous.

## What is measured

- **Drag D**, as in M1-051: impulse from the cylinder to the oil in the first 14 ms over the exact value, closed ring. **Right: 0.75 to 1.25.**
- **The gap is closed** in a splash run if in each of the last two frames (a) the nearest oil outside the disk is within 1.0 spacing of its surface, and (b) the oil within 1.0
  spacing is at least 25 % of what it was in the first frame. A single particle is no contact; a disk at speed may lose oil on its lee side, hence not more than a quarter.
- **Oil is thrown**, as in M1-051: at least 1 mL counted at the window, or above the axis and more than two spacings from the disk in the last frame.
- **Oil reaches the window:** at least 1 mL counted there. A smaller count is reported as a number and is a "no".
- **Oil in the walls:** in every frame the oil inside the disk, inside the tank, and outside the housing's oil space, and the deepest one. More than half a spacing deep is called a
  leak and is named next to the result. Oil inside the disk does not count for the gap.
- **Still works without sliding:**
  - Splash case with the disk at rest, 4 mm, 0.15 s: over the second half the vertical force on all walls is within 2 % of the oil's weight, no leak, and the fastest oil is
    at most 1.25 times that of the same run without the option, or below 0.01 sqrt(g H) = 8.6 mm/s.
  - Committed Couette case with the opt-in scheme: torque and profile within its 3 %. If the run without the option misses that too, the option passes if its error is no more
    than 1 percentage point larger.
- **Option off:** 4 mm splash and 4 mm ring with the opt-in scheme repeat the M1-051 records in every field that is not a time, a path, a revision or a memory size.

## Runs

Opt-in scheme of M1-051 everywhere, one run each. "New" = plus the option. The M1-051 runs are the comparison.

1. Option off: splash 4 mm, ring 4 mm.
2. Ring, new: 4, 2 and 1.5 mm. 1.5 mm is an addition to the assignment, about 3 minutes: the M1-051 condition for starting M1-035 asks for it.
3. Disk at rest, 4 mm: without and with the option. Couette, committed case: without and with the option.
4. Splash, new, 4 mm, 0.15 s.
5. Splash, new, 2 mm, 0.3 s, **only if run 4 reaches its end and its gap is closed.** Otherwise say what is in the way and stop.

At most 4 h of device time. A stopped run is a result. No speed limit, sound speed or other setting is changed.

## Predictions, from the pair formulas

The layer model in `wall_push.py` (flat layers that only slide) gives 4.75, 3.09 and 2.60 for today's rule at 4, 2 and 1.5 mm; M1-051 measured 5.03, 3.07 and 2.54. For the new rule:

| spacing | D, new rule | the same without dissipation between oil layers |
| --- | --- | --- |
| 4 mm | 0.46 | 0.45 |
| 2 mm | 0.79 | 0.75 |
| 1.5 mm | 0.94 | 0.86 |

- **At 4 mm the drag should come out too low (0.4 to 0.55), not right.** Friction reaches 0.3 spacings into the oil, and the first layer sits at half a spacing. 0.45 is the best any
  wall rule without numerical drag can give there. At 2 mm expect 0.7 to 0.9, at 1.5 mm 0.85 to 1.05. Results outside these ranges refute the layer model.
- If D is outside the band, the model says which is next: the spacing if the two columns agree, the limiter between oil particles if the first is above 1.25 and the second is not.

## The answer

| question | yes if |
| --- | --- |
| Does the gap close? | the rule above, at 4 mm, and at 2 mm if run |
| Is the drag right? | D in the band, per spacing |
| Does oil reach the window? | at least 1 mL counted, per spacing |

**Proposal for M1-035: start** only if at 2 mm at least 1 mL is counted at the window, D is right at 2 and 1.5 mm (both as in M1-051) and no run has a leak. Otherwise do not start, and name what comes first.

## Notes added later

- 2026-12-13, after all runs. No rule above is changed. **The gap rule was too easy at 2 mm:** it compares with the first frame, and the starting lattice fills only 32 % of the
  first layer on the disk there (44 % at 4 mm). The notes therefore also give the share of a full first layer. `summary.json` lists this and two other figures under
  `added_after_the_runs`; they have no role in the verdict.
