# M1-087: the weight of the liquid beside the wall, and a counted guard, in the exact-wall map

LLM-built (R26/A16 executor, Claude), not expert-reviewed. Rules: [RULES.md](RULES.md), committed before the runs. Runs at revision 8260fd1 on an RTX A2000, one per setting, nothing tuned.

## Answer

**With the weight the map passes still water and the ring. It does not pass the jet.** The guard keeps the plate free of liquid, but one limit of the jet (the wall gap) still cannot be told, and the guard works harder with time. So the map has not passed all three checks, with or without the guard.

| check | limit | map without weight (M1-080) | map with weight | and guard |
| --- | --- | --- | --- | --- |
| still water, pressure at three depths | within 2 % | 5.2 % | **0.44 %, met** | the same |
| still water, fastest at the end | 9.9 mm/s | 17.4 | **2.2, met** | the same |
| still water, behind a wall | 0 of 16 000 | 24 | **0, met** | the same |
| ring, drag D at 2 mm | 0.75 to 1.25 | 0.882 | **0.883, met** | the same |
| ring, oil in a wall, 4 and 2 mm | 0.5 spacings | none | **none, met** | the same |
| jet, particles behind the plate | 4 | 514 | **550, not met** | 0, met by construction |
| jet, wall gap | 0.0265 | 0.029 +- 0.005 | 0.029 +- 0.005, **cannot be told** | 0.029 +- 0.005, **cannot be told** |
| jet, pressure layer | 0.065 | 0.024 +- 0.013 | 0.024 +- 0.013, met | 0.023 +- 0.015, met |
| jet, force on the plate | 1 +- 0.05 | 1.028 | 1.029, met | 1.029, met |

D at 4 mm is 0.52 (0.51 before), reported only. "The same": the guard was never used in still water and the ring.

![Fastest particle in still water, drag on the ring at 2 mm, particles behind the plate of the jet, for wall particles, the map without and with the weight, and with the guard](checks.png)

seen: [summary.json](summary.json), [records/](records), [histories/](histories).

## Why the jet fails

- **The weight cannot help there.** The case has next to no gravity. In the film on the plate the liquid has no pressure, so the wall does not push (M1-080).
- **Part of the way into the plate is made by the particle shifting.** It moves places without touching velocities, and nothing stops it at the smooth wall. Behind the plate, velocity explains 74 % of the net way deeper; the rest is not in the velocity. This was read after the runs and was not in the rules.
- The case has `particle_shifting` on and the existing option `no_shift_at_walls` off. Whether that option closes the leak is **not tested**: it would be another change of the case. It is the next thing to try.

## The guard: a backstop by the rule, but only just

| measure, jet | at most | found |
| --- | --- | --- |
| uses per step over the liquid, whole run | 0.1 % | **0.095 %** (110 per step, 3.1 million in all) |
| liquid ever put back | 1 % | 0.59 % (689 particles) |
| impulse of the guard over that of the jet | 1 % | 0.005 % |

- **The first figure grows.** In the last 0.1 s it is 0.20 %, twice the limit. A longer run would cross it. I would not call this settled.
- **Nearly every use corrects the shifting, not the flow.** The velocity taken away explains 0.1 % of the way the particles are moved back (1.7e-7 m per use). One particle was put back 20 670 times.
- It takes next to no momentum or energy: 0.0019 N s and 6e-6 J.

My forecast was right on still water, ring and the jet without guard. On the guard I expected 0.1 to 0.5 % and no backstop; it came out just below.

## Premises

Checked on the host before the solver code ([premises.py](premises.py), [premises.json](premises.json)). All three hold, one with a remark.

1. **Weight over the true wall.** Unsupported part of gravity on a lattice, without and with it: side wall 0.25 / 0.015, floor edge 0.64 / 0.017, disk rim 0.39 / 0.023 (median, oil laid in rings). With oil and wall both without grain it is 0 everywhere. **Remark:** where a square lattice of oil meets the round rim, 0.16 stays (worst 0.28). That comes from the gaps between oil and rim, not from the wall.
2. **Surface point from the map's distance and slope.** On faces exact. At outer edges oil may stay up to 0.16 spacings behind, below the 0.5 that the splash case allows. In the window only oil within 0.21 spacings of its rim is touched; the rest passes.
3. **Gravity and wall acceleration.** `Solver::gravity` (`wcsph.rs`, set per case) and `RotatingBody::angular_acceleration` (`kinematics.rs`), both read in `Solver::launch_map_rates`; the kernel forms alpha x r + omega x (omega x r).

