# Half-precision wall map: kept (M1-115 step 4)

LLM-built (R26/A65, PR #292; run and notes by the planner), not expert-reviewed. Rules, fixed before the run: [RULES.md](../half_map/RULES.md).

**Answer by the rules: kept.** `wcsph.wall_map_half` halves the wall maps and costs neither speed nor a limit.

| | old | with the option |
| --- | ---: | ---: |
| wall maps, `base_1.5mm` | 2162.6 MB | 1081.3 MB |
| peak device memory, `base_1.5mm` (0.001 s) | 2754 MiB | **1730 MiB** |
| peak device memory, `mixed_2mm` | 1218 MiB | **770 MiB** |
| speed, `mixed_2mm` | 1.208 M/s | 1.215 M/s (1.004 and 1.007 in the two pairs) |
| speed, `fresh_2mm` | 3.684 M/s | 3.726 M/s (1.016, 1.007) |
| speed, `splash_4mm` | 3.715 M/s | 3.741 M/s (1.003, 1.011) |

M/s = million fluid-particle-steps per second, without sorting and without the reach test.

![Oil around the disk after the same 400 steps (2.7 ms) from the 3.0 s state, with maps in single and in half precision: no difference to be seen](slices_oil.png)

- **Speed: no gain, and no loss by the rules** (limit 0.98). No case reached 1.05. Divided by the clock of the card the pairs read 0.992 and 0.997 on mixed oil, 1.003 and 0.993 on fresh oil. The gain is memory.
- **Answers:** every figure lies inside its tolerance and no quick case fails. The option rounds, so answers are not identical: the splash torque reads 0.1406 instead of 0.1447 N m (2.8 % less, tolerance 5 %). That is slightly outside the range of ten other orders in memory, 0.1413 to 0.1447 ([drift_draws](../../M1-118/drift_draws/NOTES.md)); so is the share put back by the guard, 0.0747 % against 0.0771 to 0.0867 %. One run each; watch both in the full small set.
- **GPU tests:** 314 passed, 0 failed, 2 ignored.
- **Without the option** ring and splash are identical to the old program, apart from sums the card adds in any order.

## Overlap with other work, checked, not repeated

A two-thread host script of PR #310 ran beside the speed runs from 13:10:27 to 13:16:49 UTC. It covers all four ring runs, which are not judged for speed, and the first pair of `splash_4mm`. The second splash pair, `mixed_2mm` and `fresh_2mm` started after it. They show no loss either, so the word does not depend on the overlap.

## Planner decision

Merged as an option, off by default. It becomes the only storage when the full small set has run once with it and with the reach test. Until a GPU test covers the pair, it is to be refused together with the central viscosity form (PR #312).

**Not covered:** half maps and the reach test together on a card; a long run.

## The run

- Old `fdf05f5`, new `84c0abb`, one RTX A2000 (GPU 4), 2026-12-20, lane `m1-115-half-map`, gq `e17174b0b5` (speed, 44 min) and `d27a312c91` (GPU tests, 55 min).
- Figures: [summary.json](summary.json) (the judge's result.json), [table.md](table.md). Raw output: data folder, `validation/runs/M1-115/half_map_result/run1`; SHA-256 of `result.json` `0128ecde8fa8d67da1781dc0a0848424900238faa11c0cdbfc3b1f55b330c112`, of `gpu_tests.log` `0683f57b47858d756a06b755e4cda891199c948632476b9b5b8780dca2d6ae48`.
