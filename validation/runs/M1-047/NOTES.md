# M1-047: density at walls from the wall's real velocity

All analysis here is LLM-built (R25/A27 executor, Claude); no expert has reviewed it. One run per setting. Rules, cases and tools were committed (74c5632) before any full run. Solver code of the runs: 54bf4e8.

## Answer

**The wall gap of the jet is gone and with it the pressure layer. One check stays open: more liquid gets past the wall plane, and the number was still rising when the run ended.** So the option stays off, and by the rules it may not be proposed as a default yet.

| criterion | before | option on | limit | word |
| --- | --- | --- | --- | --- |
| wall gap | 0.053 +-0.010 | **-0.001 +-0.005** | 0.0265 | kept |
| pressure layer, over stagnation | 0.129 +-0.026 | **-0.004 +-0.008** | 0.065 | kept |
| wall force over momentum flux | 1.025 +-0.003 | 0.974 +-0.012 | 1 +-0.05 | kept |
| liquid inside walls, jet, most at once | 1 of 48000 | **11 of 48000** | kept up to 4, not kept from 48 | **cannot be told** |
| hydrostatic: pressure error / fastest particle | 0.56 % / 0.033 mm/s | 0.64 % / 0.040 mm/s | 2 % / 9.9 mm/s | kept |
| Couette: profile / torque error | 0.23 % / 0.52 % | 0.23 % / 0.52 % | 3 % / 3 % | kept |
| tank 55 and 160 mL/s: checks failed | 0 of 5, 0 of 5 | 0 of 5, 0 of 5 | 0 | kept |

Jet: 5 mm, c0 = 50 m/s, within 10 mm of the axis, mean over 0.15-0.30 s, +- half the range of three 50 ms blocks. "Before" is the committed M1-043 and M1-041 base run.

**Dam break: we read less, but the push does not change.** The accepted peak metric has failed and stays failed. Nothing here is a pass.

## The option

`wcsph.wall_density_prescribed_velocity`, default off. In the density rate a wall pair uses the wall's prescribed velocity v_w; until now it used the ghost velocity (2 v_w - u_i with the mirror rule). Dissipation, viscous part, wall loads and the pressure jump in u* are unchanged.
No extra buffer or pass. Caller: `Solver::step` through all four variants of the rates kernel. Remove it, or make it the default, when a scheme decision (M1-032, decision 0012) settles the wall treatment.

- **Failing test first:** before the kernel change a particle moving to a resting wall gained 172178 kg/m3/s where the spacing closes at 86089, a factor of 2.000.
- `tests/gpu_wall_density.rs`: resting and turning walls, three wall velocity rules, two wall pressures, FP64 and FP32, plain and per-body kernel. The rate equals the closing rate of the spacing (relative 1e-6, FP32 1e-5) and the host rule; the accelerations are bit for bit the same with the option on and off.
  The pressure jump stays, and at rest both settings give the same rate.
- **Option off is the old solver** (`identity.json`): the gear fill pair (19 and 27 mm, first 30 ms), the dam break (first 50 ms, FP64 and FP32) and the first 20 ms of the jet. All CSV files and jet states are byte for byte equal.
  The records differ only in revision, clock, speed, and the new option field.

## Jet

| | before | option on |
| --- | --- | --- |
| density in the first two spacings / at 40-60 mm (1 = fits) | 0.928 / 0.978 | 0.977 / 0.976 |
| mirror term of the budget, share of density per particle on its way in | 10.7 % | 0 |
| whole-jet gap | 0.022 +-0.004 | 0.025 +-0.006 |
| head read, 1st / 2nd spacing | 1.17 / 1.14 | 1.03 / 1.03 |
| head by the push, 1st / 2nd spacing | 0.97 / 0.98 | 0.97 / 0.97 |
| push on the wall near the axis, over stagnation | 0.97 +-0.01 | 0.97 +-0.01 |
| highest speed, m/s | 5.84 | 5.66 |

- This confirms source 1 of M1-043 with a run: without the mirror term the gap at the wall does not form. The push was right before and stays; now the reading agrees with the jet further out.
- The 2 % gap of the whole jet stays. It comes from shifting (M1-048).
- The clamped wall force goes from 2.5 % above the momentum flux to 2.6 % below it. Both are inside the limit; the size of the error is the same.

### Liquid beyond the wall

| | before | option on |
| --- | --- | --- |
| most at once, 0.20-0.25 / 0.25-0.30 / 0.30-0.32 s | 0 / 0 / 1 | **3 / 8 / 11** |
| different particles over the run | 1 | 25, of which 15 are back inside at the end |
| deepest | 0.1 mm | 1.3 mm (a quarter spacing) |
| where | 226 mm from the axis | 128-216 mm from the axis |
| speed there, median | 0.14 m/s | 0.19 m/s |

Counted every 1 ms from the saved tracks. With the option on, `budget/` counted every step and found 12 at most. All rows but the first come from `posthoc.py`, chosen after the counts were read; they change no word.

None is under the jet itself. They are in the slow liquid that has run along the wall. A particle now builds up pressure half as fast when it nears the wall, so it gets closer before it is stopped; that fits, but was not tested separately.
**The number rises until the end of the run, so a longer run may well reach the "not kept" limit.** The four regressions lose no particle.

