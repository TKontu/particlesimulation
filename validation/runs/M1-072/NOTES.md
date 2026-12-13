# M1-072: no particle shifting next to a wall

LLM-built (R26/A1 executor), not expert-reviewed. One run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs (1b5dc95).

## Answer

- **Does the 2 mm run reach 0.30 s? No.** It stops on the speed limit at 0.145 s. With shifting everywhere it stopped at 0.162 s. One run each, so the order may be chance.
- **Does the disk hold its oil? Not shown, because the run stopped.** Until then it held less than before: 29 % of the dipped rim covered (39 % without the option, limit 50 %), torque 0.147 N m (0.170, limit 0.10).
- **Does oil stay out of the walls? Nearly.** At most 0.55 spacings deep at 2 mm (1.00 without, limit 0.5), and above the limit in one state only (two particles, 90 ms). At 4 mm 0.34 (0.61).
- **New fault: the oil clumps at the disk.** 38 % of the oil within two spacings of it has other oil nearer than half a spacing (0.1 % without, limit 5 %). Shifting was what kept it apart.
- **M1-035 cannot start. The stop still comes first.**
- **Was the reading of M1-068 right? Partly.** In the replay of its stop the option takes away nine tenths of the speed gain. But suction finds another way: in the new run it pulls one particle over a clump.
- **The correction of M1-069 does not live beside the option either.** Its 4 mm run stops at 0.125 s (0.130 s with shifting).

seen: [summary.json](summary.json).

![Rim coverage, torque, fastest oil and deepest oil in a wall against time, at 4 and 2 mm. Without shifting at walls there is less oil on the rim and less torque, oil stays shallower in the walls, and the 2 mm run still reaches the speed limit, at 145 ms](contact.png)

## The runs

Suction everywhere, new update order, no reset. Means are from 0.10 s; `*` = to the stop. Bold: misses its limit.

| | limit | 4 mm, option | 4 mm, M1-065 | 4 mm, option and correction | 4 mm, correction (M1-069) | **2 mm, option** | 2 mm, M1-065 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| end [s] | 0.15 / 0.30 | 0.15 | 0.15 | **stopped 0.125** | stopped 0.130 | **stopped 0.145** | stopped 0.162 |
| filled share, mean / last [%] | 50 | 52 / **47** | 78 / 74 | 63 * / 53 | 93 * / 76 | **43 * / 47** | 56 * / 53 |
| dipped rim, mean / last [%] | 50 | **30 / 33** | 40 / 41 | **37 * / 40** | 44 * / 40 | **29 * / 34** | 39 * / 34 |
| torque [N m] | 0.10 | 0.190 | 0.251 | 0.221 * | 0.297 * | 0.147 * | 0.170 * |
| at the window [mL] | 1 | 1.3 | 0.58 | **0** | 0 | 8.3 | 14.2 |
| deepest oil in a wall [spacings] | 0.5 | 0.34 | 0.61 | 0.03 | 0.20 | **0.55** | 1.00 |
| clumps [%] | 5 | **36** | 0.2 | **36** | 0.1 | **38** | 0.1 |
| spread of the bath [%] | 2 | **3.0** | 2.6 | 1.7 | 2.1 | 0.5 | 0.5 |
| false pressure in the bath, mean / scatter [Pa] | 200 / 881 | -61 / 372 | -152 / 438 | 21 / 436 | -151 / 421 | -29 / 180 | -7 / 159 |

- The runs with the density reset (M1-064: stopped at 0.165 s) and with M1-068 (0.139 s) are in the summary. The particle ledger closed on every step.
- Of all oil with a wall in reach, the housing included, 1.3 % (2 mm) and 1.7 % (4 mm) is clumped. So the fault sits at the moving disk.
- The optional 2 mm run with both options was not made: the rules ask for it only if the 2 mm run reaches 0.30 s.

![Cut through the disk at 145 ms, 2 mm, coloured by pressure, with shifting everywhere and with none at walls. Without it the rim and the space above hold less oil, and the oil left on the rim is in strong suction](splash.png)

## Replay first: did it stop the eight particles of M1-068?

From its saved state, 8.7 ms to the step where that run passed the limit. A diagnosis, not a verdict.

| the eight together | shifted | not shifted at walls |
| --- | --- | --- |
| still gain speed | 8 of 8 | **3 of 8** |
| change of u²/2 [J/kg] | 73.0 | **7.5** |
| work of suction, oil / wall [J/kg] | 76 / 88 | 11 / 26 |
| above 9 m/s at the end | 8 | 0 |

So shifting fed the growth there. The three that still gain (id 130889, 131506, 142120) include the two on which shifting had almost no effect before.

## What stopped the 2 mm run

One particle over the limit (id 124470), one more above 9 m/s. Replayed over the last 4.8 ms; the parts add up to the change of velocity to 1e-6.

| work [J/kg] | suction from oil | suction from the wall | all other | change of u²/2 |
| --- | --- | --- | --- | --- |
| 124470, 8.0 to 10.0 m/s | **13.7** | 5.0 | -0.7 | 17.9 |
| 136251, 8.9 to 9.1 m/s, no oil in reach | 0 | **2.9** | -1.1 | 1.8 |

- The named particle rides 0.7 spacings off the rim, 50 degrees before the lowest point. Its only three oil neighbours lie 0.06 to 0.07 spacings from each other: **a clump that pulls like one particle of three times the mass**. It is drawn over that clump.
- **So the stop has the old cause, suction, and the clump makes it stronger.** One case, not a statistic.
- Pressure stays near -3 kPa. Nothing runs away; the particle is pulled from 8 to 10 m/s in 5 ms. Oil above 9 m/s is there all the time from 110 ms on; without the option it comes at 123 ms and is there three quarters of the time.

