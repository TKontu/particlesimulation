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
