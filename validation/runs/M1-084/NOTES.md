# M1-084: removed beside collected oil, and the check of the removal rate

LLM-built (R26/A14 executor), not expert-reviewed. Rules, fixed before the check was used: [RULES.md](RULES.md).

## Answer

- **The 2 mm run of M1-081 removed 0.127 g and collected 28.5 g of oil in 0.30 s: 0.45 %.** Removed oil is small beside collected oil there.
- It has no steady window (that starts at 1 s), so these are whole-run figures only.
- **The check says worse from 33 removed particles on, against 18 in the reference.** It sees a rise to 2.5 times or more, misses a doubling in three of ten cases, and cannot see a rise by a half.
- Nothing in the solver, its limits or the 1 % rule changed.

seen: [reference_2mm.json](reference_2mm.json), [live_4mm.json](live_4mm.json).

## The M1-081 run, by hand from its series

One particle is (0.002 m)³ x 885 kg/m³ = 7.08e-6 kg. The series has no removed column, so removed = 344 068 at the start + returned - counted - in the pool.

| last row at | counted | returned | in the pool | removed |
| --- | --- | --- | --- | --- |
| 0.15 s | 1149 | | | 1 |
| 0.20 s | 2154 | | | 9 |
| 0.25 s | 3122 | | | 14 |
| 0.30 s | 4022 | 2592 | 342 620 | 344 068 + 2592 - 4022 - 342 620 = 18 |

In all 881 rows this equals the number of removed particles listed up to that time.

| 0 to 0.30 s | by hand | in kg | as a rate |
| --- | --- | --- | --- |
| removed | 18 x 7.08e-6 | 1.274e-4 | / 0.30 = 4.248e-4 kg/s |
| collected | 4022 x 7.08e-6 | 0.02848 | / 0.30 = 0.0949 kg/s |
| ratio | 18 / 4022 | 0.00448 | |

`check.py` gives the same. Both rates are means from t = 0. The first oil crossed the window at 0.11 s and the first was removed at 0.15 s, so the rates late in the run are higher.

## The check

```sh
python3 -I validation/runs/M1-084/check.py RECORD.json
```

| record | result |
| --- | --- |
| the reference run itself | same, ends with 0 |
| made up: 33 or 300 removed | worse, ends with 1 |
| made up: 32 or 8 removed | same |
| made up: 7 or 0 removed | better |
| made up: nothing collected | ratio not defined; the rate is still compared |
| made up: another spacing, speed limit or time, stopped, balance open | refused, ends with 2 |
| the 4 mm run below | refused: another spacing |

A later 2 mm splash run calls it at the look after 0.3 s ([run plan](../M1-035/RUNPLAN.md)). A run that goes on past 0.30 s needs its own record at 0.30 s for this, as the run plan makes one. Settings in which the case differs from the reference are printed.

## In the records

- **Ordinary program:** the new block `circulation.removed_and_collected` holds the whole run. The program knows no steady window, and says so.
- **[verdict.py](../M1-035/verdict.py)** adds the steady window where there is one. Its verdicts are unchanged.
- **Evidence runner of M1-081:** its record has no such block; `check.py` prints the figures from its counts.

Seen in a real record: a 4 mm run of 0.30 s with the ordinary program at 1f68d52, the case of `both_4mm` (M1-081) with a later end. Collected 581 particles, 0.0329 kg; removed none, ratio 0. The balance closes on every step. 260 s on an RTX A2000. Its flow is not a result: 4 mm is no spacing of the rules.

## Premises

| premise | shown by |
| --- | --- |
| the ordinary record carries what is needed | at the base of this branch `scene.rs`:754 (`ledger`), 755 (`initial_particles`), 758 (`series`), 762 to 768 (`excluded_oil`); the spacing and density are in `case` |
| the evidence runner's record does too | `case`, `ledger` and `flow`: `M1-068/watch/main.rs`:89 to 91; `excluded` and `initial_particles` added in [make_watch.py](../M1-081/make_watch.py), lines 12 and 13 |
| 18 removed, 4022 counted, 344 068 at the start | the record with the SHA-256 below |
| `verdict.py` accepts a record with removed oil | a made-up 2 mm record with 18 removed counts, with the same flow. `gates()` reads the program's own flag, and that flag includes removed oil (`scene.rs`:742 at the base) |

## Limits of this result

- The reference is one run with 18 particles. The rule assumes they go one by one and independently.
- No real run has been judged better or worse yet. Only made-up records have.
- No real run with a steady window and removed oil exists yet, so the window figures are tested on made-up records only.

## Raw data, not in git

| file | SHA-256 |
| --- | --- |
| M1-081, `both_2mm/record.json` | `aa7598b5da96553e8705fcc25e0726662bd466787bfd9653b6043d633da37ab5` |
| this item, `live_4mm.json`, 0.7 MB | `4a6d8fb44dfaa7fe8cf63e73d92130b491da118627afcde374de8926f9f0f178` |
| this item, `case_4mm.json` | `d58ad9d1a71050a7a5d307a299844aff9045344284edcb51cff43b1539bfcda3` |

They lie with the round's raw outputs of each item; see [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md).

## Reproduce

```sh
python3 validation/runs/M1-084/test_check.py
python3 validation/runs/M1-035/test_verdict.py
python3 -I validation/runs/M1-084/check.py RAW_OF_M1_081/both_2mm/record.json
# under a gq lease on an RTX A2000
target/release/particlesimulation run case_4mm.json --out live_4mm.json
```
