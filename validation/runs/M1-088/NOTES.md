# M1-088: does the level at the disk decide the cover of the dipped rim?

LLM-built (R26/A17 executor), not expert-reviewed. One run. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the run; the test was not blind.

**A diagnosis.** 84 mm of oil is not the published fill. The fill of M1-035 stays 78 mm and no limit changes.

## Answer

- **Both, by the rules.** With 6 mm more oil the dipped rim is **47 % covered** from 0.165 to 0.30 s. With 78 mm it was 41 %. 50 % or more would have meant that the level decides, 43 % or less that it does not.
- **The test did not do exactly what it was meant to do.** The oil surface beside the rim was meant to end 2 to 6 mm below 78 mm. It ended 1.6 mm below, so 0.4 mm outside that band and 2.4 mm higher than the old height.
- **What can still be said:** the surface was a little higher than needed, and the cover still did not come back to the 53 % of before. So a higher level helps, but by this reading it is not enough alone.
- **Close to the border:** 47.2 % is less than 3 points from 50 %, and the cover moves by more than that from turn to turn.

seen: [summary.json](summary.json).

![Cover, oil surface beside the rim and torque against time, with 78 and 84 mm of oil. With more oil the cover is higher most of the time after 165 ms, the surface lies about 8 mm higher and the torque is higher throughout](level.png)

## Beside M1-081

Means from 0.165 to 0.30 s, the same arc (-41.4 to +41.4 degrees) in both. Heights against 78 mm.

| | 78 mm, 0.10 to 0.145 s | 78 mm | **84 mm** |
| --- | --- | --- | --- |
| **cover** | 53.3 % | 40.6 % | **47.2 %** |
| **surface beside the rim, entry side** | -4.0 mm | -9.8 mm | **-1.6 mm** |
| rim enters the oil at | -37 degrees | -29 degrees | -40 degrees |
| cover over the arc that is really dipped | 53.9 % | 46.9 % | 48.2 % |
| middle third of the width | 50 % | 25 % | 35 % |
| outer two thirds | 55 % | 48 % | 53 % |
| covered 10 to 20 degrees after the real entry | 51 % | 37 % | 34 % |
| torque on the disk | 0.153 N m | 0.120 N m | 0.153 N m |

Cover per turn of the disk from 0.125 s: 50, 49, 45 % with 84 mm; 46, 43, 38 % with 78 mm. Both fall. The last state stands at 38 %.

Oil taken out in the whole run: 13 of 368 524 particles (0.004 %, 0.10 mL); M1-081: 18 of 344 068 (0.005 %). The balance closes exactly on every step.

## What it shows

