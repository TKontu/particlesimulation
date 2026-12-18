# M1-035 Step 2: `base_3mm` and `base_2mm` from 0.30 s to 3.0 s

LLM-built (R26/A42 executor), not expert-reviewed. Step 2 of [RUNPLAN.md](RUNPLAN.md) for the two coarser spacings, with zero solver changes: the program built at `601d43c` for Step 1, the locked [SCHEME.json](SCHEME.json) (`@100, beta = 0.02`), the Step 1 states at 0.30 s. One run per spacing, on RTX A2000 cards.

**Result: both runs reached 3.0 s and neither is steady over 1-3 s by [the rules](../M1-050/RULES.md), so the rules give no flow yet.** `verdict.py` says for each run "not steady over 1-3 s: go on once to 5 s" and overall "cannot be told" (also because the 1.5 mm run is missing). The flow is inside its limit in both runs; the level in the `near_wall` gauge is not: its means over 1-2 s and 2-3 s differ by 2.428 mm at 3 mm and 0.735 mm at 2 mm (limit 0.5 mm).

**The extension is running.** The planner decided to go on to 5.0 s on both spacings, the one continuation the rules allow. It runs as R26/A50 from the 3.0 s states kept here and writes to `ext5/` in the raw folder. Every 1-3 s flow figure below is a provisional diagnostic, not a verdict and not a result of the rules. No "agrees" or "does not agree" is claimed: that needs steady runs, `base_1.5mm` and the assumption tests.

> Two or three spacings this close do not prove an order. The oil layer on the disk is about 1.3 mm by the paper's own formula, so it is at most one particle thick at both spacings.

seen: [step2_3mm_2mm_summary.json](step2_3mm_2mm_summary.json), [step2_3mm_2mm_results.png](step2_3mm_2mm_results.png), [step2_3mm_2mm_slices_3s.png](step2_3mm_2mm_slices_3s.png), [step2_3mm_2mm_raw_sha256.txt](step2_3mm_2mm_raw_sha256.txt); raw: `/work/particlesimulation/.agent-runs/R26/M1-035-out/{base_3mm,base_2mm,verdict_3mm_2mm}.json`.

![Flow at the window, counted oil, near_wall level and churning torque of both runs over 0-3 s](step2_3mm_2mm_results.png)

![Oil near the mid-depth plane of both runs at t = 3.0 s, coloured by speed](step2_3mm_2mm_slices_3s.png)

The slices show the oil within one spacing of the mid-depth plane (z = 52 mm) at t = 3.0 s, from the last frame of each run (`step2_base_*/frame_4.csv`): 4 693 of 98 562 particles at 3 mm, 11 494 of 342 965 at 2 mm. Grey: disk (turning anticlockwise) and collector tank. Dashed green: the window. Dotted red: the level at rest, 78 mm. At 2 mm more oil is in flight between the rising side of the disk and the window than at 3 mm, and the bath is piled up against the tank. A picture of one instant and one slab, not a measurement.

## Basis of every figure below

- **Population:** one run per spacing; 98 731 oil particles at 3 mm, 344 068 at 2 mm at the start. Case F047 of the rules (smooth disk 161 x 25 mm, 1000 rpm, oil at 20 °C).
- **Metric:** as the rules define it. Flow Q = particles counted at the window x dp³ / time, over 1-3 s in 8 blocks of 0.25 s; U_stat = 2.36 x standard deviation of the blocks / sqrt(8). Computed with the functions of `verdict.py` itself.
- **Reference:** 177.5 mL/s measured (Leprince, operating point F047; U_exp 14.2 mL/s). E = Q - 177.5.
- **Who built it:** LLM-built, by `step2_3mm_2mm_analyse.py` from the run records. Not expert-reviewed.

## Figures

