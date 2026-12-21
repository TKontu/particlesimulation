# Particle shift in single precision: rounding on the host

LLM-built (R26/A78), not expert-reviewed. Done before the kernel was final. No card was used: the source of the kernel, `kernels/wcsph.cu`, is compiled for the host and called with the particles of saved states.

**In mixed oil single precision changes a typical shift by 6 parts in a million. 6 of 342,965 particles sit so close to the edge of a surface class that they fall on the other side; the largest difference, 0.00022 of the spacing, is among them.**

## What was compared

For every liquid particle: the shift of one step from the pass in double precision (`ps_particle_shift_map`) and from the one in single precision (`ps_particle_shift_map_f32`), with the options of the locked scheme and the exact wall map. Before the projection at walls, which is the same double-precision pass for both. Two builds each: with and without joined products and sums (fused multiply-add), because the card may use either. The table gives the worse of the two.

| state | liquid | particles that change class | median difference, spacings | 99 % below | worst | worst without a change of class |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| mixed oil, `base_2mm` at 3.0 s | 342,965 | **6** | 1.9e-11 | 5.9e-10 | **2.2e-4** | 7.1e-8 |
| oil at rest, `rest_4mm` at 3.3 ms | 48,412 | 0 | 1.2e-12 | 1.3e-11 | 7.7e-11 | 7.7e-11 |
| its start lattice, at rest | 48,412 | 0 | 0 | 0 | 0 | 0 |
| its start lattice, all at a tenth of the speed of sound | 48,412 | 0 | 4.5e-9 | 2.1e-8 | 2.6e-8 | 2.6e-8 |

As a share of the shift itself, for shifts above a millionth of the spacing (below that, both are nothing):

| state | particles | median | 99 % below | worst | largest shift, spacings |
| --- | ---: | ---: | ---: | ---: | ---: |
| mixed oil | 248,122 | 5.7e-6 | 3.6e-5 | 48.5 | 0.0165 |
| oil at rest | 5,336 | 2.4e-6 | 1.3e-5 | 2.0e-5 | 3.2e-5 |
| start lattice, moving | 20,812 | 5.3e-6 | 8.7e-4 | 2.8e-3 | 0.0075 |

## What it says

- **The worst values come from the six particles at an edge.** The classes are cut at 0.4 and 0.9 of the kernel sum: below 0.4 there is no shift, between them only its part along the surface, from 0.9 on the whole of it. A particle at a cut to the last digits falls on either side, and its shift jumps. "48.5 times" is one with almost nothing along the surface and a small shift in full. The rule jumps in double precision as well.
- **2.2e-4 of the spacing is small beside the cap** of 0.05 spacings per step, and beside the largest shift in the same state, 0.0165.
- **A lattice at rest stays at rest, exactly.** The shift is proportional to the speed of the particle. A lattice that moves as a whole gets shifts of at most 2.6e-8 spacings from rounding, where double precision leaves about 1e-16.
- **This is one step.** How the difference grows over thousands of steps, and whether answers stay within their tolerances, is the question of the [card check](RULES.md).

## What stays in double precision, and why

| part | reason |
| --- | --- |
| difference of two positions, and the wrap along a periodic slab | a position has 7 digits in single precision. At 1 m from the origin that is 6e-8 m, 3e-5 of a 2 mm spacing, and more further out |
| distance to a wall particle, with `no_shift_at_walls` | one wall particle decides between a whole shift and none, and on a lattice it lies at exactly 2h. Not used by the locked scheme |
| everything after the sums: class, part along the surface, wall modes, cap | once per particle, not per pair. By the count of operations about 0.5 ms of a step of about 98 ms (an estimate, not measured) |
| S and G of the walls, read from the map | they are calculated in `kernels/wall_map.cu` by a pass of their own, which this option does not touch |
| projection at walls, `ps_wall_map_project_shift` | it is there to keep particles out of the wall; the same file, a pass of its own |

**No other double-precision part of the stage matters much for speed.** In the stage profile of sorted mixed oil the shift took 51 % of the card time; the sums over the wall map 3.4 % and the projection 2.7 %. After the pair sums, these two are the next candidates, worth at most 6 % together.

## Repeat

Reads two saved states in the data folder (read only), takes about a minute after the build. Build and run want a `cpu:4` lease.

```bash
cargo test --release -p particlesimulation --test shift_single_precision -- --ignored --nocapture
```

The states: `metrics/small_set/states/base_2mm_3s.bin` (SHA-256 `d003dc91…`) and `runs/M1-118/first_run/quick1/rest_4mm/states/record.state_0000000245.bin`, both under `/work/particlesimulation-data/validation`. Figures from revision `a96d4dd`.
