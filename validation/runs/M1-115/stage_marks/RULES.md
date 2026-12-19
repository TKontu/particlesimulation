# Finer stage marks: rules of the GPU check (M1-115 step 0)

LLM-built (R26/A55 executor), not expert-reviewed. Written before any run; **nothing here has run on a GPU yet**. A later change needs a dated note at the end.

## What it answers

1. Does the solver still compute exactly the same with the new marks? (parity with the parent revision `1c380eb`)
2. Where does the time of a step go, on small cases and on the 2 mm case of M1-035, early and late? (profile)

`run_stage_check.sh` does both in one `gq` lease on one RTX A2000. Both programs are built on the CPU before the card is leased.

## Runs

| run | program | case |
| --- | --- | --- |
| GPU tests | head | `cargo test --workspace --features gpu` |
| `ring_2mm` | parent, head, parent again | the turning ring as M1-109 ran it, 0.028 s |
| `splash_4mm` | parent, head, parent again | the 4 mm splash of M1-109, 0.15 s, with five CSV frames |
| `base_2mm_start` | head | `base_2mm` of M1-035, its first 2000 steps |
| `base_2mm_late` | head | the same case, 2000 steps from the saved 3.0 s state |

- The splash and `base_2mm` carry every setting of the locked scheme (`validation/runs/M1-035/SCHEME.json`).
- The ring has the same reset, maps, shift and guard, but keeps two settings of its own from M1-109: no second density rate, and a pressure floor of 0 Pa with walls that do not pull. It was never run with the other values. It therefore tests a step without `kick` and `second_density_rate`.
- The ring returns an error code after writing its record, because it never meets the torque limit of its case (M1-109). That one message is accepted, for both programs.
- The 3.0 s state was saved by revision `601d43c`, so the late run needs `--allow-other-revision`.

## Parity

Compared: every field of the run record, digit by digit, and every CSV file, byte by byte. Only these fields may differ: the revision, times and rates, the stage block, and device memory. The list is `MAY_DIFFER` in `compare_stage_check.py`; a field that only one record has counts as different unless it is on that list.

| word, per case | rule |
| --- | --- |
| identical | head and parent agree in everything compared |
| cannot be told | they differ only in fields in which the parent also differs from itself |
| different | anything else |

The parent runs twice because the guard at the wall map adds its sums on the card in any order, so their last digits may differ between two equal runs (`wcsph.rs`, `guard_totals`).

**The check passes only if** both cases are "identical", no GPU test fails, and all four profiles are complete. "Cannot be told" is not a pass: the coordinator decides on the listed fields.

## Profile

No limit is set: the profile orders the next steps of M1-115, it does not pass or fail a speed. A profile is complete when the run timed the expected number of steps and every stage that ran has a time.

- A stage's time is its mean over the timed steps it ran in, times the number of steps it ran in. The second number is counted on every step.
- The density reset runs in steps 1, 101, 201, ... and the guard is read in steps 50, 100, ...: they never meet, so the old sampling would never have seen a reset. Steps with a reset are now timed as well, and their events are read at the next guard readback.
- "Outside the stages" is 1 - sum of the GPU stages / wall time of the step loop. Waiting for the guard readback overlaps the GPU stages and is not added to them.
- One run each, so a difference of a few percent between runs means nothing. The card's clock is not logged.

## Expected card time

About 50 minutes, estimated from earlier runs on an A2000: GPU tests 26 min (PR #188 gate, 1553 s), ring 3 x 0.5 min, splash 3 x 2 min, `base_2mm` about 3 min at the start and 10 min late.

## Result (2026-12-19), written by the R26 planner after the run

Rules above unchanged. One RTX A2000 (GPU 4), 20:49Z to 21:48Z, head `f35e427`, parent `1c380eb`. Files: [comparison.json](comparison.json), [profile.json](profile.json); raw output in the data folder, `validation/runs/M1-115/stage_marks/run1`.

**The word of the check is "not passed". PR #276 was merged by planner decision all the same.**

- GPU tests: 260 passed, 0 failed, 1 ignored. All four profiles complete. `ring_2mm`: identical.
- `splash_4mm`: "different" in one of 9 835 fields, `wall_map_guard.totals[1].moment_origin_nm_s[0]`, by 2 units in the last digit (3 parts in 10^16). The five CSV files are identical.
- **Why it was merged:** the card adds that sum in no fixed order. The two parent runs agreed by chance. In the [order test](../order_test/NOTES.md) one program, run twice from one state, differed in the same block of sums by 1 to 10 units in the last digit, with final states alike bit for bit. The pull request changes no kernel, launch or argument.
- **Next parity checks** use a tolerance of 1e-12, fixed before they run, for the real-valued sums of `wall_map_guard.totals` and for the wall loads that contain the guard's force (`body_loads`, and the force and moment in `history`). It is relative to the largest component of the same vector, because components that nearly cancel carry the rounding of the large terms. In the order test these loads differed by at most 4e-15 between runs of one program. Final states, CSV files, counts and times stay exact.

| share of a step, `base_2mm` | fresh oil, 93.3 ms | mixed oil at 3.0 s, 283.1 ms |
| --- | ---: | ---: |
| particle shift | 51.2 % | 20.4 % |
| first rates | 13.2 % | 17.3 % |
| neighbour list (with hash and sort) | 11.1 % | 36.6 % |
| second density rate | 9.1 % | 17.1 % |
| wall maps, four stages together | 13.8 % | 6.7 % |

One run each, clock not logged, machine busy with other work: differences of a few percent mean nothing. Writing the neighbour list takes 10 times as long on mixed oil (103 against 10 ms), the shift 1.2 times.
