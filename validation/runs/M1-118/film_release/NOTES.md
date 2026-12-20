# What holds the outermost row of a hanging film, and why it lets go (M1-118)

LLM-built (R26/A74 executor), not expert-reviewed. Desk study: no card, no solver change. Margins and choice rules were committed first ([RULES.md](RULES.md)). Figures: [summary.json](summary.json), from [film_release.py](film_release.py). "Calculated" means by that script, "recorded" means a card run of [film_causes](../film_causes/RULES.md).

## Answer

1. **Only a slight suction in the outermost row holds it, and the scheme evens that suction out.** The row needs 11 Pa (1 mm) to 18 Pa (2 mm) of suction of its own. The pressure jump in the density rate and the density diffusion pull it towards the true value, zero, within 0.1 to 0.3 ms. What is left of it comes from the creep itself: a row that moves outwards makes new suction all the time. So the row does not stand still, it creeps outwards until the pull is too weak, and falls.
2. **The host model gives the recorded times back** (2 and 1 mm: 17 % early to 14 % late, margin 20 %), so it counts by the rules. Without both terms the row has not fallen by 0.6 s in five of six cases (it still creeps, 6 to 11 times more slowly) and leaves 1.9 times later in the sixth.
3. **No change is ready to build.** The one tried that comes closest holds six of nine cases. **Recommended instead: one card run of about 5 minutes** with the sound speed at 5 and 20 m/s.

![Oil hanging under a wall, calculated: with the scheme in use the third row creeps down and has fallen at 0.32 s; without the evening-out of density it still hangs](slices.png)

Calculated by the host model, start 0.80, not a card run. The recorded runs saved one layer at their end only.

## 1. Every term that acts across the wall on the outermost row

Lines of `kernels/wcsph.cu` unless named otherwise. The order of a step is in `wcsph.rs`, `Solver::step`, from line 1694.

| term | line | what it does to the row |
| --- | --- | --- |
| pair pressure | 275, 287 | **holds**, but only under suction: the pull is the sum of both pressures. There are neighbours on one side only |
| dissipation with limiter | 265, 275 | pushes approaching pairs apart, never pulls. Nothing at these speeds |
| tension floor | 270 | none: it acts below -100 000 Pa |
| wall map, pressure | `wall_map.cu` 170-184, 209 | the wall pressure is the particle's own plus the weight, so suction is passed on. It also carries part of the weight directly: half of it for a row half a spacing away |
| density rate, motion | 313; wall `wall_map.cu` 173 | **makes the suction:** the density falls when the particle moves away |
| density rate, pressure jump | 311-313 | **removes it:** evens the pressure of neighbours out, up to the weight between them |
| density diffusion | 317-318 | **removes it** in the same way |
| density reset | 998; due `wcsph.rs` 1749 | removes it slowly: here never below rest density, 2 % every 100 steps |
| particle shift | 653-655, projection `wall_map.cu` 474 | none across the wall: that part is taken out within 2h, and the whole film is nearer |
| viscosity | 294; wall `wall_map.cu` 185, 210 | slows the creep, holds nothing |

At the wall there is no evening-out (the jump there is zero unless the suction is cut off, `wall_map.cu` 173).

## 2. Forces on the rows in their places (calculated, start 0.80)

Plus = away from the wall. Weight alone is 9.81 m/s2. "True pressure" is minus density x g x depth below the surface.

| spacing | row, height | filled | left over at rest density | left over at true pressure | true pressure | pressure that holds it | density deficit for that |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 mm | 1, 2.0 mm | 60 % | 5.2 m/s2 | 4.4 m/s2 | -3.5 Pa | -22.2 Pa | 0.025 % |
| 2 mm | 1, 1.0 mm | 100 % | 5.2 | 0.0 | -12.2 | -14.0 | 0.016 % |
| 2 mm | **2, 3.0 mm** | 20 % | 8.3 | **5.8** | 0.0 | **-18.3** | 0.021 % |
| 1 mm | 1, 0.5 mm | 100 % | 5.2 | 0.2 | -16.6 | -17.2 | 0.019 % |
| 1 mm | 2, 1.5 mm | 100 % | 8.3 | -1.8 | -7.9 | -7.4 | 0.008 % |
| 1 mm | **3, 2.5 mm** | 41 % | 9.8 | **5.3** | 0.0 | **-11.2** | 0.013 % |

