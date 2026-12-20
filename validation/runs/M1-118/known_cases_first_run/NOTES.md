# First run of the cases that were expected to fail (M1-118)

LLM-built (R26 planner; cases by R26/A60), not expert-reviewed. All figures: [summary.json](summary.json), with the SHA-256 of every raw file. Raw output: data folder, `validation/runs/M1-118/known_cases_first_run`. Cases and limits: [CASES](../../../metrics/small_set/CASES.md), sections 13 to 15.

Program `12f9dad`, one RTX A2000 12 GB (GPU 4) with nothing else on the card, one lease, one run per case, 2026-12-20.

## Result: 4 of 9 checks pass, 1 fails as known, 4 fail in the dam break

**`dam_5mm`, locked scheme for the first time, one draw.** Reference: Lobovsky et al. 2014, 100 tests.

| figure | locked scheme | older scheme, seven draws ([M1-031](../M1-031/NOTES.md)) | limit |
| --- | ---: | ---: | ---: |
| front speed, of sqrt(g H) | **1.787** | 1.605 to 1.614 | 1.40 to 1.72 |
| area peak at the wall, mb | **360** | 1472 to 2491 | 75 to 131 |
| later pressure over measured | **1.89** | 1.60 to 1.82 | 0.917 to 1.135 |
| impulse in 88 ms, mb s | **8.14** | 5.95 to 9.56 | 2.12 to 7.67 |

- The impact peak is at least four times smaller than before, and still 2.8 times the limit.
- **The front is now too fast.** It passed with the older scheme. The two differ in several options (exact wall map, limiter, shifting, density reset, no separate switch against wall suction), so this run does not say which one does it.
- One draw can show a failure. It could not have shown a pass of the pressure limits.

**`drain_n10`**: discharge coefficient 0.71879 against 0.60 to 0.63, the same to five digits as the record of [M1-033](../M1-033/NOTES.md). **`emitter_n10`**: what goes in comes out within 0.03 %. Both run with wall particles and the older scheme; the locked scheme is not tested there.

![Dam break, 5 mm, at 0.56 s](slices_dam.png)
