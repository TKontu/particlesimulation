# When is the order in memory lost? The measure and its threshold (M1-115)

LLM-built (R26/A68), not expert-reviewed. Written on 2026-12-20 from saved states and records, before the new program ran on a card. Figures: [order_threshold.json](order_threshold.json), made by `order_threshold.py` (host only, 12 s).

## The measure

Take the slots that follow each other in memory and both hold a particle. The measure is the **share of these pairs whose particles lie in the same grid cell or in two cells that touch**. The solver counts it with integers in one pass over the cell numbers of the step (`ps_order_seen`), so the same state always gives the same answer. Below **0.95** the particles are moved (`IN_ORDER_FROM` in `cell_order.rs`).

| state | as it is | in cell order |
| --- | ---: | ---: |
| `fresh_2mm`, start lattice and after 999 steps | 0.990 | 0.999 |
| `splash_4mm`, start lattice | 0.980 | |
| `splash_4mm`, after 10 999 steps, its lowest | 0.959 | 0.994 |
| `mixed_2mm`, start (`base_2mm` at 3.0 s) | 0.414 | 0.992 |
| `base_2mm` at 4.3 s | 0.310 | 0.992 |
| `base_3mm` at 3.0 s / 5.0 s | 0.293 / 0.145 | 0.987 |
| `mixed_2mm`, 399 steps after a sort | 0.990 | 0.992 |
| `splash_4mm`, 999 steps after a sort | 0.990 | 0.994 |

The share in the *same* cell alone would not do: it is 0.66 on the start lattice, 0.96 in cell order and 0.87 a thousand steps after a sort.

## The threshold

| what fixes it | threshold |
| --- | --- |
| mixed oil must be moved | above 0.414 |
| the splash must be left alone over its whole run | at most 0.959 |
| below this unsorted oil is slower than sorted oil, 2 mm | 0.959 |
| the same for the 4 mm splash, a little beyond its data | 0.956 |

- **By the small set alone the gap is wide, 0.42 to 0.95.** Every value in it passes the rules for the same reason.
- **By speed it is narrow.** Two independent comparisons give 0.956 and 0.959. The value is 0.95, just below both: near the crossing a wrong word costs little either way, and the splash stays alone.
- **2 mm:** the first 0.3 s of `base_2mm`, never sorted, against `fresh_2mm` sorted (3.50 million particle-steps/s). The run falls through 3.5 million at 0.959. At 0.944 it makes 3.35 million, at 0.87 2.59 million.
- **4 mm:** quarters of the splash, unsorted over sorted speed 1.048, 1.038, 1.034, 1.016 at 0.980, 0.978, 0.973, 0.964 (two runs each, from the times at which the frames were written).

## What the data do not fix

- **The crossing depends on the case.** It is known for one 2 mm and one 4 mm case. For 3 mm and 1.5 mm there is no sorted run. The old `base_*` runs used an earlier program and partly another card of the same type.
- **Oil that has been sorted once is not a lattice.** It lost 0.0018 in 399 steps (2 mm) and 0.0039 in 999 steps (4 mm). At that rate, a straight line, it reaches 0.95 after roughly 9 000 to 11 000 steps and is sorted again then, not after 1000. How much speed it loses until then is not measured. Taking the 2 mm line above, it would be up to 10 % just before the next sort.
- **Short rows.** On a lattice the measure is lowered by the ends of the rows. A bath less than about 20 particles long in x reads below 0.95 at its start and is moved at once, whether that helps or not.
- Empty slots are skipped. A frame leaves them out, so its figure differs from the solver's in the fourth decimal.
