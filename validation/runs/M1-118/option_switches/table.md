# One option at a time: still water, the thin film, the jet on a plate

LLM-built, not expert-reviewed. Programs of `3dba429f6cc1100000b8e2174f4cccb185549ebc`. No time is judged.

## The film `film_thin`: which option throws oil off

**Answer by RULES.md: cannot be told**. oil is thrown off in every run: no option alone does it

| run | switched | thrown off | first at [s] | ends at [s] | lost |
| --- | ---: | ---: | ---: | ---: | ---: |
| `film_locked` | - | 101 of 768 | 0.792 | 1.106 (stopped by the program) | 88 |
| `film_corner_push` | corner push | 101 of 768 | 0.792 | 1.106 (stopped by the program) | 88 |
| `film_shift_at_walls` | shift at walls | 99 of 768 | 0.792 | 1.103 (stopped by the program) | 88 |
| `film_density_reset` | density reset | 102 of 768 | 0.792 | 1.107 (stopped by the program) | 88 |
| `film_density_diffusion` | density diffusion | 105 of 768 | 0.792 | 1.106 (stopped by the program) | 88 |
| `film_inward_damping` | inward damping | 101 of 768 | 0.830 | 1.151 (stopped by the program) | 86 |

## The jet `jet_032`: which option raises the pressure at the plate

**Answer by RULES.md: one option**: inward damping

Force over the momentum flux of the jet, 0.15 to 0.3 s; exact 1.

| run | switched | from the pressure, all readings | negative ones set to zero | negative readings | from the momentum lost |
| --- | ---: | ---: | ---: | ---: | ---: |
| `jet_locked` | - | 1.323 | 1.600 | 29 % | 0.9995 |
| `jet_corner_push` | corner push | 1.323 | 1.600 | 29 % | 0.9995 |
| `jet_shift_at_walls` | shift at walls | 1.323 | 1.603 | 29 % | 0.9995 |
| `jet_density_reset` | density reset | 1.350 | 1.350 | 2 % | 1.0010 |
| `jet_density_diffusion` | density diffusion | 1.345 | 1.624 | 29 % | 0.9995 |
| `jet_inward_damping` | inward damping | 0.983 | 1.001 | 32 % | 1.0019 |
| `jet_dissipation_along_the_normal` | dissipation along the normal | 1.323 | 1.600 | 29 % | 0.9995 |
| `jet_negative_wall_pressure` | negative wall pressure | 1.273 | 1.356 | 37 % | 1.0027 |
| `jet_tension_floor` | tension floor | 1.342 | 1.349 | 24 % | 1.0016 |

## Still water `tank_h40`: does the corner push move it

**Answer by RULES.md: one option**: corner push

The limit of 9.9 mm/s at the end is met by 0 of 5 runs with the corner push and by 0 of 5 without it. Speeds of the fastest particle in mm/s.

| run | switched | order in memory | mean after 1.0 s | largest | at 1.5 s | worst pressure error [%] | the fastest is in |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `still_with_corner_push_3` | - | 3 | 111.2 | 483.3 | 43.6 | 1.66 | edge 61, corner 7 |
| `still_without_corner_push_3` | corner push | 3 | 17.5 | 24.3 | 22.7 | 1.61 | inside 8, one wall 33, edge 24, corner 3 |
| `still_with_corner_push_4` | - | 4 | 319.6 | 621.3 | 70.7 | 1.71 | edge 2, corner 66 |
| `still_without_corner_push_4` | corner push | 4 | 17.8 | 32.2 | 22.0 | 1.66 | inside 10, one wall 28, edge 24, corner 6 |
| `still_with_corner_push_5` | - | 5 | 207.8 | 512.9 | 139.7 | 1.58 | edge 28, corner 40 |
| `still_without_corner_push_5` | corner push | 5 | 18.9 | 33.7 | 17.0 | 1.61 | inside 29, one wall 21, edge 18 |
| `still_with_corner_push_6` | - | 6 | 323.9 | 702.5 | 315.8 | 2.00 | corner 68 |
| `still_without_corner_push_6` | corner push | 6 | 18.2 | 29.9 | 16.2 | 1.48 | inside 17, one wall 39, edge 12 |
| `still_with_corner_push_7` | - | 7 | 84.3 | 330.5 | 73.4 | 1.71 | one wall 1, edge 56, corner 11 |
| `still_without_corner_push_7` | corner push | 7 | 18.0 | 29.8 | 15.7 | 1.53 | inside 26, one wall 23, edge 17, corner 2 |
