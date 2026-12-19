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
