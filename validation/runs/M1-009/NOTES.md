# M1-009: is there a steady capture rate, and does the fill difference persist?

Executor R25/A6. The runs, analysis and text are LLM-built; no expert has reviewed them. The rules were fixed in `PROTOCOL.md` before the first full run.
Changes to the run set are in `DEPARTURES.md`. These are simulation results from an unconverged case, not engineering figures.

## Answer
**Unresolved: this case has no steady capture rate.** The collector removes liquid and nothing replaces it.

- **27 mm fill:** the capture rate falls throughout, from 0.60 g per revolution (revolutions 3–8) to 0.11 (17–24) at 1 mm, and from 0.37 to 0.09 at 0.75 mm.
- **19 mm fill:** the rate is small and irregular. At 1 mm it almost stops for ten revolutions and then picks up again.
- **The difference shrinks as the 27 mm sump drains.** At 0.75 mm both fills pass through 24.5 to 25.1 g of liquid left after start-up. Over that range they capture
  0.084 (27 mm) and 0.075 (19 mm) g per revolution. This suggests that the difference follows the amount of liquid left rather than the starting fill.
  It is exploratory: one run per fill, 7 to 8 revolutions each, on different GPU models.

![capture per revolution and against liquid left](capture_per_revolution.png)

The shaded revolutions 1–2 are the least the protocol excludes. No longer exclusion gave a steady window either. Thin lines are the single runs.

## Premises
1. **No resupply: confirmed.** Liquid left falls from 34.42 to 25.15 g (27 mm, 1 mm spacing), 33.78 to 24.47 g (27 mm, 0.75 mm), 26.10 to 24.61 g (19 mm, 1 mm) and 25.23 to 23.50 g
   (19 mm, 0.75 mm). For the 27 mm fill an exponential fit from revolution 2 levels off at 72 % (1 mm) and 71 % (0.75 mm) of the initial liquid, with time constants of 8 and 10 revolutions.
   The rate follows the inventory down; the data show no plateau. (The fit assumes a decaying rate, so it does not prove one.) For the 19 mm fill the fit does not determine an end level.
2. **One c0: 20 m/s** for both fills and spacings. The largest speed was 1.34 m/s against the guard at 2.0 m/s. No run tripped.
3. **No code change was needed.** `precision`, `guard_interval_steps`, `end_time_s` and the CSV interval are case settings, and `--fill-height` sets the fill.

## Runs
All FP32, c0 = 20 m/s, 24 revolutions with the collector open, code revision 4afcf3e (no source change against 2ebf53a). Records, curves and logs are in `records/`.

| run | device | steps | captured / initial particles | captured | balance error | inside housing wall | wall time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 mm, 19 mm, member 1 | RTX 3090 | 359 736 | 1 657 / 29 000 | 5.7 % | 0 | 300 | 0.17 h |
| 1 mm, 19 mm, member 2 | RTX 3090 | 359 737 | 1 645 / 29 000 | 5.7 % | 0 | 302 | 0.16 h |
| 1 mm, 27 mm, member 1 | RTX 3090 | 359 736 | 10 316 / 38 248 | 27.0 % | 0 | 520 | 0.54 h |
| 1 mm, 27 mm, member 2 | RTX 3090 | 359 737 | 10 290 / 38 248 | 26.9 % | 0 | 521 | 0.53 h |
| 0.75 mm, 19 mm | RTX 3090 | 479 648 | 4 563 / 66 460 | 6.9 % | 0 | 340 | 0.57 h |
| 0.75 mm, 27 mm | RTX A2000 | 479 648 | 24 525 / 88 972 | 27.6 % | 0 | 330 | 5.74 h |

No run was stopped by the solver. Two attempts at the last run were stopped for device reasons and discarded (`DEPARTURES.md` items 3 and 5).
Member 2 has a time step 1.8e-6 smaller (relative). The protocol said about 1e-6; the changed end time also added one step.

## Verdict by the protocol (`comparison.json`)
- **1 mm: unresolved, no steady window.** All seven exclusions (2 to 14 revolutions) fail for both fills. Examples, rate in g per revolution with its 95 % interval:

| window | 27 mm rate | 27 mm drift across the window | 19 mm rate | 19 mm drift |
| --- | --- | --- | --- | --- |
| revolutions 3–24 | 0.287 (−0.335 to 0.909) | −345 % to −134 % | 0.013 (−0.007 to 0.033) | −562 % to +618 % |
| revolutions 15–24 | 0.118 (−0.012 to 0.249) | −177 % to −42 % | 0.016 (−0.055 to 0.086) | +69 % to +568 % |

  The steadiness limit is ±30 %. These means are not steady rates; the wide intervals come from the trend, which the correlation correction reads as few independent revolutions.
- **0.75 mm: unresolved.** There is one run per fill, so the protocol allows no verdict. The same tests on the single runs, for windows starting after 2, 10 and 14 revolutions, also find no steady window.
- **Spacing dependence of a steady rate:** not defined, because there is none. The total captured by the 27 mm fill is close at both spacings (27.0 and 27.6 %), but the 19 mm curves differ in shape:
  over revolutions 9–16 it captures 0.001 g per revolution at 1 mm and 0.109 at 0.75 mm.

## Finding: liquid settles inside the housing walls
**All six runs fail the solver's end check and exit 1.** At the end 300 to 521 particles (0.5 to 1.9 % of the liquid left) sit inside the housing side walls, and 7 to 61 are more than one spacing inside the gear.
- The depth in the housing walls is below one spacing (at most 0.62 mm), and nothing left the domain. The mass balance is exact because these particles still count as liquid left.
- In the saved frames the number grows with time. The 0.6 s runs of M1-004 to M1-007 had none at their end, so they did not reveal it.
- The cause was not investigated, and neither was the effect on capture. FP64 was not run at this length, so FP32 is not ruled out.

## Particle ids
The CSV holds counts only. The frame files have no id column, and this case identifies a particle only by its buffer index inside the solver. **Particles cannot be followed between outputs of this case.**
That part of the item's scope is an open gap; no output format was added here.

## Cost against forecast
- **Forecast 3.0 GPU h for 12 runs; actual 7.7 GPU h for 6 runs** (2.0 h on an RTX 3090, 5.7 h on an A2000), plus about 1.6 h in the two discarded attempts.
- The pilots were too short to show that steps slow down as liquid is captured. In the 1 mm runs the neighbour-list time averaged 1.09 ms per step at 19 mm and 4.85 ms at 27 mm.
- Likely cause, from reading the code and not tested: captured particles are parked along x only, so they all fall into one edge cell of the search grid and are tested against each other. `pool.cu` spreads its parked slots to avoid this.

## Residuals and proposed follow-ups
- **Resupply in the gear case.** A steady rate needs the collected flow returned or a fixed supply (the M1-011 emitter). Without it, longer runs only drain further.
- **Wall penetration in long runs**, including an FP64 comparison.
- **Spread the collector's parked particles** as `pool.cu` does.
- **Stable ids in gear-case outputs** (decision 0006).
- One run per fill at 0.75 mm, on two device models. FP32 agreement between the two was not tested.
- Two members at 1 mm show sensitivity to a tiny time-step change only, not model or resolution error. Two spacings do not show convergence.
- Magnitudes are not comparable with M1-004 to M1-006, which used c0 = 15 or 16.5 m/s.

## Commands
```sh
cargo build --release
python3 validation/runs/M1-009/analyse.py --self-test
# under gq leases; run_all.sh was stopped after its first three runs (DEPARTURES.md item 1)
bash validation/runs/M1-009/run_all.sh <out>
bash validation/runs/M1-009/run_rest.sh <out> repeats <leased device index>
bash validation/runs/M1-009/run_rest.sh <out> long <leased device index>
python3 validation/runs/M1-009/analyse.py validation/runs/M1-009/records validation/runs/M1-009/comparison.json
python3 validation/runs/M1-009/explore.py validation/runs/M1-009/comparison.json validation/runs/M1-009/records validation/runs/M1-009/exploratory.json validation/runs/M1-009/capture_per_revolution.png
```
