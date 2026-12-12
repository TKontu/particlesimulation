# Scheme change: present defaults (M1-007, M1-011, M1-012) against limiter, diffusion, shifting, pressure floors (M1-017)

LLM-built table (validation/metrics/scheme_change/compare.py). A missing, stopped, refused or smoke run is never a pass.

- **before**: all options off. Code: 0d7d413f1a37, 25cc134f9abf, 2f27072f3ed4, bb3885d184a2.
- **after**: riemann_dissipation_limiter true, density_diffusion_delta 0.1, particle_shifting 2.0, wall_pressure_non_negative true, tensile_pressure_floor_pa 0.0. Code: c289b70bd05b.

## Regressions

| run | check | limit | before | after |
| --- | --- | --- | --- | --- |
| hydrostatic | largest pressure error at 0.25, 0.5, 0.75 H | 0.02 | 0.00558 **pass** | **missing** |
| hydrostatic | fastest particle at rest, m/s | 0.0099 | 3.26e-05 **pass** | **missing** |
| hydrostatic | particles lost | 0 | 0 **pass** | **missing** |
| couette | largest profile error / (omega R1) | 0.03 | 0.0023 **pass** | **missing** |
| couette | inner torque error | 0.03 | 0.00519 **pass** | **missing** |
| couette | particles lost | 0 | 0 **pass** | **missing** |
| tank_q55 | integrity checks failed, of 5 | 0 | 0 **pass** | **missing** |
| tank_flood | integrity checks failed, of 5 | 0 | 0 **pass** | **missing** |
| tank_flood | verdict at 160 mL/s | flooding | flooding **pass** | **missing** |
| **all** | | | **pass** | **not passed** |

Drain at 55 mL/s, not a regression (never steady so far): flooding before, missing after.

## Dam-break scores

Median (min-max) over the scored runs.

| score | limit | before | after |
| --- | --- | --- | --- |
| front speed / sqrt(gH) | 1.4-1.72 | 0.2934 (0.2934-0.2934), n 1 **fail** (n < 3) | 1.641 (1.641-1.641), n 1 **pass** (n < 3) |
| impulse, paper's definition / 88 ms, mb s | 2.12-7.67, both | **not scored** (no impact in any record) | 3.001 (3.001-3.001), n 1 / 9.987 (9.987-9.987), n 1 **fail** (n < 3) |
| sensor-area peak, mb | 75.1-131 | **not scored** (no impact in any record) | **not scored** (no sensor-area probe) |
| pressure 10-88 ms / measured | 0.917-1.13 | **not scored** (no impact in any record) | 1.785 (1.785-1.785), n 1 **fail** (n < 3) |
| **all four** | | **fail** | **fail** |
| runs scored / planned, stopped | | 1 / 1, 0 | 1 / 1, 0 |

## Cost

Peak memory is the fall in free device memory, so other processes on the device add to it.

| run | steps before | steps after | wall s before | wall s after | peak MB before | peak MB after |
| --- | --- | --- | --- | --- | --- | --- |
| hydrostatic | 24653 | missing | 192.4 | missing | 69.21 | missing |
| couette | 10667 | missing | 383.8 | missing | 69.21 | missing |
| tank_q55 | 48400 | missing | 333.9 | missing | 69.21 | missing |
| tank_flood | 10400 | missing | 68.17 | missing | 102.8 | missing |
| dam_break_nom | 35200 | 35200 | 1551 | 4556 | 102.8 | 509 |
| **sum, runs with a time** | | | 2529 (5 runs) | 4556 (1 runs) | | |

Device: NVIDIA RTX A2000 12GB before, NVIDIA RTX A2000 12GB after.

## Missing, stopped or refused

- after, hydrostatic: no committed record at this setting
- after, couette: no committed record at this setting
- after, tank_q55: no committed record at this setting
- after, tank_flood: no committed record at this setting
