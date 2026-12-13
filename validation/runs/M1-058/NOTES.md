# M1-058: the splash case in DualSPHysics

LLM-built (R25/A36 executor), not expert-reviewed. One run per spacing. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs, with three dated notes.

## Answer

- **By the rules: cannot be told, at both spacings.** The 2 mm run was ended by us at 0.1575 s of 0.3 s, when the device time was used up. At 4 mm the code excluded 2.6 % of the oil; our limit is 1 %.
- **Plainly: yes, DualSPHysics throws oil off the disk and gets it through the window, at 4 and at 2 mm.** At 2 mm 2.0 mL had come through by 0.1575 s and it was still rising. A longer run could only add to that.
- **So neither setup nor spacing keeps the oil from the window.** Our solver of M1-051 got 0.016 mL there in 0.3 s; that gap was in our scheme.
- **Our new wall rule (M1-056, merged meanwhile) already closes most of it:** 1.1 mL at the same time at 2 mm, 2.3 mL in 0.3 s.
- **What still differs is the oil on the rim:** 5.2 mL within 1.5 spacings in DualSPHysics, 0.25 mL in ours (2 mm, 0.15 s).
- **DualSPHysics is no clean reference here.** Oil gets into its disk and walls, and some of it reaches 40 to 70 m/s beside a rim at 8.4. Its amounts should not be used as a target.

seen: [summary.json](summary.json).

![Side view at 0.15 s: DualSPHysics, our solver in M1-051 and with the new wall rule, at 4 and 2 mm](splash.png)

Cut through the disk's thickness. Dots inside the disk are oil that should not be there.

## Per spacing

| | DualSPHysics 4 mm | DualSPHysics 2 mm | ours M1-051, 4 / 2 mm | ours M1-056, 4 / 2 mm |
| --- | --- | --- | --- | --- |
| run ends [s] | 0.30 | **0.1575, ended by us** | 0.15 / 0.30 | 0.15 / 0.30 |
| **throws oil** | yes, 20 mL free above the axis | yes, 10 mL | no / no | yes, 4.1 / 9.8 mL |
| **reaches the window** | yes, 11.5 mL, first at 0.17 s | yes, 2.0 mL, first at 0.12 s | no / no (0.016 mL) | no / yes, 2.3 mL |
| **gap at the disk** | no | no | 1.7 / 1.5 spacings | no / no |
| **oil inside walls**, deeper than half a spacing | **yes**: disk 15, tank 14, housing 9 mL | **yes**: disk 4.5, tank 0.3, housing 0.2 mL | no / no | no / no |
| oil excluded by the code | **2.6 %** (1063 particles) | 0.13 % (442) | none | none |
| fastest oil [m/s] | 73 | 62 | 1.4 / 3.1 | 5.1 / 7.6 |

The values are for the end of each run, so different times. The level would fall by 1.5 mm at 4 mm and 0.08 mm at 2 mm from the oil in the tank.

![Oil through the window, thrown oil and nearest oil over time](history.png)

## Is the oil at the window real?

Added after the runs, not part of the rules. Oil that entered the disk is carried round and kicked out too fast. Was that the oil at the window? From the saved frames:

| oil at the window | 4 mm | 2 mm |
| --- | --- | --- |
| all | 11.5 mL | 2.0 mL |
| never deeper than half a spacing in the disk, never above 1.1 times the rim speed | 9.7 | 1.8 |
| never in the disk at all, never above 1.1 times the rim speed | 6.9 | **1.3** |

**Also without every suspect particle more than 1 mL arrives.** Not excluded: that fast oil pushed the good oil. Frames are 2.5 ms apart, so a short stay in the disk can be missed.

## What this says about our scheme

- The gap under the disk in M1-051 is not there in DualSPHysics. That supports M1-051: our limiter made it.
- DualSPHysics has no limit on suction between oil particles in these settings, while our opt-in scheme cuts it off. M1-062 found that our rim runs dry with that cut-off. The wet rim here fits, but many other terms differ too, so this
  is a hint and not a proof.
- **The price is the same in both codes:** without the cut-off our runs stop on the speed limit (M1-062). DualSPHysics has no such limit and runs on with oil at 40 to 70 m/s.
- The drag on the disk was not measured. Throwing does not prove that it is right.

