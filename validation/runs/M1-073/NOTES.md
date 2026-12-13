# M1-073: viscous no-slip at moving walls with a cavitation floor

LLM-built (R26/A2 executor), not expert-reviewed. One run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs.

## Answer

- **Does the 2 mm run reach 0.30 s? No.** It stops on the speed limit at 0.150 s (without the two rules: 0.162 s). One run each, so the order may be chance.
- **Does enough oil stay? Not shown, because the run stopped.** Until then the disk held more oil: 53 % of the dipped rim covered against 40 % in the same time (limit 50 %), but 49 % in the last state. Torque 0.152 N m (limit 0.10).
- **Does oil stay out of the walls? No at 2 mm** (0.99 spacings into the collector wall, as before; limit 0.5). Yes at 4 mm (0.38, before 0.61).
- **What the floor did: nothing at 4 mm**, where the run is byte for byte the one without it. At 2 mm it is idle by the rule: 3 particles below -100 kPa in 31 states, none of the fast ones ever.
- **What no-slip did:** all of the difference at 4 mm. More oil on the rim, less torque. It did not remove the fast oil; at 2 mm there was more of it.
- **M1-035 cannot start. The stop comes first.** Next is the ruled step, the DualSPHysics-like profile.

seen: [summary.json](summary.json).

![Rim coverage, torque and fastest oil against time at 4 and 2 mm. Floor alone lies on the run without it, both together on no-slip alone. With no-slip the rim is better covered and the torque lower; both 2 mm runs stop when the fastest oil reaches 10 m/s](contact.png)

## The runs

Suction everywhere, new update order, shifting as today. Means are from 0.10 s; `*` = to the stop. Bold: misses its limit.

| | limit | 4 mm, without | 4 mm, floor | 4 mm, no-slip | 4 mm, both | 2 mm, without | 2 mm, both |
| --- | --- | --- | --- | --- | --- | --- | --- |
| end [s] | 0.15 / 0.30 | 0.15 | 0.15 | 0.15 | 0.15 | **stopped 0.162** | **stopped 0.150** |
| filled share, mean / last [%] | 50 | 78 / 74 | the same | 96 / 87 | as no-slip | 56 * / 53 | 64 * / 60 |
| dipped rim, mean / last [%] | 50 | **40 / 41** | the same | 57 / 56 | as no-slip | **39 * / 34** | 53 * / **49** |
| torque [N m] | 0.10 | 0.251 | the same | 0.200 | as no-slip | 0.170 * | 0.152 * |
| at the window [mL] | 1 | **0.58** | the same | **0** | as no-slip | 14.2 | 9.2 |
| deepest oil in a wall [spacings] | 0.5 | **0.61** | the same | 0.38 | as no-slip | **1.00** | **0.99** |
| clumps [%] | 5 | 0.2 | the same | 0.2 | as no-slip | 0.1 | 0.1 |
| spread of the bath [%] | 2 | **2.6** | the same | **2.3** | as no-slip | 0.5 | 0.6 |
| false pressure in the bath, mean / scatter [Pa] | 200 / 881 | -152 / 438 | the same | 3 / 232 | as no-slip | -7 / 159 | -11 / 100 |

"The same" and "as no-slip" are byte-identical frames and states (66 files each). The runs without are those of M1-065, read with the same code. The particle ledger closed on every step. M1-072 was not merged when this was written, so it is not compared.

**The two 2 mm runs over the same time, 0.10 to 0.145 s** (added after the runs, no role in the verdict):

| | without | both |
| --- | --- | --- |
| filled share [%] | 57 | 64 |
| dipped rim [%] | 40 | 53 |
| torque [N m] | 0.176 | 0.153 |
| oil above 9 m/s, particles per state | 1.3 | 4.8 |

More contact with less torque shows at both spacings. The reason is not known; the ring below shows no weaker drag.

## Ring drag

Impulse on the oil in the first 14 ms over the exact value; right from 0.75 to 1.25. Only the wall velocity differs from the stored mirror runs of M1-056, which keep both floors at 0 and the old update order.

| | mirror | no-slip |
| --- | --- | --- |
| 4 mm | 0.42 | 0.44 |
| 2 mm | 0.753 | 0.775 |

3 to 4 % more drag. Right at 2 mm, still too low at 4 mm. As expected: the first layer sits at half a spacing, where the mirror is nearly right already.

![Cut through the disk at 145 ms, 2 mm, coloured by pressure, without the two rules and with them. The rim is better covered with them, but the same lone particles under suction ride over the top](splash.png)

## Which particles are too fast, and what drives them

The last 1396 steps before the limit (9.5 ms) were replayed from a saved state, with the same step, particle and speed at the end. The forces add up to the change of velocity on the device to 1.2e-6.

- **Who:** the particle named by the solver (id 137503) and eleven more above 9 m/s; the rim moves at 8.43 m/s. All are on the side going down. Five end inside the disk surface, up to 0.5 spacings deep. Two are loose drops off the rim.
- **Suction does the work again**, in J/kg over the 9.5 ms:

