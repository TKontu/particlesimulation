# M1-094: rules, fixed before the full runs

LLM-built (R26/A24 executor), not expert-reviewed. A later change needs a dated note at the end.

## Question

Does the jet pass with the exact-wall map and normal-projected shifting (`shift_tangent_at_walls`), without the guard? If not, does the guard act as a backstop (all four guard limits met, including ever-put-back <= 1 % and growth <= 1.2x) while keeping clumps at the plate below 5 %?

## Known when this was written

- All results of M1-080, M1-087 and M1-092.
- In M1-087 (exact-wall map, full shifting): clumps near zero (`0.007 %` without guard, `0.0 %` with guard), distinct particles ever put back by the guard `0.59 %` (689), but `550` particles leaked behind the plate without the guard, wall gap was `0.029 +- 0.005` (cannot be told), and guard uses per step were `0.095 %` growing `2.06x` in the last 0.1 s (missed).
- In M1-092 (exact-wall map, `no_shift_at_walls`): wall gap dropped to `0.0099 +- 0.0012` (kept) and guard uses per step dropped 6.7x to `0.014 %`, but clumps rose to `18.0 %` (`17.7 %` with guard, limit 5 %), leak tripled to `1606` particles, distinct particles ever put back rose 4.3x to `2.53 %` (2933, limit 1 %), and guard growth stayed `2.13x` (limit 1.2x).
- No full flow has been computed with `shift_tangent_at_walls`.

## Premises, checked

1. **Sign convention and behaviour of wall-map `S` and `G`.** In `crates/particlesimulation/src/wall_map.rs` (`integrate`) and `kernels/wall_map.cu` (`map_read`, `ps_wall_map_sums`), `S = integral_wall W dV` and `G = grad S` points **into the wall** (verified from the ray integral `sum[1+k] += f * (v[1]-u[1]) * e[k]` where `e` points from liquid into wall, and from `wall_map.cu` where `into = rel . G` and pressure push is along `-G`). `ps_wall_map_sums` rotates each body's `G` into the global frame and sums `S` and `G` across all bodies. Therefore the unit outward normal pointing **from wall into fluid** is **`n = -G / |G|`**. Within 2h of a flat wall, curved wall, corner, or moving body, `S > 0` and `|G| > 1e-12 / h`, with `-G / |G|` pointing into the fluid; deep inside a solid or at an exact symmetric midplane `|G| ~ 0` and the `|G| > 1e-12 / h` guard leaves the shift unchanged without division by zero. In `kernels/wcsph.cu` (`particle_shift_impl<true>`), when `shift_tangent_at_walls` is enabled (`wall_mode == 2`), after the free-surface projection and before the `max_shift` cap, where `S > 0` and `|G| > 1e-12 / h`, if `dn = dot(delta_r, n) < 0` we subtract `dn * n`; if `dn >= 0` or `S == 0`, `delta_r` is unchanged.
2. **Baseline and validation.** `shift_tangent_at_walls` defaults to `false`, is omitted from serialized records when `false`, and when `false` (`wall_mode == 0`) executes the exact same floating-point path as before. Therefore the stored M1-087 and M1-092 runs serve as the baseline without rerunning them. Validation (`validate_run_controls` and `wall_map::check_settings`) requires `particle_shifting > 0` and `exact_wall_map: true`, and refuses `shift_tangent_at_walls` together with `no_shift_at_walls` or without shifting (such as still water). Verified by host and GPU device tests in `crates/particlesimulation/tests/shift_tangent_at_walls.rs` (both `f64` and `f32`).

## Runs, one per setting, RTX A2000

| run | case | change |
| --- | --- | --- |
| `jet_map_tangent` | M1-080 `jet_on_map`, 0.96 s | `shift_tangent_at_walls: true` |
| `jet_guard_tangent` | M1-087 `jet_on_guard`, 0.96 s | `shift_tangent_at_walls: true` |
| `ring_2mm_tangent` | M1-080 `ring_2mm_map` | `shift_tangent_at_walls: true` |

**Still water is skipped:** its case has no shifting, so there is nothing to project, and the case check refuses `shift_tangent_at_walls` there. The ring shifts (coefficient 2). A stop is a result and is not repeated.

## Limits

All M1-080, M1-087 and M1-092 limits are unchanged:

| check | limit | from |
| --- | --- | --- |
| jet, particles behind the plate at once | at most 4 kept, 48 or more not kept, between: cannot be told | M1-080 |
| jet, wall gap, 0.15 to 0.30 s | below 0.0265 with its half range | M1-080 |
| jet, pressure layer | below 0.065 with its half range | M1-080 |
| jet, force on the plate | 1 +- 0.05 with its half range | M1-080 |
| ring, drag D at 2 mm | 0.75 to 1.25 | M1-080 |
| ring, oil in a wall | at most 0.5 spacings | M1-080 |
| guard, uses per step over the liquid, whole run | at most 0.1 % | M1-087 |
| guard, liquid ever put back | at most 1 % | M1-087 |
| guard, impulse over that of the jet | at most 1 % | M1-087 |
| guard, growth | share in the last 0.1 s at most 1.2 times that of the whole run, and itself at most 0.1 % | M1-092 |
| clumps at the plate | below 5 % | M1-072 / M1-092 |

- **Growth:** if the last 0.1 s has less than 0.001 % (about one use per step), growth is not judged and counts as none.
- **Clumps:** liquid in front of the plate and less than two spacings from it, all states from 0.10 s together; the share that has other liquid nearer than half a spacing.
- **Wall gap:** limit and window (0.15 to 0.30 s) stay. Later blocks are given as information only.

## What the results mean

"The jet passes" needs all four jet limits kept **and** clumps below 5 %. If only the wall gap cannot be told, the words are "passes but for the wall gap, which cannot be told".

| map and tangent shift, no guard | with the guard as well | what is said |
| --- | --- | --- |
| 4 or fewer behind the plate, rest met | any | the leak is closed by the option; the guard is a spare |
| the same, but clumps 5 % or more | any | leak closed at the price of order; not a pass |
| more than 4 behind the plate | all four guard limits and clumps met | passes only with the guard, which is a backstop |
| more than 4 | a guard limit missed | not passed; inward shifting is not the only cause |
| a limit on gap, layer or force newly missed | any | the option harms the flow at the plate; not a pass |

## Forecast

- **Clumps at the plate:** kept well below 5 % (likely < 0.5 %), because tangential shifting along the plate remains active to keep the film ordered.
- **Jet without the guard:** likely still not kept (velocity accounted for ~74 % of inward drift in M1-087), though substantially fewer than 550 particles (forecast 20 to 300) because shifting no longer pushes particles toward the plate.
- **Guard:** uses per step well below 0.095 % (forecast 0.005 to 0.03 %), distinct particles ever put back below 1 % (forecast 0.1 to 0.6 %), impulse well below 1 %. Growth is the tightest check: if the remaining leak is still a growing film driven by velocity, last 0.1 s / whole may still exceed 1.2x unless the total rate falls below 0.001 %.
- **Wall gap:** improves relative to M1-087 (`0.029 +- 0.005`) toward `0.010 to 0.022` (kept), because inward shifting no longer compresses the near-wall layer while outward shifting is kept. Pressure layer and force stay kept.
- **Ring at 2 mm:** passes (`D` in `0.85 to 0.95`, no oil in a wall).

## Device time

About 2.5 h: two jets of ~1.1 h each in parallel on two A2000 cards (#2 and #4), the 2 mm ring ~2 min, GPU unit tests ~3 min. At most 4 h.

## Notes added later
