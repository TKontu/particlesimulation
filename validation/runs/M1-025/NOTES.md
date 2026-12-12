# M1-025: peak memory of the second fill in a pair (run notes)

LLM-built (R25/A8 executor): the code, the runs and this text. No expert has reviewed them.

## Cause, measured before any fix

Temporary probe on start revision 9b0468a (not committed), `gear_sump_collector.json`, `--end-time 0.12`, RTX A2000 12GB, two
repeats with identical figures. Free device memory (`cuMemGetInfo`) in one `--fill-pair 0.019 0.027` process:

| point | free | below the first baseline |
| --- | --- | --- |
| before the first fill (its baseline) | 7 261 847 552 B | 0 |
| after the 19 mm solver is dropped | 7 159 087 104 B | 102 760 448 B |
| after an added stream synchronise | 7 259 750 400 B | 2 097 152 B |
| after trimming the default memory pool | 7 259 750 400 B | 2 097 152 B |

The M1-008 explanation holds: the driver still has the first fill's memory when the second baseline is taken. The buffers are freed in
stream order, and the driver returns them only at the next synchronise. Without one, the second baseline is too low by the whole
first fill. A further 2 MiB stays with the CUDA context, which both fills share.

## Declared before the fixed runs

- **Tolerance:** the peak that the second fill of a pair reports is within 2 097 152 B (2 MiB, inclusive) of the peak that the same
  fill reports when run alone. 2 MiB is the smallest step seen in free memory here. Equality is expected on a quiet device.
- **Orders:** 19 then 27 mm, and 27 then 19 mm. In the second order a baseline shared by both fills would report the larger fill's peak.
- **Shared device:** other processes can move free memory. A miss is measured again, at most three times in total, and every figure is
  printed. The defect is the same size on every run, so repeating does not hide it.
- **Before and after:** a short pair (to 0.12 s) at the start revision and with the fix. Every record field must be identical except
  timing, memory, revision and paths; the capture CSVs must be byte-identical.

## Result

**The second fill now reports the peak it has alone, less 2 MiB.** Every other record field is identical before and after.

`peak_used_bytes` of short runs to 0.12 s (`comparison.json`), before = 9b0468a, after = 1495b1c, RTX A2000 12GB, one run each:

| run | before | after | same fill alone (same before and after) |
| --- | --- | --- | --- |
| 27 mm, second after 19 mm | 33 554 432 B | 134 217 728 B | 136 314 880 B |
| 19 mm, second after 27 mm | 0 B | 100 663 296 B | 102 760 448 B |
| 19 mm, first | 102 760 448 B | 102 760 448 B | 102 760 448 B |
| 27 mm, first | 136 314 880 B | 136 314 880 B | 136 314 880 B |

- **The remaining difference is 2 097 152 B in both orders, which is exactly the tolerance and not below it.** It is the memory the CUDA
  context keeps after the first fill. It is in use before the second fill starts, so the second fill's figure leaves it out. The
  record's `device_memory.method` text now says so. For the peak of a whole pair, take the larger fill when it runs first, or add 2 MiB.
- **Fields:** about 4 350 values per run record and all four capture CSVs are identical. Excluded were timing, memory, revision and
  paths; `compare.py` names each field. The first comparison flagged `collector.csv_path`, a path field missing from that list, and it was added.
- **Fix:** one stream synchronise in `gear_sump_device_run` before the baseline is taken. Each fill keeps its own baseline, so memory that
  other processes take between the two fills is not counted.
- **Test:** `tests/gpu_fill_pair_memory.rs` failed on the old code in all three attempts (33 554 432 B against 136 314 880 B; it
  stops at the first failing order) and passes with the fix on the first attempt in both orders. It uses a window of 4 ms.

**A first fix did not work.** Opening a new CUDA context for each fill (044b184) left the second fill at 33 554 432 B in three attempts.
The primary context is still active after this program drops its handles. What keeps it open was not traced; the CUDA runtime behind
the CUB sort is a candidate.

## Limits

- Pair records made before this fix keep their low second-fill figure: M1-004 and M1-008 are not changed. Use the run-alone figure.
- The peak is sampled after allocation and at each history sample, so a shorter spike between samples is missed. Another process
  on the same GPU can still move the figure.
- One GPU model and driver (595.112.07). No full-length pair was run.
