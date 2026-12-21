# Particle shift in single precision: rules of its check on a card

LLM-built (R26/A78), not expert-reviewed. Written and committed before the script of the check exists and before any run. Item: [M1-115](../../../../backlog/items/M1-115.md), milestone 2 of decision [0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md).

**Nothing has been measured on a card yet.** The question: with `wcsph.shift_single_precision`, is the program at least 1.3 times as fast on mixed oil, and are its answers as good?

## What is compared

One program, built once from the head to check. **A:** the locked scheme. **B:** the same with `shift_single_precision`. On both sides:

- `wcsph.wall_map_reach_test` is on, in every case;
- the oil of `mixed_2mm`, `fresh_2mm` and `splash_4mm` is kept in cell order (`--reorder-every 1000`), in the limit runs too. The program refuses that control for `rest_4mm`, the ring, the block in flight and the tank.

There is no run of the parent program. With the option off, the machine code (PTX) of every kernel that was there before is the parent's, apart from label numbers; that is compared on the host, and no launch or allocation is added.

## Order, leases, and what stops it

| step | lease | estimate |
| --- | --- | --- |
| build of program, tests and tank tool | `cpu:4` | 25 min |
| case files, start state for B, every case read by the program | none | 3 min |
| all GPU tests, `--no-fail-fast` | `gpu.a2000:1GB cpu:4`, its own; others may share the card | 90 min |
| the runs | one whole `gpu.a2000`, `cpu:2`, nothing else on it | 65 min |
| judge | none | 5 min |

- **The GPU tests come first, and the runs start only if every test passed.** If a test of the option fails, no timed run is worth its time: the word is "rejected". If only other tests fail, nothing is said about the option: "cannot be told", and the same tests must first be run at the parent. In both cases the second lease is not taken.
- **The speed of `mixed_2mm` is the first thing in the second lease.** If both pairs are told and both are below 1.3, the option is rejected whatever the rest says, so the rest is not run and the card is given back.

## The runs

| case | runs | for |
| --- | --- | --- |
| `mixed_2mm` | A B A B | gain; torque tolerance; limits |
| `fresh_2mm`, `splash_4mm` | A B A B each | no loss; torque and put-back tolerance |
| `rest_4mm`, `ring_2mm`, `splash_4mm` | A, B, with the saved states of the quick part | limits and tolerances |
| `blob_flight` | A, B | a free surface all round, where the shift acts with no wall near: `centre_off_parabola_spacings` carries the word, `worst_place_off_spacings` is reported |
| `tank_h40` | A, B in each of three orders of the particles in memory (0, 1, 2) | still water: see below |

`mixed_2mm` saves the same states in both parts, so its limits are read from A1 and B1 and it is not run again. `wall_read` reads the wall map on the host; the option does not touch that.

`mixed_2mm` starts from a saved state of a run without the option. The program refuses it for B, rightly. The check writes a copy with the same liquid, bit for bit, and the option in the case of its header. That is right for a comparison of speed and tolerance. It is no way to go on with a real run.

### What `tank_h40` can say

With the locked scheme this water does not come to rest. The order of the particles in memory alone moved the mean of the fastest particle from 64.7 to 376.9 mm/s, 5.8 times ([still water](../../M1-118/still_water/table.md)); the limit of 9.9 is missed every time. So:

- **The fastest particle carries no word**, neither for nor against. A and B are reported for all three orders.
- **A run that stops itself, and a lost particle, do carry one.** Neither has happened with the locked scheme in any order.
- **The pressure error** (limit 2 %) read 1.61, 1.74 and 1.92 % in the three orders: one run alone can cross the limit by the order. It is broken if B misses it in at least two orders more than A. If B misses it at all and that is not so, it cannot be told.

## The words

Limits, tolerances and the speed rule are those of [cases.json](../../../metrics/small_set/cases.json) at the time of the run. None is changed or copied here, apart from the gain of 1.3, which is decision 0033's.

**Kept**, if all of this holds:

