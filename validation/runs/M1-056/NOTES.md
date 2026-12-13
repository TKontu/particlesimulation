# M1-056: a wall that slides past the oil no longer pushes it away

LLM-built (R25/A34 executor), not expert-reviewed. One run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs.

## Answer

- **Oil reaches the window at 2 mm: 2.34 mL in 0.3 s** (293 particles), against 0.016 mL before. At 4 mm none in 0.15 s, but 4.1 mL is thrown above the axis, where before there was none.
- **The gap closes by the rule at both spacings, but the contact is thin.** At the end only about 13 to 15 % of the first layer on the disk is filled. The rule was too easy here.
- **The drag is right at 2 mm (0.75) and 1.5 mm (0.90), too low at 4 mm (0.42).** All three came out in the range predicted before the runs.
- **The disk still moves far too little oil:** its torque is 0.028 N m at 2 mm, a tenth of the laminar estimate of M1-051 (0.28).
- **No leak.** At 2 mm 4 to 12 particles sit inside the disk in a frame, at most 0.28 spacings deep. None in the tank or the housing walls.

seen: [summary.json](summary.json), [wall_push.json](wall_push.json).

![Oil at the end of four runs, before and with the new rule](splash.png)

Cut through the disk's thickness, seen from the side. Top: the case. Bottom: the oil under the disk. The dots drawn inside the disk at 2 mm entered through its flat sides and are at most 0.1 spacings deep.

## The splash case

| run | end [s] | torque on disk [N m] | fastest oil [m/s] | above the axis, off the disk [mL] | at the window [mL] | first layer on the disk filled |
| --- | --- | --- | --- | --- | --- | --- |
| before, 4 mm | 0.15 | 0.024 | 1.4 | 0 | 0 | 0 |
| **new rule, 4 mm** | 0.15 | 0.034 | 5.1 | 4.1 | 0 | 15 % |
| before, 2 mm | 0.30 | 0.019 | 3.1 | 0.06 | 0.016 | 0 |
| **new rule, 2 mm** | 0.30 | 0.028 | 7.6 | 9.8 | **2.34** | 13 % |

"Before" is the opt-in scheme of M1-051. The rim runs at 8.4 m/s. No run stopped; the particle ledger closed on every step.

- About half of the window oil arrives in a first burst between 0.09 and 0.14 s. After 0.15 s it is 8.5 mL/s. M1-051 put the smallest flow M1-035 could tell from zero at about 20 mL/s.
- **The low torque fits the thin contact:** 0.28 N m x drag 0.75 x 13 % contact = 0.027 N m. Where oil touches the disk the wall now drags about right; too little oil touches it.

## Where the answer is known

| closed ring, first 14 ms | 4 mm | 2 mm | 1.5 mm |
| --- | --- | --- | --- |
| before (M1-051) | 5.03 | 3.07 | 2.54 |
| **new rule** | **0.42** | **0.75** | **0.90** |
| predicted before the runs | 0.46 | 0.79 | 0.94 |
| the same without dissipation between oil layers | 0.45 | 0.75 | 0.86 |

- Right is 0.75 to 1.25. **2 mm passes by a hair (0.753).**
- **4 mm cannot be right with any wall rule that adds no numerical drag.** Friction reaches 0.3 spacings into the oil in that time. The cause there is the spacing, not the limiter
  between oil particles: the last two rows agree.
- Towards finer spacings the limiter between oil particles starts to add drag: 1.12 against 0.95 at 1 mm, by the model only.

![Drag in the ring against the spacing](drag.png)

| walls that do not slide, or slowly | without the option | with it |
| --- | --- | --- |
| disk at rest, force on all walls / weight of the oil | 1.000 | 1.000 |
| disk at rest, fastest oil in the second half [m/s] | 0.117 | 0.136 |
| committed Couette case, torque error (limit 3 %) | -4.6 % | -4.6 % |
| committed Couette case, profile error (limit 3 %) | 0.2 % | 0.2 % |

