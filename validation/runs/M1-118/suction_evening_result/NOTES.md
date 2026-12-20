# No evening-out of density under suction: the film holds twice as long, the word is "cannot be told" (M1-118 step 4)

LLM-built (R26/A76, PR #314; run and notes by the planner), not expert-reviewed. Rules, fixed before the run: `validation/runs/M1-118/suction_evening/RULES.md` in PR #314. Cause looked for: [film_release](../film_release/NOTES.md), [film_sound_speed](../film_sound_speed/NOTES.md).

**Answer by the rules: cannot be told.** The film part says "holds much longer". In the harm part nothing got worse, but the jet with the option was not steady, so two of its checks have no answer.

## The film: later, not cured

![Left: first oil off the film. At 2 and 1 mm it moves from about 0.3 s to 0.58 to 0.74 s with the option, at 4 mm hardly at all; no film holds to 1.25 s. Middle and right: the 1 mm film when the program stopped it, at 0.57 s without and 0.91 s with the option](film.png)

| spacing | first oil off without (recorded) | with the option | times later | limit |
| --- | ---: | ---: | ---: | ---: |
| 1 mm, three starts | 0.306 to 0.324 s | 0.649 to 0.736 s | 2.08 to 2.27 | 1.5 |
| 2 mm, three starts | 0.287 to 0.293 s | 0.580 to 0.642 s | 1.98 to 2.24 | 1.5 |
| 4 mm, three starts | 0.730 to 0.792 s | 0.761 to 0.811 s | 1.02 to 1.06 | reported only |

- The three runs without the option gave the recorded times again.
- **Every film still comes off,** and the program stopped all nine runs with the option at 0.84 to 1.16 s, because falling oil passed the speed limit.
- **The calculation was too hopeful.** The host model held five of these six 2 and 1 mm films to 0.6 s without any release. On the card two of the 2 mm films let go before that (0.580 and 0.586 s), and all six by 0.74 s. So the evening-out is one cause, and at least one more is open. At 4 mm it is not the main one.

## The harm part

| case | result with the option |
| --- | --- |
| `splash_4mm` | all 7 checks inside their limits; torque 0.1447 to 0.1418 N m; sump scatter 93 to 117 Pa, limit 124 |
| `mixed_2mm` | all 4 inside; only 2.7 ms long, shows a quick break at most |
| `tank_h40` | pressure error, middle of three orders, 1.74 to 1.62 %, limit 2; no liquid lost |
| `jet_032` | **no answer:** the force on the plate was not steady |

**The jet, read afterwards and outside the rules:** no water behind the plate and 0.0014 % clumps, both far inside their limits. The force reads 1.68 times the exact value (blocks 1.71, 1.72, 1.61) against 1.60 without (1.61, 1.60, 1.58); the limit is 1.05, missed both ways. So a higher wall pressure with the option is possible, from one run.

![Oil in the 4 mm splash case at 0.15 s, speed in colour: much the same with and without the option, with a little more oil standing off the left of the disk with it](slices_splash.png)

## Planner decision

- **PR #314 is not merged.** The rules keep the option only with every check answered. The judge is not changed after the result.
- **Next:** settle the jet with rules written first, for example several runs or a longer jet, so that "not steady" can be told from "worse". Then look for the second cause in the film.

**Not shown:** real oil, a fast wheel, the cost in speed, slow harm in mixed oil.

## The run

- Program `fb71686`, one RTX A2000 (GPU 2), 2026-12-20, lane `m1-118-suction-evening`, gq `2dfe76df18` (6 minutes) and `d058ea027f` (32 minutes). The three GPU tests of the option passed. No time is judged.
- Figures: [summary.json](summary.json) (the judge's result.json), [table.md](table.md). Raw output: data folder, `validation/runs/M1-118/suction_evening`; SHA-256 of `result.json` `e39a45ac84d694488a9b223ab33adaddaec4ae430ef012bd96054258616f960f`.
- The `slices.png` of the film runs in the raw output name the planned end, 1.25 s, as their time. That is wrong: they show the time of the stop.
- Figures again: `python3 draw.py RAW`, and `python3 scripts/render_2d_slices.py compare --runs RAW/splash_4mm_without/watch RAW/splash_4mm_with/watch --labels "without the option" "with the option" --time 0.15 --plane xy --color speed --vmin 0 --out slices_splash.png`.
