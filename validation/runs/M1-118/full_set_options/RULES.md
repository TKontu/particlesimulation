# The full small set once with sort, reach test and half-precision wall maps: rules

LLM-built (R26/A77), not expert-reviewed. Written and committed before the launcher, the judge and any run on a card. Items: [M1-115](../../../../backlog/items/M1-115.md) (steps 1, 3 and 4), [M1-118](../../../../backlog/items/M1-118.md). It is the last part of the foundation of [decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md), point 1.

## Question

**Do the three speed options together change any answer of the small set?** Words: **no**, **yes**, **cannot be told**, for each of the 16 cases that use the card and in all.

An answer is what a case says about its limits: which checks pass, which fail and how far, and for a run that stops early when and why. The options claim to change rounding at most, so a large change for the better counts as a change too.

## The options, and where each one runs

| option | what it does | claim |
| --- | --- | --- |
| `wcsph.reorder_every` 1000 ("sort") | looks every 1000 steps and puts the particles in cell order if their order in memory is lost | another order of sums: rounding |
| `wcsph.wall_map_reach_test` | skips reads of the wall map that cannot change a number | no bit changes |
| `wcsph.wall_map_half` | wall maps as half floats | the numbers of the wall are rounded |

The program decides where an option can go; the command asks it before the lease and again in the lease. Asked on 2026-12-20 without a card, program of `23b83e8`:

| cases | sort | reach test | half maps |
| --- | --- | --- | --- |
| `splash_4mm`, `mixed_2mm` | on | on | on |
| `drain_n10`, `emitter_n10` | on | off: "needs exact_wall_map" | off: "needs exact_wall_map" |
| the other twelve | off: "needs a case with a particle pool" | on | on |

- **So all three run together in two cases only.** The answer for the set is the sum of the cases, not sixteen tests of the three together.
- **Two refusals cannot be seen in the case itself.** For a tank the program asks for the card before it checks the wall options. The command therefore puts the solver options of the case into a `dam_break` case, where the program checks them first.
- If the program of the run gives another table, the cases that differ cannot be told.
- An option that is on must also show in the record: `wall_map.reach_test`, `wall_map.stored_as`, and for the sort `cell_order` or the stage of that name. If it does not, the case cannot be told.
- **`mixed_2mm`** starts from a state saved without half maps. The run gets a copy with the same liquid bit for bit and the option added to its header, made by the function of [the half-map check](../../M1-115/half_map/RULES.md).

## Reference

The recorded first runs of 2026-12-20 with the locked scheme and none of the options, one run per case. Figures: `reference.json` in this folder, made from the raw output in the data folder, with SHA-256.

| run | program | cases |
| --- | --- | --- |
| [first_run](../first_run/NOTES.md), quick 1 | `152f13d` | `rest_4mm`, `ring_2mm`, `splash_4mm`, `mixed_2mm` |
| [file cases](../file_cases_first_run/NOTES.md) | `2604e59` | `tank_h40`, `rest_edges_4mm`, `couette_050`, `two_rollers` |
| [film cases](../film_cases_first_run/NOTES.md) | `03f73db` | `film_roll`, `film_thin` |
| [known failures](../known_cases_first_run/NOTES.md) | `12f9dad` | `dam_5mm`, `drain_n10`, `emitter_n10` |
| [jet and falling cubes](../jet_fall_cases_first_run/NOTES.md) | `9a6c8d4` | `jet_032`, `fall_4mm` |

**`blob_flight` has no recorded answer.** Its judge of that day could not follow the block, and that run did not save all particles. So it runs once more without the options, in the same lease and with the same program (about 40 s). That control run is its reference.

**The programs are older.** The case files are the same byte for byte today, apart from `blob_flight`. What changed in the solver since:

