# M1-068: no suction only where there is little oil

LLM-built (R25/A47 executor), not expert-reviewed. One run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs.

## Answer

- **Does the 2 mm run reach 0.30 s? No.** It stops on the speed limit at 0.139 s. That is earlier than with suction everywhere (0.162 s) and with the density reset (0.165 s). One run each, so the order may be chance.
- **Does the disk hold its oil? Not shown, because the run stopped.** Until then it held as much as before: torque 0.173 N m (limit 0.10), dipped rim 40 % covered (limit 50 %).
- **Does oil stay out of the walls? No.** It gets 0.95 spacings into the collector wall and 0.78 into the disk. The limit is 0.5. This option was not meant to help there.
- **M1-035 cannot start. The stop comes first.**
- **The threshold is not the problem.** Of the eight particles above 9 m/s at the stop, seven were never below 0.56 in the last 9 ms. Their sums (0.57 to 0.89) are those of ordinary oil on the rim, so no threshold can tell them apart without drying the rim.
- **What drives them is suction, from other oil and from the disk.** For most of them particle shifting keeps it going: it sets the particle back in every step and leaves its velocity as it is.

seen: [summary.json](summary.json).

![Rim coverage, torque and fastest oil against time, at 4 and 2 mm, for suction everywhere, the density reset and this option. Coverage and torque are nearly the same in all three; all 2 mm runs stop when the fastest oil reaches 10 m/s, this one first at 139 ms](contact.png)

## The runs

Both floors off, new update order, no reset. Means are from 0.10 s; `*` = to the stop. Bold: misses its limit.

| | limit | 4 mm | 4 mm, suction everywhere | 2 mm | 2 mm, suction everywhere | 2 mm, reset |
| --- | --- | --- | --- | --- | --- | --- |
| end [s] | 0.15 / 0.30 | 0.15 | 0.15 | **stopped 0.139** | stopped 0.162 | stopped 0.165 |
| filled share, mean / last [%] | 50 | 79 / 65 | 78 / 74 | 55 * / 53 | 56 * / 53 | 58 * / 58 |
| dipped rim, mean / last [%] | 50 | **44 / 39** | 40 / 41 | **40 * / 42** | 39 * / 34 | 43 * / 44 |
| torque [N m] | 0.10 | 0.250 | 0.251 | 0.173 * | 0.170 * | 0.174 * |
| at the window [mL] | 1 | **0.70** | 0.58 | 6.9 | 14.2 | 15.2 |
| deepest oil in a wall [spacings] | 0.5 | **0.53** | 0.61 | **0.95** | 1.00 | 0.99 |
| clumps [%] | 5 | 0.3 | 0.2 | 0.1 | 0.1 | 0.1 |
| spread of the bath [%] | 2 | **2.6** | 2.6 | 0.5 | 0.5 | 0.5 |
| false pressure in the bath, mean / scatter [Pa] | 200 / 881 | 29 / 436 | -152 / 438 | -23 / 128 | -7 / 159 | -15 / 62 |

The comparison runs are those of M1-065 and M1-064, read with the same code and each with the disk centre of its own case. The particle ledger closed on every step. Less oil at the window at 2 mm goes with the earlier stop.

![Cut through the disk at 135 ms, 2 mm, coloured by pressure, with suction everywhere and with suction only where there is enough oil. The rim looks the same in both; the lone drops in the air are dark red in the right picture](splash.png)

## Which particles are too fast, and what drives them

The last 1275 steps before the limit (8.7 ms) were replayed from a saved state. The replay ends with the same error, step and speed as the run. The force of every step was split on the host; the parts add up to the change of velocity on the device to 1e-6.

- **Who:** the particle named by the solver (id 147692) and seven more above 9 m/s; the rim moves at 8.43 m/s. All eight are on the side going down, 46 to 118 degrees before the lowest point: oil that has ridden over the top. At the end five of the eight lie inside the disk surface, 0.1 to 0.5 spacings deep.
- **Suction does the work**, in J/kg over the 8.7 ms:

| | suction from oil | suction from the wall | dissipation | viscosity | gravity | change of u²/2 |
| --- | --- | --- | --- | --- | --- | --- |
| named particle, 7.97 to 10.0 m/s | **23.2** | 5.7 | -3.9 | -7.2 | 0.5 | 18.3 |
| all eight together | 75.9 | **88.2** | -46.8 | -48.7 | 4.5 | 73.1 |

- No pair pushed: every pair pressure on these particles was suction in every step. The largest term is suction from oil for five of them and from the wall for three.
- For the named particle all of this happened above the threshold. Its sum was never below 0.797.

**Why suction does not bring them to rest (added after the runs, no role in the verdict).** A round wall should pull a particle inwards, not forwards. Here it also pulls all eight forwards, with 86 to 301 m/s² on average. The way they really make shows why:

| particle | stored velocity along the rim [m/s] | set back by shifting [m/s] | way made [m/s] | rim at that radius [m/s] |
| --- | --- | --- | --- | --- |
| 131678 | 9.27 | -0.90 | 8.37 | 8.36 |
| 131823 | 9.18 | -0.76 | 8.42 | 8.39 |
| 218140 | 9.33 | -0.94 | 8.40 | 8.38 |
| 147692 (named) | 9.13 | -0.45 | 8.68 | 8.40 |
| 131506 | 8.71 | -0.54 | 8.17 | 8.44 |
| 124763 | 9.28 | -0.33 | 8.95 | 8.46 |
| 142120 | 8.38 | 0.02 | 8.40 | 8.47 |
| 130889 | 8.32 | 0.02 | 8.34 | 8.56 |

