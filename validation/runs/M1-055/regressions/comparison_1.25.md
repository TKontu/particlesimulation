# Scheme change: after against reg_1.25

LLM-built table (validation/metrics/scheme_change/compare.py). A missing, stopped, refused or smoke run is never a pass.

- **before**: wall_density_prescribed_velocity true. Code: 54bf4e8ff2b2.
- **after**: wall_density_prescribed_velocity true, wall_density_ghost_within_spacings 1.25. Code: b939b5f5c5b7.

## Regressions

| run | check | limit | before | after |
| --- | --- | --- | --- | --- |
| hydrostatic | largest pressure error at 0.25, 0.5, 0.75 H | 0.02 | 0.00637 **pass** | 0.00639 **pass** |
| hydrostatic | fastest particle at rest, m/s | 0.0099 | 3.96e-05 **pass** | 3.97e-05 **pass** |
| hydrostatic | particles lost | 0 | 0 **pass** | 0 **pass** |
| couette | largest profile error / (omega R1) | 0.03 | 0.00231 **pass** | 0.00275 **pass** |
| couette | inner torque error | 0.03 | 0.00523 **pass** | 0.00625 **pass** |
| couette | particles lost | 0 | 0 **pass** | 0 **pass** |
| tank_q55 | integrity checks failed, of 5 | 0 | 0 **pass** | 0 **pass** |
| tank_flood | integrity checks failed, of 5 | 0 | 0 **pass** | 0 **pass** |
| tank_flood | verdict at 160 mL/s | flooding | flooding **pass** | flooding **pass** |
| **all** | | | **pass** | **pass** |

Drain at 55 mL/s, not a regression (never steady so far): flooding before, flooding after.

## Dam-break scores

Median (min-max) over the scored runs.

| score | limit | before | after |
| --- | --- | --- | --- |
| front speed / sqrt(gH) | 1.4-1.72 | **missing** | **missing** |
| impulse, paper's definition / 88 ms, mb s | 2.12-7.67, both | **missing** | **missing** |
| sensor-area peak, mb | 75.1-131 | **missing** | **missing** |
| pressure 10-88 ms / measured | 0.917-1.13 | **missing** | **missing** |
| **all four** | | **missing** | **missing** |
| runs scored / planned, stopped | | 0 / 0, 0 | 0 / 0, 0 |

## Cost

Peak memory is the fall in free device memory, so other processes on the device add to it.

| run | steps before | steps after | wall s before | wall s after | peak MB before | peak MB after |
| --- | --- | --- | --- | --- | --- | --- |
| hydrostatic | 24653 | 24653 | 452.3 | 168 | 69.21 | 35.65 |
| couette | 10667 | 10667 | 731.5 | 305.9 | 69.21 | 69.21 |
| tank_q55 | 48200 | 48400 | 629.3 | 288.3 | 69.21 | 35.65 |
| tank_flood | 10200 | 10400 | 129 | 60.59 | 102.8 | 102.8 |
| **sum, runs with a time** | | | 1942 (4 runs) | 823 (4 runs) | | |

Device: NVIDIA RTX A2000 12GB before, NVIDIA RTX A2000 12GB after.
