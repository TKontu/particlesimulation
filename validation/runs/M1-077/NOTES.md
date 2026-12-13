# M1-077: the splash runs with the profile like DualSPHysics

LLM-built (R26/A6 executor, Claude), not expert-reviewed. One run per spacing. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs (6c950f0), with dated notes. This is step 2 of [M1-074](../M1-074/NOTES.md).

## Answer at 2 mm

- **Does the run reach 0.30 s? No.** It stops at the speed limit at **0.080 s**, before the disk is at full speed. That is earlier than every other 2 mm run compared here (0.145 to 0.162 s).
- **Does enough oil stay? Not shown, because the run stopped.** In the last state before the stop: first layer 59 % filled (limit 50), dipped rim 44 % covered (limit 50, **missed**), torque 0.19 N m (limit 0.10).
- **Does oil stay out of the walls? No.** Up to 3.5 spacings deep in the disk (limit 0.5), past the limit from 0.035 s.
- **Clumps near the disk: 52 %** (limit 5). With shifting there are none at that time.

A stop was expected. By the rules: the terms of DualSPHysics do not cure the stop under our speed limit. **M1-035 cannot start; the stop comes first.** 4 mm shows the same: stopped at 0.095 s.

seen: [summary.json](summary.json).

![Rim coverage, fastest oil, deepest oil in a wall and clumps near the disk against time, at 4 and 2 mm. The profile stops first. Its clumps grow like those of DualSPHysics, and in both oil goes deep into the disk](history.png)

## Against the limits

Last regular state before the stop, since both runs ended before 0.10 s. Bold: misses its limit.

| | limit | 4 mm | 2 mm |
| --- | --- | --- | --- |
| end [s] | 0.15 / 0.30 | **stopped 0.095** | **stopped 0.080** |
| first layer filled [%] | 50 | 64 | 59 |
| dipped rim [%] | 50 | **49.5** | **44** |
| torque, last 10 ms [N m] | 0.10 | 0.25 | 0.19 |
| at the window [mL] | 1 | **0** | **0** |
| deepest oil in a wall [spacings] | 0.5 | **1.7** | **3.5** |
| clumps, all oil / near the disk [%] | 5 / 5 | 2.2 / **48** | 1.1 / **52** |
| false pressure in the bath, mean / scatter [Pa] | 200 / 881 | **201** / 385 | -157 / 224 |
| spread of the bath [%] | 2 | 0.8 | 0.3 |

Nothing at the window says little: the runs ended before oil gets there.

## Beside the other runs, 2 mm at 0.080 s

| | this profile | DualSPHysics (M1-058) | shifting, suction everywhere (M1-065) | no shift at walls (M1-072) | no-slip and floor (M1-073) |
| --- | --- | --- | --- | --- | --- |
| dipped rim [%] | 47 | 35 | 53 | 41 | 64 |
| deepest oil in the disk [spacings] | 3.5 | **5.7** | 0.25 | 0.27 | 0.67 |
| clumps near the disk [%] | 52 | **48** | 0 | 34 | 0 |
| fastest oil [m/s], rim 6.8 | 9.3 | **13.8** | 5.3 | 5.6 | 6.7 |
| stops at [s] | 0.080 | no limit | 0.162 | 0.145 | 0.150 |

The profile is read at its stop, 0.0805 s.

- **The profile does what DualSPHysics does, faults included.** In its stored frames DualSPHysics is past 10 m/s from 0.055 s at 2 mm and 0.093 s at 4 mm. With our limit it would have stopped too, a little earlier than ours at 4 mm and well before it at 2 mm.
- The two runs without clumps are the ones that shift particles everywhere.

![Cut through the disk at 80 ms, 2 mm, coloured by speed. With no-slip and shifting an even layer rides up. With the profile and in DualSPHysics the layer breaks into clumps and oil sits inside the disk](splash.png)

## Which particles are too fast, and what drives them

A diagnosis, not a verdict. The last 5 ms were replayed from a saved state: same step, particle and speed at the stop. The forces add up to the change of velocity on the device to 2e-6. Work in J/kg up to the step of the limit:

| | from, to [m/s] | push from oil | suction from oil | push from wall | suction from wall | viscosity | change of u²/2 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **2 mm, named** (194664) | 4.1, 10.0 | -53.2 | 3.6 | **69.6** | 19.9 | 1.9 | 41.9 |
| the same without the last 0.33 ms | 4.1, 9.8 | **19.9** | 3.5 | -5.8 | **19.9** | 2.1 | 39.8 |
| **4 mm, named** (23177) | 4.6, 10.0 | 0.6 | **21.4** | -1.6 | 20.2 | -0.9 | 39.5 |
| 4 mm, second above 9 m/s (17515) | 3.9, 8.7 | **21.5** | 0.4 | -1.9 | 8.8 | 1.5 | 30.1 |

