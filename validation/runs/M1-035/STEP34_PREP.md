# M1-035 Steps 3 and 4: ready to queue at 2 mm

LLM-built (R26/A51 executor), not expert-reviewed. Nothing here was run on a GPU or queued, and no flow is claimed. Figures: [step34_summary.json](step34_summary.json), from [step34_evidence.json](step34_evidence.json) (snapshot of 2026-12-19 06:24Z; one run per spacing, two of them still going).

## Answer

- **The runs get slower as simulated time goes on, on every spacing and on both cards.** At 2 mm a step takes 3.0 times longer at 2.25-3.0 s than in the first 0.075 s. The first 0.30 s is therefore no basis for an estimate.
- **Likely cause, not settled:** the oil mixes while the particles keep their place in memory, so neighbours in space end up far apart in memory. Heat, another job on the card, saving, more neighbour pairs and the wall guard are ruled out as the main cause. One short GPU test would settle it (below).
- **Cost of the seven runs at 2 mm: about 170 h to 3 s and 345 h to 5 s** (ranges 153-187 and 298-400), or 3.5 and 7.2 days on two cards. Expect the 5 s figure: `base_2mm` itself was not steady over 1-3 s.
- **All seven cases pass the preflight.** None is refused.
- **Before queueing, work out U_stat and U_num from the two base flows.** They can settle the verdict without any of the seven runs ([below](#order-and-what-could-end-the-comparison-early)).

## Why the runs slow down

Time per step and 1000 particles [us], from `scene.performance.elapsed_s`, the run time in the saved states and the file times of the frames:

| simulated time [s] | 3 mm | 2 mm | 1.5 mm |
| --- | ---: | ---: | ---: |
| 0-0.075 | 241 | 264 | 317 |
| 0.225-0.30 | 275 | 299 | 375 |
| 0.30-0.75 | 313 | 386 | 458 |
| 0.75-1.5 | 387 | 535 | 647 |
| 1.5-2.25 | 440 | 683 | 789 |
| 2.25-3.0 | 481 | 783 | 850 (to 2.30 s) |
| 3.0-3.75 | 531 | 828 (3.10-3.15 s) | |
| 3.75-5.0 | 565 | | |

The card changed at 0.30 s for 2 mm (GPU 2 to 4) and 1.5 mm (GPU 4 to 2), and at 3.0 s for 3 mm (GPU 2 to 4).

| possible cause | evidence | verdict |
| --- | --- | --- |
| Heat | The driver has counted 44 s (GPU 2) and 45 s (GPU 4) of thermal slowdown since it was loaded, against legs of up to 60 h. The hardware thermal counter is 0. | ruled out |
| The other card | The slow-down goes on inside every leg on one card, and 2 mm and 1.5 mm changed cards in opposite directions. | ruled out as the main cause |
| Another job on the card | `gq` leased each card whole. Memory in use was constant in every leg (0.51, 1.29, 2.79 GB). | ruled out |
| Host work, saving | Saving took 0.010 h of the 23.5 h leg at 2 mm. Read-backs come at a fixed number of steps. Card load was at least 96 % in every 5-minute row. A restart did not bring the speed back. | ruled out as the main cause |
| More neighbour pairs | The largest number of pairs in any step was reached by 0.006 s. In the frames, neighbours per particle fall by 1 % (1.5 mm) to 12 % (3 mm) from start to end. | ruled out |
| Wall guard | 14 uses per step at 2 mm, for 344 068 particles. Its kernel runs over all particles in every step anyway. | ruled out |
| Power limit | Both cards are always at their limit: 60 W, set below the 70 W default; 1.0-1.2 GHz of at most 2.1 GHz on 2026-12-19. The limit did not change, so it did not start the slow-down. Past clocks were not recorded, so a clock that fell with the changing load cannot be excluded. | open as a contribution |
| Lost memory order | See below. | likely, not settled |

**Memory order.** The solver sorts only an index. Position, velocity and density stay at the particle's first place (`kernels/neighbours.cu:5`; [M1-115](../../../backlog/items/M1-115.md) point 2). From the frames we counted how many 128-byte cache lines of one position array 32 neighbouring particles touch through their neighbours, per particle (400 such groups per frame):

| simulated time [s] | 3 mm | 2 mm | 1.5 mm | 2 mm, same particles in cell order |
| --- | ---: | ---: | ---: | ---: |
| 0 | 2.6 | 2.5 | 2.7 | 1.6 |
| 0.30 | 4.7 | 4.3 | 5.2 | 1.6 |
| 0.75 | 12.7 | 11.1 | 11.7 | 1.6 |
| 1.5 | 23.1 | 23.0 | 23.8 | 1.6 |
| 2.25 | 30.7 | 32.5 | 30.7 | 1.6 |
| 3.0 | 37.4 | 39.3 | | 1.7 |
| 5.0 | 50.7 | | | |

Within each run the time per step follows this number on a straight line (R² 0.99; 7 to 10 intervals per run). The lines differ between the runs, the larger runs being steeper. This is a correlation: everything that grows with time in a run would fit a similar line.

**Cheapest test that would settle it, about 30 minutes on one A2000 (estimate), no solver change:** copy the 3.0 s state of `base_2mm`, put the particles of the copy in cell order with a small host script (position, velocity, density, removal flag, id, guard count, and the pool's slot numbers), and run 2000 steps from each state in turn, A-B-A-B, on the same card in one lease, logging the clock once a second. If the sorted copy runs near 10 steps/s instead of 3.7, the cause is memory order. If both run alike, it is not. The script does not exist yet.

**What it would be worth.** If every step were as fast as in the first 0.075 s, the seven runs would take 77 h to 3 s and 128 h to 5 s. That is a bound for a perfect cure, not a forecast. The cure is step 3 of M1-115 and changes the order of sums, so it needs its parity check and a planner decision before tests run with it.

## The seven cases

Made by `make_cases.py . SCHEME.json OUT --tests-at 2 --level-drop 4`, in `/work/particlesimulation/.agent-runs/R26/M1-035-step34/cases`; digests in [step34_cases_sha256.txt](step34_cases_sha256.txt). `housing_2mm` is byte for byte the case made in Step 1.

**`level_2mm` is provisional.** It uses the 4 mm cap of the rules, because the provisional drops of both base runs are above 4 mm. If `verdict.py` prints a `near_wall_drop_mm` below 4 mm for the steady window of `base_2mm`, make it again with that number, run its preflight again and replace its line in `step34_cases_sha256.txt`. The launcher refuses it otherwise.

Preflight with the program of `base_2mm` (`601d43c`), `--init-only`, no GPU visible:

| case | particles | largest wall map [nodes] | all wall maps | device memory (estimate) | refused |
| --- | ---: | ---: | ---: | ---: | --- |
| `level_2mm` | 360 400 | 13 676 551 | 912 MiB | 1 231 MiB | no |
| `noreturn_2mm` | 344 068 | 13 676 551 | 912 MiB | 1 217 MiB | no |
| `housing_2mm` | 305 292 | 12 211 375 | 825 MiB | 1 099 MiB | no |
| `width60_2mm` | 347 188 | 13 676 551 | 906 MiB | 1 214 MiB | no |
| `width84_2mm` | 328 468 | 13 676 551 | 940 MiB | 1 233 MiB | no |
| `length60_2mm` | 356 548 | 13 676 551 | 888 MiB | 1 204 MiB | no |
| `length90_2mm` | 337 828 | 13 676 551 | 923 MiB | 1 224 MiB | no |

- No case has oil inside a body or outside the housing at the start, and each level check at rest passes.
- `MAX_MAP_NODES` is 19 173 961 in that program and 76 695 844 on `main`. `--init-only` does not test this bound, so the sizes are computed with the arithmetic of `map_size`. The same code gives exactly the sizes in the records of `base_3mm` and `base_2mm`.
- Device memory = wall maps + 18.7 MiB + 874 bytes per particle, fitted to the three 0.30 s records (largest error 1 MiB). The card has 12 GB.

seen: `/work/particlesimulation/.agent-runs/R26/M1-035-step34/preflight/init_*.json`.

## Hours

| case | 0-0.30 s | to 3 s | to 5 s |
| --- | ---: | ---: | ---: |
| `level_2mm` | 1.2 | 26 (23-28) | 52 (45-61) |
| `noreturn_2mm` | 1.2 | 25 (22-27) | 50 (43-58) |
| `housing_2mm` | 1.0 | 22 (20-24) | 44 (38-51) |
| `width60_2mm` | 1.2 | 25 (22-27) | 50 (44-58) |
| `width84_2mm` | 1.1 | 24 (21-26) | 48 (41-55) |
| `length60_2mm` | 1.2 | 26 (23-28) | 52 (45-60) |
| `length90_2mm` | 1.2 | 24 (22-27) | 49 (42-57) |
| **all seven** | **8.1** | **170 (153-187)** | **345 (298-400)** |
| two cards, all day | | 3.5 days (3.2-3.9) | 7.2 days (6.2-8.3) |

Hours to 3 s and to 5 s count from the start of the case. Days assume both cards free without a break and no queue.

- **To 3 s:** `base_2mm` as measured, 24.6 h, scaled by the number of particles. All seven have its spacing, step size and number of steps.
- **From 3 to 5 s:** a forecast for `base_2mm`. Low 23.2 h: the newest measured rate holds. Middle 25.2 h: it slows as the 3 mm run did after 3 s (15 %). High 28.0 h: it goes on slowing as fast as between 1.5 and 3 s.
- **Range:** on top of that 10 % either way, an assumption, because another case may mix faster or slower. No test case has run.
- `noreturn_2mm` has its own end: 192 mL after 1 s. It may be done before 3 s or need longer.

## Launcher

[step34_launch.sh](step34_launch.sh), one case and one leg per call; the planner calls it, nothing else does (unwired by design until Step 3/4, item M1-035).

```bash
# From the repository. Print the command first, then run it
validation/runs/M1-035/step34_launch.sh --dry-run level_2mm look
validation/runs/M1-035/step34_launch.sh level_2mm look
# After the planner's look
validation/runs/M1-035/step34_launch.sh level_2mm 3
# Only if verdict.py says "not steady over 1-3 s"
validation/runs/M1-035/step34_launch.sh level_2mm 5
```

It checks the SHA-256 of program and case, goes on from the newest state after a crash, leaves a finished leg alone, stops at a run the solver stopped, and runs only on GPU 2 or 4. Records and states go to `/work/particlesimulation/.agent-runs/R26/M1-035-step34`. Copies named `look_*` and `to3s_*` keep the record of each leg: do not give them to `verdict.py` together with the final record.

Tested with `--dry-run` only: all 21 combinations of case and leg, and the crash, finished, stopped, damaged and wrong-case branches on a made-up folder. The run itself, the lock and the card check have not been exercised.

## Order, and what could end the comparison early

By [RULES.md](../M1-050/RULES.md) as written, read together with `verdict.py`:

1. **No test is needed if a base run fails.** If `base_2mm` or `base_1.5mm` does not count or is not steady over 3-5 s, the result is "cannot be told".
2. **The two base flows alone can settle it.** The tests can only add to U_sim. With U_0 = sqrt(U_stat² + U_num²) and U_num at least 3 |Q(1.5) - Q(2)|:
   - "agrees" is out once the two flows differ by more than 4.7 mL/s, because U_num alone is then above 14.2 mL/s;
   - if also U_0 is at least |E| - 14.2 mL/s, the result is "cannot be told" whatever the seven runs give. They would then only fill in U_in.
3. **A single test can end it.** One that stops, does not count, or is not steady over 3-5 s leaves U_in unknown: "cannot be told". So does one whose d is large enough: Q(1.5) x d above 14.2 mL/s when |E| is at most 14.2, or a U_sim of |E| - 14.2 or more when it is larger.

Stopping early is the planner's decision. The runs not made are then reported as missing, and no run is dropped after its flow is known.

**Recommended order**

1. The first legs of all seven (8.1 h, about 4 h on two cards). A stop by the solver shows here, at 5 % of the cost.
2. `level_2mm`, `noreturn_2mm`: the rules expect the level to matter most.
3. `housing_2mm`: the shortest run, and an assumption with one test only.
4. `width84_2mm`, `width60_2mm`, then `length90_2mm`, `length60_2mm`. Each pair counts only when both are done.

Run the 30-minute test above before step 2 of this list if the planner accepts it: it is small beside 345 h.

## Repeat

`python3 validation/runs/M1-035/step34_analyse.py /work/particlesimulation/.agent-runs/R26` (numpy, scipy; 1 minute) gives a byte-identical `step34_summary.json`. `step34_evidence.py` took the snapshot once; the states it read are replaced as the runs go on, so it gives newer numbers if run again. The `gq` samples are in `M1-035-step34/gq_usage_72h_5min.csv` outside git, SHA-256 in the snapshot.

## Open

- The cause of the slow-down (test above), and the part the falling clock may have in it.
- `level_2mm` waits for the drop in the steady window of `base_2mm`.
- `base_1.5mm` had used 62.6 h at 2.30 s. At its newest rate it reaches 3 s after about 89 h. If it is not steady it must also go on to 5 s.
