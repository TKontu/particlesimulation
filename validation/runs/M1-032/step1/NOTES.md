# M1-032 step 1: density diffusion against today's defaults (R25/A24)

LLM-built (R25/A24 executor, Claude); no expert has reviewed it. Rules (`RULES.md`) and run scripts were committed before any full run (73379ab). Nothing was changed in solver, defaults, cases or limits.
Full tables: [tables.md](tables.md). Figure: `step1.png`.

## Answer

| set | answer | why |
| --- | --- | --- |
| B, density diffusion (delta 0.1) | **not kept** | the solver stopped the tank run at 160 mL/s; all seven other checks pass |
| C, density diffusion and limiter | **not kept** | both tank runs stopped, and the Couette torque is 4.6 % off (limit 3 %) |

- Today's defaults (A) pass all nine checks, so the failures are not there before the change.
- **It depends on the limiter.** Both sets get the same answer, but by the rules a differing check is enough: the Couette torque and the tank at 55 mL/s pass in B and not in C. The dam break differs too.
- All other options are off in A, B and C, also the non-negative wall pressure.
- One run per regression. That B's stop would also come with a slightly different time step, or that it would not, is not shown.

## Regressions

| run, check | limit | A | B | C |
| --- | --- | --- | --- | --- |
| still water, largest pressure error | 2 % | 0.56 % | 0.54 % | 0.73 % |
| still water, fastest particle, mm/s | 9.90 | 0.033 | 0.033 | 6.2 |
| Couette, largest profile error | 3 % | 0.23 % | 0.23 % | 0.23 % |
| Couette, inner torque error (size) | 3 % | 0.52 % | 0.52 % | **4.6 %, fail** |
| particles lost, still water and Couette | 0 | 0 | 0 | 0 |
| tank 55 mL/s, bookkeeping | all 5 | pass | pass | **stopped**, step 950 |
| tank 160 mL/s, bookkeeping | all 5 | pass | **stopped**, step 9950 | **stopped**, step 600 |
| tank 160 mL/s, verdict | flooding | flooding | **stopped** | **stopped** |

B's stop: the speed passes 0.1 c0 = 1.5 m/s at step 9913 and is 9.5e6 m/s at step 9950, so the run blew up. A ends as "flooding" at step 10400, 450 steps later. The cause was not looked for.

## Dam break, 3 draws each, 1.2 s

| score | limit | A | B | C |
| --- | --- | --- | --- | --- |
| front speed / sqrt(gH) | 1.40-1.72 | 0.2516, fail (3 of 3) | 0.2517, fail (3 of 3) | not scored |
| impulse, sensor-area peak, later pressure | see tables.md | not scored | not scored | not scored |
| complete / stopped runs | | 3 / 0 | 3 / 0 | 0 / 3 |

- **In A and B the water never reaches the far wall**: the front is at 1.16 m of 1.61 m after 1.2 s. So three of the four scores say nothing about density diffusion, and B moves the front speed by less than 0.1 %.
- **In C all three runs stopped at 0.41 s** (step 19140, speed guard 8 m/s), before the impact. The front moved at 1.53 until then. That is inside the band, but it is a part of the way only and not a score. M1-012 saw the same stop at 0.41 s.
- No pressure at the wall was read in any set, so the caveat of M1-041 has no use here.

## Still water, six settings

| setting | fastest particle at the end, mm/s | limit 9.90 mm/s | largest in the last 0.25 s, mm/s |
| --- | --- | --- | --- |
| A, today's defaults | 0.033 | passes | 0.039 |
| B, density diffusion | 0.033 | passes | 0.039 |
| shifting alone | 0.029 | passes | 0.033 |
| limiter alone | 8.6 | passes | 9.3 |
| C, density diffusion and limiter | 6.2 | passes | 9.4 |
| M1-029 option set | 6.8 | passes | 7.9 |

- **All six pass, so no option is named as enough by itself to break the limit.**
- **The motion comes with the limiter.** Every setting with it is at least 190 times faster than today's defaults; density diffusion and shifting alone add none. The limiter alone has only 14 % left to the limit.
- It does not die away: with the limiter the speed is higher after the damping ends at 1.0 s than before. The run is too short to see where it settles.
- This does not take back M1-029's 26-38 mm/s. That tank is three times deeper, has another c0 and spacing, and no damping. Wall pressure and tensile floor were not tried alone.

