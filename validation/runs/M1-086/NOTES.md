# M1-086: why the dipped rim loses oil after 0.15 s

LLM-built (R26/A15 executor), not expert-reviewed. Read from stored states, plus one short 4 mm run. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the analysis; the test was not blind.

## Answer

- **Nothing takes the oil off harder than before. Less oil gets on.** The bath comes away from the rim where the rim enters it, and an air gap forms under the middle of the disk.
- **Where:** the loss sits in the first two thirds of the dipped arc (51 % of it in the first third, 37 % round the lowest point). Across the width the middle third goes from 50 to 25 % covered, the outer two thirds from 55 to 48 %.
- **When:** the cover falls from 73 % at 0.06 s, before full speed, to 37 % at 0.17 to 0.19 s. **The 53 % from 0.10 to 0.15 s was never a settled value**, but a point on the way down. Up to 0.565 s it stays between 36 and 43 % per turn of the disk.
- **Why, as far as it can be told:** the bath sinks on the side where the rim enters, because the disk carries oil to the other side faster than it comes back. That explains **a part of the loss: 41 to 45 %** by the rules. How much exactly depends on what is called the surface (13 to 72 %).
- **The rest:** the rim also gets wet more slowly after the point where it really enters. The reason for that is not known.
- The rim enters almost bare (2 to 3 % covered), but it did so before the loss too. So this keeps the cover low in general and does not explain the fall.
- **The limit stays missed.** Over the arc that is really dipped the mean cover would be 47 %, still under 50 %. With the loosest reading of the surface it would be 52 %, so a changed measure would stand right at the limit.

seen: [summary.json](summary.json).

![Cut through the middle of the disk at 100, 170 and 280 ms, 2 mm. The bath surface on the left, where the rim enters, sinks below the level at rest, and an air gap opens between the rim and the bath all along the bottom](bath.png)

## The candidates

Loss: 53.3 % from 0.10 to 0.145 s minus 40.6 % from 0.165 to 0.30 s, 12.7 points. The second number starts at 0.12 s instead.

| | share of the loss | word by the rules |
| --- | --- | --- |
| (a) the rim enters bare | -4 / 3 % | **not the reason** for the loss. Covered at the entry: 1.9 % before, 2.5 % after |
| (b) pushed or thrown off under the level | | **not pushed off more**: 19 % of the layer per 5 ms before, 16 % after. **Less comes in** from the bath: 14.2 and 10.7 points per 5 ms |
| (c) suction noise or the floor | | **no sign**: no particle of the layer at -100 kPa (lowest -34 kPa). Oil that leaves has nearly the pressure of oil that stays |
| (d) into the disk or a wall | 15 / 12 % at most | **cannot be told** whether a small part or none. 0.2 points per 5 ms go into the disk, before and after; more than that comes back out |
| (e) the level at the disk sinks | 45 / 41 % | **a part** |
| (f) the measure: layer too thin | -18 / -22 % | **not the reason**: with a layer of 1.5, 2 or 3 spacings the loss is larger. Patches with no oil within 3 spacings: 4 % before, 18 % after |

The measure counts right, but its fixed level at rest is no longer the level at the disk. That is (e). The limit was not changed.

![Cover round the disk before and after: the same from the rising side over the top to the entry, lower over the first two thirds of the dipped arc. Below: cover against time at 2 and 4 mm, and the bath on the entry side, which sinks by 8 mm](where.png)

## The books of the dipped arc

Every particle followed over 5 ms. Points of a full layer, per 5 ms.

| | before | after |
| --- | --- | --- |
| oil in the layer | 53.3 | 40.5 |
| came in from the bath | 14.2 | 10.7 |
| came in from the sides of the disk, its inside, the rim above | 4.8 | 4.9 |
| pushed off, still below the level | 10.2 | 6.3 |
| thrown off above the level | 2.9 | 2.3 |
| carried out with the rim on the rising side | 6.6 | 6.8 |

- **The rim carries out as much as before**, and the film above the level is the same. Only the supply from the bath has dropped. In the first third it has halved (18.6 to 9.3).
- Before: more goes out than comes in. After: both are equal. So after 0.165 s the cover is lower but in balance.

## The bath

