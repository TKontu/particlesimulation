# First whole check of the cell order (M1-115 step 3): rejected for speed on fresh oil

LLM-built (R26/A61; check by the R26 planner), not expert-reviewed. All figures: [summary.json](summary.json), made by [analyse.py](analyse.py), with the SHA-256 of every record. Raw output: data folder, `validation/runs/M1-115/cell_order_first_result/run2` (list: `SHA256SUMS` there). Rules, fixed before the run: `validation/runs/M1-115/cell_order/RULES.md` at `4317e9a` ([PR #287](https://github.com/TKontu/particlesimulation/pull/287)).

Old program `95b726e` (A), new program `4317e9a` with `--reorder-every 1000` (B), one RTX A2000 12 GB (GPU 4) with nothing else on the card, one lease, A-B-A-B, 2026-12-20.

## Result: rejected, because two cases lost more than 2 %

| case | old, million | new, million | new/old, two pairs | limit | word |
| --- | ---: | ---: | ---: | ---: | --- |
| `mixed_2mm`, oil mixed for 3 s | 1.22 | **3.54** | 2.900, 2.900 | at least 1.05 | met |
| `splash_4mm`, first 0.15 s | 3.72 | 3.60 | 0.966, 0.969 | at least 0.98 | **broken** |
| `fresh_2mm`, first 1000 steps | 3.71 | 3.50 | 0.946, 0.945 | at least 0.98 | **broken** |
| `ring_2mm` | 2.87 | 2.80 | 0.927, 1.033 | - | reported only, repeats differ by 7 to 17 % |

Million fluid-particle-steps per second.

- **The answers stay the same.** 289 GPU tests pass. Without the option both scenes are identical to the old program. With it, torque and oil put back stay inside the tolerances (splash torque 2.3 % apart, limit 5 %; mixed oil 0).
- **The target is met on mixed oil:** 3.53 million over 2000 steps with two sorts included, target 2.8 (decision 0032). Looking every 200 or 5000 steps gives 3.56 and 3.50; one run each, so no difference is shown.
- **The sort costs nothing that matters:** 0.5 to 0.8 ms each, 2 819 bytes on the card.

![Fresh and mixed oil, not sorted and sorted, coloured by place in memory](slices_place_in_memory.png)

## Where fresh oil loses

Seconds on the card, mean of two runs. In both cases the loss is in the loops over neighbours, not in the move.

| stage | `fresh_2mm` old | new | `splash_4mm` old | new |
| --- | ---: | ---: | ---: | ---: |
| shift | 47.9 | 50.2 | 53.4 | 57.9 |
| second density rate | 8.4 | 10.8 | 12.1 | 12.2 |
| fluid rates | 12.1 | 12.7 | 20.7 | 21.4 |
| neighbour list | 9.9 | 10.0 | 14.9 | 14.6 |
| wall-map rates | 4.0 | 3.7 | 7.8 | 7.1 |

**Likely reason, not proven:** oil that still lies on its start lattice has a better order than cell order. Particles side by side in memory then have their first, second, third neighbours side by side too, and the card reads them together.

## What follows

- **PR #287 is not merged**, by the condition written before the run. The rule is not loosened after seeing the result.
- **Next (R26/A68):** the solver looks every N steps how far the order is lost and sorts only then. Fresh oil would stay as it is; mixed oil should keep its gain. The same rules decide.

## What it does not show

One case at two ages of the oil plus a short splash, one card type, short runs. When in a run sorting starts to pay was not measured here. Other projects used the processors of the machine meanwhile; our own test run overlapped the GPU tests only, no timed run (`run2-host-load.md`).