| | suction from oil | suction from the wall | dissipation | viscosity | gravity | change of u²/2 |
| --- | --- | --- | --- | --- | --- | --- |
| named particle, 8.20 to 10.0 m/s | **19.4** | -3.7 | -0.6 | 0.7 | 0.7 | 16.5 |
| all twelve together | **132** | 74.8 | -47.6 | -73.0 | 9.0 | 94.3 |

- The largest term is suction from oil for seven, from the wall for four, gravity for one.
- **The viscous drag works against it, but is too weak:** -67.5 J/kg from the wall on all twelve, about half of what suction from oil adds.
- **The floor is out of reach.** The lowest pressure on any of the twelve in any step is -21 kPa. For ten of them the median lies between -1.3 and -2.5 kPa, much as in M1-068.
- The named particle is not held back by shifting (0.05 m/s). Six of the twelve are, by 0.3 to 1.0 m/s; four of these move with the rim while their stored velocity is 0.7 to 1.1 m/s higher.

## What this says about the next ruled step (LLM-built; the planner decides)

- A cut of suction at the wall alone would remove 75 of the 207 J/kg. Most comes from other oil, and the named particle got nothing from the wall. So the profile has to change how oil pulls oil, not only the wall.
- This suction is a few kPa. No physical cavitation pressure reaches it; only a numerical rule can.
- Keep no-slip as a candidate for the profile: it covers the rim better and costs nothing measurable. It is not a cure.

## What was wrong, and the fix

- A scene case with `wall_velocity` = extrapolated ran with depth 0 at every wall particle. The ghost velocity was then the wall's own velocity, with no message. Now normals and depths reach the solver whenever this rule is chosen (`build_solver` to `Solver::from_particles`). Cases without normals (gears) refuse it. No committed scene case used it.
- The test failed before the fix: 72 % of the largest acceleration off, and equal to the depth-0 rule to 2e-10. Now 2e-10 (f64) and 6e-7 (f32) off the right rule, at the start and after a turn of the disk (tests/no_slip_at_scene_walls.rs).
- With the mirror the stored run `both_off_4mm` is repeated byte for byte, 66 files.
- **More than the viscous force changes.** The same ghost velocity goes into the limited dissipation (by up to 2.2 times for oil nearer than half a spacing that closes on the wall) and into the density rate (up to 1.3 times); [premises.json](premises.json). Changing that would change the committed Couette case or need a new option. So "no-slip" here is all three together, and they are **not told apart**. Wall dissipation did +21 J/kg on the twelve particles.

## Cost

- No cost that can be told from noise: both rules against neither, 0.80, 0.87 and 1.04 times the time per step at 4 mm, 1.05 and 0.87 at 2 mm. Other jobs shared the card. No new buffer on the device.

## Limits

- The floor alone and no-slip alone were not run at 2 mm. That the floor is idle there rests on states 5 ms apart and on the replay of the last 9.5 ms.
- Runs made at revision 49809e6, solver code of commit dca0ec5. SHA-256: `kernels/wcsph.cu` 360868f55899574b88694f821313a47dccb5e0b949db6df9cfd9aad0f17818d7, `crates/particlesimulation/src/scene.rs` ed2b565ce931d967e24774f523293306ab25c88cc2483504ea4b924252f48c6d.
- Device time 1.02 h for the splash, ring and check runs, on a shared RTX A2000; replay, cost pairs and tests on top.

## Reproduce

```sh
python3 validation/runs/M1-056/make_cases.py . CASES_056
python3 validation/runs/M1-062/make_cases.py . CASES_062
python3 validation/runs/M1-065/make_cases.py CASES_062 CASES_065
python3 validation/runs/M1-073/make_cases.py CASES_065 CASES_056 CASES
python3 validation/runs/M1-073/premises.py RAW_R25          # folder with M1-065-out and M1-068-out
cargo build --release
python3 validation/runs/M1-073/make_watch.py WATCH_SRC && (cd WATCH_SRC && cargo build --release)
# under a gq lease on an RTX A2000; WATCH: the program just built
validation/runs/M1-068/run.sh WATCH CASES_065 PREMISE REVISION both_off_4mm
validation/runs/M1-051/run.sh target/release/particlesimulation CASES RAW ring/noslip_4mm ring/noslip_2mm   # exit 1: steady Couette check, not used
validation/runs/M1-068/run.sh WATCH CASES RAW REVISION noslip_4mm floor_4mm both_4mm both_2mm
WATCH replay CASES/both_2mm.json RAW/both_2mm/full.state_0000020552.bin RAW/both_2mm/replay.csv 22050 137503 130120 130887 143121 200167 210848 216586 217362 217516 217825 217830 222867
# needs commits 2659dfe, 8f98e28, 8aaed46, d4d2b07 and 2d893c0 in the repository; WALLS_2MM: WATCH walls CASES/both_2mm.json
python3 validation/runs/M1-073/analyse.py RAW PREMISE RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 WALLS_2MM.bin COST
```