| change | can it move a figure with the options off? |
| --- | --- |
| stage marks (PR #276) | not by design; ring identical, one guard sum of the splash differed by 2 units in the last digit |
| film block of the ring case (PR #283) | not by design: a ring without the block takes the old path; host test only |
| states and falling cubes in `dam_break` (PR #289) | not by design: both absent in the older cases; not compared byte for byte |
| sort (PR #300), reach test (PR #288), half maps (PR #292) | off: ring and splash identical to the program before, each checked on a card |

Only ring and splash were compared in this way. For the other cases "a change of `main`" and "the options" cannot be told apart. If such a case says "yes", run it once with the new program without options before blaming an option.

## How a case is compared

The value decides, not the word of `run.py`: sharing a card changes no number. Limits are those of `cases.json`.

**1. The check passed in the reference.**

- Still inside its limit: no.
- Outside: **yes**.
- Three figures have a parity tolerance ([cases.json](../../../metrics/small_set/cases.json)): the torque of `splash_4mm` within 5 %, its put-back share within 0.1 points, the torque of `mixed_2mm` within 2 %. Outside the tolerance: **yes**, also inside the limit.

**2. The check failed in the reference.** A known failure may not get worse beyond its scatter. Distance to the reference value, either way: up to the scatter: no. Up to twice the scatter: cannot be told. More: **yes**.

| case, figure | reference | scatter | where the scatter comes from |
| --- | ---: | ---: | --- |
| `drain_n10` discharge coefficient | 0.71879 | 0.00252 | `cases.json`: single against double precision |
| `rest_edges_4mm` pressure scatter | 100.95 Pa | 5 % | not measured; borrowed |
| `couette_050` torque error | 37.71 % | 5 % of it | not measured; borrowed |
| `jet_032` force | 1.599 | 5 % | not measured; a second locked run read 1.600 |
| `dam_5mm` front speed | 1.787 | 5 % | seven older draws: 0.6 %; borrowed |
| `dam_5mm` area peak | 360 mb | 52 % | range over median of seven draws with the older scheme ([M1-031](../../M1-031/NOTES.md)) |
| `dam_5mm` later pressure | 1.889 | 12 % | the same |
| `dam_5mm` impulse, 88 ms | 8.138 mb s | 42 % | the same |

**Borrowed:** 5 % is the tolerance of the splash torque, the only flow figure whose scatter from rounding was measured with a rule ([drift_draws](../drift_draws/NOTES.md)). A scatter of 0 in `cases.json` means "one run", not "no scatter".

A known failure that comes inside its limit within the scatter is named and is no cure. One run.

**3. The run stopped early in the reference (both films).** Never a pass. Compared by why and when:

- Stopped by the same guard (fastest particle above 0.3 c0), time within 5 % of the reference (0.7713 s and 1.1062 s): no. Within 10 %: cannot be told.
- More than 10 % away, stopped for another reason, or run to its end: **yes**.
- No run of the films differs in memory order alone. Evidence for 5 %: from the same start, switching any set of five options moved the stop of `film_thin` by -0.3 to +5.1 % ([film_causes](../film_causes/NOTES.md)).

**4. The run stopped early only now.** A guard of the program or an error of it: **yes**. Missing, refused, over its time limit or ended from outside: cannot be told.

**In all:** one "yes" gives yes. Otherwise one "cannot be told" gives cannot be told. Otherwise no.

`wall_read` is a host test of the map, and the options do not enter it. It is in the table of `run.py` and not in this answer.

## Cases that scatter by memory order alone

Sort and half maps both act like another order in memory: they change rounding.

- **`tank_h40`, fastest particle: one run says almost nothing.** Eight orders with the locked scheme end between 30.9 and 315.8 mm/s (the means after 1.0 s differ 5.8 times), and all eight miss the limit of 9.9.
  - 30.9 to 315.8: no; it fails as before. A change smaller than tenfold would not be seen.
  - Below 30.9, or up to 600.7 (the largest plus the whole range): cannot be told. If nothing were changed, a ninth draw would still be the largest with a chance of 1 in 9.
  - Above 600.7: yes.
- **`tank_h40`, pressure error, limit 2 %:** the same eight orders read 1.58 to 2.003 %, so one of them misses the limit with no option changed. Above 2 and up to 2.43 %: cannot be told. Above: yes.
- **`splash_4mm`, torque:** ten orders read 0.1413 to 0.1447 N m, hence the 5 %. A smaller shift cannot be seen. The half-map check read 0.1406 in one run, 2.8 % low. Together with this run that makes two.
- **Every other case** has one or two runs, and its scatter is not known.

## What the run costs, and speed

- **Time on the card:** 65 minutes by the recorded times of the same 15 cases plus the control run, less with the options. One lease of one whole RTX A2000: estimate 80 minutes, ended by force after 110. The estimates in `cases.json` add up to 106 minutes; they are upper estimates from before the first runs. If both films held to the end it would be about 7 minutes more.
- **Before the lease:** build and `wall_read` under CPU leases of their own, then the host check. Nothing else of this project may run beside the card part. The launcher cannot prevent it; it keeps the output of `gq status` from the start and the end of the card part.
- **After it:** the card is free before any judging.
- **Cost against decision 0033:** GPU-hours per simulated second of `mixed_2mm`, beside 11.7 without options, 4.1 with the sort, the first milestone 5.0 and the target 1.15. The decision asks for 2000 steps twice; this run has 400 steps once, sort included. So the figure is an indication. It decides nothing here.
- Speed of the other cases is shown beside the reference. Another lease and an older program: an indication too.

**What is lost between two sorts.** Wanted: steps per second early and late in the longest case that is sorted. Expected, before the run: **the records will not answer it.**

- `mixed_2mm` is sorted once and has only 400 steps. `splash_4mm` was never sorted in earlier runs (its share in order stayed at 0.959 or more; the sort starts below 0.95).
- `emitter_n10` (53 387 steps) and `drain_n10` (24 640) are the longest with the option. Their records do not say how often they were sorted, and the amount of liquid changes meanwhile.
- The judge still gives the rate in the first and the last quarter of the steps where a run has saved states or pictures, and the sorts of the scenes. So the sort needs its own measurement in any case.

## What follows from the word

The planner decides. These rules only propose:

- **No:** reach test and half maps become the only way, and the old ways go. The sort still needs the loss between two sorts measured.
- **Yes:** none of the three becomes the only way because of this run. The case that changed runs again: new program without options, then with one option at a time.
- **Cannot be told:** the missing or open cases run again by name (`run.py cases --group ... --only ... --with ...`). Nothing becomes the only way until they are told.

**Not covered, whatever the word:** long runs, spacing below the cases of the set, several orders in memory, the central viscosity form together with half maps, and the GPU tests with all three options.

## Pictures

The saved states stay in the output folder: `watch/` for scenes, films, dam break and tanks, `record_states/` for flight, jet and falling cubes. The judge of the set draws `slices.png` for each from them. They are for the review page.