## Cost

| | A | B | C |
| --- | --- | --- | --- |
| whole set, wall time | 2.6 h | 2.8 h | 0.9 h (5 of 7 runs stopped) |
| dam break, ms per step (3 draws) | 49.0-49.7 | 51.4-55.1 | 45.5-48.9, first 0.41 s only |
| still water / Couette, ms per step | 6.8 / 31.1 | 9.1 / 36.8 | 8.1 / 33.0 |
| solver memory, still water / dam break, MB | 69 / 103 | 69 / 103 | 69 / stopped |

- B takes 8 % longer per step in the dam break and 8-34 % in the regressions. The force part of a step alone is 17-41 % slower.
- **These are rough.** Building the neighbour list, which the option does not touch by itself, also took up to 21 % longer in B. C, with one option more, was faster than B in still water and Couette.
- Sharing: RTX A2000, device 3, one run at a time. Another project's service held about 5 GB there all the time; its use of the device cannot be told apart. Machine load was 22 on average in A, 24 in B and 19 in C (20 cores).

## Records a changed default would make out of date

If density diffusion became the default, these could not be repeated from their case files, which do not state the option:

- cases: `couette`, `hydrostatic`, `tank_drain` (4), `gear_sump` (9), `two_body`, and `dam_break/lobovsky_h300`, `_limiter`, `_limiter_c80`;
- run records with the option off: M1-001 to M1-009, M1-011, M1-012 (`lobovsky_h300`), M1-013, M1-014 and M1-022 (the runs with delta 0), M1-018, M1-023, M1-024 and M1-025 (their comparisons), M1-038, one drain of M1-045, and the copies in `review/runs`;
- the GPU tests that use the default options (`gpu_wcsph.rs`, `gpu_precision.rs`, `gpu_collector.rs`, `gpu_neighbour_pool.rs`).

Not affected, because they state it: M1-017, M1-019, M1-021, M1-029, M1-030, M1-033, M1-039, M1-041 to M1-044, M1-047 and set A here. Summaries without a run record were not searched one by one.

## Proposals for the order of M1-032 (LLM-built, not decisions)

1. Do not change the density-diffusion default now.
2. Decide on the limiter before any further step. Without it the dam break never reaches the wall and cannot judge a scheme change; with it the tank, Couette and dam-break runs fail. Testing options one by one on top of today's defaults says little about the dam break.
3. Look first at why the limiter stops the tank within 1000 steps. That is the shortest run that fails (seconds).
4. Try shifting, and a tensile floor, together with the limiter in the same four flows. M1-021's runs with that set reached the wall at 80 m/s, but its tank and Couette runs have never been made.
5. M1-047 goes before this change (planner, round 28). When B is repeated with it, set A can serve as "before" for the results, not for the cost: see below.

## Main has changed since these runs

The runs used d8e4130. Main now keeps neighbour lists in another form by default (M1-024, which found identical results) and has an eighth scheme option, off by default (M1-047).
M1-047 ran the same still-water, Couette and tank cases with today's defaults on newer code and got the values of set A. Nothing was rerun here. Times and memory are those of the old lists.
After the merge the comparison files were written again: they now also list the eighth option as off, and no value or verdict changed.

## Departures and script fix

- Rules: none. No run was repeated.
- `compare.py` had a bug, fixed in its own commit with a check that fails before the fix: it named another end time for stopped runs of the same case, because the solver writes a number back one rounding step off. No value or verdict changed.
- `analyse.py` was committed while set A was running, after its still-water run had ended. Later only the step count of stopped runs, for the cost table, was added. `plot.py` was written during the runs and changed after them.
- The README of the scripts still says they were never used on a real set. Out of scope here.

## Run facts

Release binary of d8e4130, SHA-256 9abc018b..., one for all. 24 runs in 6.5 h under one lease of 2 GB; 6 were stopped by the solver (1 in B, 5 in C). Seen: `sets/` holds every run and stop record unchanged, and the dam-break histories with
every sample but only the four columns that are scored. The comparison made from these files is the same as from the raw output, apart from file names.

```
run.sh <binary> <raw dir>       # under a gq lease; refuses to start without one
python3 analyse.py --check      # sets with known answers
python3 analyse.py --collect <raw dir>
python3 analyse.py              # comparison_*, summary.json, tables.md; byte-identical on rerun
python3 plot.py
```
