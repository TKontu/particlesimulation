# M1-062: rules, fixed before any run

LLM-built (R25/A39 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.

## Known when this was written: the test is not blind

- **M1-051:** these two settings changed nothing, but there the push of the wall hid them. **M1-056:** 13 to 15 % of the first layer filled, torque 0.028 N m at 2 mm.
- **The stored M1-056 frames were split into rim and flat sides before these rules.** At 2 mm the rim is bare (0.4 to 0.7 % filled in the last three frames) and the sides are 22 to 25 % filled.
  At 4 mm the rim is empty and the sides are 25 to 39 % filled.
- [estimate.json](estimate.json), formulas only: half of the 0.28 N m comes from the rim, half from the two sides. To bend the friction layer round the rim takes about 620 Pa at mid-arc and 880 Pa
  at its end; one full spacing at rim speed takes 1560 Pa at 2 mm and 3130 Pa at 4 mm. The weight of the oil gives 175 Pa at most. On the flat sides nothing has to be bent off the wall.

## The two settings, read in `kernels/wcsph.cu`

| | pressure used for an oil pair | pressure used for the wall |
| --- | --- | --- |
| both on (base) | not below 0 | not below 0 |
| `wall_off` (`wall_pressure_non_negative` off) | not below 0 | **still not below 0: the tensile floor also clips the wall.** Only the density rate changes |
| `tensile_off` (`tensile_pressure_floor_pa` off) | free | not below 0, so a pair at the wall pulls with half the pressure of the oil |
| `both_off` | free | free |

0 is the pressure of the air. So `wall_off` alone cannot make suction. **Prediction:** `wall_off` is like the base; `tensile_off` holds some oil on the rim; `both_off` the most.

## Premises

1. Both settings are on in the M1-056 cases and go away in the case file: **true**, the cases differ in these lines only.
2. Pressure near the disk: **not in the stored frames** (no density). `watch/` runs the case through the unmodified library and keeps the density.
3. The stored M1-056 runs serve for contact, torque and window, **not for pressure**. So the 4 mm base is repeated with `watch`. Its five frames must equal the stored ones byte for byte; if not, the stored
   runs are not used and that is reported.

## Measures

Times compared: the frames at 0.1125 and 0.15 s at 4 mm, at 0.15, 0.225 and 0.30 s at 2 mm. Contact figures are the mean over them.

- **Filled share:** oil outside the disk within 1 spacing of its surface over the volume of a full layer on the part that dips in at rest (as in M1-056). Also for **rim** and **sides** alone. Oil carried
  above the level counts, so more than 100 % is possible.
- **Torque:** mean from 0.10 s to the end.
- **Oil above the axis**, more than 2 spacings from the disk, last frame; **oil at the window**, counted.
- **Oil in walls:** more than half a spacing deep is a leak.
- **Pressure next to the disk:** from the density, not clipped, of the oil in the first layer on the rim and on the sides, over all states from 0.10 s: lowest, 5 %, median, share below 0. A single particle is
  noisy (1 % of density is 88 500 Pa), so the **median** is judged, and the lowest is reported. For the noise: the same figures in the bath more than 10 spacings from the disk and 3 from walls.
- **Is it still oil?** Share of particles within 2 spacings of the disk with a neighbour nearer than half a spacing (clumps), and particles below -101 kPa, where no oil stays whole.

## What the results mean

- **More oil stays on the disk:** filled share and torque both at least 1.5 times the base at the same spacing. Only one of them: "partly", counted as no.
- **Enough oil stays:** more oil stays, at least 50 % filled, and torque at least 0.10 N m (half of 0.28 x drag 0.75).
- **The guess holds** if with `both_off` more oil stays, the rim is at least 25 % filled, and the median pressure in the rim layer is below 0. If more oil stays without the last two, something else did it.
- **A stopped run counts and is not repeated.** It is compared with the base at its last state before the stop, torque over the last 10 ms, marked "early". It can show that more oil stays, never that a
  setting is fit for M1-035. If the base has no state at that time, the answer for that run is "cannot be told".

| more oil stays with | answer |
| --- | --- |
| one single setting off | that setting; both if each alone does it |
| `both_off` only | the two together |
| none | neither; the guess is refuted as the main reason |
| a single one, not `both_off` | that setting, and the two work against each other |

**2 mm decides**, because at 4 mm the drag is too low (0.42). 4 mm gives a direction. If 2 mm was not run for a setting, the answer names it as not shown.

## Runs, one per setting, RTX A2000

1. 4 mm, 0.15 s: base, `wall_off`, `tensile_off`, `both_off`.
2. 2 mm, 0.30 s: **`both_off`, always**, because it is the full test of the guess, also if it changed nothing or stopped at 4 mm.
3. 2 mm, 0.30 s: **the single setting with the larger (filled share x torque) at 4 mm**. Within 10 % of each other: `tensile_off`, the only one of the two that allows suction.
4. 2 mm base to 0.15 s, for the pressure only, if it fits into the 4 h of device time. It is no new set.

No change of speed limit, sound speed, time step or anything else.

## Proposal for M1-035

**Start** only with a setting that at 2 mm reaches 0.30 s, has enough oil on the disk, at least 1 mL at the window, no leak, and less than 5 % clumps. Otherwise do not start, and name what comes first.
More oil at the window is no reason to choose a setting.

## Notes added later

- 2026-12-13, after all runs. No rule above is changed, and the verdict in `summary.json` follows them as written.
  - **The limit of 1.5 times the filled share could not be reached by a run that stops early.** When `both_off` stopped at 2 mm the base was still 75 % filled, so even a full layer gives 1.34. The rule was
    written for the thin contact at full speed (13 %), which no 2 mm run without the tensile floor lived to see.
  - For a run stopped before 0.10 s the pressure figures cover its last 10 ms, as for the torque. The rules did not say so.
  - Everything in `summary.json` under `added_after_the_first_runs` was chosen after seeing runs and has no role in the verdict.