1. Every GPU test passed, and the ones of the option ran.
2. `mixed_2mm`: B1/A1 and B2/A2 are both at least **1.3**.
3. `fresh_2mm` and `splash_4mm`: the mean of the two pairs is at least `speed_rule.loss_on_any_case` (0.98).
4. Every parity tolerance holds: B1 against A1, B2 against A2, and in the quick part.
5. No figure of the quick part, nor `centre_off_parabola_spacings` of `blob_flight`, misses its limit with B while it keeps it with A (`worst_place_off_spacings` of `blob_flight` misses its limit of 1 without the option too, 1.6846, so it is reported with both A and B values and carries no word).
6. `tank_h40` as above.

**Rejected**, if one of them is broken by runs that count. For the gain: both pairs below 1.3. A program that a guard of the solver stops with B (the guards listed in [full_set_options](../../M1-118/full_set_options/RULES.md), section 4: speed guard, non-finite particles, too much oil taken out for its speed, too many neighbours, exhausted neighbour or particle pool) while the same run with A is whole is broken too.

**Cannot be told**, if nothing is broken but something has no answer: one pair on each side of 1.3; a run is missing, over its time limit, or shared its card (or that is not known); the two runs of one side differ by more than `noise_limit`; the clock log is thin; a figure that carries a word misses its limit with A as well; a record does not show the option, the reach test, the cell order or the program it should have, on A or on B; the recorded cases of A and B differ in anything apart from `shift_single_precision`; or B has the same last state as A, which means the option did nothing.

**No word at all**, exit 70: a crash, an error of the driver or of the card (also `cudaError` in a run or in the GPU tests), a record that cannot be read, a failed step, states that could not be saved (`saved_states.errors`), an unlisted stop or wrong step count, or an error in the judge. This goes before every word, also before a rule that is broken. It is repeated, not read.

A missing, stopped or shared run never counts as a pass.

| exit | meaning |
| ---: | --- |
| 0, 1, 3 | kept, rejected, cannot be told |
| 2 | wrong call, or the folder exists |
| 4 | wrong checkout, program, case or state |
| 7 | no lease, or the wrong card |
| 70 | fault: no word |

The launcher deletes an earlier result before it calls the judge, and passes a word on only if the judge has written a new result with the same exit code.

## Going on after an interruption

`--resume OUT` keeps the build and what has a valid answer, and repeats everything else: GPU tests that did not all pass, and runs that are missing, stopped by a fault or the time limit, shared, or of another program or option. The four runs of a speed case are repeated together, also when their noise was too large. What is repeated is moved to `OUT/attempts`, not deleted. **A whole run with an unwelcome figure is an answer. It is not repeated**, and neither is a pair of ratios on both sides of 1.3.

## After the word

Kept: the planner decides whether the option joins the locked scheme; then the double-precision form and the option go. Rejected: option and kernels are removed, the [host study](HOST_STUDY.md) stays. Saved states of the quick part and of `blob_flight` are kept in OUT for 2D slices.

**Still to be known before "kept" is used:** the GPU tests and the runs are made at the head of this branch, not at its merge with later changes of `main`.

**Not covered:** a long run; the option together with half-precision maps; the option on a card of another kind.

## Changes

2026-12-20, while the script was written, before any run on a card:

1. `rest_4mm` runs without `--reorder-every`, on both sides. The first text asked for it in every scene; the program has that control only where there is a particle pool, and would have refused the run on the card. Nothing that is judged changed.

2026-12-21, after review of PR #319, before any run on a card:

1. `blob_flight`: `centre_off_parabola_spacings` (limit 0.1) carries the word; `worst_place_off_spacings` misses its limit of 1 without the option too (1.6846), so it is reported with both A and B values and carries no word. No limit changed.
2. Stops of the program: only the solver guards listed in `full_set_options/full_set.py` count as a stop by the program (`own stop`); any other stop (such as `cudaError 2` from CUB sort or a wrong step count) is a fault (exit 70) and is repeated by `--resume`.
3. GPU tests: `cudaError`, `CUDA error` and `no CUDA-capable device` are treated as driver/card faults (exit 70), not as a rejection or open word.
4. Recorded cases of A and B are compared apart from `shift_single_precision` (and output paths); any unintended difference (such as `wall_map_half` on one side only) gives "cannot be told".
5. States that could not be saved (`saved_states.errors`) are a fault (exit 70), never a pass.

## Repeat

```bash
bash validation/runs/M1-115/shift_f32/run_shift_check.sh --dry-run /tmp/shift_f32      # prints every command, writes nothing
python3 validation/runs/M1-115/shift_f32/test_shift_check.py
```
