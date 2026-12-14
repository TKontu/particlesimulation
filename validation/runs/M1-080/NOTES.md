# M1-080: the exact-wall map as a wall model, on still water, the ring and the jet

LLM-built (R26/A9 executor, Claude), not expert-reviewed. Rules: [RULES.md](RULES.md), committed before the runs. Runs at revision 077b614 on an RTX A2000, one per setting, nothing tuned.

## Answer

**The map passes the ring and fails still water and the jet. Do not run the splash case with it as it is.** The same cases with wall particles pass still water and the ring, and let fewer particles into the plate.

| check | limit | wall particles | map | map meets it? |
| --- | --- | --- | --- | --- |
| still water, pressure at three depths | within 2 % | 0.3 to 0.6 % | 3.6 to 5.2 % too high | **no** |
| still water, fastest at the end | 9.9 mm/s | 0.03 | 17.4 | **no** |
| still water, all in the tank | 0 outside | 0 | 24 of 16 000 behind a wall, at most 0.37 spacings | **no** |
| ring, drag D at 2 mm | 0.75 to 1.25 | 0.753 | 0.882 | yes |
| ring, oil in a wall | 0.5 spacings | none | none; the closest stays 0.37 spacings in front | yes |
| jet, particles behind the plate at once | 4 | 93 | 514, at most 0.50 spacings | **no** |
| jet, wall gap | 0.0265 | 0.003 +- 0.002 | 0.029 +- 0.005 | cannot be told |
| jet, pressure layer | 0.065 | 0.004 +- 0.006 | 0.024 +- 0.013 | yes |
| jet, force on the wall | 1 +- 0.05 | 0.966 | 1.028 | yes |

D at 4 mm: 0.51 with the map, 0.42 with wall particles (not judged). `jet_off`, for information: 721 particles behind the plate (34 with wall particles), wall gap 0.094, pressure layer 0.19, force 1.16; none kept.
The "wall particles" jets are the stored M1-052 and M1-055 runs; tank and ring were run again on the same card and build.

![Fastest particle in still water, drag on the ring at 2 mm, and particles behind the plate of the jet, with wall particles and with the map](checks.png)

seen: [summary.json](summary.json), [records/](records), [histories/](histories).

## Why

**Still water: the weight that was left out is needed.**

- Water beside a vertical wall gets part of its support from the wall side. Without the weight of the liquid column there, the first layer starts with a quarter of gravity unsupported, the edge of floor and side with 0.6 of it or more ([posthoc.json](posthoc.json), host only).
- At a floor a small shift of the layer makes up for it. Along a side wall no shift can. The water there sinks: after 20 ms the first layer moves down at 6.8 mm/s on average and the rest up at 2.2. This circulation never stops, presses water into the floor and raises the pressure.
- With the weight added back, summed on the host over the true wall, the unsupported part along the wall drops from 0.25 to 0.015 of gravity. That shows the need. It is not in the solver and was not run.

**Jet: in the thin film on the plate nothing pushes back.**

- The wall's push is pressure times G. Away from the jet the film has no pressure, and suction is cut off. What is left is the dissipation and the rise in density as a particle closes in.
- At 0.96 s all 512 particles behind the plate are more than 2 m from the jet axis (the jet is 0.1 m wide) and slide at about 3.3 m/s; 79 % are at or below rest density. With wall particles all 89 are within 0.5 m of the axis and nearly stand still.
- They stay shallow, up to half a spacing. They do not run through the plate, but their number grows to the end.
- Why the film stays in front of wall particles was not tested. A likely part: rows of particles resist a film that slides close over them, the smooth wall does not.

**This is not an error of the map.** Its integrals are right ([premises.json](premises.json)). An exact wall has no push at zero pressure either, so the second choice of decision 0017, semi-analytic walls, would probably show the same film leak. This is an inference, not a test.

My forecast was wrong on still water (pass expected) and on the jet (fewer particles expected, five times as many found). The ring came out just above the forecast of 0.65 to 0.85.

## Formulas

Checked on the host before any kernel code, against wall cubes of 0.05 spacings at the floor, the rim, the disk edge and the concave outer wall of the ring.

