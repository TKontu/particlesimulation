# Second whole check of the cell order (M1-115 step 3): kept

LLM-built (R26/A68; check by the R26 planner), not expert-reviewed. All figures: [summary.json](summary.json), made by [analyse.py](analyse.py), with the SHA-256 of every record. Raw output: data folder, `validation/runs/M1-115/cell_order_result/run3`. Rules, fixed before the run: [RULES.md](../cell_order/RULES.md).

Old program `95b726e` (A), new program `1b818df` with `--reorder-every 1000` (B), one RTX A2000 12 GB (GPU 4) with nothing else on the card, A-B-A-B, 2026-12-20.

## Result: mixed oil 2.9 times as fast, fresh oil unchanged

| case | old, million | new, million | new/old, two pairs | limit | word |
| --- | ---: | ---: | ---: | ---: | --- |
| `mixed_2mm`, oil mixed for 3 s | 1.20 | **3.49** | 2.904, 2.905 | at least 1.05 | met |
| `splash_4mm`, first 0.15 s | 3.73 | 3.70 | 0.989, 0.995 | at least 0.98 | met |
| `fresh_2mm`, first 1000 steps | 3.65 | 3.64 | 0.997, 0.999 | at least 0.98 | met |
| `ring_2mm` | 3.47 | 3.54 | 1.046, 0.996 | - | reported only |

Million fluid-particle-steps per second.

- **Why it works now:** the solver looks every 1000 steps and sorts only where the order is lost. Fresh oil and the splash were never sorted (lowest share in order 0.990 and 0.963, threshold 0.95). Mixed oil was sorted at the first look (0.414). The [first version](../cell_order_first_result/NOTES.md) always sorted and cost fresh oil 5 %.
- **Cost of mixed oil:** 4.1 GPU-hours per simulated second with the option, 11.7 without it; target 1.15 ([decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md)). Calculated from the measured rates, with looks and the one sort included (3.44 million over 2000 steps).
- **The answers stay the same.** 294 GPU tests pass, 1 is ignored. Without the option, ring and splash are identical to the old program.
- **Looking costs nothing that matters:** below 1 ms per look, 2 827 bytes on the card.

![Fresh and mixed oil, without and with the option, coloured by place in memory](slices_place_in_memory.png)

## What takes the time now

Mixed oil with the option, seconds on the card of 39.4: **shift 20.0 (51 %)**, rates 5.0, second density rate 4.1, neighbour list 4.0. The shift still calculates in double precision.

## What it does not show

- **How much speed oil loses between two sorts.** Estimate: up to about 10 % before the next one, after roughly 9 000 to 11 000 steps. These runs sort once and are too short. It has to be measured before the option becomes a default.
- One case at two ages of the oil plus a short splash, one card type. The threshold rests on 2 and 4 mm.
- Other projects used the processors of the machine meanwhile. Own work on the host was light reading. A search over the whole disk overlapped the first ring runs, whose speed is not judged, and the first splash run.
