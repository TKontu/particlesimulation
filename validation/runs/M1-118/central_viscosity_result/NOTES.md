# The central viscosity form with the exact wall map: kept (M1-118 step 3)

LLM-built (R26/A73, PR #312; run and notes by the planner), not expert-reviewed. Rules, fixed before the run: [RULES.md](../central_viscosity/RULES.md). Cause of the fault: [shear_torque](../shear_torque/NOTES.md).

**Answer by the rules: kept.** With `viscosity_form: monaghan_central` the torque in steady shear is right within 1 %, and for the reason the desk study gave.

| `couette_050`, 0.5 mm | locked form | central form | calculated before | limit |
| --- | ---: | ---: | ---: | ---: |
| torque error, inner cylinder | -37.7 % | **-0.91 %** | -0.8 % | 3 % |
| torque error, outer cylinder | - | -0.89 % | equal to the inner | - |
| largest speed error, % of wall speed | 0.74 | **1.97** (at 12 mm) | 2.0 | 3 |

At 1.0 mm (no limit, only a prediction): torque +2.13 % (calculated +2.3), largest speed error 2.54 %.

![Left: torque error on the inner cylinder, -37.7 % with the locked form, -0.9 % with the central form at 0.5 mm and +2.1 % at 1.0 mm; the limit is 3 %. Right: speed error between the cylinders with the central form, from +2.0 % near the inner wall to -0.4 % near the outer one at 0.5 mm, +2.5 to -0.4 % at 1.0 mm](torque_and_profile.png)

- **It is partly luck.** Two errors of opposite sign nearly cancel: the coarser run reads higher, as calculated. At 0.25 mm the desk study expects 2.5 % too little.
- **The speed profile got worse,** 0.74 to 1.97 %, inside the limit.
- **Splash, one pair of runs:** torque 0.1447 to 0.1618 N m, +11.8 %. Named before the run: 0 to +7.6 %, with 5 points of drift each way. It is inside, near the upper end, and decides nothing. Every check of `splash_4mm` passes with and without the form. The slices show more oil thrown off the disk with the form; one pair cannot tell this from chance.
- **GPU tests:** 322 passed, 0 failed, 2 ignored, alone on the card.

![Oil in the 4 mm splash case at 0.15 s, speed in colour: with the locked form a thin film and little spray, with the central form more drops to the left of the disk](slices_splash.png)

## Planner decision

Merged as an option, off by default. Next: the other small cases in which viscosity matters, with and without the form, and enough splash runs to tell the rise of the torque from scatter (R26/A79). Only that can make it part of the scheme. The program refuses it together with half-precision wall maps until a GPU test covers the pair.

**Not shown:** edges and corners against an exact flow; other speeds; films; real gear cases.

## The run

- Program `2ca19a5`, one RTX A2000 (GPU 4), 2026-12-20, lane `m1-118-central-viscosity`, gq `06428c7e8d`, 88 minutes: 7 for the four runs, 76 for the GPU tests. No time is judged.
- Figures: [summary.json](summary.json) (the judge's result.json), [table.md](table.md). Raw output: data folder, `validation/runs/M1-118/central_viscosity/run1`; SHA-256 of `result.json` `c8095b180724425fe12c142ed87e7e89c9dd0857e56877acc8643e770b545a4c`, of `gpu_tests.log` `13602d3e0058b49816570d43057a092e07ebca82c8583be12bd20382da35d75e`.
- Figures again: `python3 draw.py RAW`, and `python3 scripts/render_2d_slices.py compare --runs RAW/splash_locked/watch RAW/splash_central/watch --labels "locked form" "central form" --time 0.15 --plane xy --color speed --vmin 0 --out slices_splash.png`.