**The clumps** start early, at 25 to 50 ms, while the disk still speeds up. At 100 ms half of the oil near the disk has its nearest neighbour within 0.61 spacings (0.81 with shifting). It fits the known clumping of particles in suction; we did not test that.

## What stopped the 4 mm run with the correction

- One particle (id 23105) on the rim past the top, 11.5 m/s. In 4.8 ms suction from the wall does 41.5 J/kg, suction from oil takes 18.2.
- The correction acted on it in 77 of 392 steps and, near the end, in nearly every second one (53 of the last 120). Meanwhile its pressure fell from -7 to -307 kPa, and that suction drives it.
- **This fits the guess of M1-069:** turned back again and again, the particle stays in its place while its density runs down. Shifting is not the cause, since there was none. That the correction lowers the density is our reading; a run that changes only this was not made.

**My forecast was half right:** "weaker, need not end" holds. I did not foresee the clumps.

## Proposal (LLM-built; the planner decides)

**One change to try: keep this option and stop the clumping by a force instead.** A short-range push between oil particles in suction (Monaghan 2000), as an opt-in.

- Shifting did two things at the wall: it kept the oil apart and it fed speed. This run shows that both matter. A force keeps the oil apart too, but it acts on the velocity, equal and opposite on both particles, so it cannot add to the momentum of the oil.
- A reference form: DualSPHysics has that term in its pair force (v5.4.0, `JSphCpu.cpp:861`, `FunSphKernel.h:143`), but uses it with its cubic kernel only. For our Wendland kernel it would be our own use, to be recorded as a difference.
- First cheaply at 4 mm: clumps below 5 % and the rim at least as wet as with shifting? Only then 2 mm.
- It may not be enough: the wall alone also pulls particles forward (2.9 J/kg above).

The no-penetration correction should not go on the main path as it is.

## The option

- `no_shift_at_walls`, default off. `Solver::step` calls the shifting kernel, which leaves the shift at 0 as soon as it meets a wall particle within 2h. It stands in the case file and in the run record. Refused without `particle_shifting`.
- Device and host agree to 1e-18 m in both precisions, for fixed and moving walls and across the periodic side. In one step oil at walls goes bit by bit where it goes without shifting, the rest where it goes with it (tests/no_shift_at_walls.rs).
- Off: the stored 4 mm run of M1-065 is repeated byte for byte, 66 files, by the start revision and by this code.
- The neighbour lists are those of the step start, so oil that comes into reach during a step is held from the next one on.
- **Cost: none that we could measure.** In five pairs in turn it was 5 to 36 % faster per step (4 mm: 20.9 against 23.4 ms, 20.9 / 23.0, 11.2 / 11.7; 2 mm: 157 / 170, 83 / 130), but the card was shared and the load changed. No new buffer.
- It is removed, or made the only form, when M1-032 settles particle regularisation; removed too if M1-035 runs on another rule. With the clumps it should not be used alone.

## Limits

- The solver of the runs is commit 1b5dc95, unchanged since. SHA-256: `kernels/wcsph.cu` 98596a1e5e53ae6df68083f4d3a231bd63c538ae9bf4a885765af8b0ab0408d6, `crates/particlesimulation/src/wcsph.rs` 6ce93dd9d95cf38c198177357050f39a05234c7cf06343e16aa1f91928059289.
- States are 2.5 ms (4 mm) and 5 ms (2 mm) apart, so deeper oil in between would not show. Only particles above 9 m/s at the stop were followed.
- The replay starts from a state that grew with shifting and with the option of M1-068. It shows what feeds those eight, not how a run without shifting goes.
- The picture of clumps over time, the neighbours of the fastest particle and the count of corrected steps were added after the runs. They play no part in the verdict.

## Reproduce

```sh
python3 validation/runs/M1-062/make_cases.py . CASES_062
python3 validation/runs/M1-065/make_cases.py CASES_062 CASES_065
python3 validation/runs/M1-068/make_cases.py CASES_065 CASES_068
python3 validation/runs/M1-072/make_cases.py CASES_065 CASES_068 CASES
python3 validation/runs/M1-072/make_watch.py WATCH_DIR          # then cargo build --release in it; WATCH: the program
WATCH walls CASES/noshift_2mm.json WALLS_2MM.bin; WATCH walls CASES/noshift_4mm.json WALLS_4MM.bin
python3 validation/runs/M1-072/forecast.py RAW_OF_M1_065 RAW_OF_M1_068 WALLS_2MM.bin
# under a gq lease on an RTX A2000, one lease per run
WATCH replay CASES/replay_thin_2mm.json RAW_OF_M1_068/thin_2mm/full.state_0000019084.bin REPLAY/on_2mm/replay.csv 20359 147692 218140 131823 142120 131678 124763 130889 131506
WATCH replay CASES_068/thin_2mm.json RAW_OF_M1_068/thin_2mm/full.state_0000019084.bin REPLAY/off_100.csv 19184 147692 218140 131823 142120 131678 124763 130889 131506
validation/runs/M1-068/run.sh WATCH CASES RAW REVISION noshift_4mm noshift_nopen_4mm noshift_2mm
WATCH replay CASES/noshift_2mm.json RAW/noshift_2mm/full.state_0000020552.bin RAW/noshift_2mm/replay.csv 21300 124470 136251
WATCH replay CASES/noshift_nopen_4mm.json RAW/noshift_nopen_4mm/full.state_0000008808.bin RAW/noshift_nopen_4mm/replay.csv 9200 23105
# needs commits 2659dfe, 8f98e28, 8aaed46 and d4d2b07 in the repository
python3 validation/runs/M1-072/analyse.py RAW RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 RAW_OF_M1_068 RAW_OF_M1_069 WALLS_2MM.bin WALLS_4MM.bin REPLAY COST
```
