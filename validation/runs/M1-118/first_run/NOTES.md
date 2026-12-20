# First run of the small case set (M1-118 step 2)

LLM-built (R26 planner; command by R26/A57), not expert-reviewed. All figures: [summary.json](summary.json), with the SHA-256 of every raw file. Raw output: data folder, `validation/runs/M1-118/first_run`. Rules and cases: [README](../../../metrics/small_set/README.md), [CASES](../../../metrics/small_set/CASES.md).

Program `152f13d`, one RTX A2000 12 GB (GPU 4) with nothing else on the card, one lease, 2026-12-20. Other projects used the machine's processors.

## Result

- **Quick part: 17 of 20 checks pass, 2 fail as known, 1 had nothing to compare with.** The two known misses are the wall-map reads beside edges ([M1-117](../../../../backlog/items/M1-117.md)). The torque of `mixed_2mm` is judged against the last accepted program, and there was none yet. The full set has 55 checks; the other 35 have not run.
- **Repeats:** `rest_4mm`, `ring_2mm` and `splash_4mm` are identical in both quick runs apart from times. `mixed_2mm` differs in sums of the wall guard, which the card adds in no fixed order. In the speed part the same kind of sum differs in `splash_4mm` too.
- **Mixed oil: 1.22 to 1.23 million particle-steps per second** (six runs of 400 steps from the 3.0 s state of `base_2mm`). Target of [decision 0032](../../../../docs/decisions/0032-small-cases-and-speed-first.md): 2.8 million, measured over 2000 steps.

## Two rules that do not hold as written

**1. The torque of `splash_4mm` moves by 2.35 % when only the order in memory changes** (0.1447 against 0.1413 N m), more than the 2 % allowed between two programs. One draw, so the spread is unknown. Rounding alone could reject a good change. The put-back share stays inside its tolerance (0.0843 and 0.0819 %), and `mixed_2mm` shows no change over its 400 steps.

- Planner rule, fixed on 2026-12-20 before any further draw and before the first comparison of two programs ([PR #287, comment](https://github.com/TKontu/particlesimulation/pull/287#issuecomment-7877926794)): ten runs that differ only in memory order; s is their standard deviation; tolerance = 3 x sqrt(2) x s, rounded up, never below today's.

**2. The speed of `ring_2mm` cannot be told.** One program against itself differs by 4.5 and 7.9 % between repeats; the limit is 2 %. This small case waits for the host on every step. The time that no GPU stage covers ranges from 0.5 to 5.6 s of about 34 s, while the sum of the GPU stages stays between 29.2 and 30.2 s.

- Planner rule, same date: the ring is judged for accuracy and exact parity; its speed is reported only.

| one program against itself | B1/A1 | B2/A2 | word |
| --- | ---: | ---: | --- |
| `ring_2mm` | 1.057 | 1.091 | cannot be told |
| `splash_4mm` | 0.994 | 1.001 | told |
| `mixed_2mm` | 0.997 | 1.001 | told |
| `fresh_2mm` | 1.001 | 0.999 | told |

So for the three scene cases the measurement gives 1 within 0.6 %.

## What it does not show

The torque of `mixed_2mm` is a mean of three samples. No reference here is an experiment except where CASES.md names one. The program has no stage times for scenes; `main` has them since PR #276.

![Oil in the 4 mm splash case at 0.15 s](slices_splash_4mm.png)

![Mixed oil of the 2 mm case after its 400 steps](slices_mixed_2mm.png)
