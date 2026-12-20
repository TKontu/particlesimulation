# A set of small test cases: proposal

LLM-built (R26/A54, item M1-118), not expert-reviewed. For the operator to approve or correct. **This is the plan as written before anything was built;** what is built, what has run and what changed since: [README.md](README.md). Rulings: `small-cases-first` and `performance-first` (2026-12-19).

Details per case: [CASES.md](CASES.md). Every recorded figure: [costs.json](costs.json), checked by [check_costs.py](check_costs.py).

## In short

- **Quick subset, for every solver change:** four runs on one RTX A2000, about **5.9 min** (estimate: three recorded times, one recorded rate, 10 s start-up each), plus one host test.
- **Full set:** 17 runs and the host test, about **1.8 h** (estimate). Longest case 27.6 min, inside the 30 min the loop manager proposed.
- **Speed first:** one case goes on from a 3.0 s state of `base_2mm`, where the oil has mixed and a step takes 3.0 times as long as at the start.
- **Known failures stay failures**, with their true limits. The report keeps "fails, known" apart from "fails, new".
- **Biggest gap:** a thin film on a turning wall. There is a published solution and no case.

## The cases

Reference: **A** analytic or exact property, **P** published, **O** our own run (shows change, not truth). Time: **r** recorded, **e** estimated; basis in CASES.md. "Today" is the nearest recorded result. With the locked scheme only `ring_2mm` (three options of its own), `splash_4mm` and the long `base_2mm` run behind `mixed_2mm` and `fresh_2mm` have run.

| case | condition | ref. | limit | today | time |
| --- | --- | --- | --- | --- | ---: |
| **quick subset** | | | | | |
| `rest_4mm` | liquid at rest | A | scatter < 100 Pa, no guard use | 47.05 Pa, near-locked scheme | 43.0 s r |
| `ring_2mm` | drag at a turning wall | A | 0.75-1.25 of exact | 0.9075, passes | 30.5 s r |
| `splash_4mm` | splash, bath, pump return | O | five M1-109 limits | passes | 126.9 s r |
| `mixed_2mm` | oil mixed for long: speed | O | ledger closes, torque within 2 % | never run as a case | 113 s e |
| `wall_read` (host) | wall edges and corners | A | 0.02 and 0.2 | 0.0236 and 0.231, **fails, known** | no card |
| **added in the full set** | | | | | |
| `tank_h40` | still water to rest | A | 2 %, 9.90 mm/s | passes without limiter; may miss the speed with it | 182 s e |
| `rest_edges_4mm` new | edges and corners in a flow | A | as `rest_4mm` | never run | 43 s e |
| `couette_050` | steady viscous torque | A | 3 % | 4.6 % low in another form; **expected to fail** | 257.7 s r |
| `film_roll` new | thin film on a turning wall | P | 10 % | never run | 920 s e |
| `film_thin` new | film thinner than one spacing | P | 10 % | never run, likely to fail | seconds e |
| `blob_flight` new | oil that has come off | A | 0.1 spacing | never run | 54 s e |
| `jet_032` | steady pressure on a wall | A | 1 within 0.05 | 1.0151, long jet, no reset | 348 s e |
| `dam_5mm` | first impact | P | front 1.40-1.72, peak 75-131 mb | front 1.613 passes; peak 1472 mb or more, **fails, known** | up to 1 460 s e |
| `drain_n10` | drain | A | 0.60-0.63 | 0.719, **fails, known** | 685 s r |
| `emitter_n10` | inflow | A | 1 % | 0.029 %, passes | 158 s r |
| `fall_4mm` | density drift, folded surface | A | 3.0 points | -0.0002 pp with a stronger reset | 1 654 s r |
| `two_rollers` new | several bodies | A | 2 % | never run | 105 s e |
| `fresh_2mm` | speed at the start | none | none, speed only | 11.0 steps/s | 91 s e |

The locked scheme is refused by `drain_n10` and `emitter_n10`: they have no wall map. They run with wall particles and say so.

## What the set cannot judge

