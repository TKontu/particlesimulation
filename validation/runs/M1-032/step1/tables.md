# M1-032 step 1: tables

LLM-built (analyse.py). One run per regression and setting, three draws of the dam break. n: runs behind a value.

## Regressions

| run | check | limit | A | B | C |
| --- | --- | --- | --- | --- | --- |
| hydrostatic | largest pressure error at 0.25, 0.5, 0.75 H | 0.02 | 0.00558 pass | 0.00545 pass | 0.00731 pass |
| hydrostatic | fastest particle at rest, m/s | 0.0099 | 3.26e-05 pass | 3.27e-05 pass | 0.00623 pass |
| hydrostatic | particles lost | 0 | 0 pass | 0 pass | 0 pass |
| couette | largest profile error / (omega R1) | 0.03 | 0.0023 pass | 0.00231 pass | 0.0023 pass |
| couette | inner torque error | 0.03 | 0.00519 pass | 0.00521 pass | 0.0461 fail |
| couette | particles lost | 0 | 0 pass | 0 pass | 0 pass |
| tank_q55 | integrity checks failed, of 5 | 0 | 0 pass | 0 pass | stopped |
| tank_flood | integrity checks failed, of 5 | 0 | 0 pass | stopped | stopped |
| tank_flood | verdict at 160 mL/s | flooding | flooding pass | stopped | stopped |

## Dam break, median (range)

| score | A | B | C |
| --- | --- | --- | --- |
| front | 0.2516 (0.2516-0.2516), n 3 **fail** | 0.2517 (0.2517-0.2517), n 3 **fail** | **not scored** (no run covers it) |
| impulse | **not scored** (no impact in any record) | **not scored** (no impact in any record) | **not scored** (no impact in any record) |
| area_peak | **not scored** (no impact in any record) | **not scored** (no impact in any record) | **not scored** (no impact in any record) |
| later | **not scored** (no impact in any record) | **not scored** (no impact in any record) | **not scored** (no impact in any record) |
| runs planned / with history / stopped | 3 / 3 / 0 | 3 / 3 / 0 | 3 / 3 / 3 |

## Still water

| setting | pressure error (limit 2 %) | fastest particle at the end, mm/s (limit 9.90) | speed limit | largest in the last 0.25 s, mm/s | particles lost |
| --- | --- | --- | --- | --- | --- |
| A, today's defaults | 0.56 % | 0.0326 | **passes** | 0.0388 | 0 |
| B, density diffusion | 0.54 % | 0.0327 | **passes** | 0.0387 | 0 |
| C, density diffusion and limiter | 0.73 % | 6.23 | **passes** | 9.36 | 0 |
| limiter alone | 0.76 % | 8.56 | **passes** | 9.33 | 0 |
| shifting alone | 0.56 % | 0.029 | **passes** | 0.0331 | 0 |
| M1-029 option set | 0.80 % | 6.77 | **passes** | 7.86 | 0 |

## Cost

| run | A steps | B steps | C steps | A wall s | B wall s | C wall s | A ms/step | B ms/step | C ms/step |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hydrostatic | 24653 | 24653 | 24653 | 168 | 224 | 201 | 6.8 | 9.1 | 8.1 |
| couette | 10667 | 10667 | 10667 | 332 | 392 | 352 | 31.1 | 36.8 | 33.0 |
| tank_q55 | 48400 | 48400 | 950 (stopped) | 340 | 377 | 7 | 7.0 | 7.8 | 7.5 |
| tank_flood | 10400 | 9950 (stopped) | 600 (stopped) | 72 | 74 | 4 | 6.9 | 7.5 | 6.7 |
| dam_break_nom | 56321 | 56321 | 19140 (stopped) | 2761 | 2994 | 871 | 49.0 | 53.2 | 45.5 |
| dam_break_p1e-6 | 56321 | 56321 | 19140 (stopped) | 2792 | 3103 | 871 | 49.6 | 55.1 | 45.5 |
| dam_break_m1e-6 | 56321 | 56321 | 19140 (stopped) | 2797 | 2893 | 936 | 49.7 | 51.4 | 48.9 |
| **sum** | | | | 9262 | 10058 | 3242 | | | |

## Stopped runs

- B, tank_flood: error: max |u| = 9478454.904859405 m/s exceeds 0.1 c0 = 1.5 m/s at step 9950; first exceeding particle 13554 at step 9913: sound speed assumption broken
- C, tank_q55: error: max |u| = 2.021428404677698 m/s exceeds 0.1 c0 = 1.5 m/s at step 950; first exceeding particle 2414 at step 931: sound speed assumption broken
- C, tank_flood: error: max |u| = 3.7047299178024233 m/s exceeds 0.1 c0 = 1.5 m/s at step 600; first exceeding particle 6059 at step 554: sound speed assumption broken
- C, dam_break_nom: error: max |u| = 8.075321935472079 m/s exceeds 0.1 c0 = 8 m/s at step 19140; first exceeding particle 9839 at step 19138: sound speed assumption broken (last sample 0.408 s)
- C, dam_break_p1e-6: error: max |u| = 8.079337739850182 m/s exceeds 0.1 c0 = 8 m/s at step 19140; first exceeding particle 2639 at step 19138: sound speed assumption broken (last sample 0.408 s)
- C, dam_break_m1e-6: error: max |u| = 8.071278023479184 m/s exceeds 0.1 c0 = 8 m/s at step 19140; first exceeding particle 24239 at step 19138: sound speed assumption broken (last sample 0.408 s)
