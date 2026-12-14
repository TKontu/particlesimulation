# M1-092: rules, fixed before the full runs

LLM-built (R26/A21 executor), not expert-reviewed. A later change needs a dated note at the end.

## Question

Does the jet pass with the wall map and `no_shift_at_walls`, without the guard? If not, does the guard then act on little, and evenly in time? What does the option cost in order of the particles near the plate?

## Known when this was written

- All results of M1-087, M1-080 and M1-072. In the splash case with wall particles this option made oil clump at the disk (38 %, limit 5 %).
- [baseline.json](baseline.json), read from the stored M1-087 runs for these rules: no clumps at the plate (0.007 % and none), the wall gap in later blocks, and the guard's share, which rises steadily from 0.01 to 0.20 %.
- The first 0.07 s of the jet with the map alone, repeated with this build. No flow has been computed with the map and the option.

## Premises, checked

1. **How a wall is found near.** `Solver::launch_shift` (`crates/particlesimulation/src/wcsph.rs:2031`) first reads the map at the place after the drift. The kernel (`kernels/wcsph.cu:615`) leaves the shift at 0 where the map's S, the kernel integral over the wall, is above 0. No wall particle is needed. The older tests did not show that the other oil keeps its shift, so two device tests were added (`crates/particlesimulation/tests/no_shift_at_walls.rs`, names with `with_the_map`). **True:** within 2h of a wall exactly none, elsewhere bit by bit the shift it had. **Remark:** the map is read between nodes half a spacing apart. At a wall that lies off the nodes (a round one) oil up to one cell beyond 2h can be held too. The plate of the jet lies on nodes; there the edge is 2h itself.
2. **The options are accepted together:** true, `wall_map::check_settings` and the test `settings_it_cannot_serve_are_refused` for map and option; the case with the guard as well is accepted by the same checks, and a refusal would stop its run at the start.
3. **This build repeats the stored `jet_on_map`:** true. The eight states to 0.07 s and all gauges of 2200 steps are the same byte for byte. So the stored runs are the baseline.

## Runs, one per setting, RTX A2000

| run | case | change |
| --- | --- | --- |
| `jet_map_noshift` | M1-080 `jet_on_map`, 0.96 s | `no_shift_at_walls` |
| `jet_guard_noshift` | M1-087 `jet_on_guard`, 0.96 s | `no_shift_at_walls` |
| `ring_2mm_noshift` | M1-080 `ring_2mm_map` | `no_shift_at_walls` |

**Still water is skipped:** its case has no shifting, so there is nothing to leave out, and the case check refuses the option there. The ring shifts (coefficient 2). A stop is a result and is not repeated.

## Limits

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
| **guard, growth** | share in the last 0.1 s at most 1.2 times that of the whole run, and itself at most 0.1 % | new |
| **clumps at the plate** | below 5 % | M1-072 |

- **Growth.** The stored run has 2.1 times: a share that rises in step with time gives nearly 2, an even one 1. The margin of 0.2 is my choice for chance; no source gives it. If the last 0.1 s has less than 0.001 % (about one use per step), growth is not judged and counts as none.
- **Clumps:** liquid in front of the plate and less than two spacings from it, all states from 0.10 s together; the share that has other liquid nearer than half a spacing. Beside it, without a limit: the last 0.1 s, the worst state, the part within 0.1 m of the jet axis, and the distance to the nearest other liquid (10 % and median).
- **Wall gap.** Limit and window stay. Later blocks are given as information and change no word.

## What the results mean

"The jet passes" needs all four jet limits kept **and** clumps below 5 %. If only the wall gap cannot be told, as before, the words are "passes but for the wall gap, which cannot be told".

| map and option, no guard | with the guard as well | what is said |
| --- | --- | --- |
| 4 or fewer behind the plate, rest met | any | the leak is closed by the option; the guard is a spare |
| the same, but clumps 5 % or more | any | leak closed at the price of order; not a pass |
| more than 4 behind the plate | all four guard limits and clumps met | passes only with the guard, which is a backstop |
| more than 4 | a guard limit missed | not passed; shifting is not the only cause |
| a limit on gap, layer or force newly missed | any | the option harms the flow at the plate; not a pass |

**None of these is a go for the splash case.** There the option made oil clump at a moving disk, in suction. The jet's plate is at rest and suction is cut off, so a low clump share here does not answer that.

## Forecast

- **Jet without the guard: not kept.** Velocity explained 74 % of the way into the plate in the stored run, so I expect 50 to 400 particles behind it, fewer than 550.
- **Guard:** fewer uses per step than 0.095 %, but each one a larger way; the share still grows, because the film on the plate grows. More likely missed than met.
- **Clumps at the plate:** 1 to 10 %; on either side of the limit. Pressure pushes the particles apart near the jet, but the film has none.
- **Gap, layer and force:** within 0.005, 0.02 and 0.02 of before. **Ring:** D 0.80 to 0.95, clumps not judged there, no oil in a wall.

## Device time

About 2.2 h: two jets of about an hour side by side on two cards, the ring 4 minutes, checks before 4 minutes. At most 4 h.

## Notes added later
