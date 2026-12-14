# M1-078: tension control of delta-plus SPH in the splash case

LLM-built (R26/A7 executor, Claude), not expert-reviewed. One run per setting, nothing tuned. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs (4cd74c5).

## Answer at 2 mm

- **Does the run reach 0.30 s? No.** It stops at the speed limit at **0.143 s**. Earlier 2 mm runs stopped between 0.139 and 0.168 s, so by the rules this is **no evidence for or against the term**.
- **Does enough oil stay? Not shown, because the run stopped.** Up to the stop the three oil limits were met: first layer 70 % filled, dipped rim 58 % covered, torque 0.14 N m.
- **Does oil stay out of the walls? No.** Up to 0.97 spacings deep (limit 0.5), the same as without the term.
- **Why it did not help: it never reached the oil that stops the run.** The seven fastest particles were on the new form in **0 of 7721** particle steps. They are thin oil on the disk, which belongs to the free-surface region, where the papers switch the term off.
- **A new problem: the switch breaks the balance of forces.** It leaves a false upward force on the oil of **17 % of its weight** at 2 mm and 24 % at 4 mm. By the rules, torque and wall loads of these runs are not used as results.

**M1-035 stays blocked by the stop.**

seen: [summary.json](summary.json), [premises.json](premises.json).

![Rim coverage, torque, fastest oil and share of switched oil against time at 4 and 2 mm, with and without the term. At 2 mm the fastest oil follows the same curve in both runs and both stop at the limit](history.png)

## Against the limits

Bold: missed.

| | limit | 4 mm | 2 mm |
| --- | --- | --- | --- |
| end [s] | 0.15 / 0.30 | 0.15 | **stopped 0.143** |
| first layer filled, mean / last [%] | 50 | 107 / 101 | 75 / 70 |
| dipped rim, mean / last [%] | 50 | 69 / 70 | 65 / 58 |
| torque on the disk, mean [N m] | 0.10 | 0.21 | 0.16, last 10 ms 0.14 |
| oil at the window [mL] | 1 | **0** | 2.2 |
| deepest oil in a wall [spacings] | 0.5 | 0.39 | **0.97** |
| clumps, all oil / near the disk, mean [%] | 5 / 5 | 0.07 / 0.2 | 0.01 / 0.1 |
| false pressure in the bath, mean / scatter [Pa] | 200 / 881 | -31 / 227 | -3 / 122 |
| spread of the bath [%] | 2 | **2.6** | 0.6 |

The 4 mm run without the term misses the same two limits (window 0, spread 2.3 %).

## Beside the runs without it (M1-073), from 0.10 s over the time both lived

| | 4 mm without | 4 mm with | 2 mm without | 2 mm with |
| --- | --- | --- | --- | --- |
| first layer filled [%] | 92 | 103 | 64 | 75 |
| dipped rim covered [%] | 57 | 69 | 54 | 64 |
| torque [N m] | 0.20 | 0.21 | 0.15 | 0.16 |
| deepest oil in a wall [spacings] | 0.38 | 0.39 | 0.99 | 0.97 |
| fastest oil [m/s] | 7.5 | 6.7 | 9.9 | 10.0 |
| stops at [s] | - | - | 0.150 | 0.143 |

More of the rim stays covered, by 10 to 12 points at both spacings. That is a direction from one run each. It may come from the false force below, so it is not a point for the term.

![Cut through the disk at 140 ms, 2 mm, coloured by pressure, without and with the term. Circles: oil above 9 m/s. With the term they are still thin oil on the rim](splash.png)

## Who stops the run

A diagnosis, not a verdict. The last 7.5 ms were replayed from a saved state: same step and same particle. The forces add up to the change of velocity on the device to 1.2e-6. Work in J/kg:

| | from, to [m/s] | suction from oil | suction from wall | viscosity and dissipation | change of u²/2 | on the new form |
| --- | --- | --- | --- | --- | --- | --- |
| **named** (224276) | 9.0, 10.0 | -0.3 | **25.7** | -15.5 | 9.7 | 0 of 1103 steps |
| 125721 | 9.1, 9.8 | 1.0 | **25.0** | -20.0 | 5.9 | 0 |
| 218148 | 6.6, 9.1 | **10.9** | 6.4 | 1.6 | 19.5 | 0 |
| all seven above 9 m/s | | 15.4 | **87.2** | -50.9 | | 0 of 7721 |

