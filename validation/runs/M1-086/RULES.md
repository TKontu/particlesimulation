# M1-086: rules, fixed before the analysis

LLM-built (R26/A15 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. No limit is changed.
Question: in the 2 mm run of M1-081 the dipped rim is 53 % covered from 0.10 to 0.15 s and 38 to 44 % after that. Where does the oil go, and what takes it off?

## Known when this was written: the test is not blind

- All results of M1-058, M1-064, M1-073 and M1-081, with their pictures.
- From the premise check: the cover of each state. It peaks near 73 % at 0.06 s, is 54 % at 0.14 s, falls to 37 % at 0.185 s, comes back to 50 % at 0.22 s and is 35 to 41 % from 0.27 s. So it falls from before full speed on, not at 0.15 s only.
- Not looked at yet: cover by angle, oil coming and going, pressure, level at the disk, the states of M1-085, 4 mm after 0.15 s.

## Premises

1. **States 5 ms apart that allow single particles to be followed: true, with a step in between.** The 61 states hold place, velocity and pressure but no id. The five frames with ids (0, 0.075, 0.15, 0.225, 0.30 s) hold the same particles in the same order as the states of those times (places equal to 1e-7 m). So the order is that of the slots. A state lists only slots in use, so a particle moves up in the list when one before it leaves.
   The analysis finds these shifts from the places. Shown right if, between the frames, at least 99.9 % of the particles with an id in both are matched to the same id. Below that, followed particles are not used.
2. **The measure gives 0.533, 0.409, 0.439, 0.382 per 50 ms: true.**

## Words

- **Rim layer:** oil outside the disk, less than one spacing off the rim, within its width. 100 % is one particle per spacing squared. This is the measure of M1-064.
- **Angle:** from the lowest point, positive where the rim comes up. Dipped: -41.4 to +41.4 degrees, from the level at rest. The rim passes it in 13.8 ms at full speed; one turn takes 60 ms.
- **Before:** states from 0.10 to 0.145 s. **After:** states from 0.165 to 0.30 s. The **loss** is the difference of the mean covers.

## How each candidate would show

Measure and level first. Each is given as the part of the loss it explains.

| | measured | explains the loss if |
| --- | --- | --- |
| **(f) the measure** | cover with a layer of 1, 1.5, 2 and 3 spacings; distance from each patch of the rim (one spacing wide, 2.5 degrees long) to the nearest oil | the loss is gone (less than a third left) with a layer of 1.5 spacings: the oil only stands a little further off |
| **(e) the level** | height of the oil surface 3 to 10 spacings off the rim on both sides, and far from the disk; cover again over the arc that is really dipped | the loss over the real arc is less than half of the loss over the fixed one |
| **(a) enters bare** | cover at the point of entry (-55 to -41 degrees), and how it changes from there along the dipped arc | at least half of the mean loss is there at the entry already |
| **(b) pushed or thrown off under the level** | followed over 5 ms: share of the layer in the dipped arc that ends further off the rim and below the level | the loss arises between entry and exit, and this share grows, or less oil comes in from the bath |
| **(c) suction noise or the floor** | pressure, kernel sum and neighbours in the layer; share at or below -100 kPa; of the oil that leaves outwards against the oil that stays | oil at the floor is more than 1 % of the layer; or oil that leaves had clearly other pressure than oil that stays, and that difference grew |
| **(d) into the disk or a wall** | followed: share of the layer that ends inside the disk; oil inside the disk surface in the dipped arc counted as cover | counting it brings back at least half of the loss |

**Told apart:** a candidate is *the reason* at half of the loss or more, *a part* from 15 to 50 %, *not the reason* below 15 %. These shares can overlap, because the candidates are not steps of one chain; that is said where it happens. If the number depends on the choice of "before" (0.10 to 0.145 s or 0.12 to 0.145 s) so far that the word changes, the word is *cannot be told*.

**Where (a) applies it is not the end of the chain.** Then the same books are kept for the rim above the level: rise (41 to 120 degrees), top (120 to 240) and fall (240 to 305): what comes in, what goes off and to where.

**What forces do:** from 5 ms states the force on a particle cannot be rebuilt over its way. A cause named from pressure alone is a hint, not a proof.

## The run

`both_4mm` of M1-073 to 0.30 s with the program of M1-081, RTX A2000, states every 2.5 ms. Up to 0.15 s they have to be byte for byte the stored ones. The loss **also appears at 4 mm** if the cover after is at most 0.85 times that before (2 mm: about 0.78). 4 mm is a direction only. Nothing tuned, no other run.

## Later states

Those of M1-085 past 0.30 s, as far as written when the analysis is made. The cover **settles** if the means of the last two full 60 ms turns differ by less than 5 points and neither trend is above 5 points per turn; **falls on** if each turn is lower than the one before by more than 2 points. Otherwise cannot be told.

## Notes added later

- 2026-12-14, after a first look at the states and before the final analysis. No rule above is changed.
  1. **Height of the surface:** the rules did not say how it is read. The script takes the highest two rows that are at least half full. Added beside it: thresholds of 0.3 and 0.7, a band 10 to 20 spacings off, and a reading upwards from below that stops at the first hole. The last one was what I tried first; it explains more of the loss. The first one counts for the word, the spread is reported.
  2. **Candidate (b)** holds two things, "pushed off more" and "less comes in". They get one answer each.
  3. Added, no role in the words: cover over the middle third and the outer thirds of the width; how the rim gets wet again counted from the real point of entry; the books of the oil of the entry side.
