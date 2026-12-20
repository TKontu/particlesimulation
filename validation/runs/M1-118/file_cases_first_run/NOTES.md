# First run of the cases from files (M1-118 step 3)

LLM-built (R26 planner; cases by R26/A58), not expert-reviewed. All figures: [summary.json](summary.json), with the SHA-256 of every raw file. Raw output: data folder, `validation/runs/M1-118/file_cases_first_run`. Cases and limits: [CASES](../../../metrics/small_set/CASES.md).

Program `2604e59`, one RTX A2000 12 GB (GPU 4) with nothing else on the card, one lease, one run per case, 2026-12-20.

## Result: 9 of 14 checks pass, 3 fail, 2 have no answer

| case | figure | value | limit | word |
| --- | --- | ---: | ---: | --- |
| `tank_h40`, still water | fastest particle | 295 mm/s | 9.9 mm/s | **fails** |
| | pressure error | 1.74 % | 2 % | passes |
| `rest_edges_4mm`, rest around a box | pressure scatter | 100.95 Pa | 100 Pa | **fails**, by 1 % |
| `couette_050`, steady shear | torque error | -37.7 % | 3 % | **fails**, expected |
| | profile error | 0.74 % | 3 % | passes |
| `blob_flight`, free flight | both | - | - | cannot be told |
| `two_rollers`, pair of rollers | torque difference | 0.007 % | 2 % | passes |

Not in the table: five more checks, all passed.

## What it means

**Still water never comes to rest with the locked scheme.** The fastest particle moves at 0.16 to 0.70 m/s over the whole run, from the first sample at 0.0075 s on, whether the motion is damped or not. An earlier scheme gave 23 mm/s in the same tank at 0.5 s ([M1-099](../M1-099/NOTES.md)). So something added since then, or the density reset, drives it. Not known yet: which option, and where in the tank. The pressure stays right. Follow-up: R26/A66.

![Fastest particle in still water against time](still_water_speed.png)

**The torque in steady shear is 38 % too low.** Expected: the same viscosity form gave 35.5 % too low with wall particles ([M1-002](../M1-002/NOTES.md)). The velocity profile is right, so the flow is right and the stress read from it is not. The other viscosity form is closer (4.6 % low, [M1-061](../M1-061/NOTES.md)), but the exact-wall map refuses it.

**Rest around a box** misses by 1 %. No wall put any particle back. Whether the scatter sits at the box or in the open bath is part of R26/A66.

**Free flight cannot be judged as built.** The judge follows one of ten layers, and particles change layers: it finds 798 to 802 instead of 800 from 0.21 s on. The block stays whole, 39.3 x 19.3 spacings at the end against 39 x 19 at the start. The judge has to follow all 8 000 particles (R26/A66).

![Rest around a box, 4 mm, at 0.05 s](slices_rest_edges.png)

![Block of oil after 0.3 s of free flight](slices_blob_flight.png)