- **At the true pressure the rows below are nearly in balance, the outermost is not.** More than half of its weight is left over at 2 and 1 mm, 44 % at 4 mm. It can hang only with more suction than a real film has there.
- **Who can give it:** only the motion term, and it is strong. Who takes it away, and how fast (calculated):

| spacing | jump + diffusion, outermost row | density reset |
| ---: | ---: | ---: |
| 4 mm | 0.83 ms (within the row only: there is no other) | 0.74 s |
| 2 mm | 0.28 ms | 0.37 s |
| 1 mm | 0.10 ms | 0.19 s |

By the rules (below 0.24 s) the reset at 1 mm also counts as a term that removes the deficit. Switching it off moves the release by 1 % at most.

## 3. The host model

120 to 490 particles under a flat wall, formulas and step order of the kernels. Nothing was tuned after the first run. Its forces agree with those of part 2, which are written separately, within 0.003 m/s2.

| gate of RULES.md | recorded (0.79 / 0.80 / 0.81) | calculated | result |
| --- | --- | --- | --- |
| time, 2 mm | 0.287 / 0.293 / 0.293 s | 0.294 / 0.244 / 0.275 s | +2 / -17 / -6 %, **met** |
| time, 1 mm | 0.306 / 0.312 / 0.324 s | 0.325 / 0.331 / 0.370 s | +6 / +6 / +14 %, **met** |
| 4 mm, later with wall suction than without | 3.8 / 4.1 / 4.1 times | 4.7 / 5.2 / 4.7 times | **met** |
| what is left at 1 mm | the two full rows | the two full rows, exactly | **met** |

Reported, not judged:

- **4 mm with suction: 16 to 31 % later than recorded,** which would miss the 20 %. The model leaves out gravity along the wall, which piles the oil up there. Without suction it agrees within 3 %.
- **Creep of the outermost row, 0.1 to 0.2 s at 1 mm:** 0.14 to 0.19 mm calculated, 0.22 to 0.26 mm recorded. So the record creeps faster than the model.

**One term off at a time,** release later by (six cases: 2 and 1 mm, three starts):

| switched off | later by | word by the rules (1.5 in all six) |
| --- | --- | --- |
| pressure jump in the density rate | 1.48 to 1.86 times, one not by 0.6 s | not named: one case misses by 0.02 |
| density diffusion | 1.04 to 1.09 | not named |
| **both** | **1.87 times, five not by 0.6 s** | **named** |
| density reset | 0.99 to 1.01 | not named |
| particle shift | 0.92 to 1.04 | not named |
| dissipation in the pair pressure | 1.00 | not named |

The recorded series does not contradict this: its switches covered the diffusion, but the pressure jump has no switch, and in the model it does most of the work. That series ran at 4 mm, these rows are 2 and 1 mm.

**Changes tried** (the rules ask for all nine cases: 4, 2 and 1 mm, three starts):

| change | holds |
| --- | --- |
| neither jump nor diffusion between two particles whose pressures add up to suction | 6 of 9. Off at 2 mm (0.81) at 0.51 s, at 4 mm at 0.86 and 0.89 s |
| the same for the jump alone | 1 of 9 |

**A second cause is therefore open at 4 mm,** where the film is one broken row: there the change leaves two of three starts as they were (0.79: 0.864 instead of 0.870 s; 0.81: 0.891 instead of 0.885 s). Start 0.80 holds to 1.25 s instead of leaving at 1.04 s. The card run below says nothing about this cause.