- **The level is a part.** The surface lies 8.2 mm higher than in M1-081, and that brought 6.6 points, about half of the 12.7 points lost there. The surface had sunk by only 5.8 mm, so the level explains about half at most if the cover follows it evenly. M1-086 said 41 to 45 %.
- **The other part is how the rim gets wet, and more oil did not change that.** After the point where it really enters, the rim gets covered as slowly as in M1-081. The gain comes mostly from the longer way in the oil.
- **The air gap under the middle of the disk is still there** ([picture](#the-bath)), only weaker.
- **The bath still sinks.** The entry side falls 5.7 mm below its own start (M1-081: 4.5 mm). More oil does not stop it.

## How sure

- **How the surface is read matters.** It is ragged and is read in steps of 2 mm. By three of four readings it stood higher than it did before the loss in M1-081; by the strictest one (rows at least 70 % full) it stood 5.5 mm lower: -11.3 against -5.8 mm. By that reading the old height was not reached, and the level could explain more than half.
- **Looked up after the result, no role in the answer:** in the 8 of 28 states where the surface was inside the meant band, the cover is 46 %. From 0.22 s the mean surface is -3.5 mm, as meant, and the cover is 45 %. So the 0.4 mm do not decide the answer.
- One run, 0.135 s read. More oil also changes the mass and the pressure of the bath, not only the height at the rim. One run cannot separate these.

## The limits of M1-081, for information only

Meeting a limit here unblocks nothing, because the fill is not the published one.

| from 0.10 s | limit | 78 mm | 84 mm |
| --- | --- | --- | --- |
| reaches the end | 0.30 s | yes | yes |
| oil taken out | at most 1 % | 0.005 % | 0.004 % |
| filled share of the first layer, mean / last | at least 50 % | 57 / 55 % | 70 / 63 % |
| **dipped rim covered, mean / last** | at least 50 % | 44 / 41 % | 49 / 38 %, **missed** |
| torque | at least 0.10 N m | 0.129 | 0.159 |
| oil at the window | at least 1 mL | 32 mL | 44 mL |
| **deepest oil in a wall** | at most 0.5 spacings | 1.0 | 1.0 (tank), 0.88 (disk), **missed** |
| clumps near the disk, mean / last | below 5 % | 0.1 / 0.5 % | 0.1 / 0.2 % |
| spread of the bath | at most 2 % | 0.8 % | 0.8 % |
| false pressure, mean / scatter | 200 / 881 Pa | -11 / 75 Pa | -23 / 88 Pa |

## My forecast

Right: 46 % and "both", 10 to 60 particles taken out, about one spacing deep in a wall. The surface came out 2.4 mm higher than my middle value, inside my 3 mm. Wrong: the torque, 0.159 instead of about 0.14 N m.

## What it means for the next step

**A right level alone will not bring the rim over 50 % at the published fill.** M1-035 stays blocked by the dipped rim and by oil in walls. Proposed (the planner decides): work next on how the rim gets wet after it enters, above all the air gap under the middle of the disk. The level at the disk is worth checking against a reference as well, but second.

## What stays unknown

- Whether the sinking bath and the air gap are real flow or a fault of the solver. It has no air, and nothing here is compared with a measurement.
- Why the rim gets wet more slowly after 0.15 s.
- Whether the cover settles after 0.30 s with this fill. It was still falling.

## The bath

![Cut through the middle of the disk at 280 ms with 78 and 84 mm of oil. In both the bath on the left, where the rim enters, lies below the level at rest, and a gap with little oil runs along the bottom of the disk](bath.png)

## Checks

- The case differs from that of M1-081 in `fill_height_m` only; step size, wall particles and program are the same. Return 10 mm and window 74 mm above the oil.
- The full analysis of M1-086 was repeated first: summary and both pictures byte for byte. The script here reads both runs with the same functions and stops if a published number of M1-081 or M1-086 does not come out again.
- The analysis was run twice, with identical summary and pictures.
- Run at revision 376c090, program SHA-256 `ed25fd2f69c4dc618a6ad377b10b154e4f3ee963aa70f7f613d26a705b2f52b6`, 1.8 h on an RTX A2000 under a lease.

## Raw data, not in git

71 files, 0.7 GB: `record.json`, frames, 61 states, the last two full states and logs. Name and SHA-256 of each: [raw_sha256.txt](raw_sha256.txt). They lie with the round's raw outputs of this item. Case file: SHA-256 `cb203a88514fd81fcd7b612ed3428e8b6b81315362272ebf5b6f5bd1f05b82b0`.

## Reproduce

```sh
# program and cases: "Reproduce" in validation/runs/M1-081/NOTES.md. CASES_84: a folder with both_2mm.json, fill_height_m set from 0.078 to 0.084
# under a gq lease on an RTX A2000
validation/runs/M1-068/run.sh WATCH CASES_84 RAW 376c090804eced58fe73b1c286484df024eabedd both_2mm
# WALLS_2MM: WATCH walls CASES_84/both_2mm.json WALLS_2MM.bin
python3 validation/runs/M1-088/analyse.py RAW RAW_OF_M1_081 RAW_OF_M1_073 RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 WALLS_2MM.bin
```
