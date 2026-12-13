# M1-046: the fill-pair memory test on a shared card (run notes)

LLM-built (R25/A46 executor): the code, the runs and this text. No expert has reviewed them.

Start revision ffc5f5d, test at c437900, one RTX A2000 12GB that other jobs used at the same time, driver 595.112.07.
The helper is `crates/particlesimulation/tests/gpu_memory_neighbour.py`: a second process that takes and returns 32 to 64 MiB
about four times a second.

## What changed

The test used to compare two figures from the run records. Those come from the free memory of the whole card, so every other
process moves them. The test now reads the memory of the run's own process through NVML, about once per millisecond:

- **Baseline:** the level held for most of the time while the fill is prepared. The record takes its baseline in the same phase.
- **Peak:** the highest level while the fill runs. The test compares peak minus baseline, with the same 2 MiB tolerance.
- **Run records:** their figures are still compared if the rest of the card did not change during both runs. Otherwise the log
  says `not assessed: card shared` and how to run the test alone. That line is not a pass for the record figures.

There are no repeated attempts any more. The program and the run records are unchanged.

## Premises

1. True: `peak_used_bytes` is the card's free memory at the start of the fill minus the lowest seen.
2. True: the driver lists memory per process. Allocations of 1 to 100 MiB showed up in full, in steps of 2 MiB, and equal to the
   change in free memory.
3. True: taking out the synchronise in `gear_sump_device_run` brings the fault back.

## Seen

Old test, helper running: failed in all three attempts (309 s).

```
0.019 then 0.027, attempt 1: second fill 134217728 B, alone 169869312 B
0.019 then 0.027, attempt 2: second fill 1485963264 B, alone 136314880 B
0.019 then 0.027, attempt 3: second fill 134217728 B, alone 0 B
test result: FAILED. 0 passed; 1 failed
```

New test, helper running: passed (131 s). A release build gave the same own-process figures and passed too (97 s).

```
0.019 then 0.027, own process: second fill 100663296 B, alone 102760448 B
0.019 then 0.027, run records: not assessed: card shared (second fill 167772160 B, alone 270532608 B). [...]
0.027 then 0.019, own process: second fill 100663296 B, alone 102760448 B
0.027 then 0.019, run records: not assessed: card shared (second fill 1342177280 B, alone 169869312 B). [...]
test result: ok. 1 passed; 0 failed
```

M1-025 fix taken out (not committed), helper running: failed. Without the helper: failed with the same figures.

```
0.019 then 0.027, own process: second fill 0 B, alone 102760448 B
test result: FAILED. 0 passed; 1 failed
```

In the full GPU gate at e77b061, without the helper, the rest of the card stood still in both orders. The record figures were
assessed there and passed (125 s).

```
0.019 then 0.027, own process: second fill 100663296 B, alone 102760448 B
0.019 then 0.027, run records: second fill 100663296 B, alone 102760448 B
0.027 then 0.019, own process: second fill 100663296 B, alone 102760448 B
0.027 then 0.019, run records: second fill 100663296 B, alone 102760448 B
```

## Limits

- While other jobs change their memory on the card, the record figures are not assessed, only the run's own process.
- Both fills now use the same 102 760 448 B alone. In M1-025 the 27 mm fill used 136 314 880 B; the cause of the change was not
  traced. So the order 27 then 19 mm can no longer show a baseline shared by both fills, in the old test or in this one.
- The test recognises the phases by the lines the program prints. If one of those lines goes away, it
  stops with "no sample while the fill ...".
- The difference is still exactly the 2 MiB tolerance, as in M1-025.
- One card model and driver.
