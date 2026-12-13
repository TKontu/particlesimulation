# M1-062: why so little oil stays on the turning disk

> **Correction, 2026-12-13 (planner, LLM-built; found in M1-064).** Every **4 mm** figure below for the filled share, the dipped rim, the pressure in the rim layer and the depth of oil in the disk is wrong. The analysis uses a disk centre at y = 138.4 mm, that of the 2 mm case; the 4 mm case has 136.4 mm. The 4 mm figures were not worked out again. Torque, oil at the window, stop times and all 2 mm figures are not affected. No verdict that decided something rests on the 4 mm figures. `summary.json` and the pictures are unchanged and carry the same fault.

LLM-built (R25/A39 executor), not expert-reviewed. One run per setting. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the runs.

## Answer

- **By the rules: neither setting, alone or together.** No run without them reaches "more oil stays on the disk", and our guess about suction does not pass its pressure test.
- **The rules could not settle it for both off.** Every run without the tensile floor stops on the speed limit, with both off at 33 ms (2 mm) and 60 ms (4 mm) of a 100 ms start-up. Most of the contact is lost later than that.
- **Beyond the rules, the runs point to the two together, at the rim.** Until it stops, the run with both off keeps its rim wet (79 % against 36 % filled at 2 mm, 36 % against 0 at 4 mm) and its torque
  follows the formula for a wetted disk. With both on, the rim runs dry during the start-up and stays dry.
- **M1-035: do not start.** With the settings the disk keeps too little oil, without them the run does not live.

seen: [summary.json](summary.json), [estimate.json](estimate.json).

![Filled share of the first layer and torque against time, at 4 and 2 mm](contact.png)

## The runs

| run | end [s] | first layer filled: all / rim / sides [%] | the base at that time | torque [N m] | the base | at the window [mL] |
| --- | --- | --- | --- | --- | --- | --- |
| 4 mm, both on | 0.15 | 20 / 0 / 32 | | 0.034 | | 0 |
| 4 mm, wall setting off | 0.15 | 19 / 0 / 30 | 20 / 0 / 32 | 0.033 | 0.034 | 0.64 |
| 4 mm, tensile floor off | **stopped 0.134** | 11 / 4 / 18 | 13 / 0 / 20 | 0.059 * | 0.040 | 0 |
| 4 mm, both off | **stopped 0.060** | 68 / 36 / 78 | 48 / 0 / 82 | 0.141 * | 0.051 | 0 |
| 2 mm, both on (M1-056) | 0.30 | 13 / 0.6 / 23 | | 0.028 | | 2.34 |
| 2 mm, tensile floor off | **stopped 0.074** | 49 / 7 / 70 | 37 / 0.6 / 66 | 0.066 * | 0.039 | 0 |
| 2 mm, both off | **stopped 0.033** | 95 / 79 / 101 | 75 / 36 / 104 | 0.051 * | 0.031 | 0 |

\* mean of the last 10 ms before the stop. The disk reaches full speed at 0.10 s. All stops are the speed limit of 10 m/s; the rim runs at 8.4. The particle ledger closed on every step.

- **The wall setting alone changes nothing** at 4 mm. That was expected: the tensile floor clips the wall pressure too. At 2 mm it was not run.
- **The tensile floor alone raises the torque, not the contact.** Its rim runs dry as well, at 2 mm a little later. At 4 mm it lived to 0.134 s and ended as thin as the base.
- **No leak.** The deepest oil in a wall is 0.39 spacings, in the disk, 2 mm, tensile floor off. At most 35 particles are in the disk at a time (2 mm, both on; M1-056 saw 12, in five frames only). Clumps: below 1 % of the oil near the disk in every run.

![Oil under the disk at 2 mm, coloured by pressure: 30 ms with both on and both off, 70 ms with both on and the tensile floor off](splash.png)

A cut at half the disk's width. Dotted: oil level at rest.

## Pressure next to the disk: suction not shown

- **The guess fails its test:** with both off the median pressure in the rim layer is +420 Pa at 2 mm and +1700 Pa at 4 mm. We asked for a value below 0.
- **The test was too weak for the question.** At the speed of the stop at 2 mm the friction layer needs about 150 Pa of suction (880 at full speed). The pressure of single particles there scatters by
  1500 Pa with both off and by 7500 Pa with both on. 26 to 30 % of the rim layer is below 0 with both off.
- With both on the oil at the rim does read far below the air (mean -4900 Pa at 0.03 s), but the floor keeps that from acting. A part of it is noise, a part may be the missing suction; we cannot separate them.
- **A second guess, not tested:** the floor turns noise into a push. Of a pressure that swings around 0 it keeps only the positive half. At 2 mm with both off, clipping would raise the mean by 50 to 360 Pa, two to five times
  the suction needed at that speed.

