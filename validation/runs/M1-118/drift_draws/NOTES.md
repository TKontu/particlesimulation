# How far the splash drifts from rounding alone, and the tolerance that follows

LLM-built (R26/A64, planner), not expert-reviewed. Figures: [summary.json](summary.json), with the SHA-256 of the raw records. Raw output: data folder, `validation/runs/M1-118/drift_draws`.

**Question.** The parity check lets the torque of `splash_4mm` differ by 2 % between two programs. One program with its particles in another order in memory already differed by 2.35 %. What tolerance does rounding need?

**Method.** Ten runs of program `152f13d` from the same liquid, which differ only in the order in memory, so only the rounding differs. Two existed, eight were made on 2026-12-20 on a shared RTX A2000; no time is judged. The rule was fixed by the planner before the eight: tolerance = 3 x sqrt(2) x s, rounded up, never below the one in force.

| figure | range | s | 3 x sqrt(2) x s | before | now |
| --- | ---: | ---: | ---: | ---: | ---: |
| torque | 0.1413 to 0.1447 N m | 1.18 % | 5.00 % | 2 % | **5 %** |
| oil put back by the guard | 0.0771 to 0.0867 % | 0.0030 points | 0.0127 points | 0.1 points | 0.1 points |

All ten runs meet every limit of the case.

**The torques form two groups:** 0.1413 to 0.1414 (five runs) and 0.1445 to 0.1447 (five runs), nothing between. So the spread is not a smooth scatter; rounding picks one of two outcomes about 2.3 % apart. What differs between them is not known. The rule treats them as scatter, which makes the tolerance about twice the gap.

**What is lost:** a change of the splash torque below 5 % can no longer be seen in this case. The ring's drag, the torque of `mixed_2mm` (2 %) and the limits of the cases still watch for one.
