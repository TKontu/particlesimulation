# Wall-map reads out of reach: what is skipped, and the rules of the check

LLM-built (R26/A63), not expert-reviewed. Written and committed before any run on a card. Item: [M1-115](../../../../backlog/items/M1-115.md), step 1.

**No speed has been measured yet.** The bound is 1.14 times ([stage profile](../stage_marks/RULES.md): wall maps take 13.8 % of a step of sorted oil; [step_bounds](../step_bounds/NOTES.md): 87 % of the reads do nothing). A bound is not an expectation.

## What the option does

`wcsph.wall_map_reach_test` (off by default, needs `exact_wall_map`). When a map is finished, the host writes one byte per block of 4 x 4 x 4 cells (edge cells apart): what do the nodes of these cells hold? A kernel looks at the byte of the cell it would read and ends if that cell cannot change a number.

- It needs no formula per shape. It works for box, cylinder, ring and gear, and for bodies that turn, because the byte is looked up in the body's own frame like the map.
- A closed formula for box and cylinder was considered. It would save the byte, but it needs its own proof for each shape, for the window and for the gear, and a margin for the cell between two nodes. Not chosen.
- The kernels without the option are unchanged: their PTX is the same text as that of the parent, apart from the numbers in jump labels.

## Why a skipped read changes nothing

A read mixes the eight nodes of one cell with weights from 0 to 1. Nothing outside the cell enters, so "one cell beyond the reach" is covered.

| kernel (`kernels/wall_map.cu`) | reads | skipped only if, at every node of the block | then without the option |
| --- | --- | --- | --- |
| `ps_wall_map_rates`, `_f32` (twice per step) | 13 fields | L <= 0, S = 0, G = 0 | it returns on `!(w.l > 0)` before it writes anything, so no load and no `body_record` either |
| `ps_wall_map_sums` | 7 fields | the same | it adds S (or S_lat, computed only where L > 0) and G, all +0 or -0, to sums the host has cleared to +0. A sum that starts at +0 never becomes -0, so no bit changes |
| `ps_wall_map_surface_sums` (reset steps) | 13 fields | the same | it returns on `!(w.l > 0)` |
| `ps_wall_map_guard` | distance | d >= 0 | its first pass ends on `!(d < 0)`, the way is 0, it returns |
| `ps_wall_map_project_shift` | distance | d is one and the same number, at most 50 spacings | the slope is rounding alone, below 1.3e-14 times d, and it returns below 1e-12 |
| `ps_wall_map_kernel_sum` | no map | never skipped | - |

Two things deserve a second look:

- **Distance out of reach is not 0.** It is held at 2h. Therefore the shift projection asks whether the distance changes, not whether it is large. Its own test `d < 2h` would not be enough: 2h in spacings, stored in single precision, can be a little below 2h.
- **Test and read must find the same cell.** Both compute the place with the same expression. In the PTX of all six new kernels the two expand to the same text on all three axes (for the guard: its first pass). The later step from PTX to machine code was not looked at, but `fma.rn.f64` leaves it no freedom to round otherwise.

## What one byte per block costs and loses

Counted on the host from two saved states of `base_2mm` (2.95 s and 3.00 s; about 343,000 liquid particles; three maps with 956 MB). Mean of both states. Source: [counts.json](counts.json), made by [count_reads.py](count_reads.py). It also checked each of these places: no read with an effect is skipped.

| cells per block edge | table | part of the maps | time to build | housing, 13 and 7 fields | disk, fields | tank, fields | mean, fields | mean, guard |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 16772 kB | 1/57 | 0.48 s | 76.0 % | 98.5 % | 94.1 % | 89.6 % | 100.0 % |
| 2 | 2171 kB | 1/440 | 0.18 s | 76.0 % | 98.4 % | 94.1 % | 89.5 % | 100.0 % |
| 4 | 295 kB | 1/3237 | 0.26 s | 75.5 % | 98.1 % | 94.1 % | 89.3 % | 96.8 % |
| 8 | 44 kB | 1/21932 | 0.20 s | 66.7 % | 97.7 % | 94.1 % | 86.2 % | 94.3 % |

