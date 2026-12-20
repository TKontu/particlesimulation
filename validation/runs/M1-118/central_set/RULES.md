# Rules: the rest of the small set with the central viscosity form

LLM-built (R26/A79), not expert-reviewed. Written and committed before the script and before any run. Item: [M1-118](../../../../backlog/items/M1-118.md), step 3; foundation of [decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md).

## Question

The [first check](../central_viscosity/RULES.md) said "kept": `viscosity_form: monaghan_central` with `exact_wall_map` brings the torque of `couette_050` from 37.7 % low to 0.91 % low. Is it also no worse than the locked form (`morris`) in the other cases of the [small set](../../../metrics/small_set/README.md) in which viscosity matters? Only that can make it part of the scheme.

This changes no limit, no default and no locked scheme. Nothing here makes a case pass.

## The runs: 36

One program for all, that of the first check: revision `2ca19a5`, SHA-256 `4daaf953...`. Nothing is built. Each case runs without the form (the case of the set, unchanged) and with it. With it two values change: `viscosity_form` `monaghan_central` and `viscous_cfl` 0.05, which the program asks for.

| part (one lease each) | case | runs | time, card alone |
| --- | --- | ---: | ---: |
| 1 | `ring_2mm`, `two_rollers`, `film_thin`, `tank_h40`, `rest_4mm`, `blob_flight` | 2 each | 12 min |
| 1 | `rest_edges_4mm`: from the start, and in three more orders in memory | 2 + 6 | 8 min |
| 2 | `splash_4mm` in six orders in memory | 12 | 28 min |
| 3 | `film_roll` | 2 | 22 min if both stop as before, 36 to the end |
| 4 | `fall_4mm` | 2 | 39 min |

- **The step length** changes in `film_roll` only: 88 889 instead of 67 334 steps. Everywhere else sound sets it. So in `film_roll` form and step change together.
- **Not again:** `couette_050` with the form. The first check ran it with this program. Its record is read again and must meet both limits (3 %).
- **Not to be combined** with half-precision wall maps (`wall_map_half`): the program refuses the pair.
- **No time is judged,** and sharing a card does not change what a run calculates ([drift_draws](../drift_draws/NOTES.md)). So 1 GB of a shared RTX A2000 is enough; the largest run took 258 MiB.

### Left out

| case | why |
| --- | --- |
| `mixed_2mm` | goes on from a state saved with the locked form; the program refuses another form there. A state of its own costs about a day of card time |
| `fresh_2mm` | speed only, no figure of accuracy |
| `jet_032`, `dam_5mm` | water. The viscous stress of either form is about 0.01 % of the pressure of the flow (viscosity x speed / spacing: 0.5 of 3 900 Pa, and 0.4 of 3 000 Pa). The form could only move their figures by chance, and for neither is the scatter of the locked scheme known. **So nothing here speaks about them** |
| `drain_n10`, `emitter_n10` | wall particles, not the exact wall map |
| `wall_read` | host test of the map, no flow |

## Orders in memory

A run in another order in memory differs only in rounding. That is the scatter a change has to exceed. The tool is the one of drift_draws: the first saved state, shuffled with a seed.

- **`splash_4mm`:** six orders without and six with the form, all from the states at 5 ms of the first check, each with its own form. **The pair of the first check is not counted:** it raised the question. It is shown beside the answer.
- **`rest_edges_4mm`:** the run from the start and three orders from its state at 3.3 ms. The locked scheme misses its limit there by 1 %, so a single pair could not tell anything.
- The other cases cannot go on from a saved state. They are one pair each.

## Word of a case

Every check of the case in [cases.json](../../../metrics/small_set/cases.json) is read, limits unchanged. The case gets the worst word of its checks: not ready, then cannot be told, then ready.

**One pair:**

| without the form | with it | word |
| --- | --- | --- |
| any | meets the limit | ready |
| meets the limit | misses it | **not ready**; cannot be told if the figure has a listed scatter and moved by no more than that |
| misses it | misses it by no more than without | ready: no worse |
| misses it | misses it by more | within the listed scatter: ready. Beyond it: **not ready**. No scatter listed: cannot be told |
| no value on either side | | cannot be told |

**Scatter taken from other runs.** Only these, for nothing else:

| figure | scatter | from |
| --- | --- | --- |
| `tank_h40`, worst pressure error | 0.43 points: 1.58 to 2.00 % | eight orders in memory with the locked scheme, programs `cc6c0d4` and `3dba429` ([still_water](../still_water/result.json), [option_switches](../option_switches/result.json)) |
| `tank_h40`, fastest particle at the end | 30.9 to 315.8 mm/s | the same eight |
| the two film cases, time of the first oil off and of the stop | factor 1.12 | the rule of [film_sound_speed](../film_sound_speed/RULES.md), fixed there for "the same"; three starts at 1 mm differed by 7 %. At 4 and 0.5 mm it is an assumption |

**`tank_h40`, fastest particle:** one run cannot show that the form makes it worse. If nothing changed, a ninth value would still be the largest of nine in one case out of nine. So it is **never a reason for "not ready"**: up to 315.8 mm/s no worse, above that cannot be told. If it meets the limit of 9.9 mm/s, that is one order in memory and no cure.

**Several orders** (`splash_4mm`, `rest_edges_4mm`):

| runs without the form | runs with it | word |
| --- | --- | --- |
| any | all meet the limit | ready |
| all meet the limit | some miss it | **not ready** if more than half miss it, or if every one is worse than every one without; else cannot be told |
| some miss it | some miss it | **not ready** if every one with the form is worse than every one without; else ready: no worse than the scatter |

By chance alone the first "not ready" comes up in at most 3 % of cases with six against six and 7 % with four against four; every one worse in 0.1 % and 1.4 %.

