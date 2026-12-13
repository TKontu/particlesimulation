# M1-069: rules, fixed before the runs

LLM-built (R25/A48 executor), not expert-reviewed. Question: does the no-penetration correction of DualSPHysics (`wall_no_penetration`) keep oil within half a spacing of every wall surface without harming the flow? A later change needs a dated note at the end.

## The rule, and what was found at source

DualSPHysics 5.4.0 (LGPL: read, not copied), `src/source/JSphCpu.cpp`.

| question | source | here |
| --- | --- | --- |
| which wall particles | nearer than 1.25 spacings, normal shorter than 1.75 spacings (first layer), oil nearer to its plane than 0.75 of that normal (`:955-960`). The normal there is twice the depth below the surface | the same: depth d below 0.875, nearer than 1.5 d. On a flat wall 0.25 spacings above the surface |
| "closing" | velocity at the step start minus the wall particle's own velocity (`:961-970`, `:719-720`) | the same |
| where in the step | found with the forces, applied at the update: new velocity = old plus correction, the forces along it are dropped, the particle moves with the new velocity (`:1552-1569`, `:1918-1935`) | the same; with the new update order the density rate sees the mirrored velocity |
| several wall particles | mean over those it closes on (`:1106-1118`) | the nearest one; another one only if it is another face (normals more than 26 degrees apart), at most three |
| tilted walls | **x, y and z are mirrored apart** (`:716-727`) | mirrored along the normal |

- **Premise 1 is false in one point.** Mirroring x, y and z apart is a mirror only on walls along the axes. At 45 degrees it stops the particle instead, and it changes motion along the wall. The disk is round, so we mirror along the normal, as the item asks. On walls along the axes, also in edges and corners, both agree.
- **Premise 2 is true on flat walls:** the softer range needs a distance above 0.25 m there. Left out.
- **Premise 3 is true for the splash case only.** Tank and dam-break cases had no normals. With the option on they now get them. Tank drain and gears still have none and refuse the option.

## Momentum: beside the wall loads, not in them

The correction acts on few particles in few steps, and the loads are read every 50 steps. Inside the loads it would be a few random spikes. It is summed over every step instead, per wall body: impulse, moment, energy, number. Each is the difference to the same step without the correction, so load plus correction is the whole force and nothing counts twice. The moment is taken at the oil particle.

## Forecast, from stored states ([premise.json](premise.json)); the test is not blind

- **4 mm splash, both settings off, new order:** deepest oil 0.61 spacings, at the disk. (M1-065 gives 0.89: it used the disk centre of the 2 mm case.) None in the collector wall. 2 mm: 0.77 disk, 1.0 tank.
- **Nearly all of it is in reach of the rule** (100 % at 4 mm, 91 % at 2 mm), but only about half is closing at that moment (55 % and 52 %).
- **It goes in slowly:** 0.6 m/s or less for 95 %, that is 0.002 spacings per step. Particle shifting may move a particle by up to 0.05 spacings per step and has no velocity the rule could see. **If shifting carries the oil in, the rule will not hold it.** Expected: fewer and shallower, not surely below 0.5.
- **Jet with 1 spacing (M1-055):** most at once 40, deepest 0.46, so the depth limit was already met. They enter at 0.02 to 0.13 m/s.

## Runs, one per setting, RTX A2000

1. **Option off:** `both_off_4mm` in full against the stored M1-065 run, the jet to 0.03 s against the stored M1-055 run, still water against the stored acceptance figures. States and frames byte for byte. If not equal, stop and report.
2. Still water (`tank_h40`), option on.
3. 4 mm splash, both no-suction settings off, new order, to 0.15 s, option on.
4. 5 mm jet of M1-055 (distance 1.0) to 0.96 s, option on.
5. Cost: the splash case to 0.01 s, off and on in turn, three times each.

Not run: the 2 mm splash case (waits for M1-068). At most 2.5 h of device time. A stopped run counts and is not repeated. The distance is not tuned.

## Judgement

| question | yes if |
| --- | --- |
| **Keeps oil out** | deepest oil at most 0.5 spacings in every stored state of the splash run (61), at every step of the jet, and no oil outside the tank at the end of still water. All three runs reach their end |
| **Disk not harmed** | mean torque from 0.10 s to the end, correction included, and the filled share of the first layer (all; mean of 0.1125 and 0.15 s) each at least 0.95 of the run without it |
| **Still water still** | the case's own check passes: pressure within 2 %, speed at most 9.90e-3 m/s, mass kept |
| **Jet not harmed** | wall gap and pressure layer stay "kept" by the M1-055 limits (0.0265 and 0.065) |

- The answer is "yes" only if all four are yes. Otherwise each is given.
- Two nearly equal splash runs of M1-062 differ by 5 % in contact and 2 % in torque. A miss by less than that counts as a miss and is called close.
- Disk figures use the centre of the case (y = 0.1364 m) for both runs.
- **Reported, not judged:** rim and sides apart, torque without the correction, oil in walls by number, the jet count against its old limits (kept up to 4, not kept from 48), jet force over momentum flux, impulse, moment and energy of the correction per body, cost per step.

## Notes added later

- 2026-12-13, after all runs. No rule above is changed.
  - The splash run stopped at 0.130 s. The same-time figures (`added_after_the_runs`) and the place of the stop were added because of that. They have no role in the answers.
  - Still water was compared with the stored M1-032 record of the same case; the rules did not name one.
  - [at_rest.py](at_rest.py) was added to explain the corrections counted at the collector tank from the first step on.
