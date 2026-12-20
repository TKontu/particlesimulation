# Check of the reach test (M1-115 step 1): kept

LLM-built (R26/A63; check by the R26 planner), not expert-reviewed. All figures: [summary.json](summary.json), made by [analyse.py](analyse.py), with the SHA-256 of every record. Raw output: data folder, `validation/runs/M1-115/reach_test_result/run1`. Rules, fixed before the run: [RULES.md](../reach_test/RULES.md).

Old program `93846dc` (A), new program `02488bc` with `wcsph.wall_map_reach_test` (B), both keeping the oil sorted, one RTX A2000 12 GB (GPU 4), A-B-A-B, 2026-12-20, lane `m1-115-reach-test-2`.

## Result: 8 % faster on mixed oil, and no answer changes

| case | old, million | new, million | new/old, two pairs | limit | word |
| --- | ---: | ---: | ---: | ---: | --- |
| `mixed_2mm`, oil mixed for 3 s | 3.51 | **3.79** | 1.084, 1.080 | one of the two at least 1.05 | met |
| `fresh_2mm` | 3.66 | 3.88 | 1.060, 1.060 | (as above) | met |
| `splash_4mm`, first 0.15 s | 3.70 | 3.81 | 1.026, 1.032 | at least 0.98 | met |
| `ring_2mm` | 3.56 | 3.48 | 0.968, 0.989 | - | reported only |

Million fluid-particle-steps per second.

- **Same answers.** All four cases read "identical" in both runs with the option, ring and splash also without it. The wall sums that the card adds in no fixed order are compared within 1e-12 (RULES.md). In the last saved state of `mixed_2mm` and `fresh_2mm` every particle array is the same byte for byte.
- **GPU tests:** 304 passed, 0 failed, 2 ignored.
- **Where the time goes:** the four map stages of mixed oil take 2.8 s instead of 5.5 s, so 8 % instead of 14 % of the time on the card. The particle shift is untouched and is now 54 %.
- **Cost of mixed oil:** 3.7 GPU-hours per simulated second instead of 4.0, calculated from these short runs; target 1.15 ([decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md)). The 4.1 quoted for the sort comes from a longer run that contains the sorting itself.

![One layer of oil with housing, disk and tank, coloured by speed, at the end of the run with the option: fresh oil and oil mixed for 3 s](slices_oil.png)

## What it does not show

- The bound was 1.14 times. The gain is smaller, because every particle now reads the small table first.
- Three told cases, one card type. The ring waits for the host on every step, so its speed is not judged: the two runs of the old program differ by 3.1 %.
- No run together with the half-precision map (PR #292) on a card.
- **The option stays off by default.** It becomes the only way, and the option goes, when the full small set has run once with it.