- **Pressure, friction and density rate of the study are right:** within 0.15 % of the same term at a flat wall. Sliding along the rim gives no push (sideways share 5e-6). Force on the body is the opposite of that on the oil; pressure gives no torque on the disk.
- **One term was missing in the study.** When the wall's pressure is floored and the oil's is not, the density rate also has -(p_i - p_w)/c M, with M = integral of |W'|. So a node holds seven numbers: S, G (3), L, M, distance.
- **"Dissipation once, along the normal" is not the same as the sum over pairs:** pairs give 0.69 to 0.96 of it without the limiter and 0.52 to 0.93 with it, from 0.25 to 2.5 spacings. It was built as decided.
- Friction torque on a body is taken at the nearest surface point, so it differs from that on the oil by the distance between them.

## Where each check gets its wall

The packet expected `scene.rs` for all but the ring. In fact still water is built by `Solver::new`, the jet by `dam_break.rs` and the ring by `couette.rs`, so `dam_break.rs` had to be touched too. Boxes: everything outside a box. Ring: a cylinder and everything outside a larger one. Scenes: housing, cylinders, and boxes with the window cut out; they are tested, not judged here. Gears, tank drain and gear sump are refused.

## What the option refuses

Tension control (M1-078), the profile of M1-074, the rules of M1-069 and of M1-055 (distance to each wall particle), wall velocity other than mirror, wall pressure other than pair, wall acceleration, the central viscosity form, and a map above 1 GB per body. Suction floor, shifting, density reset, kernel-sum switch and update order work with the map and are tested.

## Cost

| case | ms per step, walls / map | device memory, walls / map | map |
| --- | --- | --- | --- |
| still water, 16 000 liquid | 6.87 / 6.71 | 36 / 36 MB | 1.3 MB |
| ring 4 mm, 14 556 | 4.86 / 4.67 | 36 / 36 MB | 0.7 MB |
| ring 2 mm, 26 688 | 7.87 / 7.15 | 69 / 36 MB | 2.1 MB |
| jet, 116 000, 0.05 s | 209 / 208 | 237 / 304 MB | 181 MB |

- **The map is not slower and hardly faster.** The jet pair was measured while another job used the same card, and most of its time goes into the gauges that are read every step. The other rows had the card alone.
- Dense maps of the splash case at 2 mm: 383 MB housing, 59 MB collector tank, 35 MB disk. At 1.5 mm 863 MB for the housing. At 1 mm the housing is beyond the bound and is refused.

## Option off

- The ring with wall particles, 4 and 2 mm, repeats the M1-056 records in every field that is not a time, a path, a revision or a memory size.
- All 33 kernels of `wcsph.cu` on main compile to the same code ([same_kernels.py](same_kernels.py)); one is new.

## Needed before a splash run

1. **The weight of the liquid beside the wall** in the map (six more numbers per node, as the study says), then still water again.
2. **Something that keeps a film without pressure out of the wall.** The numbers point at the film, not at the push under pressure. A guard is the known candidate; decision 0017 keeps it as a backstop. This needs a planner decision.
3. Still water, the ring and the jet again, with the same limits.
4. Memory is enough for 2 mm. A finer housing needs a sparse map.

## Limits of this work

- One run per setting, no spread known. The wall gap of the jet lies on its limit.
- The shifting leaves out the tensile term for the wall. The rule "no shift at walls" uses S > 0.
- The tank's side walls go on above its rim in the map. No water gets there.
- Nothing here was compared with a measurement.

## Repeat

```
python3 -I premises.py premises.json                        # host, about 30 s
python3 make_cases.py                                       # cases/
gq run -c gpu.a2000#2:2GB -e 2m -- ./on_gpu.sh ./run_jobs.sh <bin dir> <runs dir> run:tank_map
python3 analyse.py <runs dir> <raw M1-047 walldens>         # summary.json, records/, histories/, checks.png
python3 posthoc.py posthoc.json
```

Jobs: `run:` tank, ring_4mm and ring_2mm, each with `_walls` and `_map`; `watch:jet_on_map`, `watch:jet_off_map`; `cost:jet_on:0.05`, `cost:jet_on_map:0.05`. `<bin dir>` holds `particlesimulation` and `m1052-watch` (M1-052/watch). `m1080-still` (still/) wrote `<runs dir>/still_tank_map`. Running `analyse.py` twice gave identical files.
