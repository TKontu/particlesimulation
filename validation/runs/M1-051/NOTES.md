# M1-051: why no oil reaches the window

LLM-built (R25/A32 executor), not expert-reviewed. One run per setting. No flow is compared with the measured 177.5 mL/s. Rules: [RULES.md](RULES.md), committed before the runs.

## Answer

- **By the rules: cannot be told.** No single setting makes the 4 mm case work, and 2 mm does not help either.
- **Beyond the rules, the runs point to one setting: the dissipation limiter at the moving wall.** It pushes the oil off the disk, so the disk turns in an
  empty gap. Without the limiter the disk does throw oil, but for the wrong reason: the oil is then hundreds of times too viscous.
- **Window at 2 mm: 2 particles, 0.016 mL in 0.3 s**, where we asked for 1 mL.
- **M1-035: do not start**, at any spacing. The limiter at walls must be corrected first.

seen: [summary.json](summary.json), [wall_push.json](wall_push.json).

![Oil at the end of three runs, and the gap under the disk](splash.png)

Cut through the disk's thickness, seen from the side. Top: the case; bottom: the oil right under the disk.

## 4 mm: one setting changed at a time

| run | end [s] | torque on disk [N m] | fastest oil [m/s] | above the axis, off the disk [mL] | at the window [mL] | nearest oil to the disk [mm] |
| --- | --- | --- | --- | --- | --- | --- |
| **opt-in** | 0.15 | 0.024 | 1.4 | 0 | 0 | 6.8 |
| without limiter | **stopped 0.109** | 1.44 * | 10.0 | 83 | 2.0 | 1.1 |
| without density diffusion | 0.15 | 0.024 | 1.6 | 0 | 0 | 6.8 |
| without shifting | 0.15 | 0.025 | 2.4 | 0 | 0 | 6.9 |
| without wall pressure floor | 0.15 | 0.024 | 1.4 | 0 | 0 | 6.8 |
| without tensile floor | 0.15 | 0.025 | 9.8 | 0 | 0 | 6.7 |
| FP64 | 0.15 | 0.024 | 1.4 | 0 | 0 | 6.8 |
| with the M1-047 wall density | 0.15 | 0.024 | 1.3 | 0 | 0 | 6.9 |
| **default** | **stopped 0.097** | 0.63 * | 10.3 | 42 | 0 | 1.9 |
| default with limiter | **stopped 0.098** | 0.045 * | 9.9 | 0 | 0 | 6.3 |
| default with tensile floor | 0.15 | 1.31 | 8.6 | 13 | 0.5 | 3.7 |
| **opt-in, 2 mm** | 0.30 | 0.019 | 3.1 | 0.06 | 0.016 | 3.0 |

Torque: mean from 0.10 s; * mean of the last 10 ms before the stop. The rim runs at 8.4 m/s. All stops are the speed limit. The particle ledger closed on every step.

- **Only the limiter matters.** With it the torque is 0.02 to 0.05 N m, without it 0.6 to 1.4. From the opt-in side nothing else moves it by more than 7 %.
- For scale: laminar friction on the dipped part of the disk would be about 0.28 N m (flat-surface formula, our estimate, not a reference value).

## The same settings where the answer is known

Start-up of a cylinder of the disk's size in a closed ring of the same oil, first 14 ms (the time oil passes the disk). Drag divided by the exact value; right is 0.75 to 1.25.

| scheme | 4 mm | 2 mm | 1.5 mm | 1 mm |
| --- | --- | --- | --- | --- |
| opt-in | 5.0 | 3.1 | 2.5 | 2.0 |
| default | 38 | 29 | 26 | 18 |

- **No setting drags correctly at any spacing tested.** All settings with the limiter give 4.9 to 5.0 at 4 mm and 3.0 to 3.1 at 2 mm, all without it 38 and 29.
- **The disk does not slip in a full ring: it drags too hard.** There the oil cannot get away from the wall. In the splash case it can.
- Without the limiter the numerical viscosity is c h / 9, from the pair formulas: 570 times that of the oil at 4 mm, 214 times at 1.5 mm. The measured
  steady torque ratio in the ring at 4 mm is 569. No affordable spacing repairs that.
- Steady slow Couette with 6 particles across: torque error -7 % (opt-in), +6 % (default). It did not reveal the problem, because there the numerical viscosity is
  small beside the real one. 6 is the smallest number that case allows; the oil layer on the disk is less than one.

## Why the limiter pushes the oil away

Found after the 4 mm runs, so this is an explanation, not a verdict by the rules.

- The wall's ghost particles move at twice the wall speed. Seen from an oil particle, those upstream come closer and those downstream move off, although the wall only slides past.
- Without the limiter the two sides cancel in the direction away from the wall. The limiter removes the term for the pairs that move off, so only a push remains.
- `wall_push.py` adds it up for a flat wall at rim speed: about 1000 times gravity at half a spacing, 24 times at 1.7 spacings, below gravity at 2.25 (4 mm). At 2 mm the push is
  twice as large at the same number of spacings: **refining shrinks the gap but never closes it.**
- **Prediction written down before the 2 mm run:** nearest oil at the end 1.5 to 2 spacings from the disk. Found: 1.51, at the edge of the range; 1.36 to 1.58 in the four frames.
- The real viscous friction is the same term in both schemes. The limiter acts only on the Riemann pressure term, at walls and between oil particles.

![Drag in the ring against the spacing, and the push away from a sliding wall](drag.png)

## Proposal for M1-035

1. **Do not start.** Opt-in: no oil at the window. Default: stops at 4 mm, and its drag is 26 times too high at 1.5 mm.
2. **First a code item:** for wall pairs, let the limited Riemann term see only the motion towards the wall (along the wall's normal), and leave sliding to the real
   viscosity. Scene bodies carry no wall normals today, so it needs them too. This is a defect of the opt-in limiter, reported here and not fixed.
3. **Test it** with the ring at 4 and 2 mm and the opt-in splash case at 4 mm: about 10 minutes on a shared A2000. Wanted: drag 0.75 to 1.25 and no gap at the disk.
4. The limiter also acts between oil particles and may still drag too hard there. If the ring stays above 1.25, that comes next.
5. Only then 2 mm, 0.3 s again. That run took 1.75 h here, so 3 s would take about 18 h; the estimates of M1-050 stand.

The other work with the limiter (dam break, drains) has fixed walls. Oil sliding past them feels the same push; how much it matters there was not checked.

## Limits

- The 2 mm run lasted 0.3 s. Oil was still piling up at the tank, so a later arrival is not excluded.
- The ring is closed, with a sudden start and a laminar answer without vortices. The drag band of 25 % is our choice.
- 2 mm was run with the opt-in scheme only. Nothing was repeated.
- **Not finished:** the rings at 0.5 mm. The opt-in one was stopped by us after 30 minutes because the 4 h of device time were used up (4.1 h in all, 3.6 h of it
  in the records); the default one never started. The card was shared, so no speed here is a clean measurement.

## Reproduce

```sh
python3 -I validation/runs/M1-051/make_cases.py . RAW/../cases
# under a gq lease on an RTX A2000; the ring runs exit with 1 because the steady check of the couette case does not apply to a start-up
validation/runs/M1-051/run.sh BINARY RAW/../cases RAW splash/opt_4mm ring/opt_4mm ...
python3 validation/runs/M1-051/wall_push.py
python3 validation/runs/M1-051/analyse.py RAW
```
