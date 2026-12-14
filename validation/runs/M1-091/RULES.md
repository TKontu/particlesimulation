# M1-091: rules, fixed before the runs

LLM-built (R26/A20 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one, no limit is changed.
DualSPHysics is a comparison and not the truth: agreement does not prove real flow, a difference does not prove which is wrong.

**Question:** how much of the dipped rim is covered, is there a gap under the disk, and does the bath sink, in DualSPHysics v5.4.0 at 2 mm from 0.165 to 0.30 s, when its own correction against oil in walls (`NoPenetration`) is on?

## Known when this was written

- All results of M1-058, M1-081, M1-086 and M1-089. **Ours is known in every window**, also at 2 mm from 0.165 to 0.30 s: 41 % covered (M1-081, M1-086), the entry side 4.5 mm down. DualSPHysics without the option is known to 0.1575 s at 2 mm and 0.30 s at 4 mm.
- With the option on: only a start of 0.022 s at 4 mm, for premise 1. Its log was read, its oil was not.
- What the option does, from the program's source: oil nearer than 0.75 spacings to a wall particle of the outer layer, measured along the wall's normal, and moving towards it has its speed changed, for each of the three axes by itself. Those wall particles stand half a spacing under the surface.
  So it acts in the last quarter of a spacing only. Nothing in it is about oil particles clumping together.

## Premises, checked

1. **The option works together with `Boundary` 2 and `SlipMode` 2: true.** The package's list of parameters (`doc/xml_format/_FmtXML__Parameters.xml`): "Activate No-Penetration option for no-slip or free slip mDBC(SlipMode 2 or 3 only) 0:Off, 1:On (default=0)".
   `Run.out` of the start says `Boundary="mDBC"`, `SlipMode="No-slip"`, `No Penetration=True`; the recorded run of M1-058 says `No Penetration=False`. Every other setting printed there is the same.
2. **Only that parameter differs: true.** With the option off, `case91.py` gives the text of `M1-058/make_case.py`; with it on, one line more. The start particles of GenCase are byte-identical to the recorded ones of M1-058 at 2 and 4 mm, on and off. (The recorded case *text* is older, see the end of the M1-058 notes; the settings the program printed are the same.)
3. **The scripts of M1-089 give their published numbers again on the old frames, and read the new folder.** **True:** its summary of the old frames comes out byte-identical. `analyse91.py` calls its functions on the new folder, and stops if the published numbers do not come out.

## Runs

1. **4 mm to 0.30 s**, to see whether the option runs and what it does to oil in the disk.
2. **2 mm to 0.30 s**, unless run 1 ends with an error, or its mean amount of oil in the disk from 0.10 to 0.30 s is larger than without the option. It is ended with the file `TERMINATE` at 6 device hours; the time it reached is reported.

Frames every 2.5 ms. Nothing else is varied. If the option does not help, that is the result.

## What is read

- Functions, words, windows and thresholds of [M1-089](../M1-089/RULES.md), unchanged: cover, gap, sinking; *the same in both*, *lower in ours*, and so on. The window **0.165 to 0.30 s at 2 mm** is added and is the one that counts.
- If the run ends early, that window ends with it, for both codes. If it does not reach 0.235 s, there is no word for it.
- 4 mm stays a direction only.
- **What the option did:** oil in the disk, oil deeper than half a spacing in walls, clumps near the disk, excluded oil and fastest oil, with and without it, over the same windows (2 mm: 0.10 to 0.145 and 0.15 to 0.155 s).
  *Less* when at most half, *more* when at least twice, otherwise *about the same*.
- **Spread of the bath:** `split.py` of M1-089, unchanged, in all windows.

## Clean enough to be used

All four must hold over the window that is read. If one fails, DualSPHysics is not used for or against the 50 % limit, whatever the words say.

| check | limit | why this number |
| --- | --- | --- |
| **oil excluded** by the end of the window | at most 1 % | the limit of M1-058 |
| **oil in disk and walls**, deeper than half a spacing, mean | at most 1 mL together | the limit of M1-058. A full first layer on the dipped rim is 5.8 mL at 2 mm, so 1 mL that belongs there would move the cover by 17 points at most |
| **clumps near the disk**, mean | at most 10 % | a clumped particle can count as cover without covering anything; 10 % of 50 % is 5 points, half of what the words allow |
| **oil faster than twice the rim speed** (16.9 m/s), mean | at most 0.1 mL | a wall at rim speed can throw oil that comes to meet it off at up to twice its own speed, not faster; 0.1 mL is 2 % of that layer. The fastest oil is given beside it |

Ours is put through the same checks and the result is given. It does not change the table below.

## What each outcome means for the 50 % limit

The late window at 2 mm decides. The table of M1-089, completed for the case that the run named there has been made.

| clean enough | word for the cover | proposal |
| --- | --- | --- |
| yes | the same in both | **replace or drop** as a gate: the reference code does not reach much more. Keep the number as a report |
| yes | lower in ours | **keep**; the wetting of the rim stays the work. If DualSPHysics itself is below 50 %, the number is too high and is to be replaced by one it reaches |
| yes | lower in DualSPHysics | **drop** as a gate: no support from this side |
| yes | cannot be told | as for "no" |
| no | any | **cannot be told**. DualSPHysics cannot supply a source for this limit, and no further run of it is proposed. The limit then has no source and none in sight: **drop as a gate, keep as a report**, and let checks that have a source decide. This rests on the missing source, not on a finding that our cover is right |

## Forecast

- The option runs. Oil in the disk falls to less than half at both spacings.
- Clumps stay: above 30 % near the disk. Some oil stays faster than twice the rim speed.
- So **not clean enough**, because of the clumps.
- Cover at 2 mm, late: 45 % (30 to 60). Gap: cannot be told. Entry side sinks by 2 mm, less than ours.

## Notes added later
