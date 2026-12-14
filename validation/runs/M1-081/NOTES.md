# M1-081: runaway oil taken out and counted, 2 mm splash run to 0.30 s

LLM-built (R26/A10 executor), not expert-reviewed. One run. No flow is compared with the measured one. Rules: [RULES.md](RULES.md), committed before the run. Operator ruling: [decision 0018](../../../docs/decisions/0018-runaway-oil-and-raw-outputs.md).

## Answer

- **Does the 2 mm run reach 0.30 s? Yes**, the first one at the usual sound speed. Earlier ones stopped between 0.107 and 0.190 s.
- **Share of oil taken out: 0.005 %**, 18 of 344 068 particles, 0.14 mL. The limit is 1 %. My forecast of 0.02 to 0.5 % was too high.
- **This is not a cure.** Suction still makes single particles too fast. They are now taken out one by one and the run goes on.
- **M1-035 still cannot start.** Two limits are missed: oil gets 1.0 spacings into a wall (limit 0.5), and the dipped rim is only 44 % covered (limit 50 %).

seen: [summary.json](summary.json).

![Oil taken out, rim coverage, torque and deepest oil in a wall against time. The run follows M1-073 exactly until that one stopped at 150 ms. After that the rim stays below its limit, the torque above it, and oil stays about one spacing deep in a wall](history.png)

## Each limit

| 2 mm, means from 0.10 s | limit | this run | |
| --- | --- | --- | --- |
| reaches the end | 0.30 s | 0.30 s | met |
| oil taken out | at most 1 % | 0.005 % | met |
| filled share of the first layer, mean / last | at least 50 % | 57 / 55 % | met |
| **dipped rim covered, mean / last** | at least 50 % | 44 / 41 % | **missed** |
| torque | at least 0.10 N m | 0.129 N m | met |
| oil at the window | at least 1 mL | 32 mL | met |
| **deepest oil in a wall** | at most 0.5 spacings | 1.0 (tank), 0.83 (disk) | **missed** |
| clumps near the disk, mean / last | below 5 % | 0.1 / 0.5 % | met |
| spread of the bath | at most 2 % | 0.8 % | met |
| false pressure in the bath, mean / scatter | 200 / 881 Pa | -11 / 75 Pa | met |

The rim coverage was 53 % from 0.10 to 0.15 s and 38 to 44 % after that. The short runs could not show this. The torque went from 0.152 to 0.114 N m. Taking out 0.14 mL cannot explain either; the cause was not looked into.

## The oil that was taken out

- **When:** the first at 0.1496 s, the same particle and step at which M1-073 stopped (id 137503, step 21948). The last at 0.293 s. Never two in one step.
- **Does the rate grow? Cannot be told** by the rule: 5 from 0.20 to 0.25 s, 4 from 0.25 to 0.30 s. No sign of growth. Oil above 9 m/s rose from 5 to about 10 particles per state after 0.15 s and then stayed there.
- **Where:** 17 of 18 on the side of the disk going down, 15 of them above the oil level. 8 were just inside the disk surface (up to 0.54 spacings), 7 on the disk, 3 between 2 and 5 spacings off it. None in the tank or housing wall.
- **Speed:** 10.000 to 10.009 m/s, so each was caught in the step in which it passed.
- The balance closes exactly on every step: 344 068 at the start + 2592 returned = 342 620 in the pool + 0 captured + 4022 drained + 18 excluded.

![Left: cut through the disk at 300 ms, coloured by speed; a thin broken film rides on the rim. Right: the places where 18 particles passed 10 m/s, nearly all on the left side, where the rim goes down](splash.png)

## What taking them out does

- **To neighbours: nothing that shows.** 2 of 18 had another one taken out near them within 1 ms before; 1 of 18 in the control window 5 ms earlier. Too few for more than "no chain of runaways". The states are 5 ms apart, so a short push on neighbours would not be seen.
- **To the torque: nothing that shows.** From one sample to the next (0.34 ms) it changes by 0.0025 N m with an exclusion in between and by 0.0035 without (medians, 17 and 425 pairs). The oil took 0.0007 N m of mean torque along, half a percent of the torque on the disk.
- Compared with a run that keeps them: cannot be told, that run stops.

