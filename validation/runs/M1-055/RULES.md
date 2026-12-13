# M1-055: rules, fixed before any full run (R25/A33)

LLM-built (R25/A33 executor, Claude); no expert has reviewed it. Question: does `wall_density_ghost_within_spacings` ("the distance") keep the right wall pressure of `wall_density_prescribed_velocity` (M1-047) and let less liquid into the wall?
With a distance set, a wall pair closer than it and still closing uses the old ghost velocity in the density rate; every other wall pair uses v_w. No default is changed here.

## Known when this was written

- All results of M1-047 and M1-052. No run with a distance has been made, only the device tests.
- `premise.json`, from saved states. (1) In the kernel `uRd` is the only place where the M1-047 option acts. (2) The rule reaches the particles in time: of the 25 that entered the short jet all were touched for at least 9 ms without a break before they crossed; of the 273 of the long jet 99 % were touched in the last state before.
  They cross at rest density (+-0.06 %), so without pressure. (3) In its normal place (0.4-0.6 spacings from the plate) 12 % of the liquid under the jet and 8 % beside it is touched, and the rule adds 3 % to the size of its wall density rate there.
- `reading.py` on the old long jets gives the M1-047 numbers: gap 0.053 and 0.003 (there 0.053 and -0.001), layer 0.131 and 0.004 (0.129 and -0.004), force 1.024 and 0.966 (1.025 and 0.974), old rule and M1-047 rule.
- A risk seen beforehand: the rule is one-sided. A particle that jitters near the wall gains twice on the way in and loses once on the way out, so its density can creep up. Gap and layer would show it.

## Distances

**1.0 spacing** first. The one other distance is **1.25 spacings**. It also reaches liquid in its normal place. It is run only if 1.0 keeps gap and layer but its count word is not "kept". If 1.0 loses gap or layer, more of the same would not help, and the item ends there.

## Jet (5 mm, 0.96 s, the M1-052 case `jet_on` plus the distance)

The old jets are not rerun. "Still a jet" and the count with its limits are those of M1-052.

| criterion | kept | not kept |
| --- | --- | --- |
| liquid beyond any wall, every 1 ms | at most 4 at every saved time | 48 or more at any saved time |
| wall gap, 0.15-0.30 s | abs(v) + u <= 0.0265 | abs(v) - u > 0.0265 |
| pressure layer over stagnation | abs(v) + u <= 0.065 | abs(v) - u > 0.065 |
| wall force over momentum flux, minus 1 | abs(v) + u <= 0.05 | abs(v) - u > 0.05 |

- v is the mean and u half the range of the three 50 ms blocks, as M1-047. Everything in between, a run without a steady level, and a stop before 0.64 s without reaching 48 are "cannot be told".
- **The gains are kept** if gap and layer are both "kept". Otherwise the distance is not kept, whatever the count.
- **Against the old rule** (`jet_off`, 34 at most): *lower* if the mean count is lower in each quarter from 0.32 s to the end, *higher* if higher in each, otherwise *not clear*. This is stated beside the word and makes no default.
- Beside every count: whether it levels off (M1-052 rule), where the particles are, how deep, how many different ones, and how many come back.

## After the jet, only for a distance that keeps the gains

1. Hydrostatic, Couette and both tanks with the M1-037 scripts, M1-047 option on and the distance set. "Before" is the raw M1-047 set with its option on. Kept: every check that passed before passes.
2. Gear, 1 mm, 19 mm fill, 24 revolutions, with `wall_pressure_non_negative`. Kept: the solver's end check passes. Captured mass is given as a ratio to the M1-052 run; there is no reference for it.

If both distances keep the gains, step 1 and 2 are done for 1.0 first, and for 1.25 only if its count is lower in each quarter than that of 1.0.

## Option off

Before any full run, the new binary with the distance off repeats: both M1-052 jets to 0.03 s, and the gear case `gear_base` to 1.5329645 s. Every state, frame and CSV byte for byte. If not, nothing else is run.

## Order and cut

Option-off pieces, a 0.03 s smoke of the 1.0 jet, jet 1.0, regressions, gear, jet 1.25, then its regressions and gear. One run at a time on the leased A2000.
**At most 7 h of device time.** The smoke gives the time per jet step. A run starts only if time used plus its forecast (jet from the smoke, gear 30 min, regressions 45 min) stays under 7 h; if not it is cut and named. If the 1.0 set alone does not fit, the 1.25 jet goes first, then the gear, then the regressions.
A run stopped by the solver is a result. It is not repeated with another setting.

## Proposal

Use it: only if count, gap, layer, force, regressions and gear are all "kept". Leave it: if the gains are lost or the count is not below the old rule. In between, the numbers are given with what a wall model would have to do; the planner decides.

These rules are not changed after this commit; a departure is logged in NOTES.md.
