# M1-087: rules, fixed before any run

LLM-built (R26/A16 executor), not expert-reviewed. A later change needs a dated note at the end.
Known when this was written: all results of M1-080, the host check of the new formulas ([premises.json](premises.json)) and the device tests. No flow has been computed with the weight or the guard.

## What is tested

1. **Weight**, now part of `wcsph.exact_wall_map`: p_wall = p_i + rho (g - a_wall) . (x_wall - x_i), integrated over the true wall. a_wall is taken at the particle. Where an option floors the wall pressure, the floor acts on its mean along the normal.
2. **Guard**, `wcsph.wall_map_guard`, off by default: liquid behind the surface goes back to it and loses the part of its velocity relative to the wall that points into it. Counted; its impulse is in the load on that body.

Nothing is tuned and no other term is new.

## Checks and limits

The limits are those of [M1-080](../M1-080/RULES.md), unchanged, and read with the same code.

| check | case | limit |
| --- | --- | --- |
| still water | `tank_h40`, 1.5 s | pressure at three depths within 2 %; fastest liquid at the end at most 9.9 mm/s; all liquid in the tank |
| ring | M1-056 "new", 4 and 2 mm | drag D in the first 14 ms 0.75 to 1.25 at 2 mm (4 mm is reported only); no oil more than 0.5 spacings behind a wall |
| jet | M1-052 `jet_on`, 0.96 s | at most 4 particles behind the plate at once (48 or more: not kept; between: cannot be told); wall gap below 0.0265, pressure layer below 0.065, force 1 +- 0.05, each with its half range |

- Order: still water, ring 4 and 2 mm, jet with the weight alone. Then the same cases with the guard as well. All run even if an earlier one fails. One run per setting.
- Comparison: the stored runs of M1-080 (wall particles, and the map without the weight). The kernels of the wall particles are not touched by this item.
- A stop is a result and is not repeated, unless the cause is a bug. Then the bug is described, fixed with a test, and all checks run again.
- Still water is also run with the watch tool of M1-080 (`still/`), the same setting, to see liquid behind a wall at any time and not only at the end.

## What a count of the guard means

With the guard, "nothing behind the wall" is met by construction. So it counts only if the guard is a backstop. **It is a backstop only if all three hold over the whole run:**

| measure | at most |
| --- | --- |
| uses per step, mean, over the number of liquid particles | 0.1 % |
| liquid particles ever put back, over all | 1 % (the share at which M1-081 calls removed oil too much) |
| impulse of the guard on the walls, over the impulse the check expects there (still water: weight of the water x time; jet: momentum flux x time) | 1 % |

The ring has no such expected impulse; there the first two decide. If one is passed over, the words are "the guard acts on much oil, it is not a backstop", and the check is **not passed**, whatever the limits say. The numbers are my choice, made before the runs; no source gives them.

## Outcomes

| weight alone | with the guard | what is said |
| --- | --- | --- |
| all three checks pass | any | the map passes; the guard is not needed for them |
| a check fails | it passes and the guard is a backstop | passes only with the guard |
| a check fails | limits met, but not a backstop | not passed; the cause is not cured |
| a check fails | it fails | not passed, and why |

## Cost

Time per step and device memory from the runs, and three short jets (0.05 s: wall particles, map, map and guard) one after the other in one lease. Another job may share the card; that is written beside the numbers. Map sizes of the splash case from the rule of `map_size`.

## Forecast

- **Still water passes:** pressure within 1 %, below 3 mm/s, nothing behind a wall.
- **Ring passes:** D 0.80 to 0.95 at 2 mm. The wall's acceleration lowers the pressure at the inner wall a little.
- **Jet with the weight alone fails as before:** 300 to 700 particles behind the plate. There is no gravity in this case to speak of, so the weight does nothing.
- **Jet with the guard:** none behind the plate, wall gap and force as without. The guard acts on 0.1 to 0.5 % of the liquid per step, so probably **not** a backstop by the rule above.

## Device time

About 4 h: two jets of about 1 h or more, three short ones, the rest minutes.