- **The wall does the pulling here.** In M1-073 suction from oil did 132 and from the wall 75 J/kg on twelve particles.
- The named particle sits 0.3 to 0.4 spacings inside the rim, with four oil neighbours and about 72 wall particles in reach, at about -2 kPa.
- **It does not really move at 10 m/s.** Its stored velocity is 9.5 m/s on average, but shifting sets it back by 1.1 m/s, so it travels at 8.4 m/s, the speed of the rim there (8.35). Suction goes on adding speed that never becomes motion. M1-068 saw the same. Four more of the seven are set back by 0.4 to 1.0 m/s; for two shifting does almost nothing.

## The momentum error

Mean sizes from 0.10 s on:

| | 4 mm | 2 mm |
| --- | --- | --- |
| net force the oil pairs leave on the oil, over its weight (limit 5 %) | **24 %**, largest 48 % | **17 %**, largest 29 % |
| its moment about the disk axis, over the disk torque (limit 5 %) | **13 %** | **5.1 %** |
| upward load the moving bodies gain by the switch, over the weight | 22 % | 16 % |
| change of the total force on the oil, over the weight (added after the first run) | 3.5 % | 2.1 % |
| oil on the new form | 6 % | 3 % |

- The force points up and is nearly constant. It comes from oil under suction just below the disk. Before, that oil was pulled up by the disk, and the disk down by the oil. With the switch the disk lets go, and the same pull comes from the other oil, which feels no reaction.
- So the oil moves nearly as before, but **the disk no longer feels the suction of the oil under it**. The reported load is the true reaction to the force used, and still it is wrong by that amount.
- The moment on the moving bodies also changes, by 18 % of the disk torque. This sum holds disk and collector tank together, so it cannot be put on the disk alone.
- The particle ledger closes at every step.

## Premises ([premises.json](premises.json), before the code)

None of the twelve fast particles of M1-073 was outside the region, and the switch would have changed 0 of the 207 J/kg that suction did on them. The runs confirm this on new particles.

## Small checks

| check | result | met |
| --- | --- | --- |
| option off: `both_4mm` of M1-073 again | 61 states, 5 frames and all series byte for byte the same; all 26 earlier kernels compile to the same code | yes |
| still water | pressure within 0.6 %, fastest 0.03 mm/s (limit 9.90), none lost | yes |
| disk at rest, 4 mm | force on the walls 1.000 of the weight, no oil in walls, fastest 0.137 m/s as without | yes |
| ring drag, 2 mm | 0.775 with and without (0.75 to 1.25) | yes |
| ring drag, 4 mm | 0.439 with and without | **no**, missed without the term too |
| device against host, F64 and F32 | 7 tests; 6 of them failed before the code, two of those through faults of the tests themselves | yes |

Restart files carry the case settings in their head, so they differ from older ones by a setting that came with M1-072.

## The option

- `wcsph.tension_control`, default off. Reached from the case file through `build_solver` and `Solver::from_particles`; the splash runs used it that way, and it is in their run records. Refused together with `scheme_profile`.
- **Remove it** when a recorded scheme decision (M1-032) settles the treatment of suction, or if M1-035 runs without it.
- **Cost per step**, three alternating pairs on a card of its own: 4 mm 12.4 to 13.3 ms (+7 %), 2 mm 87 to 98 ms (+12 %). **Memory:** 8 bytes per oil particle, 2.7 MB at 2 mm.

## Our shifting beside that of delta-plus SPH