## Dam break (reported, no pass)

5 mm, c0 = 50 m/s, the three M1-042 members. **`nom` stopped** at 0.4506 s, 4.5 ms after arrival: speed 5.21 m/s over the guard of 5. It did not stop without the option (M1-042). It is counted and was not repeated.
Four of the seven M1-021 members stopped within 12 ms of arrival without the option, so one stop in three says little about the option.

Pressure over the measured median, 10 mm corner box at sensor 1:

| 10-87 ms after arrival | `p1e-6` before | on | `m2e-5` before | on | spread of the three M1-042 runs |
| --- | --- | --- | --- | --- | --- |
| **reading** | 1.69 | **1.42** | 1.52 | **1.35** | 1.52-1.69 |
| **push** | 0.41 | **0.40** | 0.40 | **0.40** | 0.40-0.42 |
| line probe | 1.76 | 1.47 | 1.58 | 1.45 | 1.58-1.76 |
| density of the box (1 = fits) | 0.62 | 0.65 | 0.63 | 0.65 | 0.62-0.63 |
| reading, 0-10 ms | 3.93 | 1.34 | 4.12 | 2.21 | 3.93-6.19 |
| push, 0-10 ms | 0.14 | 0.26 | 0.23 | 0.24 | 0.14-0.23 |

- The reading falls in both runs, by 0.27 and 0.17. The spread between the old runs is 0.17, so by the rules only the first counts as a change. The push does not change.
- **The gap in density stays in the corner**: 0.65 after, 0.63 before. The mirror velocity is the main source in the jet, but not here. What is, was not looked into.
- The liquid arrives 3 to 4 ms later in all three members (0.446-0.447 s, before 0.442-0.443 s).
- At most 2 of 72000 particles are beyond a wall plane (before 0), up to 0.5 mm: kept.

## What it means (proposal, LLM-built; the planner decides)

1. Keep the option off for now, and test the liquid beyond the walls before any default: the same jet run longer until the count levels off or passes 48, and a gear case, where M1-009 and M1-038 already find liquid in the housing.
2. Where a pressure reading at a wall matters, the option is worth switching on and naming in the record. The jet says the reading is then right to about 3 % of stagnation; the dam break says that it does not cure a thin, sparse layer.
3. For the dam break the missing push remains the open question, not the reading.

## Cost

No difference seen. Regressions on a shared card, so no clean measurement: 18.5 and 18.4 ms per step (hydrostatic, before and after), 68.9 and 68.6 (Couette), 13.1 and 13.1 (tank). Device memory is the same (69 MB, tank at 160 mL/s 103 MB).

## Departures

- **Dam-break window 10-87 ms instead of 10-88.** The rules use 10-88. With the option on the liquid arrives later, and the last saved state (0.534 s) is 87.3-87.7 ms after arrival. Both sides are computed for 10-87 with the M1-042 code. This was decided before any number of that window was read.
  The old runs change by at most 0.004 between the two windows. The probes are saved for longer: line probe 10-88 ms is 1.47 and 1.45 with the option on.
- `RULES.md` says that the regressions cover "liquid inside walls" through their own counts. For the tank that is the count of particles that left the domain box, not the wall plane, so it is the weaker check there.

## Residuals

- One run per setting, one speed, one spacing, one angle. Nothing at 2.5 mm, and no gear case: a turning wall was tested only in Couette and in the device test.
- Not run: the option together with Shepard or Adami walls in a full flow (only in the device test).
- The regressions ran with the other options off. The jet and the dam break ran with the scheme of M1-021 (limiter, density diffusion, shifting, no wall suction).
- The per-body kernel with the option off was compared by its GPU tests, not against the start revision.

## Reproduce

```
python3 make_cases.py
python3 evaluate.py --check
(cd budget && cargo build --release --locked); (cd ../M1-041/dump && cargo build --release --locked)
gq run -c gpu.a2000#2:1GB -c cpu:4 -e 35m -- ./run_jobs.sh jet <m1047-budget binary> <out_dir> full walldens
gq run -c gpu.a2000#2:1GB -e 2h -- ./run_jobs.sh dam <m1041-dump binary> <out_dir> full nom p1e-6 m2e-5
gq run -c gpu.a2000#2:1GB -e 80m -- python3 run_regressions.py <particlesimulation binary> <reg_dir>
python3 ../../metrics/scheme_change/compare.py <reg_dir>/before/setting.json <reg_dir>/after/setting.json --json regressions/comparison.json --md regressions/comparison.md
python3 collect.py jet <out_dir> <raw M1-043 base> <raw M1-041 base> <raw M1-039 base>   # jet/, head/, walls.csv, baseline.json
python3 collect.py dam <out_dir>                                                         # dam/
python3 evaluate.py                                                                      # summary.json, from tracked files only, identical on rerun
python3 posthoc.py <out_dir> <raw M1-043 base>                                           # posthoc.json
python3 plot.py                                                                          # effect.png
```

Identity: `run_identity.sh` and `identity.py`. The rows of `base` made again here equal the committed M1-041 and M1-043 ones (`baseline.json`).
