# M1-050: the splash-collector case, ready to run, but no oil reaches the window yet

LLM-built (R25/A28 executor), not expert-reviewed. No flow here may be compared with the measured 177.5 mL/s: 4 mm cannot resolve it.

## Answer

- **The case works as a tool.** Disk, fixed tank, open window, count and return run from one case file. The particle ledger closed on every step of
  every run, and the state at rest has no liquid in disk, housing or tank. The level is the stated 76.0 mm (60.4 mm below the axis).
- **At 4 mm neither scheme throws oil through the window.** The default scheme drags a lump of oil around the disk and stops on the
  speed limit. The opt-in scheme runs to the end, but the disk hardly moves the oil.
- So M1-035 should not start with its long runs. See "Before M1-035".

seen: [summary.json](summary.json), [flow.png](flow.png). Rules for M1-035: [RULES.md](RULES.md).

## The runs (4 mm, 132 462 particles, sound speed 100 m/s, revision 4584ffe, RTX A2000)

| run | end | fastest oil | counted | returned | level near wall / behind tank, start 76.0 | checks |
| --- | --- | --- | --- | --- | --- | --- |
| default scheme | stopped at 0.097 of 0.5 s | 10.3 m/s, limit 10 | 0 | 0 | 70.1 / 76.0 mm | failed: stopped |
| opt-in scheme of M1-045 | 0.5 s | 1.9 m/s | 0 | 0 | 73.9 / 81.3 mm | passed |
| opt-in, window moved below the level | 0.3 s | 1.7 m/s | 76.1 mL | 55.3 mL | 72.0 / 79.2 mm | passed |

![Oil at the end of each run and the volumes counted and returned](flow.png)

Seen from the side. Oil drawn inside the tank outline stands in the gaps beside the tank. One run each.

- **Default scheme.** The rim moves at 8.4 m/s. Oil beyond the rim turns with the disk like a solid and so gets faster than the rim. The limit is a tenth of the sound
  speed. Not retuned and not repeated with a higher limit.
- **Why, probably: far too much numerical viscosity.** In a small box (`small_window.json`) the default scheme lets 0.5 mL through a window below the level in 0.15 s;
  the opt-in scheme 5.6 mL, close to the 6 mL of the orifice formula (coefficient 0.6). The opt-in scheme differs in several settings; we did not
  test which one matters.
- **Third run: a check of count and return only**, because the first two counted nothing. 1189 particles were counted and 864 returned, with new ids.
  The other 325 (20.8 mL) were on their way: the return lags by 0.06 s and waits for a whole layer of 108 particles.
- **Levels differ by 7 mm between the two ends**, also without any return. The disk pumps oil past the tank, and the side gaps (20 mm) let it back slowly. The gap
  width is one of the four assumptions.

## A defect found and fixed on the way

In the first version of the third run 20 particles got into the tank uncounted (1171 were counted). The opening between wall particles is a little
wider than the exact window. Liquid that gets in there is now counted one spacing behind the window, and the tank ends empty.
This is noted in RULES.md.

## What was built

- A scene can hold a fixed `box` body and a `circulation` block: window, return, level gauges (`cases/splash_collector/README.md`). It uses the particle pool
  of M1-011 unchanged; new are a return flow that follows the count and the second counting plane. No change to `wcsph.rs` or the GPU code.
- The return is behind the tank, 16 mm above the level. It is not inside the bath: new particles among existing ones would push them apart.
  The rig does not return the oil. It fills 192 mL per measurement.
- The pool holds exactly the initial liquid. The return never gives back more than was counted, so the pool cannot run empty. If it did,
  the run ends with "particle pool empty" (tested by forcing it).
- **Cost:** 12 bytes per liquid slot, 36 with particle shifting; nothing for cases without the block. No readback per step: count and gauges every 50 steps.
- **Unchanged cases:** `two_body` (5280 steps) and `tank_drain` q55 (48400 steps) give identical records before (main at 260324c) and after, q55 also identical frames.

The same runs at ecad763 (stored neighbour lists) and 772fbec (pooled lists, the default since M1-024) gave the same results.

## Cost of M1-035, an estimate

3 simulated seconds. Particles are counted (`--init-only`), the time step is scaled from 4 mm, the speed is that of the 4 mm runs. The A2000 was shared with jobs of A17
and A25 and our own regression runs, so this is not a clean speed: the opt-in run was repeated and ran at 3.3 to 5.5 million particle-steps per second, hence the ranges. `summary.json` holds the last run only. Memory: 755 B per particle (M1-014, pooled neighbour lists).

| spacing | liquid + wall particles | steps | default scheme, FP64 | opt-in scheme, FP32 | memory |
| --- | --- | --- | --- | --- | --- |
| 3 mm | 0.10 + 0.16 M | 293 k | 7 to 8 h | 4 to 6 h | 0.2 GB |
| 2 mm | 0.34 + 0.36 M | 440 k | 30 to 33 h | 16 to 26 h | 0.5 GB |
| 1.5 mm | 0.81 + 0.64 M | 587 k | 81 to 91 h | 43 to 72 h | 1.1 GB |

With the opt-in scheme: 63 to 105 h for the three spacings, and 27 to 45 h more for seven tests of the assumptions at 3 mm. At 2 mm those would take 110 to 185 h.

## Before M1-035

1. **A scheme that throws oil.** Run 0.3 s at 2 mm with the opt-in scheme first (2 to 3 h). If no oil reaches the window, the full runs would only give
   "does not agree" at a flow of zero. The oil layer on the disk is about 1.3 mm by the paper's formula, less than one particle at 2 mm.
2. **The default scheme stops.** A higher limit or sound speed may only hide that the oil turns with the disk.
3. The scheme is not chosen yet. The wall option of M1-047 is opt-in and was not tried here.
4. Not tested: more than 0.5 s, a steady state, 3 mm and finer (only their states at rest), the return under splash.

## Reproduce

```sh
python3 -I validation/runs/M1-050/make_cases.py cases/splash_collector/splash_collector.json CASES
# under a gq lease on an RTX A2000; default_4mm is the bundled case, the others are in CASES
particlesimulation run CASE.json --out RAW/head/NAME.json --frames RAW/head/NAME
particlesimulation run CASES/m1035_2mm.json --init-only --out RAW/head/init_2.json   # also 3 and 1.5
python3 validation/runs/M1-050/analyse.py RAW   # RAW/base and RAW/after: two_gears and q55 with the binary before and after
```