## A run of 3 to 5 s

At the rate of the last 50 ms the share would be 0.07 % after 3 s and 0.12 % after 5 s; 1 % would come after about 43 s. This rests on four particles. With their counting error (95 %: 1 to 10) it is 0.02 to 0.17 % after 3 s and 0.03 to 0.28 % after 5 s, if the flow stays as it is. So the 1 % rule alone would not stop M1-035.

**What still blocks M1-035:** oil in walls and the thin cover of the dipped rim. The cause of the fast oil is also still there; with this share it no longer decides whether a run ends, but each excluded share has to be reported.

## The change

- `ps_pool_exclude` (kernels/pool.cu) runs right after the integrator, before the particle shift and the window test. The integrator is unchanged. Called by `Solver::step`, switched on by `scene::build_solver` for cases with `circulation`; there is no switch in the case file. Tank, dam-break, ring, gear and scene cases without circulation still stop on the limit.
- In its own step a runaway still acts on its neighbours; from the shift of that step on it is gone.
- **Missing oil is not refilled.** The return gives back only what the window counted. The bath holds 0.14 mL less here.
- Record: block `excluded_oil` with total, share, series and one row per particle, and `excluded` in the ledger. The list on the device holds 16 384 rows (1 MiB). When it is full the total stays exact and the rest has no row; which particles of that last step got a row is then arbitrary. At 1 % of this case 3441 rows are used.
- The 1 % rule is read every `guard_interval_steps`, like the other stops, so a few more particles can be gone when the run stops.
- `max_speed_m_s` in a record contains the last speed of excluded oil, so it can be above the limit.
- Saved states have format 2. Older ones are refused, as with every change of format.

## Checks

- Before the code three of the four tests failed as intended: the particle stayed, the run stopped, the record had no count. The fourth, a scene without circulation that still stops, passed before and after ([gpu_runaway.rs](../../../crates/particlesimulation/tests/gpu_runaway.rs)). A fifth, the full list, came with the code.
- 4 mm `both_4mm` of M1-073: 66 of 66 frames and states and all series byte for byte the stored ones, nothing excluded.
- 2 mm: 30 of 30 states up to the first exclusion, and the torque, speed and flow series, byte for byte those of M1-073.
- A second run of the analysis gives identical files.

## Limits of this result

- One run, one spacing that decides, 0.2 s at full speed. The place in a wall is read against the true surface, not the wall particles.
- Run made at revision 376c090, solver code of commit ed29d1f, before M1-078 was merged into this branch. The 4 mm check was repeated on the merged code; the 2 mm run was not.
- Device time 2.2 h for the two runs on a shared RTX A2000, tests on top.

## Raw data, not in git

138 files in all, 0.7 GB: per run `record.json`, frames (csv), 61 states and the last two full states. Name and SHA-256 of each: [raw_sha256.txt](raw_sha256.txt). They lie with the round's raw outputs of this item; [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md) describes the data folder.

## Reproduce

```sh
python3 validation/runs/M1-056/make_cases.py . CASES_056
python3 validation/runs/M1-062/make_cases.py . CASES_062
python3 validation/runs/M1-065/make_cases.py CASES_062 CASES_065
python3 validation/runs/M1-073/make_cases.py CASES_065 CASES_056 CASES
python3 validation/runs/M1-081/make_watch.py WATCH_SRC && (cd WATCH_SRC && cargo build --release)
# under a gq lease on an RTX A2000; WATCH: the program just built
validation/runs/M1-068/run.sh WATCH CASES RAW REVISION both_4mm both_2mm
# needs commits 2d893c0, 8f98e28, 8aaed46 and d4d2b07 in the repository; WALLS_2MM: WATCH walls CASES/both_2mm.json
python3 validation/runs/M1-081/analyse.py RAW RAW_OF_M1_073 RAW_OF_M1_065 RAW_OF_M1_064 RAW_OF_M1_062 RAW_OF_M1_056 WALLS_2MM.bin
```
