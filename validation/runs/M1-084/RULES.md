# M1-084: removed beside collected oil, and the check of the removal rate

LLM-built (R26/A14 executor), not expert-reviewed. Fixed before the check was used on any run. A later change needs a dated note at the end.

Operator ruling, 2026-12-14, word for word: "With removal: report removed oil vs collected oil per run, and track the removal rate as a regression check. Wall work (0017) continues."

## The figures

- **Collected** = particles counted at the window since the start (`drained` in the ledger). **Removed** = particles taken out because they passed the speed limit (`excluded`).
- Each in kg (count x spacing³ x density) and as a mean rate in kg/s, over the whole run and over the steady window.
- **Ratio** = removed / collected. If nothing was collected it is `null` with the words "not defined", never 0.
- **Steady window:** as in [M1-050](../M1-050/RULES.md), found by [verdict.py](../M1-035/verdict.py): 1 to 3 s, or 3 to 5 s. A run without one says so and gives the whole run only. The test without return has none: its level falls on purpose.

## The check

**Reference:** the 2 mm run of M1-081: 18 particles removed from 0 to 0.30 s.

**What may be compared:** the same spacing, the same speed limit, and the same simulated time range, from 0 to the same end within 1 ms. Anything else is refused. So is a record whose balance does not close. Other differences in the case are named, not refused: the check exists to compare a changed solver or wall model.

**Counting error.** Over the same time, rates compare like counts. If both runs had the same true rate, each of the a + b removed particles would be equally likely to come from either run. With a in the reference and b in the run:

| word | when | with a = 18 | ends with |
| --- | --- | --- | --- |
| worse | the chance of b or more is at most 2.5 % | b is 33 or more | 1, fails |
| better | the chance of b or fewer is at most 2.5 % | b is 7 or fewer | 0 |
| same | otherwise | b is 8 to 32 | 0 |
| refused | not comparable | | 2, also not a pass |

**What it can and cannot see** (chance of the word "worse", if particles go one by one and independently):

| true rate against 18 in 0.30 s | 1 x | 1.25 x | 1.5 x | 2 x | 2.5 x | 3 x |
| --- | --- | --- | --- | --- | --- | --- |
| says worse | 0.1 % | 2 % | 15 % | 71 % | 97 % | over 99 % |

- It sees a rise to 2.5 times or more. It misses a doubling in three of ten cases and nearly always misses a rise by a half or less.
- **"Same" means no difference shows, not that the rates are equal.**
- A fall to a third is seen in three of four cases, a fall to a half in one of three.
- The reference is one run. Its own count has an error too (95 %: 11 to 28), and the rule contains it, but the table takes 18 as the true value.
- If particles go in groups, the true error is larger and "worse" comes too easily. M1-081 saw no groups, with 18 particles.
- A rise after 0.30 s is not seen.
- The 1 % limit of the solver is separate and unchanged.

## Notes added later
