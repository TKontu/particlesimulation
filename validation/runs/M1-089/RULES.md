# M1-089: rules, fixed before the reading

LLM-built (R26/A18 executor), not expert-reviewed. A later change needs a dated note at the end. No run, no flow compared with the measured one, no limit changed.

- **A.** Does DualSPHysics show the same low cover of the dipped rim, the gap under the middle of the disk and the sinking bath on the entry side, at the same times?
- **B.** In M1-085 the fixed bath region loses up to 4.2 % of its oil. Because the bath moves and its surface falls there (bookkeeping), or because particles stand further apart (a fault)?

## Known when this was written: the test is not blind

- All results and pictures of M1-058, M1-064, M1-081, M1-085, M1-086 and M1-088. So for A every number of **ours** is known. From M1-058: 5.2 mL of oil within 1.5 spacings of the whole rim at 2 mm, 0.15 s; no gap all round the disk; oil in the disk and in walls; 2.6 % of the oil excluded at 4 mm.
- From the premise check, seen by accident of its design: the oil in the dipped layer moves more slowly in DualSPHysics than in ours (2.2 against 3.4 m/s at 2 mm, 0.15 s; 1.1 against 2.3 at 4 mm).
- Not looked at: cover, gap and level in the DualSPHysics frames. For B nothing but the published loss over time.

## Premises

1. **Same places, disk, level and direction: true.** The first DualSPHysics frames hold our start particles to the last digit (344 068 and 41 510), after swapping two axes (its up is our y, its shaft direction our z). Disk centre and level at rest are those of our cases (60.4 mm under the axis). At the lowest point the oil moves to +x in both, so the rim enters on the left in both.
2. **The code of M1-086 gives its numbers again: true.** Every published mean of both windows at 2 and 4 mm comes out the same. The analysis checks this each time.
3. **Same speed ramp: true.** Steady rise to 104.72 rad/s at 0.1 s in both case files.

## A: what is read

The functions of M1-086, unchanged, on both codes. Dipped arc -41.4 to +41.4 degrees.

| window | 2 mm | 4 mm |
| --- | --- | --- |
| 0.10 to 0.145 s | yes | yes |
| 0.15 to 0.155 s, the last stretch at 2 mm | yes, beside it | no |
| 0.165 to 0.30 s | **none: that run ended at 0.1575 s** | yes |

| sign | number | "there" | other readings that must agree |
| --- | --- | --- | --- |
| **low cover** | oil in the first layer off the dipped rim, share of a full layer | below 50 % is said, decides nothing | counting oil up to one spacing inside the disk too; share of small patches of the rim (2.5 degrees by one spacing) with oil within 1.5 spacings |
| **gap under the middle** | within 14 degrees of the lowest point: cover of the outer two thirds of the width minus that of the middle third | at least 10 points | none |
| **sinking bath** | fall of the mean oil height on the entry side (80 to 132 mm from the axis) | at least 1 mm | the same without the missing oil, see below |

**Words**

- **Cover:** *the same in both* if the means differ by at most 10 points; otherwise *lower in ours* or *lower in DualSPHysics*.
- **Gap and sinking:** *the same in both* if there in both and within a factor of 2; *only in ours* if there in ours, not in the other, and the other is less than half; *only in DualSPHysics* the other way round; *in neither*; everything else *cannot be told*.
- **Clumps and bursts:** a word counts only if the whole window and both its halves give it, with every reading in the table. If not: *cannot be told*. Two particles on one spot count twice in the cover but once in the patches, so clumps cannot make the word alone. The share of clumps (other oil nearer than half a spacing) and the fastest oil are given beside it.
- 4 mm is a direction only. A word that rests on 4 mm alone is marked so: M1-058 called that run unreliable.

**Oil inside the disk** cannot count as cover: the layer starts at the true surface of the disk (80.5 mm from the axis) and goes outwards. The second reading of the cover shows what it would change.

**Oil that is missing** (excluded, in the disk, in the tank or a wall) is taken as a level over the free floor and subtracted from the sinking, in both codes. In ours the oil on its way back from the window is part of it.

## B: how the loss is split

[split.py](split.py), on the start lattice, in cells of 4 x 4 spacings and one spacing high. A cell is filled when it holds at least half of its starting oil.

- **Surface:** places of the region that are empty and open to the top. The surface has fallen below 60 mm there.
- **Edge:** the region cuts through the start lattice; when the lattice is gone the count changes by this without any oil leaving. A fixed number: -0.04 % at 2 mm, +1.35 % at 4 mm.
- **Spread:** one minus the particle count per volume in cells well under the surface (two filled cells above and below, filled neighbours), over all oil under the surface.
- **Holes:** empty cells with oil above them.
- **Rest:** what these four do not explain.

Tried on made-up baths ([check_split.py](check_split.py)): a tilted surface, oil thinned by 4 %, both together, and a bubble are each found under the right name, at 2 mm to within 0.25 % of the region, at 4 mm within 0.4 %.

Read for all states of M1-081 and M1-085. Word from the mean over 0.535 to 1.0 s **and** from the worst state; if they differ, *cannot be told*:

| word | when |
| --- | --- |
| **spread** | spread is at least half of the loss |
| **bookkeeping** | surface and edge are at least two thirds, spread less than one third, holes and rest together at most a quarter |
| **cannot be told** | anything else |

The same split of both codes at the windows of A is given for information.

## What each outcome means for M1-035

Nothing here changes a limit; the planner decides. Agreement of two codes does not prove real flow, and a difference does not prove which is wrong.

| outcome | proposal for the limit |
| --- | --- |
| cover the same in both | 50 % is stricter than the reference code too: replace or drop it as a gate, keep the number as a report |
| cover lower in ours | keep it; the wetting of the rim stays the work |
| cover lower in DualSPHysics | no support for 50 % from this side; say what would decide |
| cover cannot be told | keep it until the named run is made |
| B bookkeeping | replace the spread limit by one on the particle count well under the surface |
| B spread | keep it; a fault to look for |
| B cannot be told | keep it; say what is missing |

## Forecast

- Cover at 2 mm 60 % in DualSPHysics (40 to 75), so "the same" or just "lower in ours". At 4 mm late 60 %.
- The gap weaker than ours, at 4 mm cannot be told. The bath sinks in both at 4 mm, 2 to 5 mm.
- B: bookkeeping, surface about 80 % of the loss, spread below 0.5 % of the region.

## Notes added later