Both checks pass by the rules. The Couette torque misses its 3 % with the opt-in scheme either way; the option does not change it. M1-054 found the same 4.6 % for
every set with the limiter and traced it to the viscous torque. The oil at rest still moves at 0.1 m/s with
both, a property of the opt-in scheme in this case that was not looked into.

## The premises

1. **True: the push comes only from du and beta of the wall pairs.** For a sliding flat wall the new rule gives 0 push and 0 Riemann drag at every height; today it is 9520 m/s2 at half a
   spacing. Oil that hits the wall head-on feels the same force as before.
2. **True: the rates kernel gets the normals in every wall mode** and the motion kernel turns them. The scene case filled in zeros; with the option it now gives real ones.
3. **True: disk, box and housing give a normal for every wall particle.** At an edge or corner lie 11 556 of 90 952 wall particles at 4 mm (13 %) and 23 148 of 364 146 at 2 mm (6 %). Gears give none.

**Option off repeats M1-051 exactly:** the 4 mm splash run and the 4 mm ring agree in every recorded number, the five splash frames byte for byte.

## Proposal for M1-035

1. **By the rule committed before the runs: start.** At least 1 mL at the window at 2 mm, right drag at 2 and 1.5 mm, no leak.
2. **Our advice is to wait with the long runs.** With a tenth of the expected torque they would most likely show far too little oil, at a cost of days.
3. **First find out why the oil leaves the disk.** A guess, not tested: two settings of the opt-in scheme (`wall_pressure_non_negative` at walls,
   `tensile_pressure_floor_pa` = 0 between oil particles) do not let pressure fall below that of the air. To turn a friction layer with the rim takes
   about 1000 Pa; the oil's own weight gives 175 Pa at the lowest point. The oil would then be flung off and nothing draws new oil in. In M1-051 these two settings made no difference,
   but there the wall's push hid them.
4. **Test it** with the new rule and one of the two off at a time: 2 minutes per run at 4 mm, 1 hour at 2 mm. A run may stop on the speed limit; that is a result too.
5. 4 mm is too coarse for this case. Use 2 mm or finer. At the speed measured here 3 s at 2 mm take about 10 h.

**Against the references:** by the term map of M1-057 SPHinXsys also damps only along the wall normal and gives no push for sliding, but its force points along the normal, up to 2.4
times stronger for oil that hits the wall. That difference is for M1-059; it does not matter for sliding.

## Limits

- 0.3 s is short, and the disk is at full speed for 0.2 s of it. The window flow is not a steady value.
- The torque estimate is a flat-surface formula, not a reference value.
- On a curved wall the rule leaves a small error: oil turning with the disk is pushed off with at most 29 m/s2 at 4 mm and 14 at 2 mm, where turning with the rim needs 883.
- Beside an edge some wall particles carry the normal of the other face, so oil sliding there may still feel part of the push. Not measured.
- The rule needs the limiter and wall normals. Tank, gear sump, tank drain, dam break and scenes with gears refuse it; their fixed walls may push sliding oil in the same way.
- The memory figure in the 2 mm record (11.4 GB) is the fall in free memory of a card that others may use too. Our process held 0.6 GB.

**The option goes** when a recorded scheme decision (M1-032, decision 0012) settles the wall treatment, or with the limiter itself.

## Reproduce

```sh
python3 validation/runs/M1-056/wall_push.py
python3 validation/runs/M1-056/make_cases.py . CASES
# under a gq lease on an RTX A2000, 1.2 h in all; the ring and Couette runs exit with 1 (ring: the steady check does not apply to a start-up)
validation/runs/M1-051/run.sh BINARY CASES RAW splash/opt_4mm ring/opt_4mm ring/new_4mm ... splash/new_2mm
python3 validation/runs/M1-056/analyse.py RAW RAW_OF_M1_051
```