- The first three **do not overtake the rim at all**. They sit in a fixed place between the wall particles. The wall particles in front pull them, shifting puts them back, and the velocity grows although they do not move along the wall.
- For six of the eight shifting takes back 0.3 to 0.9 m/s. For the last two it does not act, so it is **not the whole cause**.
- That shifting causes the growth is our reading of the numbers. It is not tested by a run without it.

## A side effect of the option

- A drop in the air whose suction is floored is not pulled together any more, so its density keeps falling. At 0.12 s 450 particles were below -20 kPa (36 with suction everywhere), the lowest at -1.5 MPa, a density 17 % too low.
- While such a particle is alone this does no harm. When it joins more oil its sum passes 0.56 and the whole suction acts at once. At 0.12 s 17 particles were in that state. We did not see it drive the eight fast ones.

**My forecast was half right.** It said "delayed, not cured" and that the leak stays. The stop was not even delayed.

## Proposal (LLM-built; the planner decides)

**One change to try: no particle shifting for oil that has a wall particle in reach,** as an opt-in, with suction everywhere and without this option.

- It is a reference form. DualSPHysics has it as its mode "nobound" (v5.4.0, `JSphCpu.cpp:945`, `JSphShifting.cpp:418`), and its splash runs of M1-058 used no shifting at all. SPHinXsys shifts only inside the liquid ([term map](../../../docs/research/scheme-term-map.md)).
- First in a replay from the saved state here: does the named particle stop gaining speed? Then 4 mm and 2 mm with the same limits.
- It may cost evenness of the particles at the wall, so clumps and the leak must be read beside it.

This option did not do its job. It stays off, and can be removed once another rule is chosen.

## The option

- `no_suction_below_kernel_sum`, default 0 (off). `Solver::step` calls `ps_kernel_sum` once per step on the new neighbour lists, before the forces; the rates kernel reads the sums in both passes. It stands in the case file and in the run record. Refused beside either floor for all particles.
- With every particle below the threshold the solver gives the two old floors bit by bit, with none the run without floors, in both precisions, update orders and wall pressure rules (tests/floor_by_kernel_sum.rs).
- Device and host sums agree to 1.3e-15 (f64) and 1.1e-7 (f32). Off: the stored 4 mm run is repeated byte for byte, 66 files.
- Wall pressure "adami": the mean at a wall particle sees the pressures as they are; the floor acts pair by pair. Not used in these cases.
- **Cost: 13 to 14 % more time per step** (three pairs at 4 mm, two at 2 mm, e.g. 250 against 286 ms at 2 mm on a shared card). One number (8 bytes) more per oil particle on the device, 2.8 MB at 2 mm. Nothing more to save for M1-063: the sums are found anew in every step.
- It is removed, or made the default, when M1-032 settles tensile control; removed too if M1-035 runs on another rule.
- **A form of our own** (decision 0013, item 4): SPHinXsys resets the density, DualSPHysics switches wall particles off.

## Limits

- The solver of the runs is commit 68de321, unchanged since. SHA-256: `kernels/wcsph.cu` 99d27ad58d0d4a3f49659136c4c52524f36740a00905bba760b6c7bd1a3bcc68, `crates/particlesimulation/src/wcsph.rs` c85af433dab59a79a7ebefbc521ec5ad130cbc9d0f89782a4083e3d5006a1b84.
- States are 2.5 ms (4 mm) and 5 ms (2 mm) apart. The eight particles are those above 9 m/s at the stop; others that were fast earlier were not followed.
- Other jobs shared the card during all runs, so run times say nothing about cost; the pairs above ran one after another.
- Device time about 2.6 h on a shared card: 1.7 h for the two splash runs, the rest premise runs, replay, cost pairs and tests; the GPU test suite comes on top.

## Reproduce

```sh
python3 validation/runs/M1-062/make_cases.py . CASES_062
python3 validation/runs/M1-065/make_cases.py CASES_062 CASES_065
python3 validation/runs/M1-068/make_cases.py CASES_065 CASES
(cd validation/runs/M1-068/watch && cargo build --release)
WATCH walls CASES/thin_2mm.json WALLS_2MM.bin                  # WATCH: the program just built
python3 validation/runs/M1-068/forecast.py RAW_OF_M1_065 RAW_OF_M1_064 WALLS_2MM.bin
# under a gq lease on an RTX A2000
validation/runs/M1-068/run.sh WATCH CASES RAW REVISION thin_4mm thin_2mm
WATCH replay CASES/thin_2mm.json RAW/thin_2mm/full.state_0000019084.bin RAW/thin_2mm/replay.csv 20400 147692 218140 131823 142120 131678 124763 130889 131506
# needs commits 2659dfe, 8f98e28, 8aaed46 and d4d2b07 in the repository
python3 validation/runs/M1-068/analyse.py RAW RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 WALLS_2MM.bin COST
```