## 4. Recommendation: one card run

**`film_roll` at 1 mm with a sound speed of 5 and of 20 m/s, three starts, six runs.** No new code: the cases are `roll_1mm_079`, `_080` and `_081` of film_causes with three values changed: `sound_speed_m_s`, `end_time_s` 0.6 and `average_from_s` below that (the program refuses an average that starts after the end). The runs at 10 m/s exist. About 5 minutes on one RTX A2000 (estimate, from 35 s recorded for 15 288 steps).

| cause | time at 20 m/s over time at 5 m/s |
| --- | --- |
| evening-out of density | **1.57 to 1.68** (calculated: 0.26 to 0.28 s against 0.41 to 0.48 s) |
| true growth of waves, clumping under suction, viscous creep | about 1 (by argument: no sound speed in them; not calculated) |
| density reset, 2 % every 100 steps | below 1: the steps are shorter at 20 m/s, so it removes suction about 4 times faster. It can hide the effect, not fake it (not calculated) |
| rounding in single precision | unknown: about 4 times more steps at 20 m/s |

**Why later at 20 m/s, although the evening-out is faster there:** the motion makes suction in proportion to the square of the sound speed, the evening-out removes it in proportion to the sound speed. So the same creep carries more suction at 20 m/s, and the row creeps more slowly: calculated 0.09 to 0.11 mm from 0.1 to 0.2 s, against 0.31 to 0.45 mm at 5 m/s.

**Proposed reading, to be fixed before the run:** 1.35 or more in all three starts speaks for the evening-out, 1.12 or less against it, anything else is "cannot be told". Three starts differ by 6 % in the record. The rules of that run should also say:

- the times at 10 m/s must lie between the two, start by start;
- no release by 0.6 s counts as later; a stop by the speed guard after the first release is valid (the limit is 1.5 m/s at 5 m/s, the first oil 12 mm off moves at about 0.5 m/s);
- the time between two looks is the same for both speeds (6.2 ms in the record, 2 % of the release time);
- 1.35 or more speaks for a creep limited by the evening-out. It does not separate the jump from the diffusion and says nothing about 4 mm.

Also:

- **Why 1 mm only:** at 2 mm one start gives 1.42, below the 1.5 the rules ask for.
- **If it speaks for it,** the next thing to build is the first change of the table as an opt-in at `wcsph.cu` 311-318. It costs one comparison per pair. It is not a cure by itself. Cases that could get worse are those with suction inside the liquid, where the evening-out also damps pressure noise: `splash_4mm`, `mixed_2mm`, `jet_032`, `tank_h40`. Liquid under pressure alone is not touched.

## What this cannot show

- **The model and the solver share their formulas.** Agreement shows that these formulas let the row go, not that a real film would stay. Theory allows a slow growth of waves without surface tension, at most 8.7 times over 1.25 s.
- **Left out:** curvature, gravity along the wall, single precision, the lattice sum at the wall, surface flags. Beyond the list in RULES.md: the steps of the wall map between its nodes; the model reads the exact fields.
- **Not run:** `film_roll` at 0.5 mm (too many particles for this model), and the change in any other case.
- **Nothing here turns fast.** Decision 0033, point 7, stays open.

## Premises

All hold in the raw records: 96 of 96 runs at 4 mm came off, the locked options are as named, steady top speed to 0.25 to 0.29 s, then 9.8 m/s every second. One wording: "about 1.6 mm thick" at 0.5 s is the height of the highest particle centre. What stays is the two full rows, so 2 mm of oil.

## Run it again

```sh
cd validation/runs/M1-118/film_release
/work/gpuqueue/bin/gq run -c cpu:2 -e 12m -n "M1-118 film release" -- python3 film_release.py   # writes summary.json
python3 film_release.py --figure                                                                # writes slices.png
```

Needs numpy, numba and matplotlib, and the raw records in the data folder (`--raw`), which are read only.
