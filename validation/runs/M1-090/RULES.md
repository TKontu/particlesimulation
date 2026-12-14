# M1-090: rules, fixed before the runs and before the budget is read

LLM-built (R26/A19 executor), not expert-reviewed. A later change needs a dated note at the end. Diagnosis only: no solver term, limit or default changes.

**Question.** Which term lets the carried density stay at rest while the particles of the deep bath move apart?

## Known when this was written

- All of M1-089, M1-085 and M1-041, and the packet's lead on shifting. So the test is not blind for the baseline.
- The premises below. **Not seen:** any budget figure, any run with a setting changed.

## Premises

1. **The drift shows in 0.10 s: true** ([premise.json](premise.json), [premise.py](premise.py); states every 5 ms).

   | gap growth, percent per second (error of the slope) | 0.30-0.40 s | 0.40-0.50 s | 0.90-1.00 s | 0.95-1.00 s |
   | --- | --- | --- | --- | --- |
   | between disk and tank | **11.2 (0.9)** | 15.3 (0.4) | 1.9 (0.3) | 3.5 (0.7) |
   | whole deep bath | 2.6 (0.6) | 3.9 (0.3) | 3.1 (0.1) | **3.1 (0.3)** |

   The single boxes swing with the flow (behind the tank from -10 to +13). Near 1.0 s the gap between disk and tank hardly grows any more, while the whole bath still drifts.
2. **The changed runner repeats the stored run bit for bit: see [resume_check.json](resume_check.json).** Two stretches of 0.02 s, from 0.30 and 0.95 s, nothing changed. If this file does not say "agrees" for both, no variant is run.
3. **No deep-bath oil near the suction floor: true.** Lowest pressure in the deep bath in 201 states: -197 Pa; the floor is at -100 000 Pa. The floor is not a candidate.

The case is the one of M1-085: every setting equal but the end time.

## Regions ([drift.py](drift.py))

- **Deep bath:** 3 spacings (the kernel's reach) off every wall, 10 off the disk, lower than 50 mm (level at rest 78 mm). No wall particle acts directly on it.
- **Between disk and tank:** the box of M1-089.
- For the question "where": deep bath within 25 spacings of the disk, within 8 of a wall, the rest; beside it the layer within 3 spacings of the housing and the oil within 10 spacings of the disk.

## Measure

- **Gap** = carried density over rest minus particles per volume over rest. **Rate** = slope of a straight line through the states of the stretch.
- Beside it the kernel sum at chance points, which must not say the opposite.

## Two ways

1. **Budget** ([budget.py](budget.py)), no run needed: all oil is stored before and after single steps of the unchanged run. The growth of ln(carried density) - ln(kernel sum at the particle) in that step is split into shifting, time-step error, density diffusion, pressure part of the density rate, no-slip wall part, form of the rate, rest. Average over all stored steps of a stretch. It may be used if the rest is below 5 % of the total.
2. **Variants,** one change each from the same state as the stored run: shifting 0 instead of 2.0; density diffusion 0 instead of 0.1.

   | stretch | starts from | length | why |
   | --- | --- | --- | --- |
   | early | 0.30 s | 0.10 s | drift strongest between disk and tank |
   | late | 0.95 s | 0.05 s | drift steadiest in the whole bath |

A third variant only if the budget gives a term other than these two at least a quarter of the total; the reason is written below before it runs.

## Words

The deciding numbers are the two bold ones: between disk and tank early, whole deep bath late. Share = (rate stored - rate of the variant) / rate stored. In the budget, share = term / total, in the same place and stretch.

| word for a term | when |
| --- | --- |
| **drives the drift** | at least half of the rate goes away in both deciding numbers, and the budget gives it at least half in both |
| **contributes** | at least a quarter, in the same four |
| **not a cause** | less than a quarter, in all four |
| **holds it back** | at most minus a quarter, in all four |
| **cannot be told** | anything else |

- **Smallest change that counts:** twice the joint error of the two slopes. A change below that is "no change seen"; if a quarter of the rate is below it too, that number decides nothing.
- Judged is the bath, not the splash: rim cover and torque will differ and decide nothing.

## If a variant stops or clumps

- Stops: the stretch up to then counts if it is at least 0.03 s long, marked so. Shorter: cannot be told from the run; the budget alone gives no firm word.
- Clumps: share of deep-bath oil with a neighbour nearer than half a spacing. Above 5 % the gap no longer means thinning: the stretch counts only up to there.
- A variant with less drift but clumps or a noisy bath names a cause. It is not a cure.

## Outcomes

| outcome | what follows |
| --- | --- |
| shifting drives | the cure belongs to the shifting: density and momentum told about the shift (Sun et al. 2019, M1-083) |
| diffusion drives | its form or strength, against the references |
| time step | a smaller step or a rate taken at mid-step |
| none of them, or budget and runs disagree | cannot be told; a cure that does not need the cause: a reset from the kernel sum that also acts where oil is too thin |

## Forecast

Shifting drives it, share 80 to 100 %. Diffusion not a cause (it only passes density from particle to particle). Time-step error 5 to 20 %. Everywhere in the bath where oil moves, strongest near the disk. Without shifting the bath clumps a little but does not stop.

## Cost

Check 0.25 h, variants about 1.9 h, in all at most 3 device hours.

## Notes added later