## Differences between the setups

| | DualSPHysics | ours (M1-051, M1-056) |
| --- | --- | --- |
| oil at the start | the same particles, 41 510 and 344 068 | |
| walls | mDBC, no-slip, values mirrored from the oil; the disk from rings of particles 0.5 spacings below its true surface | wall particles on the lattice, pair pressure |
| viscosity | laminar, 117 mm²/s, nothing added | the same oil, plus the limited Riemann dissipation |
| density diffusion | Fourtakas, 0.1 | 0.1 |
| shifting, suction cut-off | none, none | 2.0, at 0 Pa |
| speed of sound | 168.6 m/s (its factor 20) | 100 m/s |
| time step | Symplectic, CFL 0.2 | symplectic Euler, CFL 0.25 |
| kernel, h | Wendland, 1.5 spacings | the same |
| return of the oil | none, it stays in the tank | returned to the bath |
| count at the window | from frames every 2.5 ms, can miss oil | every step |
| too fast or too dense oil | excluded one by one, the run goes on | the run stops |

The settings and their sources are in the table of RULES.md. All are defaults or from the package's template and example, except wall model, viscosity and the speed that the sound speed is based on.

## The premises

1. **True:** the installed program runs on an RTX A2000.
2. **True, with help:** GenCase builds housing, tank, window and turning disk at our positions, with the 0.1 s ramp. Two of its results had to be corrected, see below.
3. **True:** v5.4 has walls with normals (`Boundary` 2), no-slip also for moving bodies (`SlipMode` 2) and laminar viscosity (`ViscoTreatment` 3).

## Two errors of ours on the way

Three runs are invalid, and they cost about 1.1 h on the card. All are in `summary.json` under `invalid_setup_errors`.

- **Tank wall at 4 mm:** the middle of its three layers looked into the empty tank and was switched off by the code. The bath leaked in.
- **Disk:** nested GenCase cylinders left most of its outer layer empty. Oil entered through holes of 2.8 spacings.
- Since then `check_start.py` tests holes, normals, oil in walls and level. Both spacings pass. No numerical setting was changed. Oil still gets into the disk, but later and less.

## Limits

- **Not done:** 2 mm from 0.1575 to 0.3 s, and the run with the original dynamic boundary. So the answer rests on one wall model.
- **At 4 mm the tank wall is only three particles thick** and has to serve both sides. 12 mL of oil stood in it at 0.15 s, almost all below the level. At 2 mm, with six, 0.1 mL.
- The option `NoPenetration` was left at its default, off. It exists for what we see at the disk. It was not tried, because the assignment varies nothing else.
- **Device time:** 3.9 h during which at least one of our runs was on the card. Added up run by run it is 5.9 h, because some ran side by side. The card was shared with other jobs all the time, so nothing here says how fast the code is.

## Proposal (LLM-built; the planner decides)

1. Take the question "setup or scheme" as answered: scheme. No finer spacing is needed to get oil to the window.
2. Do not tune towards the amounts of DualSPHysics.
3. If a cleaner reference is wanted: the 2 mm case with `NoPenetration`, 0.3 s, on a free card. The case file is ready.

## Reproduce

```sh
# under a gq lease on an RTX A2000; DSPH = directory of DualSPHysics v5.4.0 (LGPL, used as an outside program)
validation/runs/M1-058/run.sh 4 mdbc 0.3 RAW
validation/runs/M1-058/run.sh 2 mdbc 0.3 RAW     # ours was ended at 0.1575 s with the file run/TERMINATE
python3 validation/runs/M1-058/analyse.py RAW M1_051_RAW M1_056_RAW
```

**Input rewritten on 2026-12-13** (M1-071, LLM-built), values unchanged. `case()` in `make_case.py` now builds the file from our own structure; the recorded runs used the old text, which is in the git history.
How equality was shown: GenCase makes byte-identical particles and normals from both, at 4 and 2 mm, mDBC and DBC. For mDBC they are also identical to the recorded start files.
At 4 mm the solver gives byte-identical frames for 39 steps (0.0003 s, CPU, one thread), with both wall models. The full runs were not repeated.
