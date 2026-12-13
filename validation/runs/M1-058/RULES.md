# M1-058: rules, fixed before any run longer than 0.01 s

LLM-built (R25/A36 executor), not expert-reviewed. A later change needs a dated note at the end.
Question: does DualSPHysics v5.4.0, with its own settings, throw oil off the disk and through the window at 4 and 2 mm, where our solver does not ([M1-051](../M1-051/NOTES.md))?
Nothing is compared with the measured flow: 0.3 s is too short for a steady one.

**Known when this was written:** the results of M1-051, and two short starts of at most 0.01 s. They showed no oil inside disk, tank or housing and the right level,
and an error of ours: the disk turned the wrong way in the first one. It is corrected.

## What is measured, with the limits of M1-051

- **Oil is thrown:** at least **1 mL** (16 particles at 4 mm, 125 at 2 mm) has come through the window, or is above the axis, outside the tank and more than two
  spacings from the disk in the last frame.
- **Oil reaches the window:** at least **1 mL** has come through it in 0.3 s.
- **Gap at the disk:** the nearest oil is more than 1 spacing from the disk's surface in the last frame. Also given: oil within 1 spacing.
- **Oil inside walls:** at least 1 mL is deeper than half a spacing inside the disk, a tank wall or the housing in the last frame. The plain number is given too.
- The stored frames of M1-051 go through the same script. Our runs are not repeated.

**Counting at the window.** Our solver counts in every step. Here the saved frames are used, one every 2.5 ms. A particle counts once, when it is in front of the tank's
outer face in one frame and behind it in the next, and the straight line between the two positions passes through the window (one spacing of tolerance at its edges).
Oil that gets into the tank another way is listed separately as "through the wall".

- **Missed:** oil that enters and leaves again within 2.5 ms, and oil that the code excludes in between. At rim speed oil moves 21 mm per frame; the window is 12 mm deep. So the count can be too low, not too high,
  except for oil that bounces at the window's edge between two frames.
- Oil that came in stays in the tank (in our solver it is removed). What bounces back out stays counted. The oil in the tank at the end is given as a check.
- **No return to the bath.** The level falls by 0.028 mm per mL in the tank. At the measured flow it would be 1.5 mm at most.

## Settings and where each comes from

"Template" and "parameter list" are `doc/xml_format/GenCase_CaseTemplate.xml` and `_FmtXML__Parameters.xml`, "example" is `examples/main/01_DamBreak`, all shipped with v5.4.0.
The examples for mDBC are only described in the package, not included.

| setting | value | from |
| --- | --- | --- |
| walls | mDBC with normals, `Boundary` 2; no-slip, `SlipMode` 2 | parameter list; the disk must drag the oil |
| `NoPenetration` | off | default |
| viscosity | laminar, `ViscoTreatment` 3, 117 mm²/s | parameter list; the real oil |
| density diffusion | Fourtakas, `DensityDT` 2, 0.1 | example |
| kernel, h | Wendland, h = 1.5 spacings (`coefh` 0.866) | template. The 3-D example has 1.73; that needs four wall layers, which the window leaves no room for at 4 mm |
| time step | Symplectic, CFL 0.2 | template; default |
| speed of sound | 20 x 8.43 = 168.6 m/s | default factor 20, on the rim speed instead of the automatic dam-break speed |
| shifting | none | default and example |
| density limits | 700 to 1300 kg/m³ | default; particles outside are excluded by the code and reported |
| neighbour cells | `-cellmode:half` | documented as the fastest; no change of the physics |

## Runs

1. 4 mm, 0.3 s, mDBC. 2. 2 mm, 0.3 s, mDBC. 3. If time is left: 4 mm, 0.3 s, with the original dynamic boundary (`Boundary` 1). Nothing else is varied and nothing is tuned for oil at the window.
At most 4 h of device time. A run that stops or loses particles is a result. If the code excludes more than 1 % of the oil, the answer for that run is marked as unreliable.

## Which outcome points to what

Decided on the mDBC runs, per spacing, and overall by the 2 mm run:

| DualSPHysics | points to |
| --- | --- |
| oil reaches the window | **our scheme**: the same case at the same spacing works in the reference code |
| oil is thrown, but does not reach the window | our scheme for the throwing; for the window, setup, spacing or the short time cannot be told apart |
| oil is not thrown | **setup or spacing**, not our scheme alone |
| stopped, or more than 1 % excluded | cannot be told |

- If the dynamic-boundary run gives another row than mDBC at 4 mm, the answer depends on the wall model, and this is said beside it.
- **Throwing is not proof of the right drag.** In M1-051 our solver threw oil without the limiter because the oil was numerically far too viscous. The drag is not measured here.
  Given as a hint: the speed of the oil within 1.5 spacings of the rim, and oil faster than the rim.

## Notes added later

- 2026-12-13, after the first 4 mm run, before any result at 2 mm was looked at. **The first 4 mm run had a setup error of ours and is repeated.** The tank wall is three particles thick at
  4 mm, and the middle layer is equally far from both faces. GenCase gave it a normal into the empty tank. The code switches off wall particles whose normal points into air, so only one layer held the bath:
  after 0.05 s, 11 mL of oil stood inside the tank wall below the level. Fix: the middle layer looks at the bath. Nothing else is changed. At 2 mm the wall has six layers, there is no such tie, and the case file is
  the same before and after. The first run is kept as `splash_mdbc_4mm_first` and reported, without a role in the answer.
  No limit, measure or numerical setting is changed. The first run also had very fast oil near the disk (up to 72 m/s); no setting is changed for that.
- 2026-12-13, after 0.12 s of the first 2 mm run and 0.25 s of the repeated 4 mm run. **A second setup error of ours; both runs were stopped and are invalid.** The disk was drawn as nested GenCase
  cylinders, which left its outer shell mostly empty (2421 particles at 2 mm where 12 800 belong, holes of 2.8 spacings). Oil entered the disk through the holes and became very fast. The look that found this showed oil in the disk and
  fast oil, and no oil at the window yet at 2 mm. Now the disk is built from listed points without holes, and the oil starts from exactly the particles of our own start state (GenCase had cut the hole for the disk too
  roughly; a few particles began 0.12 spacings from it). `check_start.py` now tests every start state: holes in every wall, direction of the normals, oil inside walls, level. It passes at both spacings.
  The first note's sentence that the 2 mm run was not affected is true for the tank only. All three runs are reported as invalid, without a role in the answer.
  Still no limit, measure or numerical setting is changed. If the repeated runs show oil in walls or fast oil again, that is the result and no further change follows, unless a check of the start state fails.
- 2026-12-13, after the runs. The 2 mm run was ended by us at 0.1575 s, when the 4 h of device time were nearly used up. By the table above this makes it "cannot be told"; the table is not changed.
  The run with the dynamic boundary was not started. Added to the analysis after the runs, and marked so in NOTES.md: whether the oil at the window was ever inside the disk or faster than the rim.
