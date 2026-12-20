# Half-precision wall map: what the option does, and the rules of its check

LLM-built (R26/A65), not expert-reviewed. Written and committed before any run on a card. **Changed on 2026-12-20 after a review, still before any run:** see [Changes](#changes). Item: [M1-115](../../../../backlog/items/M1-115.md), step 4, GPU part.

**Nothing has been measured on a card yet.** Half the map bytes is arithmetic (28 instead of 56 per node). The speed bound is 1.07 times ([item](../../../../backlog/items/M1-115.md), planner's reading of the stage profile); a bound is not an expectation. The purpose is memory: the maps were 2,162,571,936 bytes of the 2754 MiB peak of `base_1.5mm` (M1-110, one run).

## What the option does

`wcsph.wall_map_half` (off by default, needs `exact_wall_map`).

- **Host:** each number of a finished map is rounded to the nearest IEEE half float, ties to even. A value that would become infinite (from 65520 on) or is no number is refused. The largest value stored so far is 3.0 ([host study](../f16_read_accuracy/NOTES.md)).
- **Device:** only the 16-bit numbers are stored. Each is turned into single precision where it is read. That step is exact, so device and host work with the same stored values.
- **Two sets of kernels, no branch per read.** `kernels/wall_map.cu` is compiled twice: as it stands, and with `PS_MAP_HALF`. Only the type of the map differs. Template instances were considered; they need a second name for each of the seven entry points and touch every launch. A second compile keeps names and launches, and a kernel added later works with both forms.
- **Without the option** the program loads the same kernels as before. No launch and no allocation is added. The text of these kernels (PTX) is byte for byte that of the parent: SHA-256 `1f89646d…` before and after the change, compared on the host.
- **Saved states:** the option changes the numbers of the walls by their rounding, so it is part of the case. A state goes on only with the setting it was made with, in both directions. The refusal names `wcsph.wall_map_half`.

**Host memory at the start.** The rounding is done in place. During the upload the host holds both forms of one map at a time. For `base_1.5mm` (housing 1.742 GB, tank 0.265 GB, disk 0.155 GB in single precision) the largest sum is at the housing, the first map: 2.163 + 0.871 = 3.03 GB (arithmetic). Without the option it is 2.16 GB.

## Together with the reach test (PR #288)

That option skips reads by a table made from the finished map. The table must be made from the **rounded** values: rounding can turn a very small L, S or G into 0, and makes neighbouring distances equal. It never turns 0 into something else.

- The rounding is therefore the first thing `DeviceMaps::new` does. Everything made from the maps after it, the table too, sees the numbers the device reads. The argument of the reach test, "the nodes of this cell cannot change a number", then holds for the rounded map as it does for the other one.
- So the pair is allowed, and is exact: with half floats on, the reach test changes no bit. Shown on the host in a trial merge of the two branches (2026-12-20): the tests of the reach test, run on rounded maps of all seven kinds of wall, skip no read that changes a number. A GPU run of both options together has not been made.
- If the order in `DeviceMaps::new` is ever changed, the pair is no longer exact. A table made from the map before rounding would still skip no read that has an effect in the field kernels, but nothing here proves it for the distance.

## The check

`run_half_map_check.sh`, two leases one after the other, first the runs on a whole RTX A2000, then the GPU tests on a part of one, called by the coordinator after PR #287 is in this branch. It refuses to start (exit 4) while one of these is absent:

- What PR #287 brings: the form of the options and the rule for sums in any order.
- `parity.tolerance_source` in `cases.json`, naming `drift_draws`. The torque of `splash_4mm` moved by 2.35 % from the order in memory alone (PR #291, one pair of runs), and the tolerance in force is 2 %. The planner sets it again from ten draws and enters the key with it.

What it does:

- **Old (A):** where this branch left main. **New (B):** the head, with the option.
- **Runs:** all GPU tests; the speed cases of the small set, each A B A B; the quick subset once with each program; ring and splash once with the new program without the option; 0.001 s of `base_1.5mm` with each program, for the memory.
- **Time:** about 45 minutes of runs by the estimates in [cases.json](../../../metrics/small_set/cases.json), and about 37 minutes for the GPU tests (the last full run, alone on the card, as the review gives it; without the new tests). The start of `base_1.5mm` comes on top. Leases: 60 minutes for the runs and 90 for the tests, estimates.
- **The oil is not kept in cell order.** A gain in speed is no condition for "kept". A loss would show in `fresh_2mm`, whose oil is still in order, so map reads weigh most there.
- **`mixed_2mm` starts from a saved state of a run without the option.** The program refuses it for B, rightly. The check therefore writes a copy: the same liquid, bit for bit, and the option added to the case in the header. Hash and checksum are made new. Nothing else differs; a host test shows it on the real file. This is right for a speed and tolerance case. It is no way to go on with a real run.
- **`wall_read`** of the quick subset needs no card and is not run again here. The host study answered it for both forms: worst S 0.02364 with single precision and 0.02363 with half floats (tank box, 2 mm), worst d 0.2311 with both (pinion, 3 mm). Both limits are missed by today's map as well (M1-117). The limits of M1-079 are unchanged, and the test suite reads rounded maps against them.

## The words

Limits and tolerances are those in `cases.json` **at the time of the run**. None is copied here.

**Kept**, if all of this holds:

1. Every GPU test passed, and the five of `gpu_wall_map_half.rs` ran. If one fails the word is "rejected", but run it at the parent first: a test that fails there too says nothing about the option. A failed test stops nothing: the other tests and all runs follow.
2. The map bytes in the record halve exactly, in every case and in `base_1.5mm`. In `base_1.5mm` the peak device memory also falls, by at least 90 % of the map bytes saved.
3. Every figure with a parity tolerance lies within it: B1 against A1, B2 against A2, and in the quick subset. The ring has no tolerance, only exact parity, which cannot apply to an option that rounds; it is held by its limits.
4. No figure of the quick subset fails new with the option. The reference is the old program in the same lease as the new one. If the old program fails the same figure, the set is out of order and the word is "cannot be told".
5. No judged case is below the speed limit for a loss (`speed_rule.loss_on_any_case`). A gain is reported and not needed. A case whose speed the set does not judge does not count.
6. Without the option, ring and splash give the answers of the old program, apart from the sums the card adds in any order (`parity.sums_in_any_order`).

**Rejected**, if one of them is broken.

**Cannot be told**, if nothing is broken but something is missing: a run or a test did not run, the GPU tests ended with an error that names no failed test (over its time limit, or a crash), a run reached its time limit, the two runs of one program differ too much in speed, the clock log or the peak of `base_1.5mm` is missing, or another process was on the card in any run of the check (or that is not known). A peak or a speed from a shared card breaks no rule. A wrong number does: sharing does not change what a run calculates.

The peak memory is reported for every case. After "kept" the planner decides whether half floats become the only storage. After "rejected" option, kernels and conversion are removed; the host study stays.

**Not covered:** a long run. Acceptance 3 of the item asks for `base_2mm` to 0.30 s; this check follows the planner's rule in the assignment, which judges on the small set.

## Changes

2026-12-20, after the review of `51b0a45`, before any run on a card:

1. No start before the tolerances of `splash_4mm` are set from the drift draws.
2. New rule on the peak memory of `base_1.5mm`. Before, the peak was only reported.
3. A shared card in any run prevents "kept". Before, the memory runs, the runs without the option and the old program's quick runs were not looked at.
4. A run of the new program that reaches its time limit is "cannot be told", not "rejected".
5. Lease 120 minutes instead of 85.
6. GPU tests with `--no-fail-fast`, and the runs follow also when a test failed. The first attempt of the cell-order check (PR #287) lost its runs to one wrong test.

2026-12-20, when `main` and the reach test (PR #288) were merged in, before any run on a card (planner):

7. Two leases instead of one, as in the cell-order check: the tests took 61 minutes on a shared card there, and one lease of 120 minutes on a whole card finds no gap in the queue. The tests' time limit is 150 minutes instead of 60. Nothing that is judged changed.

## Repeat

```bash
bash validation/runs/M1-115/half_map/run_half_map_check.sh --dry-run /tmp/half_map_check      # prints every command, writes nothing
python3 validation/runs/M1-115/half_map/test_half_map_check.py
```
