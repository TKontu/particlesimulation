# M1-035 Step 2: `base_1.5mm` from 0.30 s to 3.0 s

LLM-built (R26/A46; run by an executor, written up by the planner), not expert-reviewed. No solver change: the program of [M1-110](../M1-110/NOTES.md) (`c759312`), the locked [SCHEME.json](SCHEME.json), one run on one RTX A2000.

**Result: the run is whole and steady over 1-3 s, and the flow is far too low: 64.3 mL/s against 177.5 measured (36 %).** It is the first run of this case whose flow counts by [the rules](../M1-050/RULES.md).

**Overall verdict: cannot be told.** The rules need a steady 2 mm run as well, and there is none: not steady over 1-3 s, stopped at 4.30 s by operator ruling `stop-2mm-ext`. No "agrees" and no "does not agree" is claimed.

> Two or three spacings this close do not prove an order. The oil layer on the disk is about 1.3 mm by the paper's own formula, so it is at most one particle thick at both spacings.

![Flow in blocks of 0.25 s, level at the near wall, and flow by spacing, for 3, 2 and 1.5 mm](step2_15mm_results.png)

![Oil near the mid-depth plane at 3.0 s, 2 mm and 1.5 mm, coloured by speed](step2_15mm_slices_3s.png)

## A finer spacing does not bring the flow closer

| spacing | flow over 1-3 s, mL/s | of the measured flow | level drift, limit 0.5 mm | counts? |
| ---: | ---: | ---: | ---: | --- |
| 3 mm | 50.8 +/- 7.6 | 29 % | 2.43 mm | no, not steady |
| 2 mm | 113.4 +/- 4.7 | 64 % | 0.73 mm | no, not steady |
| **1.5 mm** | **64.3 +/- 1.5** | **36 %** | **0.05 mm** | **yes** |

Plus or minus is U_stat: the spread of 8 blocks of one run, not of repeated runs.

- **The flow rises and falls again.** So the 2 mm value, the nearest to the measurement, says nothing about the truth. If the rules accepted it, the numerical error would be 3 x |64.3 - 113.4| = 147 mL/s, as large as the flow itself.
- **What the pictures show at 3.0 s:** at 1.5 mm less loose oil stands between disk and tank below the window, and the bath is smoother. One instant, one slab.
- **Not known: why.** The film on the disk is about one particle thick at 1.5 mm. The small cases have since shown that this scheme drops thin films and reads wrong pressures at walls ([M1-118](../../../backlog/items/M1-118.md)). That may be the cause; this run does not show it.
- **What it supports:** the operator's order, small cases first. More runs of this case would not have told why.

## The run

| figure | value | limit or reference |
| --- | ---: | --- |
| steps, end | 586 670 of 586 670, 3.0 s | not stopped, scene acceptance passed |
| flow 1-2 s / 2-3 s | 64.8 / 63.8 mL/s | drift 1.0, at most 14 |
| level at the near wall, 1-2 s / 2-3 s | 72.56 / 72.61 mm | drift 0.05, at most 0.5 |
| E = Q - 177.5 | -113.2 mL/s | U_exp 14.2 |
| level drop for the level test | 6.01 mm | the test uses at most 4 |
| particle ledger | closes on every step | required |
| inside the housing walls / tank / disk at the end | 0 / 1 / 18, none deeper than one spacing | 381 (1 % of the oil counted); the disk is reported only |
| taken out above 10 m/s | 24 of 807 514 (0.003 %) | the solver stops above 1 % |
| wall guard, uses per step | 39.7 (0.005 % of the oil) | reported |
| ever put back by the guard | 1.65 % of the oil | reported |
| torque of the disk, mean 1-3 s | 0.1057 N m | 3 mm 0.1257, 2 mm 0.1241 |

- **Card time: 88.3 h for this leg, 92.8 h in all,** against 40.5 h estimated. The cap of 50 h was lifted by [decision 0029](../../../docs/decisions/0029-m1-035-a46-past-cap.md). The steps ran 2.2 times slower than in the first 0.30 s, as at 2 mm. The cause is known now: oil that mixes loses its order in memory ([M1-115](../../../backlog/items/M1-115.md)).
- **Device memory:** the record says 4464 MiB. That is the whole card, which other jobs shared. The run itself used 2.8 GB (`gq`), as in M1-110.

## Repeat

```sh
python3 -I validation/runs/M1-035/verdict.py RAW/base_1.5mm.json --out RAW/verdict_15mm.json
python3 -I validation/runs/M1-035/verdict.py RAW2/base_3mm.json RAW2/base_2mm.json RAW/base_1.5mm.json --out RAW/verdict_three_spacings.json
python3 validation/runs/M1-035/step2_15mm_analyse.py      # two runs give byte-identical files
```

RAW is `/work/particlesimulation/.agent-runs/R26/M1-035-1.5mm-out`, RAW2 its neighbour `M1-035-out`, both outside git; checksums: [step2_15mm_raw_sha256.txt](step2_15mm_raw_sha256.txt). Figures: [step2_15mm_summary.json](step2_15mm_summary.json). Both states at the end are kept, so the run could go on.

## Next

Nothing follows from this run by itself. The case stays on hold (operator ruling `small-cases-first`). The assumption tests of Steps 3 and 4 are not started.
