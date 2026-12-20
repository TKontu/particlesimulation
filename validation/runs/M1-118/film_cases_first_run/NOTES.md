# First run of the thin-film cases (M1-118 step 4)

LLM-built (R26 planner; cases by R26/A59), not expert-reviewed. All figures: [summary.json](summary.json), with the SHA-256 of every raw file. Raw output: data folder, `validation/runs/M1-118/film_cases_first_run`. Case and reference: [CASES](../../../metrics/small_set/CASES.md), sections 9 and 10.

Program `03f73db`, one RTX A2000 12 GB (GPU 4) with nothing else on the card, one lease, one run per case, 2026-12-20. Its two GPU tests (`gpu_film.rs`) pass.

## Result: both films come off the wall, and both runs stopped early

| | `film_roll`, 0.5 mm | `film_thin`, 4 mm |
| --- | ---: | ---: |
| film, in particle spacings | 4.5 to 5.5 | 0.6 to 0.7 |
| first oil thrown off | 0.43 s | 0.79 s |
| stopped (planned end 1.25 s) | 0.77 s | 1.11 s |
| thrown off by then | 12 647 of 49 169 (26 %) | 101 of 768 (13 %) |
| limit | 0 | not judged |
| torque just before the break, exact 0.0438 N/m | 0.0445 N/m | 0.0726 N/m |

The command says "stopped", so none of the six checks counts as answered. The limits "none thrown off" and "none lost" of `film_roll` were already broken when it stopped.

![Where the film comes off, and the speed of the fastest particle](film.png)

## What it means

- **The stop is free fall, not an unstable solver.** After the break the top speed rises by 9.8 m/s every second. The falling oil reaches the speed limit of the run (3 m/s).
- **The film breaks where it hangs.** At 0.77 s the top and both sides still carry it. Under the cylinder, about a fifth of the way round, the wall is bare. Oil leaves in one sheet at the lower left; a few drops fall on the right.
- **Until the break the film of `film_roll` is close to right:** its torque falls from 5 % above the exact value at the start to 2 % above it just before 0.43 s. The limit is 10 %.
- The steady film is the published solution without surface tension. It needs slight suction at the wall under the cylinder: about 22 Pa (density x g x thickness; our arithmetic).

**Not known:** why it lets go. Candidates, none tested: the wall does not pass on that suction; the particle shift or the density reset disturbs the thin layer; or the film is truly unstable there and particle noise starts it. The program has no surface tension, so a few drops would not prove an error. A quarter of the film within 0.8 s is more than a few drops.

**Why it matters:** the disk in the splash cases carries oil round in such a film.
