# M1-089: is the bare dipped rim in DualSPHysics too, and what is the spread of the bath?

LLM-built (R26/A18 executor), not expert-reviewed. Read from stored states, no new run. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the DualSPHysics frames were read; the test was not blind for our side.

## Answer

**A. By the rules: cannot be told for the cover.** What the frames do show:

- **At 2 mm DualSPHysics covers no more of the dipped rim than we do, however it is counted.** First layer, 0.10 to 0.145 s: 36 % there, 53 % in ours. It would miss the 50 % limit too.
- **Why no firm word:** much of its oil sits up to one spacing *inside* the disk. Counted too, both codes have about the same (54 and 55 %). Half of its oil near the disk is in clumps (ours: 0.1 %).
- **The gap under the middle of the disk** is the same in both at 2 mm up to 0.145 s. From 0.15 to 0.155 s it is only in ours.
- **The sinking bath** has hardly begun when the 2 mm run of DualSPHysics ends. At 4 mm it is clear in ours and not in DualSPHysics, but the rules say "cannot be told" there.
- **At 2 mm there is no late window**, because that run ended at 0.1575 s. The time that matters most, after 0.165 s, can be compared at 4 mm only, and that run is unreliable.

**B. Spread, a fault of our solver, not bookkeeping.** Of the oil missing from the fixed region, 79 % (mean from 0.535 s) to 83 % (worst state) is missing because **particles stand further apart deep in the bath**. The fallen surface explains 2 %. My forecast was the opposite.

- Spread alone reaches 3.5 % at 1.0 s and is still growing. It passes the 2 % limit by itself at about 0.7 s.
- The solver does not notice: its own density stays at the rest value where 7 % of the particles are missing.

seen: [summary.json](summary.json), [density.json](density.json).

![Cut through the middle of the disk. Top, 2 mm at 155 ms: in ours the bath has come away from the rim on the left; in DualSPHysics it lies closer, with single fast particles inside the disk. Bottom, 4 mm at 280 ms: in ours the bath on the left has sunk well below the line of rest; in DualSPHysics it reaches that line but is ragged, and more particles are inside the disk](cut.png)

## A, side by side

Same functions, arc and times for both codes. First number ours, second DualSPHysics.

| | 2 mm, 0.10-0.145 s | 2 mm, 0.15-0.155 s | 4 mm, 0.10-0.145 s | 4 mm, 0.165-0.30 s |
| --- | --- | --- | --- | --- |
| **cover, first layer [%]** | 53 / 36 | 47 / 35 | 57 / 34 | 52 / 53 |
| with oil up to one spacing inside the disk [%] | 55 / 54 | 49 / 53 | 58 / 60 | 54 / 77 |
| patches of the rim with oil within 1.5 spacings [%] | 80 / 53 | 68 / 51 | 67 / 36 | 56 / 48 |
| **word** | **cannot be told** | cannot be told | cannot be told | cannot be told |
| **gap: outer minus middle cover [points]** | 15 / 17 | 30 / -1 | 12 / 47 | 20 / 34 |
| **word** | **the same in both** | only in ours | cannot be told | cannot be told |
| **entry side sinks by [mm]** | 0.5 / 0.2 | 1.5 / 0.7 | 0.1 / 1.9 | 3.4 / 1.1 |
| without missing oil [mm] | 0.4 / 0.0 | 1.2 / 0.4 | 0.1 / 0.8 | 3.0 / -1.8 |
| **word** | **in neither** | only in ours | cannot be told | cannot be told |
| surface beside the rim, entry side [mm] | -4 / -7 | -9 / -16 | -4 / 0 | -16 / -13 |
| oil missing, as level [mm] | 0.1 / 0.2 | 0.3 / 0.3 | 0.0 / 1.1 | 0.4 / 2.9 |
| clumps near the disk [%] | 0.1 / 50 | 0.2 / 51 | 0.3 / 45 | 0.2 / 46 |
| fastest oil [m/s] (rim: 8.4) | 9.5 / 42 | 9.7 / 46 | 5.7 / 27 | 7.6 / 49 |

**Weak points of the DualSPHysics run, for every figure above**

- At 4 mm the code excluded 2.6 % of the oil by the end, and more stood in the disk and the walls. No oil returns there. Together that is a level 2.9 mm too low from 0.165 to 0.30 s, as much as the sinking we look for. At 0.30 s its entry side stands 5.5 mm lower than at rest, ours 7.5 mm; 4.8 mm of its fall is put down to missing oil. That assumes the missing oil lowers the bath evenly. It is subtracted in the line "without missing oil".
- At 2 mm the same effect is 0.2 to 0.3 mm.
- **Oil inside the disk does not count as cover:** the layer starts at the true surface, 80.5 mm from the axis. The second line shows what it would add.
- Its cover swings between 34 and 69 % at 4 mm after 0.165 s. The last stretch at 2 mm holds three of its frames and two of ours.

**Careful reading:** the low cover is not peculiar to our solver at 2 mm. The sinking bath may be: at both spacings it shows in ours and not, or less, in DualSPHysics. Neither proves what is real.

![Cover, level of the entry side without missing oil, and the split of the missing oil. At 2 mm the cover of DualSPHysics lies below ours until it ends at 157 ms. At 4 mm the two meet after 180 ms; from 200 ms our entry side sinks by 7 mm, that of DualSPHysics does not. Below: nearly all oil missing from the fixed region is missing because particles stand further apart](series.png)

## B, the split

