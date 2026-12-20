# Still water: which option keeps it in motion

LLM-built, not expert-reviewed. Program `cc6c0d429348b5c21006931d6059e3e560d9a510`, case `tank_h40` (16 000 particles, 1.5 s, damped to 1.0 s). Speeds in mm/s; the limit of the case is 9.9. No time is judged.

**Answer by RULES.md: cannot be told**. the order in memory alone moves the mean by a factor of 5.82, more than 2; m1_099: stopped: over the time limit of 900 s: no output; m1_099_with_corner_push: missing: not run; m1_099_with_locked_shift: missing: not run; m1_099_with_density_reset: missing: not run

| run | switched | mean of the fastest after 1.0 s | largest | at 1.5 s | worst pressure error [%] | the fastest is in |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `locked` | - | 376.9 | 594.6 | 295.4 | 1.74 | corner 68 |
| `locked_order_1` | - | 339.9 | 754.4 | 288.0 | 1.92 | edge 1, corner 67 |
| `locked_order_2` | - | 64.7 | 197.7 | 30.9 | 1.61 | edge 49, corner 19 |
| `m1_099` | - | **stopped**: over the time limit of 900 s: no output | - | - | - | - |
| `locked_without_corner_push` | corner push | 18.1 | 33.9 | 21.4 | 1.53 | inside 13, one wall 28, edge 27 |
| `locked_with_m1_099_shift` | shift at walls | 61.6 | 148.2 | 32.2 | 1.70 | edge 68 |
| `locked_without_density_reset` | density reset | 59.0 | 193.7 | 135.3 | 0.77 | one wall 2, edge 65, corner 1 |
| `locked_without_density_diffusion` | density diffusion | 70.0 | 423.6 | 50.6 | 1.91 | edge 61, corner 7 |
| `locked_with_inward_damping` | inward damping | 142.1 | 623.7 | 412.9 | 1.71 | edge 52, corner 16 |
| `m1_099_with_corner_push` | corner push | **missing**: not run | - | - | - | - |
| `m1_099_with_locked_shift` | shift at walls | **missing**: not run | - | - | - | - |
| `m1_099_with_density_reset` | density reset | **missing**: not run | - | - | - | - |

## What each option did alone

Out: the mean falls below a quarter of the smallest locked one. Into: it rises above four times that of M1-099's options.

| option | out of the locked scheme | into M1-099's options |
| --- | ---: | ---: |

## Where it moves

All saved states from 1.0 s on. Edge and corner: two or three walls within 3 spacings.

| run | inside: fastest, rms, share above the limit | one wall: fastest, rms, share above the limit | edge: fastest, rms, share above the limit | corner: fastest, rms, share above the limit | top three layers: fastest |
| --- | ---: | ---: | ---: | ---: | ---: |
| `locked` | 24.4, 2.83, 0.3 % | 29.8, 3.35, 0.9 % | 242.2, 6.58, 6.8 % | 567.3, 55.39, 38.5 % | 40.0 |
| `locked_order_1` | 23.7, 2.64, 0.2 % | 26.7, 3.04, 0.5 % | 57.6, 5.23, 4.8 % | 548.6, 46.77, 34.3 % | 44.3 |
| `locked_order_2` | 23.9, 2.59, 0.1 % | 22.4, 2.87, 0.3 % | 124.1, 4.57, 2.3 % | 57.6, 7.38, 9.1 % | 124.1 |
| `locked_without_corner_push` | 16.7, 2.58, 0.1 % | 21.4, 2.60, 0.1 % | 16.0, 2.48, 0.2 % | 7.7, 1.40, 0.0 % | 10.7 |
| `locked_with_m1_099_shift` | 18.6, 2.72, 0.2 % | 22.0, 3.02, 0.3 % | 111.5, 4.78, 3.3 % | 25.4, 4.89, 4.2 % | 49.4 |
| `locked_without_density_reset` | 12.7, 2.33, 0.1 % | 22.8, 2.64, 0.2 % | 135.3, 4.21, 1.7 % | 25.3, 5.36, 6.1 % | 13.5 |
| `locked_without_density_diffusion` | 16.5, 2.61, 0.1 % | 40.6, 2.94, 0.3 % | 225.7, 5.22, 2.8 % | 29.2, 5.72, 7.2 % | 67.6 |
| `locked_with_inward_damping` | 26.9, 2.66, 0.3 % | 39.0, 3.22, 0.7 % | 130.3, 6.17, 5.1 % | 412.9, 20.60, 12.4 % | 51.1 |

**The run `locked` repeats the record of the program digit for digit.**
