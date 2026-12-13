# M1-065: does oil stay on the disk without the two no-suction settings, with the new update order?

> **Correction, 2026-12-13 (planner, LLM-built; found in M1-064).** Every **4 mm** figure below for the filled share, the dipped rim, the pressure in the rim layer and the depth of oil in the disk is wrong. The analysis uses a disk centre at y = 138.4 mm, that of the 2 mm case; the 4 mm case has 136.4 mm. With the right centre, "both off" at 4 mm has 78 % filled on average (not 50) and 74 % in the last frame (not 44), 40 % of the dipped rim covered (not 12), and oil up to 0.61 spacings deep in a wall (not 0.89), by the M1-064 analysis. Torque, oil at the window, stop times and all 2 mm figures are not affected. No verdict that decided something rests on the 4 mm figures. `summary.json` and the pictures are unchanged and carry the same fault.

LLM-built (R25/A42 executor), not expert-reviewed. One run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs.

## Answer

- **Does the run live to 0.30 s at 2 mm? No.** With both settings off and the new order it stopped at 0.162 s. With the old order it stopped at 0.033 s. So it now gets 60 ms into full speed, which no 2 mm run without the floor did before.
- **Does enough oil stay at full speed? Not shown, because the run stopped.** Far more stays than with both settings on: torque 0.170 against 0.028 N m. But both contact and torque were still falling at the stop.
- **Can M1-035 start? No.** The stop comes first. Behind it waits a second fault: oil enters walls (up to 1.0 spacings deep, our limit is 0.5).
- **The order alone does nothing for the oil on the disk.** It removes the early stop. The two settings decide whether the rim stays wet.

seen: [summary.json](summary.json).

![Rim filled and torque against time at 4 and 2 mm. With both settings off and the new order the rim stays covered and the torque is several times higher; the 2 mm run stops at 162 ms](contact.png)

## The runs

Filled share of the first layer as the rules define it. Full speed is from 0.10 s; torque is the mean from there.

| run | end [s] | filled: all / rim / sides [%] | torque [N m] | deepest oil in a wall [spacings] | at the window [mL] |
| --- | --- | --- | --- | --- | --- |
| 4 mm, both on, old order (M1-062) | 0.15 | 20 / 0 / 32 | 0.034 | 0 | 0 |
| 4 mm, both on | 0.15 | 22 / 0 / 34 | 0.034 | 0 | 0 |
| 4 mm, tensile floor off | 0.15 | 18 / 5 / 23 | 0.055 | 0.55 | 0 |
| 4 mm, both off | 0.15 | 50 / 59 / 21 | 0.251 | 0.89 | 0.58 |
| 2 mm, both on, old order (M1-056) | 0.30 | 13 / 0.6 / 23 | 0.028 | 0.28 | 2.34 |
| 2 mm, both off | **stopped 0.162** | 56 / 72 / 29 * | 0.170 * | 1.00 | 14.2 |

\* from 0.10 s to the stop. Both of these limits (50 %, 0.10 N m) would be met, but by the rules a stopped run cannot show it. The particle ledger closed on every step in all runs.

- **All three 4 mm runs lived to the end.** With the old order two of them stopped, at 0.060 s (both off) and 0.134 s (tensile floor off).
- **Both on, new against old order at 4 mm:** filled 1.07 times, torque 1.01 times, rim bare. By the rule the 2 mm base was therefore not run. Order and settings are told apart at 4 mm only.
- **In the first 50 ms (4 mm) and 30 ms (2 mm) old and new order agree** within 2 % in torque and contact, and the pressure scatter next to the disk is the same. So the new order does not calm the flow; it prevents the sudden end.
- At 4 mm, both off fails "enough" by the last frame (44 %, limit 50 %).

## The filled share flatters (added after the runs, not part of the rules)

It counts oil that rides over the top of the disk as if it lay in the part that dips in. Split up, at full speed:

| both off, new order | rim below the level | rim above it | sides below the level |
| --- | --- | --- | --- |
| 4 mm | 12 % | 13 % | 19 % |
| 2 mm | 39 % (34 % at the end) | 10 % | 27 % |
| 2 mm, both on, old order, to 0.15 s | 0.6 % | 0 | 24 % |

- **The gain is on the rim only.** The sides are no better than with both on.
- At 2 mm the torque falls from 0.71 of the formula at 0.10 s to 0.56 at the stop. Whether it settles above 0.10 N m is not known.
- At 4 mm the torque is close to the formula with only 12 % of the dipped rim covered. The agreement there is not evidence that the drag is right.

![Cut through the middle of the disk at 150 ms, 2 mm, coloured by pressure. Left both on: the rim is bare. Right both off: oil on the rim below the level, and a thin film and clumps riding over the top](splash.png)

## Where it stops

The solver names one particle, at step 23 698, 10.002 m/s against the limit of 10. It was the only one over the limit.

| | this stop | the four stops of M1-062 |
| --- | --- | --- |
| place | **on the side going down, 11 degrees below the height of the axis**: oil that has ridden over the top | rising side, 52 to 77 degrees past the lowest point |
| surroundings | 0.8 spacings off the rim, 3 neighbours, all at -2000 to -5300 Pa | the film just pulled out of the bath |
| how | speeds creep up: fastest oil 8.1 m/s at 0.105 s, 9.2 at 0.125 s, 9.8 at 0.155 s | sudden, 12 to 19 m/s |