## What was built

- **Six more numbers per node,** T = integral over the wall of r_k r_l |W'|/r. The weight gives the oil the acceleration -T (g - a_wall); the body gets the opposite. No new switch. `wall_acceleration_pressure` is now accepted with the map and changes nothing there.
- **The wall's acceleration is taken at the oil particle.** At the disk rim this gives 5 % more than taking it at every wall point.
- **Floors of the wall pressure act on its mean along the normal,** not on each wall point. The difference is at most 0.19 of gravity (beside a side wall, at zero pressure). Jet and ring use such a floor; still water does not.
- **Guard `wall_map_guard`,** off by default. After each step, for each body in its pose at the end of the step, before the collector and the drains. Uses, impulse, moment, energy and way are summed per body, and the impulse is in the load of that step. A saved state carries the sums on. Removal condition: with the map, or when a splash run shows that it is not needed.
- **Production callers:** `Solver::step`, `Solver::launch_map_rates`, and the run records of tank, dam break, ring and scene. The kernels of the wall particles are unchanged.
- Device tests against the host formulas failed as intended with the weight and the guard left out of the kernel, and pass with them.

## Cost

| case | ms per step: M1-080 walls / M1-080 map | map / map and guard | map |
| --- | --- | --- | --- |
| still water, 16 000 | 6.87 / 6.71 | 6.61 / 7.51 | 2.4 MB |
| ring 4 mm, 14 556 | 4.86 / 4.67 | 4.85 / 5.03 | 1.4 MB |
| ring 2 mm, 26 688 | 7.87 / 7.15 | 7.51 / 7.68 | 3.9 MB |
| jet, 116 000, 0.05 s | 209 / 208 | 214 / 215 (wall particles in the same lease: 211) | 335 MB |

- Other jobs shared the card, so differences of some percent mean little.
- The jet with the map uses 438 MB of device memory (304 without the six numbers). The 742 MB recorded for the short run with wall particles is not its own: the reading counts the whole card.
- **Splash case at 2 mm, estimated:** housing 711 MB, collector tank 110, disk 64, together **0.89 GB** (0.48 before). With about 0.3 GB for the oil it fits a shared 12 GB card in a 2 GB lease, and the housing stays below the bound of 1 GB per body. **At 1.5 mm the housing needs 1.6 GB and is refused** (before: 0.86).

## Needed before a splash run

1. **The jet again with `no_shift_at_walls`,** first without the guard. If the film then stays out, the guard goes back to being a spare.
2. **A longer or repeated reading of the wall gap.** It lies on its limit, and its first third is higher than the rest (0.035, 0.027, 0.025).
3. A decision whether a guard that just meets my own limit is good enough. That limit has no source.
4. Sparse maps only for spacings finer than 2 mm.

## Limits of this work

- One run per setting, no spread known. Nothing was compared with a measurement.
- The guard was used in one case only, on one flat wall at rest. On turning bodies and at edges it was tested in single steps, not in a flow.
- Oil deeper than two smoothing lengths in a wall finds no way out and is not counted. It did not occur.
- Still water with the map keeps moving at 2 to 4 mm/s; with wall particles it comes to rest (0.03 mm/s).

## Raw data and repeat

Raw runs are kept with the round's raw outputs of this item; every file with its SHA-256: [raw_sha256.txt](raw_sha256.txt). See [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md).

```
python3 -I premises.py premises.json                        # host, about 3 min
python3 make_cases.py                                       # cases/
python3 make_tools.py <tools dir>                           # watch tools; then cargo build --release there
gq run -c gpu.a2000#4:2GB -e 4m -- ./on_gpu.sh ./run_jobs.sh <bin dir> <runs dir> run:tank_map still:tank_map
python3 analyse.py <runs dir> <raw M1-047 walldens>         # summary.json, records/, histories/, checks.png
```

Jobs: `run:` and `still:` for `tank_map` and `tank_guard`; `run:` for `ring_4mm_` and `ring_2mm_` with `map` and `guard`; `watch:jet_on_map`, `watch:jet_on_guard`; `cost:` for `jet_on`, `jet_on_map`, `jet_on_guard` with `:0.05`. Running `analyse.py` twice gave identical files.