- **At most 89.6 %** of the field reads have no effect. Blocks of 4 find 89.3 %, so they lose 0.3 points. The shift projection gives the same share as the fields.
- **Over the five passes of a step** (rates, density rate after the kick, sums, shift projection, guard) 90.8 % are skipped, of 91.6 % without effect. `step_bounds.py` says 87 %: it counts only the reach, adds one cell diagonal as a margin, and leaves out that the guard needs far less.
- **The first and the last cell of each axis are blocks of their own.** A place beyond the grid is read in the edge cell, and most liquid is beyond the grids of disk and tank. Without this, blocks of 4 skipped only 47.8 % of the field reads and 2 % at the tank (counted the same way before the change).
- **Chosen: 4.** Blocks of 8 lose 3 points more. Blocks of 2 gain 0.2 points for seven times the memory. Which size is fastest on the card is not known; only 4 is checked.
- **Start of a run:** the maps of `base_2mm` took 9 s and 23 s to build in two runs on a busy host, the tables 0.3 s.

## The check

`run_reach_check.sh`, one lease on one RTX A2000, called by the coordinator after PR #287 (cell order) has its result and is in this branch. It refuses to start before.

- **Old (A):** where this branch left main. **New (B):** the head, with the option. Both keep the oil of the scenes in cell order (`--reorder-every 1000`), because the gain is judged on sorted oil. The ring cannot be sorted.
- **Runs:** all GPU tests; then `ring_2mm`, `splash_4mm`, `mixed_2mm` and `fresh_2mm`, each A B A B; then ring and splash once with the new program without the option.
- **Compared:** B1 and B2, each with A1: whole records without times, memory, paths and revision, and every CSV byte for byte. Both words are reported.
- **What follows from the option itself** may differ, only where it is on, and `result.json` names it: the option in the case (`case.wcsph`, for the ring also `couette.params`), the report of the tables (`wall_map.reach_test`), and in scenes the hash of the case file (`case_fnv1a64`). The hash is accepted only if each run has the hash of its own case file and the two files differ in the option alone. Without the option the hash must be the same.
- **`speed/table.md`** comes from `run.py`, which does not know this. Its parity columns will say "different"; `table.md` one folder above has the words of this check.
- **The one tolerance:** the sums named in `parity.sums_in_any_order` of [cases.json](../../../metrics/small_set/cases.json) (sums of the wall guard and the loads that contain its force) may differ by 1e-12 of the largest component, because the card adds them in no fixed order. Planner's rule of 2026-12-19; rule and code come with PR #287, there is no second version here.

## The words

**Kept**, if all of this holds:

1. Every GPU test passed, and the four of `gpu_wall_reach.rs` ran.
2. With the option, all four cases give the answers of the old program, in the first run and in the second. The packet asks for ring and splash; the claim is "no bit changes", so the other two must hold as well.
3. Without the option, ring and splash give the answers of the old program.
4. `mixed_2mm` or `fresh_2mm` is at least 1.05 times as fast in both pairs.
5. No case is below 0.98 of the old speed. The speed of `ring_2mm` is reported, not judged.

**Rejected**, if one of them is broken. One different number is enough: the option is then wrong, however fast it is.

**Cannot be told**, if nothing is broken but something is missing: a run or a test did not run, two runs of one program differ by more than 2 % in speed, the clock log is missing, another process was on the card, or the answers differ only where the old program also differs from itself.

After "kept" the planner decides whether the option becomes the only way. After "rejected" option, kernels and table are removed.

## Notes

- **2026-12-20, before any run (review of PR #288).** Two faults of the check script corrected, no limit changed. It would have called every scene different because of the hash of the case file, and the ring because its record writes the options twice. And it compared only the first of the two runs with the option.
- **2026-12-20, `scene.body_loads.sum_check`.** It stays exact in the program, so a difference there alone gives "rejected" or "cannot be told"; the planner reads a difference in `sum_check` alone as identical, as decided for PR #287.
- **2026-12-20, before any run (after merging `main` with PR #291 and #300).** The speed of `ring_2mm` is no longer judged (`speed_rule.not_judged` of cases.json): one program differs from itself by up to 8 % there. The judge of this check read that as "cannot be told"; it now takes it as `check_cell_order.py` does. The answers of the ring are judged as before.

## Repeat

```bash
bash validation/runs/M1-115/reach_test/run_reach_check.sh --dry-run /tmp/reach_check      # prints every command, writes nothing
python3 validation/runs/M1-115/reach_test/test_reach_check.py
/work/gpuqueue/bin/gq run -c cpu:2 -e 20m -n "reach test: count reads" -- python3 validation/runs/M1-115/reach_test/count_reads.py /work/particlesimulation/.agent-runs/R26 counts.json
```