- The rim moves at 8.43 m/s, so the limit is only 19 % above it. From 0.125 s there are always 2 to 6 particles above 9 m/s, and the fastest one is on the side going down. **Another stop of this kind was to be expected soon, whichever particle came first.**
- Oil faster than the wall that drags it is wrong. Falling from the top of the disk explains about 0.1 m/s of it. Our guess, not tested: particles with few neighbours and negative pressure pull each other along.

## What the reference codes do with negative pressure, read at source

S = SPHinXsys v1.5_update_sycl_2000, commit 64d6069f (folders as in the [term map](../../../docs/research/scheme-term-map.md)). D = DualSPHysics v5.4.0, commit c00d28bc (`src/source/`). Nothing was built or run.

| | between oil particles | at the wall | where there is little oil |
| --- | --- | --- | --- |
| S | not clipped: `weakly_compressible_fluid.cpp:17-20`, `fluid_integration.hpp:75` | wall pressure is the oil's plus a step that is never negative (`fluid_integration.hpp:105-107`), so suction is possible | free-surface cases set the density to the larger of kernel sum and rest density, **for every particle, before each advection step** (`density_summation.hpp:29-32`; its dam break: `Dambreak.cpp:103`, `175`). So suction lasts only for the acoustic steps in between |
| D | not clipped: `FunSphEos.h:38-40`, `JSphCpu.cpp:859-864`. The tensile correction exists for the cubic kernel only (`FunSphKernel.h:143-151`) | DBC: wall density never below rest (`JSphCpu.cpp:1617-1619`). mDBC no-slip: taken from the oil, may be negative (`JSphCpu_mdbc.cpp:182-208`, `391-392`) | mDBC: if the mirror point in the oil is not submerged the wall particle is **switched off** (`JSphCpu_mdbc.cpp:336`, `423-427`; its mass is 0, `JSphCpu.cpp:852-853`); with a small kernel sum the density is not below rest, "trying to avoid too negative pressures" (`:370-372`) |

- **Neither code has our floor at 0 for all oil pairs, and by this reading neither would let a thin film hang on the wall by suction as ours now does.** Both let suction act inside the oil and remove it where there is little oil.
- S has other density rules for a surface (`density_summation.h:141-155`). Which of them its authors would use here is not known.

## Proposal (LLM-built, nothing implemented)

1. **M1-035 does not start.**
2. **One change to try, as an opt-in: keep suction inside the oil, drop it where the kernel sum says there is little oil.** That is, the two floors at 0 act only on particles with a small kernel sum, not on all. This is the idea both codes share, in the place
   where D puts it. The threshold comes from D (kernel sum 0.1 at its mirror point) or from S (rest density), not from tuning; our form would differ from both, because D tests the wall particle and S resets the density. That has to be recorded as a difference (decision 0013).
   - First a test on paper or a host model: the named particle (3 neighbours) must fall under the rule, and oil in the dipped part must not.
   - Then `both_off` at 4 mm (4 min) and 2 mm (about 1.4 h to 0.30 s).
   - It may also cost contact: oil on the dry rim would fly off. That part does not drag on the bath.
3. **The leak is judged again in the same runs.** At 2 mm up to 86 of 344 068 particles are in the disk, at the rim, half of those at 0.16 s less than 0.2 spacings deep, and 27 in the collector wall, where the thrown oil hits it.
4. **Not proposed: a higher speed limit.** It would let the run go on and hide that oil runs faster than the disk. The narrow margin (19 %) is a fact the planner should know.

## The premises

All three true, see [RULES.md](RULES.md): the option goes on in the case file alone; with it off the stored M1-062 run `both_off_4mm` is repeated byte for byte; the host test of the pressure wave passes.

## Limits

- **The solver is the unmerged branch of M1-060 (f1254b25).** The designated reviewer has not reviewed it; the planner has read the diff. SHA-256 as run: `kernels/wcsph.cu` 58e0661b2abb473ecacf7b96ce1d2e320b5ba879db27a317d1d4c85e2574a4e8, `crates/particlesimulation/src/wcsph.rs`
  90dc01d33186b83c67fdd1a7c9586ac01685a19e4a039b423f44d9d7512169d4. A later, not yet published state of that branch (41dc8d2) has merged main, so both files differ, but the change of M1-060 itself is the same line by line. If the merged solver differs in this path, the 4 mm run is to be repeated.
- The 2 mm base with the new order was not run. The comparison at 2 mm is with the old order.
- One run per setting. States are 2.5 ms (4 mm) and 5 ms (2 mm) apart.
- Suction: with both off the median pressure in the rim layer at full speed is now below 0 (-930 Pa at both spacings), as the guess of M1-062 asks. Single particles still scatter by many times that.
- More oil at the window (14 mL) is not a success measure. DualSPHysics (M1-058) had no merged result when this was written.
- Device time 0.98 h for the four runs. The new order costs about 1.4 times the old per step at 4 mm, on a card shared with another job.

## Reproduce

```sh
python3 validation/runs/M1-062/make_cases.py . OLD_CASES
python3 validation/runs/M1-065/make_cases.py OLD_CASES CASES
(cd validation/runs/M1-062/watch && cargo build --release)
# under a gq lease on an RTX A2000
validation/runs/M1-062/run.sh WATCH_BINARY CASES RAW REVISION base_4mm both_off_4mm tensile_off_4mm both_off_2mm
python3 validation/runs/M1-065/analyse.py RAW RAW_OF_M1_062 RAW_OF_M1_056
```

The M1-062 tools are on main (commit d4d2b07), not on this branch.