- **How much oil is thrown.** No reference of this size is known. `splash_4mm` shows change only. The published comparison stays with M1-035, outside this set.
- **The film on the fast disk.** The published film solution holds for slow walls; the rig's film is thrown off. At 2 mm it is also thinner than one spacing (about 1.3 mm by the paper's formula).
- **Meshing gears.** `two_rollers` checks symmetry of two bodies, not contact.
- **Spacing convergence** of splash and mixed bath: never shown, and not part of the set.

## Speed

- **Cases:** `ring_2mm`, `splash_4mm`, `mixed_2mm` for every performance step; `fresh_2mm` in the full set.
- **Reported:** fluid-particle-steps per second over the step loop; time per stage with the part no mark covers (finer marks: assignment A55); peak device memory and wall-map bytes; mean clock. Today, from records: 3.60 million for `splash_4mm`, 1.22 million for `mixed_2mm`.
- **Noise:** old and new program in turn, A-B-A-B, in one lease on one card, no other process, clock and power logged once a second as in the [order test](../../runs/M1-115/order_test/NOTES.md). Two repeats within 2 %, or the answer is "cannot be told". Both cards run at their power limit, so speed divided by clock is reported beside the speed. Time: 20.0 min (estimate).
- **Baseline:** always measured again, in the same lease. No recorded time serves as one: none has a clock log, and many come from a shared card.
- **Exit target for FZG:** set in assignment A56. The figure that could carry it is the fluid-particle-steps per second of `mixed_2mm`.

**The mixed state.** File `base_2mm.state_0000439999.bin`, 28 567 582 bytes, SHA-256 `d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a` ([list](../../runs/M1-035/step2_3mm_2mm_raw_sha256.txt)). Today it lies only in a run folder.

- **Keep:** copy it to the [data folder](../../RAW_OUTPUTS.md) as `validation/metrics/small_set/states/base_2mm_3s.bin`. The set names it by SHA-256 and refuses any other file.
- **Recreate:** [run plan](../../runs/M1-035/RUNPLAN.md), `base_2mm` to 3.0 s, 24.6 h. A program with other arithmetic gives another mixed state, so it gets a new name and a new baseline.
- **Cheaper spare:** the 3.0 s state of `base_3mm` (SHA-256 starts `866011d4`, 3.2 h to recreate). It slows down 2.0 times instead of 3.0.
- **If the state format changes:** that change must bring a converter, or the state is made again.

## Parity for an M1-115 step

| M1-115 asks | on small cases | lost |
| --- | --- | --- |
| exact parity on `base_3mm` to 0.30 s and the ring | records and CSVs byte-identical, apart from time, memory, path and revision, on `ring_2mm` and `splash_4mm` | little: the same code paths run; fewer particles and steps to catch a rare difference |
| parity within tolerance on `base_2mm` to 0.30 s | `splash_4mm`: its limits, torque within 2 %, put-back share within 0.1 points. `mixed_2mm`: ledger, torque within 2 %. Half-precision map: `wall_read` not worse | oil at the window (20.13 mL at 0.30 s; not judged at 4 mm), torque at 2 mm over 0.15-0.30 s (0.1371 N m), slow growth over time |
| speed on `base_2mm` and FZG `OP-03` | speed cases above; kept at 1.05 times or more on one case, no loss above 2 % on another | gears and their large maps |
| memory on `base_1.5mm` | `mixed_2mm`: 1 218 MiB, maps 956 MB | nothing that does not scale |

