# Particle state in cell order: rules of the check (M1-115, decision 0032)

LLM-built (R26/A61 and A68 executors), not expert-reviewed. Written before any run. The first version of the option was [rejected for speed alone](#second-version-sorted-only-where-the-order-is-lost-2026-12-20); **the present one has not been through this check yet**. A later change needs a dated note at the end.

## What it answers

May the solver look every N steps at the order of the particles in memory, and put them in cell order where it is lost (`--reorder-every N`)? Only if the answers stay the same within the tolerances of the small set, and long-mixed oil gets faster without a loss elsewhere. The option stays off by default whatever the answer is: a "kept" lets the planner decide about the default.

`run_cell_order_check.sh` does everything, in two `gq` leases one after the other: the GPU tests on an RTX A2000 that others may use too, because nothing in them is timed, and every timed run on an RTX A2000 alone. The word needs both. Both programs are built on the CPU before a card is leased.

- **old**: the parent `95b726e`, the `main` last merged into this branch (until 2026-12-20: `1f8c9cb`, the revision this work started from). It has the finer stage marks of PR #276.
- **new**: the head of this branch.

## Runs

| run | program | what |
| --- | --- | --- |
| GPU tests | new | `cargo test --workspace --features gpu`; the seven of `gpu_cell_order.rs` must be among those that passed |
| `speed` | old, new, old, new | `run.py speed --reorder-every 1000`: `ring_2mm`, `splash_4mm`, `mixed_2mm`, `fresh_2mm`. The new program gets the option in the three scenes. The ring has no particle ids, so there it runs without |
| `off/splash_4mm` | new, without the option | compared with the first old run of `speed/splash_4mm` |
| `long/every_1000`, `every_200`, `every_5000` | new | mixed oil, 2000 steps from the saved 3.0 s state |

Every run has the case files, logs and time limits of the small set. 1000 steps is the proposed interval; it was fixed before any run and the word below is about it alone.

## Rules

No limit and no tolerance is new or looser: they are those of `validation/metrics/small_set/cases.json` and of the assignment.

| question | rule |
| --- | --- |
| **GPU tests** | none fails, and the seven tests of the cell order ran |
| **option off: same results** | `ring_2mm` and `splash_4mm`: every field of the record and every CSV file are identical to the old program, apart from times, memory, paths and revision (`same_run` of `run.py`). One exception: figures with the force of the wall guard, [below](#sums-in-any-order) |
| **option on: same answers** | `splash_4mm`: torque within 2 %, oil put back by the wall guard within 0.1 points. `mixed_2mm`: torque within 2 %. No figure of the quick subset fails new, or worse than before |
| **no new failure** | no run of the new program stops or is refused where the old one ran to its end, and none of the long runs stops |
| **the option was on** | the record of every new run in a scene names the interval 1000 and its looks at the order, and that of every old run names none. `mixed_2mm`: both new runs moved their particles at the first look |
| **gain** | `mixed_2mm`: new over old at least 1.05 in both pairs |
| **no loss** | every case: mean of new over old at least 0.98 |

| word | when |
| --- | --- |
| **rejected** | one of the rules is broken |
| **cannot be told** | none is broken, but one cannot be answered: a run or a log is missing, another process was on the card, or two runs of one program differ by more than 2 %. Also when the off run differs only in fields in which the old program differs from itself |
| **kept** | every rule is met |

"Cannot be told" is not a pass.

### Sums in any order

Figures that contain what the wall guard adds on the card count as equal if they agree within **1e-12 of the largest component of the same vector in the same sample**, over both runs. A larger difference is a difference. The list stands in `cases.json` under `parity.sums_in_any_order`, and both result tables name it.

| figure | 1e-12 of |
| --- | --- |
| `wall_map_guard.totals[]`: `impulse_n_s`, `moment_origin_nm_s` | the largest component of the vector |
| `wall_map_guard.totals[]`: `energy_j`, `moved_m` | the number itself |
| `scene.body_loads.bodies[].series[]`: `force_n`, `moment_about_global_origin_nm` | the largest component of the vector |
| the same rows: `torque_about_axis_nm` | the largest component of the moment vector in the row |
| `scene.body_loads.moving_bodies_moment_about_global_origin_nm[]` | the largest component of the vector |
| `scene.history[]`: `moving_bodies_force_n`, `housing_force_n` (entries 2 and 3) | the largest component of the vector |

- **Reason:** the card adds these sums with `atomicAdd` in no fixed order (`kernels/wall_map.cu`). In the order test one program, run twice from one state, ended in the same state bit for bit, and these figures differed by at most 3.9e-15 relative. In the stage check of PR #276 parent and head differed in one guard sum by 2 units in the last digit.
- **Why the largest component:** one that nearly cancels, about 1e-8 N beside 0.1 N, carries the rounding of the large terms. A tolerance relative to itself would fail for no reason.
- **Who and when:** the planner, on 2026-12-19, before any run of this check.
- **Everything else stays exact:** the hash of the last state, every CSV, all counts and times, and the largest speed in `history`. These show that the flow is the same.
- **Derived figures that stay exact, though they come from the same loads:** `scene.body_loads.sum_check` (`force_max_abs_n`, `force_max_relative`, `moment_max_abs_nm`, `moment_max_relative`) and, in the ring, `couette.history`, `couette.torque` and `couette.acceptance.torque_relative_error`. The ring does not use the guard (0 uses in the stage check), so nothing is added there. `sum_check` is itself a size of rounding: if it alone differs in `splash_4mm`, the word is "different" or "cannot be told", and the planner decides. `result.json` lists every field that differs.

## Reported beside the word, without a rule

- **Looks:** for every new run in a scene how often it looked, how often it moved the particles, and the lowest measure it saw. Expected: `fresh_2mm` and `splash_4mm` never move.
- **Target of decision 0032:** 2.8 million particle-steps per second on mixed oil over 2000 steps, the time for looks and moves included. The three long runs are set beside it.
- **Interval:** speed of the three long runs. Each is one run, so a difference below 2 % means nothing. Another interval than 1000 needs a check of its own.
- **Cost:** seconds per look, its move included, from the stage `cell_order`, and the extra device memory from the records.

## What to expect

From the stage check of PR #276: `base_2mm`, 344 068 particles, one A2000, 2000 steps each, one run each.

| stage | fresh oil | oil mixed for 3.0 s |
| --- | ---: | ---: |
| whole step | 93.3 ms | 283.1 ms |
| `neighbour_list` | 11 % (10 ms) | 36 % (103 ms) |
| `shift` | 51 % | 20 % |
| `fluid_rates` | 13 % | 17 % |
| `second_density_rate` | 9 % | 17 % |

- The target of 2.8 million is 123 ms per step, 2.3 times faster than the mixed step above.
- A reorder that takes T ms adds T/N ms to each step. At N = 1000 even 100 ms adds 0.1 ms, less than 0.1 % of a mixed step. At N = 200 it is 0.5 ms. In the 400 steps of `mixed_2mm` the one reorder adds 0.25 ms per step.
- So the interval is decided by how fast the order is lost again, which the long runs show, and hardly by the cost of the move. The 100 ms is an example, not a measurement.

## What these runs do not show

- The mixed case is 400 steps long, or 2000. How the answers of a whole splash run differ after seconds is not tested. Two orders of the same oil drift apart by rounding; `run.py drift` measures that for one program.
- `mixed_2mm` and `fresh_2mm` are one case at two ages of the oil, on one card type.
- The reference of every figure is our own earlier run, not an experiment.

## Changes after the first attempt (planner, 2026-12-20)

The first attempt (head `5a6159c`) ended with "rejected" after its GPU tests, before any speed run. So no answer and no speed of the option was seen when these changes were made.

- **The failed test was wrong, not the program.** It expected a scene without a pool to be refused at its first step; the program refuses it earlier, when the case is checked. The test now asks for that.
- **All GPU tests run** (`--no-fail-fast`), and the speed runs follow even if one fails. A failed test still gives "rejected". Before, the first failure kept 30 minutes of later tests and all speed runs from being made.
- **The speed of `ring_2mm` is reported, not judged** (`speed_rule.not_judged`, PR #291): one program differs from itself by up to 8 % there.
- **A second test was too strict** (`gpu_dam_break_states.rs`, from PR #289; found by running the remaining test files before the repeat). It asked for a probe pressure equal to the last bit. The card adds that figure with `atomicAdd` in no fixed order (`kernels/probes.cu`); two runs differed by 1e-15 relative. It now allows 1e-12, as for the other such sums.
- **Torque tolerance of `splash_4mm`: 5 % instead of 2 %.** Ten runs of one program that differ only in memory order gave it, by a rule fixed before those runs ([NOTES](../../M1-118/drift_draws/NOTES.md)).
- The old program is the `main` that is merged here, so that both sides have the same case files and the same record fields.

## Second version: sorted only where the order is lost (2026-12-20)

Written by the executor of R26/A68 before any run of the new program.

**First result, head `4317e9a`: rejected, for speed alone.** 289 GPU tests passed, the option off was identical to the old program, all answers lay inside the tolerances.

| case | new over old | limit |
| --- | ---: | ---: |
| `mixed_2mm` | 2.900 | at least 1.05 |
| `splash_4mm` | **0.968** | at least 0.98 |
| `fresh_2mm` | **0.946** | at least 0.98 |

- **Where the loss was:** in the pair loops, not in the move. `fresh_2mm`: `second_density_rate` +28 %, `shift` +5 %; `splash_4mm`: `shift` +8.5 %. All moves of a run together took under 1 ms.
- **Likely reason, not proven:** oil still on its start lattice has a better order than cell order, because the k-th neighbours of particles side by side also lie side by side.
- **What changed:** every N steps the solver now counts how many particles that follow each other in memory lie in the same cell or in two that touch. It moves them only if that share is below 0.95. Measure and threshold were fixed on the host from saved states: [CALIBRATION.md](CALIBRATION.md).
- **No limit, tolerance or case changed.** The loss rule stays 0.98, the gain rule 1.05.
- **One rule is new:** `mixed_2mm` must have moved its particles at its first look. Without it a program that never moves anything would pass "the option was on". A record without looks gives "cannot be told".
- **The long runs say less than before.** Sorted oil keeps a share above 0.95 for roughly 9 000 steps (estimate), so in 2000 steps each of the three moves once, at its start, and they differ only in the number of looks. What the loss of order costs between two sorts is not measured here.
- **Two leases instead of one:** the first check held a card alone for 96 minutes, 58 of them GPU tests. Those now run in a lease of 1 GB and 4 threads.
- **The old program is still `95b726e`.** `main` has since changed records and one figure script, no program.
- **2026-12-20, after review of PR #300, before any run:** the GPU tests pass only if their command also ended with code 0 (`gpu_tests.exit`); a code that is missing or not 0, without a failed test, gives "cannot be told". Their lease is 1 GB instead of 3: the full GPU tests of the first check never held more than 0.36 GB of their card (`gq` usage record, sampled every 10 s, 03:11 to 04:08 UTC).

## Expected card time

Estimates from the check of `4317e9a`: GPU tests 60 to 90 min on a part of a card, with 4 threads instead of all; timed runs about 40 min on a card alone.