| Figure | `base_3mm` | `base_2mm` | Limit or reference |
| --- | ---: | ---: | --- |
| Steps done / asked, end | 293 340 / 293 340, 3.0 s | 440 000 / 440 000, 3.0 s | not stopped (`stopped = null`) |
| `verdict.py`, per run | not steady | not steady | steady over 1-3 s |
| Flow, mean 1-2 s / 2-3 s | 54.95 / 46.56 mL/s | 112.14 / 114.69 mL/s | |
| Flow drift between the halves | 8.39 mL/s | 2.55 mL/s | at most 14 mL/s: inside |
| `near_wall` level, mean 1-2 s / 2-3 s | 61.70 / 64.13 mm | 70.16 / 70.90 mm | |
| `near_wall` level drift between the halves | **2.428 mm** | **0.735 mm** | at most 0.5 mm: **outside** |
| Q over 1-3 s (provisional) | 50.76 mL/s | 113.41 mL/s | 177.5 mL/s measured |
| U_stat over 1-3 s (provisional) | 7.60 mL/s | 4.69 mL/s | |
| E = Q - 177.5 (provisional) | -126.74 mL/s | -64.09 mL/s | U_exp 14.2 mL/s |
| Q / measured (provisional) | 28.6 % | 63.9 % | |
| `near_wall` level at t = 0, mean 1-3 s | 74.59, 62.92 mm | 78.00, 70.53 mm | |
| `near_wall_drop_mm` over 1-3 s (provisional) | 11.67 mm | 7.47 mm | the level test uses at least 2, at most 4 mm |
| `behind_tank` level, mean 1-2 s / 2-3 s | 76.77 / 74.52 mm | 76.86 / 76.86 mm | reported only |
| Ledger closes on every step | yes (residual 0, 293 340 steps checked) | yes (residual 0, 440 000 steps checked) | required |
| Ids unique, pool never empty, none left the housing | yes, deficit 0, escaped 0 | yes, deficit 0, escaped 0 | required |
| Counted at the window, 0-3 s | 4 969 particles, 134.16 mL | 40 414 particles, 323.31 mL | |
| Returned to the bath, 0-3 s | 4 800 | 39 312 | |
| Fastest oil | 9.375 m/s | 10.010 m/s | speed limit 10.0 m/s, see below |
| Removed above the speed limit (runaways) | 0 | 1 (0.00029 % of the initial oil) | the solver stops above 1 % |
| Removed / collected, 0-3 s (by mass) | 0 | 2.47e-05 | reported ([M1-084](../M1-084/RULES.md)) |
| Inside the housing walls at 3.0 s | 0 (deepest 0.00 mm) | 0 (deepest 0.00 mm) | 1 % of the oil counted: 49.7 / 404.1 particles |
| Inside the collector tank or its walls at 3.0 s | 3 (0 deeper than one spacing) | 1 (0 deeper than one spacing) | the same 1 %: inside |
| Inside the disk at 3.0 s | 0 | 6 (0 deeper than one spacing) | reported, not limited |
| `wall_map_guard` uses per step | 2.96 (0.0030 % of the liquid) | 13.59 (0.0040 % of the liquid) | |
| `wall_map_guard` ever put back | 3 528 particles, 3.57 % of the initial oil | 9 050 particles, 2.63 % of the initial oil | |
| `wall_map_guard` uses by group (housing / disk / tank) | 363 107 / 108 237 / 397 968 | 994 895 / 4 447 125 / 539 680 | |
| `wall_map_guard` impulse, sum of the groups | 0.0783 N s, 0.113 % of bath weight x 3 s | 0.0607 N s, 0.085 % of bath weight x 3 s | |
| Churning torque of the disk, mean 1-3 s | 0.1257 N m | 0.1241 N m | no reference used here |
| Churning torque, mean 1-2 s / 2-3 s | 0.1302 / 0.1213 N m | 0.1257 / 0.1224 N m | |
| Active GPU time, 0.30 to 3.0 s | 3.01 h | 23.46 h | estimates 2.5 h and 12 h; cap 16 h together |
| Peak device memory | 418 MiB | 1 218 MiB | 12 GB card |
| Device | RTX A2000, `CUDA_VISIBLE_DEVICES=2` | RTX A2000, `CUDA_VISIBLE_DEVICES=4` | GPU 3 not used |