## The torque of `splash_4mm`

One pair showed +11.8 %. The desk study expected 0 to +7.6 %: 7.6 % if the whole rim is wet ([shear_torque](../shear_torque/NOTES.md), section 4). The order in memory alone moves one run by s = 1.2 %.

**The figure:** the mean of the six torques with the form over the mean of the six without, less 1, with its 95 % interval (two-sided t, variances not assumed equal, degrees of freedom rounded down). At s = 1.2 % on both sides it is about 1.5 points wide each way; at twice that with the form, about 2.6.

| interval | meaning | word of this figure |
| --- | --- | --- |
| contains 0 | no rise can be told. The +11.8 % would have been chance | ready |
| above 0, reaches down to 7.6 % or less | a rise, and the missing moment of the locked form can explain it | ready |
| wholly above 7.6 % | a rise larger than that moment explains: the flow itself has changed, or the study is incomplete | cannot be told: the cause comes first |
| wholly below 0 | a fall, against the study | cannot be told: the cause comes first |

- From s = 1.2 % and the +11.8 %, the third line is the likeliest. That was known when this rule was written.
- **The reference is our own run, not an experiment.** So no line says that the torque is now right, or wrong. What speaks for the form is the exact solution in the rings. The limit of the case, 0.10 to 0.20 N m, is as wide as before and is judged as a check like the others.
- The torques of drift_draws do not enter. They are of another program.
- The torque without the form falls into two groups 2.3 % apart (drift_draws). Six runs may hit them unevenly; the interval contains that only roughly.

## Runs that stop early

A run that a guard of the solver stops is an answer. It is compared by when and why, and is **never a pass.** The guards are those listed in [full_set_options](../full_set_options/RULES.md), section 4, known by their messages: a particle too fast, a value that is not finite, too much oil taken out for its speed, too many neighbours, an empty pool.

Any other stop is **no answer**, also when it stands in a finished record: the program writes every error of a step there, also one of the card. Such a run counts as broken: no word, and it is made again.

| without the form | with it | word |
| --- | --- | --- |
| goes to the end | stops | **not ready** |
| stops | goes to the end | every check met: ready. Otherwise cannot be told, because there is nothing to compare with |
| stops | stops | the two film cases, see below. Any other case: cannot be told |

**Several orders:** a run that stops misses every check of its case. The torque of the splash then has no interval and cannot be told.

**The film cases** stop today: `film_thin` at 1.11 s, `film_roll` at 0.77 s, both after oil came off. [The evening-out of density](../film_sound_speed/NOTES.md) does that, not the viscosity. If both runs of a pair stop:

- **not ready** if the first oil or the stop comes earlier than without the form by more than the factor 1.12;
- **no answer** if neither does and both stop for the same reason, with oil seen off before. The case then neither passes nor counts against the form;
- **cannot be told** otherwise.

## Word for all

1. **No word** if a run is missing, crashed, was cut off, cannot be read, or is not the run that was asked for. The exit code is 5. What the other cases say stands in the table.
2. **Not ready** if a case is not ready.
3. **Cannot be told** if a case cannot be told.
4. **Ready for the scheme** otherwise. Film cases without an answer are named beside the word.

| word | what follows |
| --- | --- |
| ready | the planner can propose the form for the locked scheme, by a decision of its own. That needs new accepted values: every torque moves. `jet_032`, `dam_5mm` and `mixed_2mm` then run with it first |
| not ready | the form stays an opt-in. The named figure is explained or repaired, then a new series |
| cannot be told | the form stays an opt-in. The named figure gets more runs or a cause; the planner decides |

## Which runs count

- **Options, both ways.** A record must hold every value of its case file, name the form at the wall if it was asked for, and not name it if it was not. Records with and without the form must differ in `viscosity_form` and `viscous_cfl` and in nothing else.
- **Program, both ways.** The revision in each record is the one read before the runs; program, case files and start states have the SHA-256 noted then, before the runs and at the judging.
- An RTX A2000. Others may be on the card.
- **After a stop** the series goes on: every run that is not whole is made again, also one whose record or states are missing or damaged. A whole run is never repeated, and a fault of the machine while judging (a full disk, a missing script) does not make it broken: the judge ends without a word.
- **A judge that fails leaves no result:** the old one is deleted before it starts.

## What this cannot show

- **That the form is exact.** At 0.25 mm the desk study expects 2.5 % too little torque in the ring.
- **Water and first impact** (`jet_032`, `dam_5mm`), **oil mixed for long** (`mixed_2mm`), 2 mm splashes, gears, real oil films.
- **The size of a small loss** in the cases with one pair. "Ready" there means that no limit was crossed, not that nothing changed. Every figure stands in the table with and without the form.
- The orders in memory start at 5 and 3.3 ms, so chance before that is not in the scatter.

## Changes

**2026-12-20, while the script was written, before any run:** the line on several orders under "Runs that stop early" was added. It was missing. No limit and no margin changed.

**2026-12-20, after review of PR #317 and before any run:**

- "Runs that stop early": only the listed guards of the solver count as a stop by the program. Before, any text in the record of a splash did, also an error of the card, and enough of them would have given "not ready".
- "Which runs count": a fault of the machine while judging no longer marks a whole run as broken.

No limit and no margin changed.

**2026-12-20, after the first leases and before any judging:** the six runs of `rest_edges_4mm` in other orders in memory could not start. The tool that shuffles a saved state knew only scenes with circulation and refused the state of the box at rest. It now takes both ([what it moves](../../M1-115/order_test/NOTES.md#what-the-reordered-state-changes)); the start states of the splashes come out byte for byte as before. No case, limit, margin, seed or number of orders changes.