Ours stays, as planned. Their column is from [arXiv 2505.10215](https://arxiv.org/abs/2505.10215) (eqs. 13 to 15), [2608.22269](https://arxiv.org/abs/2608.22269) and [2511.08700](https://arxiv.org/abs/2511.08700) (eq. 12), not from the first papers.

| | ours | delta-plus SPH |
| --- | --- | --- |
| direction | down the gradient of particle concentration | the same |
| clump term 0.2 (W / W(dx))^4 | yes | in 2608.22269 yes, in 2505.10215 not written |
| size | 2 h times the **particle's own speed** | 2 h times the **highest speed** of the flow |
| cap | 0.05 spacings per step (about 15 m/s at 2 mm, so never in reach) | half the highest speed |
| free surface | by kernel sum: below 0.4 none, 0.4 to 0.9 only along the surface | by the surface test: in the region only along the surface |
| at walls | as elsewhere | as elsewhere; wall particles do not shift |
| **velocity and density follow the shift** | **no** | yes in 2511.08700, which takes it from Sun et al. 2019 |

**Possible follow-up, not built:** the last row. Those terms carry momentum and mass along with the shift. Here a particle is set back each step while its velocity keeps growing, which is what these terms are about. Whether they would stop it is not shown.

## Sources

- **Read in full:** arXiv 2505.10215, [2611.41376](https://arxiv.org/abs/2611.41376), 2608.22269, [2307.05479](https://arxiv.org/abs/2307.05479), 2511.08700. **In part:** [Krimi et al. 2020](https://www.mdpi.com/2073-4441/12/11/3189).
- **Not read:** Sun et al. 2018 (the source of the switch), Sun et al. 2017 and 2019, Marrone et al. 2010. The switch is confirmed second-hand, in a paper by two of the same authors.
- **Not confirmed:** the upper value of the surface test (0.75 or 0.8, hardly matters here), and whether wall particles count in it.
- 2511.08700 calls the loss of momentum small and says shifting reduces it. Extracts of two papers that we could not open call it the main drawback. **In our case it is not small.** Our wall takes its pressure from the oil particle, so the switch removes the wall's pull almost wholly; with a wall pressure interpolated from the liquid, as in 2505.10215, the figure may differ.

## Forecast against result

- Right: the stop and its range, ring, still water.
- **Wrong: the dipped rim is covered more, not less.** The size of the momentum error was not foreseen.
- Cost was 7 to 12 %, forecast 10 to 20 %.

## What still blocks M1-035

1. The stop at the speed limit. It now comes from thin oil held in the rim of the disk and pulled by the wall.
2. Oil in the disk and the tank, up to about one spacing at 2 mm.
3. With this term also the loads: they cannot be used while the momentum error is above 5 %.

**Our reading (LLM-built; the planner decides):** do not carry this term into M1-035. It misses the oil that matters and spoils the loads. The fast oil sits in the wall, is pulled by the wall and is held by shifting, so the wall model and the shifting terms are the better leads.

## Runs, and what went wrong on the way

- All solver runs at revision 4cd74c5. Device time about 2.4 h of the 8 allowed; 2 mm run 76 min beside another job.
- The first run of the disk at rest was stopped after two minutes and started again: the runner wrote no frames, so the depth of oil in walls could not have been read.
- The session broke off during the 2 mm run; the run went on undisturbed under its lease.
- A second run of the analysis gives identical files.

## Reproduce

```sh
cargo build --release
python3 validation/runs/M1-078/make_cases.py . CASES_OF_M1_073 CASES_OF_M1_056 CASES
python3 validation/runs/M1-078/make_watch.py WATCH_SRC && (cd WATCH_SRC && cargo build --release)
# under a gq lease on an RTX A2000; WATCH: the program just built
validation/runs/M1-068/run.sh WATCH CASES_OF_M1_073 OFF REVISION both_4mm
validation/runs/M1-078/run_small.sh target/release/particlesimulation CASES RAW still/tension rest/both_4mm rest/tension_4mm
# exit 1 of the ring: its steady check, not used
validation/runs/M1-078/run_small.sh target/release/particlesimulation CASES RAW ring/both_4mm ring/tension_4mm ring/both_2mm ring/tension_2mm
validation/runs/M1-068/run.sh WATCH CASES/splash RAW REVISION tension_4mm tension_2mm
WATCH replay CASES/splash/tension_2mm.json RAW/tension_2mm/full.state_0000019818.bin RAW/tension_2mm/replay.csv 20950 224276 125721 131512 218148 130893 224277 125714
# needs commits 2d893c0, 8f98e28, 8aaed46, d4d2b07 and 7030c94 in the repository; WALLS_2MM: WATCH walls on the 2 mm case; PAIRS: the cost pairs
python3 validation/runs/M1-078/analyse.py RAW OFF RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 RAW_OF_M1_073 WALLS_2MM.bin PAIRS
```