| share of the region [%] | mean, 0.535-1.0 s | worst, 1.0 s |
| --- | --- | --- |
| **missing** (limit 2) | 3.1 | 4.2 |
| **particles further apart** | **2.5** | **3.5** |
| surface fallen below 60 mm | 0.07 | 0.07 |
| holes | 0.12 | 0.08 |
| edge of the region on the start lattice | -0.04 | -0.04 |
| not explained | 0.50 | 0.62 |

**Checked another way** (added after the reading, no role in the word; [density.py](density.py)):

| at 1.0 s | particles per volume, against rest | density the solver carries |
| --- | --- | --- |
| **between disk and tank** | **0.926** | 1.000 |
| under the disk | 0.973 | 1.000 |
| behind the tank, where oil returns | 0.985 | 1.000 |
| entry side | 0.991 | 1.000 |

- The kernel sum at chance points between disk and tank says the same: 0.931, where the start lattice has 0.990.
- It is mostly an even thinning, not bubbles: at 1.0 s no point there is more than 0.86 spacings from oil (0.85 on the lattice).
- It starts near 0.3 s and grows steadily. Up to 0.30 s spread averages at most 0.3 % of the region in both codes, so DualSPHysics cannot say whether it would drift too.
- **What follows:** the deep bath takes up 1 % more room than its oil should at 0.5 s and 3.5 % at 1.0 s. So oil levels read too high by then, by up to about 2.5 mm if the whole bath is like the region.
- The same kind of drift, carried density against spacing, was found in [M1-041](../M1-041/NOTES.md) at a jet on a wall. What drives it here was not looked into.
- **At 4 mm the measure itself has an error:** 1.35 % is the edge of the region and not oil. The 2.6 and 2.7 % "spread" in M1-064 are about half that. At 2 mm it does not matter.

## What the 50 % rests on

On nothing outside this project.

1. [M1-062 RULES](../M1-062/RULES.md), "What the results mean": "at least 50 % filled", for the whole first layer, with no reason given. The torque limit beside it has one.
2. [M1-065 RULES](../M1-065/RULES.md), "Enough oil stays": "The limits of M1-062 are kept".
3. [M1-064 RULES](../M1-064/RULES.md), "Limits": moved to the dipped rim, "the same limit for the part that drags on the bath". Every later item copied it.

## Recommendation (LLM-built; the planner decides)

| limit | proposal | why |
| --- | --- | --- |
| **dipped rim at least 50 %** | **keep for now, marked as provisional** | by the rules the comparison gives no word. But the number has no source, and the reference run would miss it at 2 mm as well. It should not be the only thing that blocks M1-035 for good |
| **spread at most 2 %** | **keep** | it found a real fault. Report the split beside it, and take off the 1.35 % at 4 mm |

**To decide the first one:** the 2 mm DualSPHysics case to 0.30 s with `NoPenetration` on, the proposal of M1-058, read with this script. It gives the late window and keeps oil out of the disk, if the option works. It may not cure the clumps; then the cover stays uncertain and the sinking bath is the thing to read.

**For the second one:** find why the carried density and the spacing drift apart in the long run. M1-035 needs 3 to 5 s, and at 1.0 s the drift is still growing.

## Premises

All true, checked before the reading: the first frames of both codes hold the same particles to the last digit at 2 and 4 mm; disk centre, level at rest, direction and speed ramp agree; all published means of M1-086 come out again.

## Limits

- One run per code and spacing. DualSPHysics is a comparison, not the truth.
- The two codes differ in walls, shifting, suction, sound speed and return of oil (table in [M1-058](../M1-058/NOTES.md)). A difference cannot be put down to one of them.
- Known before for our side: every number of A. The rules for the gap (10 points) were set knowing ours.
- Forecast: cover 60 % in DualSPHysics at 2 mm (wrong, 36 %), at 4 mm 60 % (53 %); B wrong.

## Raw data read, not in git

SHA-256 over the list of the files' SHA-256, one per line, in order of name:

| series | files | SHA-256 |
| --- | --- | --- |
| M1-081, 2 mm, to 0.30 s | 61 | `3ced1e63a99f49721c6ef9ac9a5facdd1b5e12ef076be32444ebde6bf8329633` |
| M1-086, 4 mm | 121 | `fc856e293a8c09392c93b5ae8eeba59012fed14ac90e854e0ecaf142ef643b3c` |
| M1-058, DualSPHysics 2 mm | 64 | `a63c7ba631e9dc878b05b42833cc2210c5749dbbe0a881ea3b76ca5565a85004` |
| M1-058, DualSPHysics 4 mm | 121 | `64d132c1c4bd1fdc8e6ac86fdbab2f8209027c31780013ae447c05a0380a3c06` |
| M1-085, 2 mm, after 0.30 s | 140 | `9acac898fe0a979d28765e0b52e5427053625e38ab84b95f7eb446b3f02fceaf` |

Record of the runs: M1-058, [M1-081](../M1-081/raw_sha256.txt), [M1-086](../M1-086/raw_sha256.txt), [M1-085](../M1-085/raw_sha256.txt).

## Reproduce

```sh
# needs numpy, scipy, matplotlib, numba; no GPU; 5 to 15 minutes with 4 processes
python3 validation/runs/M1-089/check_split.py RAW_OF_M1_081/both_2mm/state_000.bin RAW_OF_M1_081/both_4mm/state_000.bin
python3 validation/runs/M1-089/analyse.py RAW_OF_M1_058 RAW_OF_M1_081 RAW_OF_M1_086 RAW_OF_M1_085/long
python3 validation/runs/M1-089/density.py RAW_OF_M1_081 RAW_OF_M1_085/long
```

Both analyses were run twice, with identical summaries and pictures.
