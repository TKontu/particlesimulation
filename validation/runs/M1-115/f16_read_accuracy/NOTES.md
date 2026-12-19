# M1-115 step 4, host-only part: is a half-precision wall map accurate enough?

LLM-built (R26/A52 executor), not expert-reviewed. No GPU was used, and the solver is unchanged: it still stores, uploads and reads `f32`. Test code at `4d5892f`. All figures: [summary.json](summary.json).

## Answer

**Yes. Storing the 14 numbers per node as IEEE half floats does not cost a read-accuracy limit.** The existing checks pass on the rounded maps with their limits unchanged (`0.02` in S, `0.10` of a full push in G). On the walls of the M1-035 and FZG C-PT cases the worst errors of the two formats agree to `0.00003` in S and `0.00018` in G. On this criterion the GPU part of step 4 is worth building.

**A separate finding, not caused by half floats:** the `f32` map itself misses the S limit beside edges and corners, by up to `0.0236` against `0.02`, and on the gears the limit in d of the existing test, by up to `0.231` against `0.2` (bold below). The existing checks do not show it, probably because they spread their places evenly and few lie near a corner. The half-precision map misses the same limits at the same walls, by the same amount to within the rounding. No limit was changed.

## Read accuracy

Worst absolute error of the host read (`WallMap::read`, linear interpolation) against `exact_sample` at the same place, for places 0.5 to 3.2 spacings in front of the wall. S has no unit, G is a share of a full push (`0.5 / spacing`), d is in spacings. The limits in S and G are those of M1-079; the limit in d is the one the existing test `map_reads_the_true_wall` uses. L, M and T stay within that test's limits in both formats and are in summary.json.

The existing checks, at their own shapes and places (smoothing length 1.5 spacings, pinion 1.3):

| wall | spacing [mm] | nodes | places | S, f32 | S, half | G, f32 | G, half | d, f32 | d, half |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| *limit* | | | | *0.02* | *0.02* | *0.10* | *0.10* | *0.2* | *0.2* |
| disk | 2 | 57 x 57 x 41 | 802 | 0.01108 | 0.01106 | 0.02362 | 0.02358 | 0.1246 | 0.1246 |
| ring | 2 | 69 x 69 x 1 | 858 | 0.01206 | 0.01205 | 0.02342 | 0.02349 | 0.1172 | 0.1171 |
| tank | 2 | 55 x 45 x 15 | 373 | 0.01814 | 0.01817 | 0.02409 | 0.02409 | 0.0998 | 0.0998 |
| box with a window | 2 | 55 x 55 x 55 | 1295 | 0.01332 | 0.01334 | 0.02235 | 0.02236 | 0.0975 | 0.0975 |
| pinion | 2 | 99 x 99 x 29 | 180 | 0.01650 | 0.01649 | 0.02137 | 0.02140 | 0.0263 | 0.0264 |

The whole walls of the cases as the solver gets them (smoothing length 1.5 spacings). The places lie within 4 spacings of faces, edges and corners, so this is a harder check:

| wall | spacing [mm] | nodes | places | S, f32 | S, half | G, f32 | G, half | d, f32 | d, half |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| *limit* | | | | *0.02* | *0.02* | *0.10* | *0.10* | *0.2* | *0.2* |
| housing | 3 | 279 x 193 x 85 | 1626 | **0.02277** | **0.02281** | 0.02913 | 0.02911 | 0.1254 | 0.1254 |
| disk | 3 | 125 x 125 x 35 | 9212 | 0.01126 | 0.01126 | 0.02864 | 0.02870 | 0.1196 | 0.1195 |
| tank box | 3 | 71 x 193 x 60 | 8142 | **0.02103** | **0.02100** | 0.03191 | 0.03189 | 0.1348 | 0.1349 |
| FZG pinion | 3 | 73 x 73 x 27 | 9711 | **0.02168** | **0.02167** | 0.04007 | 0.04005 | **0.2311** | **0.2311** |
| FZG wheel | 3 | 97 x 97 x 27 | 9771 | **0.02284** | **0.02280** | 0.04089 | 0.04084 | **0.2291** | **0.2291** |
| housing | 2 | 409 x 281 x 119 | 1626 | **0.02277** | **0.02281** | 0.02913 | 0.02911 | 0.1254 | 0.1254 |
| disk | 2 | 177 x 177 x 41 | 9212 | 0.01115 | 0.01118 | 0.02844 | 0.02855 | 0.1247 | 0.1247 |
| tank box | 2 | 95 x 281 x 79 | 8140 | **0.02364** | **0.02363** | 0.02928 | 0.02926 | 0.1435 | 0.1433 |
| FZG pinion | 2 | 99 x 99 x 29 | 9425 | **0.02128** | **0.02125** | 0.04056 | 0.04053 | **0.2117** | **0.2115** |
| FZG wheel | 2 | 135 x 135 x 29 | 9552 | **0.02283** | **0.02283** | 0.03900 | 0.03898 | **0.2088** | **0.2086** |
| housing | 1.5 | 541 x 371 x 155 | 1626 | **0.02277** | **0.02281** | 0.02913 | 0.02911 | 0.1254 | 0.1254 |
| disk | 1.5 | 233 x 233 x 51 | 9212 | 0.01137 | 0.01139 | 0.03013 | 0.03030 | 0.1166 | 0.1162 |
| tank box | 1.5 | 124 x 371 x 103 | 8140 | **0.02100** | **0.02100** | 0.02930 | 0.02932 | 0.1429 | 0.1428 |
| FZG pinion | 1.5 | 127 x 127 x 37 | 9056 | 0.01920 | 0.01920 | 0.03106 | 0.03111 | **0.2215** | **0.2211** |
| FZG wheel | 1.5 | 175 x 175 x 37 | 9213 | 0.01986 | 0.01987 | 0.02999 | 0.03000 | **0.2151** | **0.2152** |