Notes on single rows:

- **Inside counts and the 1 % rule.** The rules take 1 % of the liquid counted in the window used for the flow. A run without a flow is held against all it counted (`verdict.py`, assumption "inside"): 4 969 and 40 414 particles. Both runs are far inside the limit for the tank and for the housing walls.
- **Level at t = 0.** The gauge counts particles in its box, so its reading at rest depends on how the lattice fills the box: 74.59 mm at 3 mm and 78.00 mm at 2 mm for the same 78 mm fill. `verdict.py` takes the drop against each run's own reading at t = 0, and so does this table.
- **`near_wall_drop_mm`.** `verdict.py` prints it only for a steady run, over the steady window. The values here use the same formula over 1-3 s. Both are above 4 mm, so the level test would use 4 mm if 3-5 s shows the same.
- **Wall-map guard.** At 1.0 s the 2 mm gate run of M1-109 had 0.84 % ever put back; here it is 2.63 % at 3.0 s. The number can only grow with time, so the two are not the same measure. No limit for 3 s exists.
- **Guard impulse.** Sum over the three wall groups of the size of each group's impulse, beside the weight of the initial oil times 3 s. The same definition as in Step 1.

## Step 3 spacing rule (provisional)

|Q(3) - Q(2)| / Q(2) = |50.76 - 113.41| / 113.41 = **55.2 %**, above 30 %. If this holds on the window the rules accept, the assumption tests of Step 3 run at 2 mm instead of 3 mm. It is not decided here: the rule is applied to flows the rules accept, and there are none yet.

## The speed limit: 10.010 m/s against 10.0 m/s, and the run went on

At 2 mm the record says `max_speed_m_s = 10.010` against a limit of 10.0 m/s, and `stopped = null`. That is how the solver is built, not a missed stop:

- **In a case with circulation the limit removes the particle, it does not stop the run.** `scene.rs:640` turns this on for every case with a `circulation` block (`pool.exclude_runaways`; module note at `scene.rs:16`). After each step's velocity update, `wcsph.rs:1751` calls `pool.exclude` with the limit `(speed_guard_fraction x c0)²` from `wcsph.rs:1737`; the kernel `kernels/pool.cu:113-122` takes out every particle with `u² > u2_limit` and counts it in the ledger as excluded. It is not counted at the window and not returned.
- **The run stops only when more than 1 % of the initial oil has been removed.** `wcsph.rs:1800-1807` with `pool.rs:55` (`EXCLUDED_LIMIT_PERCENT = 1`) and `pool.rs:58` (strictly more than 1 %). At 2 mm that is 3 441 particles; 1 was removed. The plain stop above the limit, `wcsph.rs:1809-1814`, applies only when removal is off (`!excludes`), which is not the case here. A run that does stop is recorded with its reason in `circulation.stopped` (`scene.rs:806`).
- **`max_speed_m_s` is the last speed of the removed particle.** The record says so itself (`excluded_oil.rule`, written at `scene.rs:1004`; `max_speed_m_s` at `scene.rs:893`). The one removed particle (id 328432, t = 2.594 s, 79.5 mm from the disk axis, so at the rim of the 80.5 mm disk) has speed 10.010071 m/s, exactly the run's `max_speed_m_s`. No oil left in the bath was above the limit after that step.
- **`verdict.py` only reports it.** It copies the two speeds into `seen` (`verdict.py:224`) and prints them (`verdict.py:426`). Its list of reasons why a run does not count (`gates`, `verdict.py:175-192`) has no speed test: it looks at `stopped` (`verdict.py:178`), the ledger, ids, escaped particles and the pool. Removed beside collected oil is reported per run (`verdict.py:88-101`).
- **The rules have no speed limit of their own.** "When a run counts" (`RULES.md:23-27`) lists the ledger, the housing, the pool and the 1 % inside; "a run that stops ... gives no flow". "No other limit is used" (`RULES.md:55`). [RUNPLAN.md](RUNPLAN.md) line 43 treats only a run *stopped* by the solver as a result without a flow. [M1-084/RULES.md](../M1-084/RULES.md) lines 9 and 41 make removed oil a reported figure and leave the solver's 1 % apart.