- **Beside the rim** (3 to 10 spacings off) the surface stands 4 mm below rest before and 10 mm after. The rim enters at 29 degrees instead of 37, so it has less way in the oil.
- **The whole entry side sinks:** 0.5 mm before, 4.5 mm after, 8.5 mm at 0.405 s. At 0.565 s it is 6.8 mm. It moves more slowly than the cover, so the cover does not follow it step by step.
- **Where that oil goes:** between 0.10 and 0.165 s, 18 mL move under the disk to the other side, 11 mL are lifted above the level, 10 mL come back. About half of what leaves starts within the width of the disk. Oil above the level in the housing: 38 mL before, 97 mL after.
- **How sharp is 41 to 45 %?** Not sharp. The surface at the rim is ragged. Counting any hole from below as surface gives 68 to 72 %; the surface 10 to 20 spacings off gives 13 to 14 %.
  A check of another kind, where only the level changes and the rim gets wet as it did before, gives 42 %.
- **Getting wet:** 10 to 20 degrees after the real entry the rim is 51 % covered before and 37 % after.

## The 4 mm run

`both_4mm` of M1-073 to 0.30 s with the program of M1-081, not tuned. It ran to the end, nothing excluded; 61 of 61 states to 0.15 s are byte for byte the stored ones.

- **Cover 57 % before, 52 % after. By the rules the loss does not appear at 4 mm** (ratio 0.91, limit 0.85).
- **The sinking bath does appear**, later but as deep (7.5 mm at 0.30 s), and the torque falls too, from 0.200 to 0.156 N m (2 mm: 0.153 to 0.120). So the sinking is not only a matter of 2 mm spacing.
- The air gap under the middle is weaker: 56 to 48 % covered there, at 2 mm 50 to 25 %. At 4 mm a spacing is twice as thick, so a thin gap shows less.

## After 0.30 s

States of M1-085 up to 0.565 s, read while that run was still going. Cover per turn of the disk: 43, 40, 36, 39, 38, 40 %. By the rule "cannot be told", because the trend within the last turn is above 5 points. Plainly: no way back to 50 % and no steady fall.

## What is not known

- Whether the sinking and the air gap are real flow or a fault of the solver. The solver has no air, and nothing here compares with a measurement.
- What slows the wetting after the real entry. Pressure gives no sign, but states 5 ms apart cannot show the forces on the way.
- Whether oil in the disk surface takes a small part (at most 15 %).

## The one next test (LLM-built; the planner decides)

**The same 2 mm case with 6 mm more oil (84 instead of 78 mm), to 0.30 s.** That is how much the surface at the rim sinks between the two windows, so the rim enters at about the old height. One change, no new code, about 2.2 h on an A2000. Read with the same angles (-41.4 to +41.4 degrees) from 0.165 to 0.30 s:

| cover | means |
| --- | --- |
| 50 % or more | the level decides. Then the level at the disk is the thing to check against a reference |
| 43 % or less | the level does not decide. The gap at the rim comes from how the rim gets wet, and the next work is there |
| between | both, as this analysis says. It expects about 46 % |

It is a diagnosis, not a setting for M1-035: the fill of the case must stay the published one.

## Checks

- **Following particles:** the states hold no ids. They list the slots in order, and the alignment in [follow.py](follow.py) finds who left and who came in. Against the four frames with ids: 100 % right between all of them (341 324 to 344 068 particles each).
- The published cover 0.533, 0.409, 0.439, 0.382 is reproduced.
- The analysis was run twice, with identical summary and pictures.

## Limits

- One run per spacing. "Before" and "after" are windows on a flow that is not steady.
- The shares overlap and are not a sum.

## Raw data, not in git

The 4 mm run: 131 files, 146 MB, name and SHA-256 of each in [raw_sha256.txt](raw_sha256.txt). The 2 mm states are those of [M1-081](../M1-081/raw_sha256.txt). For the states of M1-085 `summary.json` holds one SHA-256 over the list of their digests, as that run has no record yet.

## Reproduce

```sh
# program and cases: "Reproduce" in validation/runs/M1-081/NOTES.md; run at revision 376c090, under a gq lease on an RTX A2000
validation/runs/M1-068/run.sh WATCH CASES RAW 376c090804eced58fe73b1c286484df024eabedd both_4mm:0.3:120
# WALLS_*: WATCH walls CASES/both_2mm.json WALLS_2MM.bin, and the same for 4 mm. Needs numpy, scipy, numba, matplotlib. 113: the last state read of M1-085
python3 validation/runs/M1-086/analyse.py RAW_OF_M1_081 RAW_OF_M1_085/long 113 RAW WALLS_2MM.bin WALLS_4MM.bin
```
