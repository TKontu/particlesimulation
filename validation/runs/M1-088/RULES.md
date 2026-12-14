# M1-088: rules, fixed before the run

LLM-built (R26/A17 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
Question: does the level at the disk decide how much of the dipped rim is covered?

**A diagnosis.** The fill of M1-035 stays the published one (78 mm). No limit changes.

## Known when this was written: the test is not blind

All results of M1-081 and [M1-086](../M1-086/NOTES.md), which proposed this run. In the 2 mm run of M1-081 the rim below the level at rest is 53.3 % covered from 0.10 to 0.145 s and 40.6 % from 0.165 to 0.30 s. Between these windows the oil surface beside the rim, where it enters, sinks from 4.0 to 9.8 mm below the level at rest.

## Premises

1. **The case takes 84 mm: true.** The stored case `both_2mm` has 78 mm. 84 mm is 42 spacings, 10 mm below the return (94 mm) and 74 mm below the window (158 mm). The program accepts the case and makes the same wall particles, byte for byte. The limit of 10 million particles is far off (about 0.7 million).
2. **The program is that of M1-081: true.** Built at 376c090, SHA-256 `ed25fd2f69c4dc618a6ad377b10b154e4f3ee963aa70f7f613d26a705b2f52b6`, the same as in the build log of M1-081. All its stored raw files still have their listed SHA-256.
3. **The code of M1-086 gives its published numbers again on the M1-081 states:** the full repeat is queued while this is written. The analysis below also checks it itself and stops if a number differs. If it fails, the new run is not read and the result is "blocked".

## The run

`both_2mm` of M1-081 with `fill_height_m` 0.084 instead of 0.078, to 0.30 s, states every 5 ms, on an RTX A2000. No other change, no second run, nothing tuned.

## How it is read

With the functions of M1-086, not copied. **All heights and angles stay those of the old case:** the level at rest is 78 mm (60.4 mm under the axis), the dipped arc -41.4 to +41.4 degrees.

| cover, mean from 0.165 to 0.30 s | answer |
| --- | --- |
| 50 % or more | **the level decides** |
| 43 % or less | **the level does not decide** |
| between | **both**: the level and how the rim gets wet |

**Did the test do what it was meant to do?** Yes, if the oil surface 3 to 10 spacings beside the rim on the entry side (the first reading of M1-086) has a mean height from 0.165 to 0.30 s within 2 mm of the 4.0 mm below 78 mm that it had from 0.10 to 0.145 s in M1-081, so from 2.0 to 6.0 mm below. If not, that is said next to the answer, with what can still be said. The other readings of the surface (thresholds 0.3 and 0.7, 10 to 20 spacings off, mean of the entry side) are given beside it and decide nothing.

**If the run stops early:** before 0.30 s the table gives no answer; what is there is reported.

**Cover per turn of the disk (60 ms)** is given beside the mean. In M1-081 and M1-085 it moves between 36 and 43 % from turn to turn, so a mean within about 3 points of a border is called close to it.

## Beside it, for information only

The limits of M1-081 with the same code: filled share of the first layer, dipped rim from 0.10 s, torque, oil at the window, deepest oil in a wall, clumps, spread, false pressure (against a level of 84 mm), oil taken out. Beside them the values of M1-081. A limit met here unblocks nothing, because the fill is not the published one.

## What the answer means for the next step

- **Level decides:** check the level at the disk against a reference next.
- **Does not decide:** the next work is how the rim gets wet after it enters.
- **Both:** neither alone will bring the rim over 50 % at the published fill.

## Forecast

- Cover 46 %, between 42 and 51 %. So most likely "both".
- The surface beside the rim ends 4 mm below 78 mm, give or take 3 mm: it sinks by about as much as before, from a level 6 mm higher.
- Torque higher, about 0.14 N m from 0.10 s (M1-081: 0.129). Oil taken out: 10 to 60 particles, far under 1 %. Oil still about one spacing deep in a wall.
- It reaches 0.30 s.

## Notes added later

- 2026-12-14, while the run was going and before any of its states was read. No rule above is changed. **Premise 3 is true:** the repeat of the M1-086 analysis gave its summary and both pictures byte for byte. The analysis script was committed at this point too; tried on the M1-081 data it repeats the published numbers and then stops, as it should, because the fill is not 84 mm.
- 2026-12-14, after the result. No rule above is changed and the answer does not use this. Added to the analysis: the cover in the states where the surface was inside the meant band, and from 0.22 s; what the gain is against the loss of M1-081.