So the 2 mm run counts as far as the speed limit goes: 1 particle of 344 068 removed, 7.08e-06 kg beside 0.286 kg collected. One small thing seen on the way, not changed: `scene.rs:893` writes `guard_speed_m_s` as `0.1 x c0` with the 0.1 fixed, while the limit actually used is `speed_guard_fraction x c0` (`scene.rs:1005`). Both are 10.0 m/s here because the fraction is 0.1.

## Device time: over the cap

| | `base_3mm` | `base_2mm` | together |
| --- | ---: | ---: | ---: |
| Estimate in the packet | 2.5 h | 12 h | cap 16.0 h |
| Active GPU time of the leg 0.30 to 3.0 s | 3.01 h | 23.46 h | **26.47 h** |
| Lease time by `gq` | 3 h 01 min | 23 h 28 min | |
| Steps per second, leg to 0.30 s / leg to 3.0 s | 39.3 / 24.4 | 10.4 / 4.7 | |

Basis: `scene.performance.elapsed_s` of each run record, which runs on across the resume, minus the same field of the Step 1 record. **The 2 mm leg took 23.46 h, almost twice its 12 h estimate, and the two legs together used 26.47 h against the hard cap of 16.0 h: 10.47 h over.** The run was not stopped at the cap. Both legs ran slower per step than the first 0.30 s, the 2 mm leg by a factor of 2.2 and on another card than its first leg. The cause was not looked into here. At the rates of this leg, 3.0 to 5.0 s needs about 2.2 h at 3 mm and 17.4 h at 2 mm (195 560 and 293 333 steps).

## Raw outputs and how to repeat the analysis

- Raw outputs stay outside git in `/work/particlesimulation/.agent-runs/R26/M1-035-out`, as in Step 1: the run records (4.2 and 6.3 MB), four frames per run, the two newest states per run and the logs. Their SHA-256 are in [step2_3mm_2mm_raw_sha256.txt](step2_3mm_2mm_raw_sha256.txt), 17 files and the program; `sha256sum -c` on the list passes.
- The states at 3.0 s are kept for the extension: `base_3mm.state_0000293339.bin` and `base_2mm.state_0000439999.bin` (and one older state each).
- `python3 validation/runs/M1-035/step2_3mm_2mm_analyse.py` reads a fixed list of files, not the folder, so the outputs of the extension in `ext5/` do not change it. Two runs give byte-identical `step2_3mm_2mm_summary.json`, `step2_3mm_2mm_raw_sha256.txt`, `step2_3mm_2mm_results.png` and `step2_3mm_2mm_slices_3s.png`.
- `python3 -I validation/runs/M1-035/verdict.py RAW/base_3mm.json RAW/base_2mm.json` run again gives `verdict_3mm_2mm.json` byte for byte (SHA-256 `5a212f88...`). The analysis stops if its two drifts differ from that file.

## What stays open

- **3.0 to 5.0 s on both spacings** (R26/A50, running), then `verdict.py` on 3-5 s. Still not steady there means "cannot be told" for that spacing.
- **`base_1.5mm` to 3.0 s** (R26/A46, running). The verdict is about the 1.5 mm run.
- **The assumption tests** of Steps 3 and 4, at 3 mm or 2 mm as the accepted flows decide.
- **Residual: device time over the cap** by 10.47 h, cause of the slower steps not known (above).
- **Residual: one run per spacing.** U_stat is the spread of 8 blocks of one run, not of repeated runs.
- **Not checked here:** why the level at 3 mm keeps moving (the `near_wall` gauge rises by 2.4 mm while `behind_tank` falls by 2.3 mm between the halves). The extension will show whether it settles.
