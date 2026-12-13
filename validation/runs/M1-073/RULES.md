# M1-073: rules, fixed before the runs

LLM-built (R26/A2 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
Question: does the 2 mm splash case reach 0.30 s with enough oil on the disk when (a) the wall's ghost velocity is the linear no-slip extrapolation through the true surface, and (b) suction is cut at a physical cavitation pressure?

## Known when this was written: the test is not blind

- All results of M1-062, M1-064, M1-065 and M1-068. Suction everywhere, 2 mm: stopped at 0.162 s; with the density reset 0.165 s; with no suction where there is little oil 0.139 s. To the stop: torque 0.17 N m, dipped rim 39 to 43 % covered, oil up to 1.0 spacings deep in walls.
- The numbers below. No splash or ring run with no-slip or with a floor at -100 kPa has been made.
- M1-072 (no shifting next to a wall) is running; its results are not known here.

## Premises, checked

1. **The silent fault: true.** A scene case with `wall_velocity` = extrapolated ran with depth 0, so the ghost velocity was the wall's own. The device agreed with that wrong rule to 2e-10, and was 72 % of the largest acceleration away from the right one. After the fix it agrees with the right rule to 2e-10 (f64) and 6e-7 (f32). Gears have no normals and are refused.
2. **The viscous force is not the only thing that changes.** In this mode the solver uses the same ghost velocity in the viscous force, in the limited dissipation and in the density rate. Factors against the mirror, flat wall, one oil particle ([premises.json](premises.json)):

   | height above the wall [spacings] | viscous drag | dissipation, closing | density rate, closing |
   | --- | --- | --- | --- |
   | 0.25 | 1.14 | 2.17 | 1.34 |
   | 0.5 | 1.09 | 1.69 | 1.20 |
   | 1.0 | 0.76 | 0.60 | 0.77 |
   | 1.5 | 0.67 | 0.44 | 0.67 |

   - The dissipation sees only the motion along the normal (`wall_dissipation_normal_only` is on), so sliding still gives none. The density rate sees the full ghost velocity.
   - **Not separated.** Changing what this mode means would change the committed Couette case, which uses it without the limiter. A mode of its own would be a new option, which is not allowed here. So "no-slip" below means all three changes together. The solver kernel is not touched.
3. **The floor reaches next to nothing.** Of the eight fast particles of M1-068 none is ever below -100 kPa (medians -1.4 to -1.8 kPa; seven never below -2.5 kPa; one briefly at -94 kPa). In the 34 stored 2 mm states of M1-065 four particles of 344 000 are below it, none faster than 7.5 m/s; at 4 mm none, lowest -58 kPa. **The floor cannot be what cures this stop.** The runs are made all the same.

**Expectation:** little change. The first layer of oil sits at about half a spacing, where both rules nearly agree. The 2 mm run will probably stop again.

## Runs, one per setting, RTX A2000

Settings of M1-065 `both_off` (suction everywhere, new update order, shifting as today, no density reset, no other option) plus:

- **no-slip:** `wall_velocity` = extrapolated. **Floor:** `tensile_pressure_floor_pa` = -100000, about the vapour limit of oil against the air. One value, not tuned.

1. Check: `both_off_4mm` of M1-065 with the code of this item; must be repeated byte for byte.
2. Ring of M1-051 and M1-056 (`new`, the mirror side), 4 and 2 mm, plus no-slip.
3. Splash 4 mm, 0.15 s: no-slip alone, floor alone, both.
4. Splash 2 mm, 0.30 s: both together, always.

A stopped run counts and is not repeated. No change of speed limit, sound speed, time step, shifting or geometry. If it fails, no other rule is tried.

## Limits: those of M1-064, unchanged, with its code (commit 8f98e28)

| measure | limit |
| --- | --- |
| reaches the end | 0.15 s / 0.30 s |
| filled share of the first layer, mean and last frame | at least 50 % |
| dipped rim: filled share below the level at rest, from 0.10 s, mean and last state | at least 50 % |
| torque, mean from 0.10 s | at least 0.10 N m |
| oil at the window | at least 1 mL |
| deepest oil in a wall | at most 0.5 spacings |
| clumps | less than 5 % |
| spread of the bath, worst state from 0.10 s | at most 2 % |
| false pressure in the bath (mean, scatter) | at most 200 Pa and 881 Pa |

Each spacing is read with its own disk centre (y = 0.1364 m at 4 mm, 0.1384 m at 2 mm).
**Ring:** drag over the exact value in the first 14 ms, right from 0.75 to 1.25. Stored mirror values 0.42 at 4 mm and 0.75 at 2 mm.

## What the results mean (2 mm decides; 4 mm is a direction only)

**A. Does the disk hold its oil?** Yes if the 2 mm run reaches 0.30 s and filled share, dipped rim and torque meet their limits. If it stops: "not shown", with the figures to the stop.
**B. Does oil stay out of the walls?** Yes if the deepest is at most 0.5 spacings.

| 2 mm | M1-035 |
| --- | --- |
| A yes, B yes, window, clumps, spread, false pressure and the 2 mm ring drag met | **can start** with this set |
| A yes, B no, the rest met | can start as soon as the leak is closed (M1-069) and one 2 mm run with both meets all limits |
| A yes, but one of the rest fails | does not start; that one comes first |
| reaches 0.30 s, too little oil | does not start |
| stops | does not start; the stop comes first. Next is the ruled step, the DualSPHysics-like profile |

**C. Which of the two did it?**
- 4 mm: each run against the stored one without both. Byte-identical states mean "did nothing". Otherwise an effect is named only if filled share, dipped rim or torque differs by a factor of 1.25 or more; less may be chance, one run each.
- 2 mm: only the run with both exists. The floor counts as idle if fewer than 1 in 10 000 particles are below it in every state and none of them is above 9 m/s. Then the difference to M1-065 is put down to no-slip or chance. Otherwise: cannot be told apart.

## If a run stops: diagnosis, not a verdict

As in M1-068, with its tool (`make_watch.py` adds the two rules to its force split): the particle named by the solver and all others above 9 m/s in the last state, replayed from the older saved state; work per mass of each force term on them. The sum must be the change of velocity the device made.

## Notes added later