## Why the runs without the floor stop

- All four stops are alike: **the fastest oil is on the rising side, 52 to 77 degrees past the lowest point**, one to three spacings off the rim. The rim leaves the level at 41 degrees. So it is the film just pulled out of the
  bath, with -800 000 to +200 000 Pa on single particles. Oil would tear at about -100 000.
- The floor was added in M1-017 against this kind of stop in a thin sheet of the dam break. M1-054 found that our update order makes pressure waves grow once the limiter is on. Both fit; neither was tested here.

## The estimate of 0.28 N m

| assumption | check |
| --- | --- |
| area | 2910 mm2 of rim and 2930 mm2 of sides, at the level at rest. **Half of the torque is the rim's (0.143), half the sides' (0.134).** The formula for a rotating disk gives 0.098 for the sides, so the total is 0.24 to 0.28 |
| boundary layer | laminar (Re 8400 along the rim). Half speed is reached 1.6 mm from the disk, 1 % at 8 mm; there is 58 mm below and 40 mm beside the disk. Fits |
| still oil ahead of the disk | at full torque the bath in front of the tank would reach 0.36 m/s in 0.2 s, 4 % of the rim speed. Fits for the 0.3 s of a run, not for many seconds |
| time | oil passes the disk in 14 ms, so the value holds from about 0.11 s. During the ramp it grows with speed^1.5: 0.04 at 0.03 s, 0.10 at 0.05 s |
| **the disk stays wet** | **the weak point.** Bending the friction layer round the rim takes 620 Pa at mid-arc and 880 Pa at its end; the oil's weight gives 175 Pa at most and 0 at the end. Without suction the rim's half is lost |

- **So at full speed the estimate holds for the sides, and for the rim only if suction holds the oil there.** A dry rim leaves 0.10 to 0.13 N m. We see 0.028, with the sides 23 % filled.
- **Before the stop the torque agrees with it:** with both off 0.042 and 0.094 N m at 0.03 and 0.05 s at 4 mm (formula 0.040 and 0.091), and 0.051 at 0.03 s at 2 mm (0.040). At 4 mm this is partly luck, because the drag in the ring is
  0.42 of the exact value there.
- **The sides are not explained by the rim.** With both on they are full until 0.055 s at 2 mm, then fall to 23 %. No run without the floor lasted long enough to say if they would stay wet.

## The premises

1. **True:** both settings are on in the M1-056 cases and go away in the case file alone.
2. **True with a small program:** the stored frames hold no density. `watch/` runs the case through the unmodified library and keeps it.
3. **True for contact, torque and window, false for pressure.** The 4 mm base was repeated: its five frames equal the stored ones byte for byte. The 2 mm base was repeated to 0.15 s for the pressure: its three common frames are equal too.

## Proposal for M1-035 (LLM-built)

1. **Do not start**, with any of the four sets. 2 mm stays the coarsest useful spacing; 3 s at 2 mm would take about 10 h on this card.
2. **First the new update order (M1-060).** If it calms the pressure waves, run `both_off` with it: 4 mm to 0.15 s (2 to 3 minutes), then 2 mm to 0.30 s (1 h). Wanted: no stop, and at full speed a filled share of at least 50 % and a
   torque of at least 0.10 N m.
3. **If it still stops,** the film in tension behind the disk is the thing to repair. Look first at how the references treat negative pressure at a free surface (decision 0013) before adding a rule of our own. A lower
   floor such as the -10 kPa of M1-017 is possible without code, but it is a tuned value and only a test.
4. Judge contact for rim and sides apart, and compare at the same time after the start.

## Limits

- All figures for "both off" are from the first 33 ms (2 mm) and 60 ms (4 mm) of the 100 ms ramp. **What the disk keeps at full speed without the floor is not known.**
- One run per setting. The 2 mm run with only the wall setting off was not made, by the rule written beforehand.
- The states are 2.5 ms (4 mm) and 5 ms (2 mm) apart; short pressure peaks between them are not seen.
- "At the window" says nothing here about a better setting: 0.64 mL at 4 mm is 10 particles.
- DualSPHysics (M1-058) had no merged result when this was written.

## Reproduce

```sh
python3 validation/runs/M1-062/estimate.py
python3 validation/runs/M1-062/make_cases.py . CASES
(cd validation/runs/M1-062/watch && cargo build --release)
# under a gq lease on an RTX A2000, 1.0 h in all
validation/runs/M1-062/run.sh WATCH_BINARY CASES RAW REVISION base_4mm wall_off_4mm tensile_off_4mm both_off_4mm both_off_2mm tensile_off_2mm base_2mm:0.15:30
python3 validation/runs/M1-062/analyse.py RAW RAW_OF_M1_056
```