The housing gives the same figures at every spacing because its faces lie on whole spacings and everything scales with the spacing.

Why the two formats agree: the largest rounding of a node is `2.4e-4` in S and `2.4e-4` in a component of G. The weights of the interpolation add up to 1, so no read anywhere in these maps can change by more than `0.00025` in S or `0.00084` in G.

## The distance d

d is held within the support (2 h, so 3 spacings), which bounds the loss of resolution. Worst rounding over all nodes of all maps, in spacings:

| distance from the surface | below 0.5 | 0.5 to 1 | 1 to 2 | 2 to 3 |
| --- | ---: | ---: | ---: | ---: |
| worst rounding of d | 1.2e-4 | 2.4e-4 | 4.9e-4 | 9.8e-4 |

- **Overflow: none.** The largest value stored in any map is `3.0`; the largest half float is `65504`.
- **`S_lat` lattice** (housing, tank box, gears: the kernel takes the sign of d at the lattice points): `0` of `780490` points within one spacing of a surface change sign. This is an observation, not a guarantee: on the pinion at 1.5 mm one point lies `1.0e-4` spacings from the surface, closer than the rounding. One changed point would move `S_lat` by up to `0.10` for liquid half a spacing away (arithmetic: `W dp^3`).
- **Guard** (host oracle `guard`): of `24858` places put back by either map, `1` is put back by only one of them. The guard's margin (`1e-5` spacings) is smaller than the rounding, so liquid lands on the rounded surface, up to about `2e-4` spacings from the `f32` one. Where the way out is ambiguous (edges) the two landing places differ more, at most `0.23` spacings (wheel, 2 mm); the deepest place behind the true surface is no deeper than with `f32` by more than `1.8e-4` spacings.
- **Slope of d** (turns the shift and the push at corners): its direction changes by at most `0.35` degrees.

## The check can fail

- With 3 significant bits instead of 11 the same check fails at every wall; the tests assert this in every run.
- Replacing the conversion by 3-bit rounding makes the three map tests fail; dropping the rounding to even (cutting the bits off) makes the conversion test fail. Both were tried by hand and undone.
- The conversion test covers every finite half float and the middle between every two neighbours, besides subnormals, overflow and signed zero.

## What only a GPU run can show

- That the device converts and interpolates the stored halves as this host model does, in `f32` arithmetic.
- The map bytes and peak memory on the device. Half the map bytes (28 instead of 56 per node) is arithmetic, not a measurement.
- Speed, in either direction. Nothing here says anything about it.
- Parity of a flow (M1-115 acceptance 3): torque, window oil, ledger and guard use over a run. Reads were only compared one at a time here, not over the steps of a run.

## Repeat

```sh
# in the regular suite: corner pieces of the housing and the tank box (3, 2, 1.5 mm), disk and pinion (3, 2 mm)
cargo test -p particlesimulation --lib half_float
# the tables above: whole maps, about 6 GB of memory; one JSON line per row of summary.json
cargo test --release -p particlesimulation --lib half_float_maps_for_the_record -- --ignored --nocapture
```

The walls come from `cases/splash_collector/splash_collector.json` with the changes of `validation/runs/M1-050/make_cases.py`, and the gears from `validation/data/fzg_cpt/rig.csv`. Map sizes at 1.5 mm (housing 541 x 371 x 155) equal those of the [M1-110](../../M1-110/NOTES.md) run.