- **2 mm: by the rules not under suction.** The particle is just inside the disk surface (up to 0.6 spacings) for three quarters of the time, near the lowest point. Oil presses from outside and the wall presses back, up to 290 kPa.
  In the last 0.33 ms these two nearly cancel. What had made it fast before that is push from oil and suction from the wall, in equal parts. Suction from other oil is small.
- **4 mm: under suction, half from oil and half from the wall.** The particle is 1 to 1.7 spacings inside the disk all the time, with about five oil neighbours, at down to -290 kPa.
- **The pressures are tens to hundreds of kPa.** In M1-073 it was a few kPa. This is another kind of stop: oil that is already in the wall, not single drops on the rim.
- **The wall's own acceleration in the mirror pressure plays almost no part in these last milliseconds:** 0.4 of 41.9 J/kg for the 2 mm particle and 0.2 of 39.5 at 4 mm; most for the second one at 4 mm, 3.8 of 30.1. Without it the suction of the wall would do 18.7 instead of 19.9 J/kg at 2 mm. This is arithmetic on the same path, not a run without the term. Whether it helped to bring the oil into the disk from 0.035 s on was not looked at.
- Five more particles between 7.5 and 9 m/s were replayed too (summary.json). No single cause: by the rules two are under suction and three are not.

## What still blocks M1-035

1. The stop at the speed limit, in every 2 mm variant so far.
2. Oil in the walls: with this profile far worse than before.
3. With the profile also clumps.

**Do the numbers speak for the next ruled step, the tension control of delta-plus SPH?** (LLM-built; the planner decides)

- **Yes, for its shifting part, and not on top of this profile.** Both runs that shift everywhere have no clumps, and both last almost twice as long. Clumps alone do not explain the early stop: the run without shifting at walls has them too and lasts to 0.145 s.
- **For its suction part: yes on the M1-073 settings**, where suction from oil did two thirds of the work. **Not shown here:** at 2 mm suction from oil did 3.6 of 41.9 J/kg.
- **It does not address the wall.** Here the wall does as much as the oil, by push and by suction. These walls let oil in, and once it is in, the mirror pressure drives it. If a wall of this kind is kept, a rule against passing through has to come with it.

## Runs, and what went wrong on the way

- Both runs started side by side on two leased RTX A2000. 4 mm: 7000 steps, 96 s. 2 mm: 11 800 steps, 17 min. Replays about 6 min. Device time about 0.4 h of the 6 allowed.
- Per step 14 ms at 4 mm and 85 ms at 2 mm, less than forecast (25 to 37, 155 to 190). Memory 98 and 747 MiB; at 2 mm more than forecast (0.4 to 0.6 GB).
- The first 2 mm replay held the named particle and eleven at rest: a sorting error of mine in the choice. It was replayed with the right ones; the named particle gave the same numbers both times. No splash run was repeated.
- A rerun of the analysis gives identical files.

## Limits

- One run per spacing: the exact time of a stop may be chance.
- The comparison with DualSPHysics rests on frames 2.5 ms apart, without pressure. Its sound speed and time step differ.
- Suction and push are told apart by the mean pressure of each pair. Other ways of splitting would move work between the two.

## Reproduce

Runs made at revision 6c950f0, solver code of 1b9856b.

```sh
cargo build --release
python3 validation/runs/M1-077/make_watch.py WATCH_SRC && (cd WATCH_SRC && cargo build --release)
# under a gq lease on an RTX A2000; WATCH: the program just built
validation/runs/M1-068/run.sh WATCH validation/runs/M1-074/splash RAW REVISION profile_4mm
validation/runs/M1-068/run.sh WATCH validation/runs/M1-074/splash RAW REVISION profile_2mm
WATCH replay validation/runs/M1-074/splash/profile_2mm.json RAW/profile_2mm/full.state_0000011010.bin RAW/profile_2mm/replay.csv 11800 194664 147695 164727
WATCH replay validation/runs/M1-074/splash/profile_4mm.json RAW/profile_4mm/full.state_0000006606.bin RAW/profile_4mm/replay.csv 7000 23177 17515 24406 26010 19043
# needs commits 2d893c0, 8f98e28, 2659dfe, 8aaed46 and d4d2b07 in the repository; WALLS_2MM: WATCH walls on the 2 mm case
python3 validation/runs/M1-077/analyse.py RAW RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 RAW_OF_M1_072 RAW_OF_M1_073 RAW_OF_M1_058 WALLS_2MM.bin
```