First measure how far two runs drift apart that differ only in rounding. If that exceeds a tolerance at this size, the tolerance is set again with the reason before the first comparison. **Changed after the first run (2026-12-20, planner):** the splash torque drifted by 2.35 %, so its tolerance is set again by a [rule fixed beforehand](README.md#rounding-drift), to 5 % instead of the 2 % in the table; and the [speed of `ring_2mm`](README.md#speed-and-parity) is reported, not judged. `base_2mm` to 0.30 s takes 70 min. It is not in the set; question 2 asks about it.

## The one command

```sh
# proposed, not built
gq run -c gpu.a2000 -e 10m -n "small set quick" -- python3 validation/metrics/small_set/run.py quick --binary BIN --out OUT
# the same with: full, or: speed --against OLD_BIN
```

**In:** program, set name, locked scheme file, the accepted record. **Out:** per case the case file, record, log and clock log; `result.json`, `table.md` and 2D oil slices.

Sketch of the table. **All numbers are made up:**

| case | value | limit | last accepted | word | speed, million | against accepted |
| --- | ---: | --- | ---: | --- | ---: | ---: |
| `ring_2mm` | 0.91 | 0.75-1.25 | 0.91 | passes | 3.9 | 1.08 |
| `drain_n10` | 0.72 | 0.60-0.63 | 0.72 | fails, known | 1.8 | - |
| `rest_4mm` | 140 Pa | < 100 Pa | 47 Pa | **fails, new** | 4.0 | 1.01 |
| `mixed_2mm` | 0.5 % | 2 % | - | passes | 1.9 | cannot be told |

- **Words:** passes; fails, known; fails, known and worse; fails, new; passes, was failing; stopped; missing; refused; cannot be told.
- **Known failures** stand in a list in git: case, figure, true limit, last value, scatter, item that is to fix it. "Worse" means beyond the last value by more than its scatter. An entry leaves the list when the case passes. Adding one needs the planner and a reason, so a new failure cannot turn into a known one on its own.
- **Last accepted revision:** the newest merged revision whose full set was recorded and has no new failure. Its record in git holds revision, program SHA-256, scheme SHA-256, every value and the card. Only the reviewer of a merge moves it.
- **It refuses:** no lease, more than one card or another process on it, not an A2000, a program with uncommitted changes, a state or scheme with another SHA-256, an output folder that exists.
- **It says "cannot be told":** repeats differ by more than 2 %, clock log missing for more than a fifth of the time, too few draws, or a state no longer readable.

**Reused** from [scheme_change](../scheme_change/README.md): device and folder checks, full options written out, stop records, "never a pass" rules, table form. From the order test: clock log, lease check, A-B-A-B. **New:** all options of the locked scheme (`run_set.py` knows ten), restart from a state, known failures, accepted record, speed table, judges for the new cases.

## Build plan

One assignment each, most valuable first.

| step | content | card time |
| --- | --- | --- |
| 1 | Command, quick subset, `fresh_2mm`, speed and parity for M1-115, known-failure list, rounding drift, state in the data folder | about 1 h |
| 2 | Cases that need only files and judges: `tank_h40`, `rest_edges_4mm`, `couette_050`, `jet_032`, `blob_flight`, `two_rollers` | about 30 min |
| 3 | `film_roll` and `film_thin`: new start state and gravity in the ring case | about 1 h |
| 4 | Known failures: `dam_5mm`, `drain_n10`, `emitter_n10` | about 1 h |
| 5 | `fall_4mm` with the wall map and the density comparison | about 1 h |

Card times are LLM-built estimates and allow for one repeat. Steps 2 to 5 wait for none of the M1-115 steps; step 1 comes before the first of them that changes a kernel.

## Progress measure for the review page

Replace the 2 mm splash gates by one line: **checks passed out of all checks in the full set, known failures named, and the speed of `mixed_2mm` against the first accepted revision.** For example (made up): "41 of 46 pass, 5 known failures, mixed oil 1.4 times as fast". A case that has not run counts as not passed.

## Questions for the operator

1. **Are 30 min per case and about 6 min for the quick subset right?** Default: yes.
2. **May `base_2mm` to 0.30 s (70 min) run once before a performance step becomes the default?** It is the only check of oil at the window at 2 mm. Default: yes, once per accepted step, outside the set.
3. **May `drain_n10` and `emitter_n10` run with wall particles, so not test the locked scheme?** Default: yes; build their wall map after the performance steps.
4. **`couette_050` will probably fail with the locked viscosity form. Should it go in as a known failure, or be cured first?** Default: in as a known failure, cure as its own item after the performance steps.
5. **Is it enough that `splash_4mm` shows change only, with no small case for the amount of oil thrown?** Default: yes; M1-035 keeps that comparison.
