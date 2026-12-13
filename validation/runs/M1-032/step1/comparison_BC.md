# Scheme change: B against C

LLM-built table (validation/metrics/scheme_change/compare.py). A missing, stopped, refused or smoke run is never a pass.

- **before**: density_diffusion_delta 0.1. Code: d8e4130c8d54.
- **after**: riemann_dissipation_limiter true, density_diffusion_delta 0.1. Code: d8e4130c8d54.

## Regressions

| run | check | limit | before | after |
| --- | --- | --- | --- | --- |
| hydrostatic | largest pressure error at 0.25, 0.5, 0.75 H | 0.02 | 0.00545 **pass** | 0.00731 **pass** |
| hydrostatic | fastest particle at rest, m/s | 0.0099 | 3.27e-05 **pass** | 0.00623 **pass** |
| hydrostatic | particles lost | 0 | 0 **pass** | 0 **pass** |
| couette | largest profile error / (omega R1) | 0.03 | 0.00231 **pass** | 0.0023 **pass** |
| couette | inner torque error | 0.03 | 0.00521 **pass** | 0.0461 **fail** |
| couette | particles lost | 0 | 0 **pass** | 0 **pass** |
| tank_q55 | integrity checks failed, of 5 | 0 | 0 **pass** | **stopped** |
| tank_flood | integrity checks failed, of 5 | 0 | **stopped** | **stopped** |
| tank_flood | verdict at 160 mL/s | flooding | **stopped** | **stopped** |
| **all** | | | **not passed** | **not passed** |

Drain at 55 mL/s, not a regression (never steady so far): flooding before, missing after.

## Dam-break scores

Median (min-max) over the scored runs.

| score | limit | before | after |
| --- | --- | --- | --- |
| front speed / sqrt(gH) | 1.4-1.72 | 0.2517 (0.2517-0.2517), n 3 **fail** | **not scored** (no run covers it) |
| impulse, paper's definition / 88 ms, mb s | 2.12-7.67, both | **not scored** (no impact in any record) | **not scored** (no impact in any record) |
| sensor-area peak, mb | 75.1-131 | **not scored** (no impact in any record) | **not scored** (no impact in any record) |
| pressure 10-88 ms / measured | 0.917-1.13 | **not scored** (no impact in any record) | **not scored** (no impact in any record) |
| **all four** | | **fail** | **not decided** |
| runs scored / planned, stopped | | 3 / 3, 0 | 3 / 3, 3 |

## Cost

Peak memory is the fall in free device memory, so other processes on the device add to it.

| run | steps before | steps after | wall s before | wall s after | peak MB before | peak MB after |
| --- | --- | --- | --- | --- | --- | --- |
| hydrostatic | 24653 | 24653 | 224.1 | 200.8 | 69.21 | 69.21 |
| couette | 10667 | 10667 | 392.5 | 352 | 69.21 | 69.27 |
| tank_q55 | 48400 | stopped | 377.5 | 7.1 | 69.21 | stopped |
| tank_flood | stopped | stopped | 74.3 | 4 | stopped | stopped |
| dam_break_nom | 56321 | stopped | 2994 | 870.8 | 102.8 | stopped |
| dam_break_p1e-6 | 56321 | stopped | 3103 | 871.1 | 102.8 | stopped |
| dam_break_m1e-6 | 56321 | stopped | 2893 | 936.4 | 102.8 | stopped |
| **sum, runs with a time** | | | 10058 (7 runs) | 3242 (7 runs) | | |

Device: NVIDIA RTX A2000 12GB before, NVIDIA RTX A2000 12GB after.

## Missing, stopped or refused

- after, tank_q55: error: max |u| = 2.021428404677698 m/s exceeds 0.1 c0 = 1.5 m/s at step 950; first exceeding particle 2414 at step 931: sound speed assumption broken
- before, tank_flood: error: max |u| = 9478454.904859405 m/s exceeds 0.1 c0 = 1.5 m/s at step 9950; first exceeding particle 13554 at step 9913: sound speed assumption broken
- after, tank_flood: error: max |u| = 3.7047299178024233 m/s exceeds 0.1 c0 = 1.5 m/s at step 600; first exceeding particle 6059 at step 554: sound speed assumption broken
- after, dam_break_nom: stopped early
- after, dam_break_p1e-6: stopped early
- after, dam_break_m1e-6: stopped early
