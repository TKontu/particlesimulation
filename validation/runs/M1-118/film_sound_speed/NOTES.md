# The film lets go later at a higher sound speed, as the evening-out of density predicts (M1-118)

LLM-built (R26/A75 rules and launcher, planner's run and notes), not expert-reviewed. Rules, fixed before the run: [RULES.md](RULES.md).

**Answer by the rules: for the evening-out.** At 20 m/s the film at 1 mm lets go 1.57 to 1.64 times later than at 5 m/s. The host model of [film_release](../film_release/NOTES.md) had predicted 1.57 to 1.68; a cause without a sound speed in it would give about 1.

| start | 5 m/s | 10 m/s (known before, film_causes) | 20 m/s | 20 over 5 m/s | predicted |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.79 | 0.238 s | 0.303 s | 0.391 s | **1.64** | 1.57 |
| 0.80 | 0.244 s | 0.309 s | 0.382 s | **1.57** | 1.59 |
| 0.81 | 0.253 s | 0.324 s | 0.403 s | **1.59** | 1.68 |

![One layer of oil under the turning cylinder at three sound speeds, each at the end of its run: a film on the wall and a few falling drops in all three. Right: time of the first oil off, card run and host model, both rising with the sound speed](slices.png)

The slices are at different times, because the record keeps one layer at the end of a run only. All three films have already lost oil.

## What it means

- The result supports that the pressure jump in the density rate and the density diffusion, taken together, set the time at which the outermost row lets go at 1 mm. It shows a dependence on the sound speed of the predicted size. Neither term was switched off on the card, and the model that made the prediction shares the solver's formulas.
- **The film still comes off at every sound speed.** A higher sound speed is no cure: it buys 0.08 s and doubles the cost.
- The host model lets go 5 to 18 % later than the card at 5 and 20 m/s. Its ratios fit better than its times.

## What it does not show

- Which of the two terms matters more: both change in the same way with the sound speed. The host model says the pressure jump.
- 4 mm, where a second cause is open; real oil; fast wheels. The three starts are close to each other.
- Other things change with the sound speed too ([RULES.md](RULES.md)). The density reset pushes the ratio down, softer oil at 5 m/s pushes it up a little, and the direction of two is unknown: rounding in four times as many steps, and the length of a step.

## Next

An opt-in that leaves out the evening-out between two particles whose pressures add up to suction (`kernels/wcsph.cu`, 311-318). In the host model it held six of nine cases. It is judged on the film cases first, then on those with suction inside the liquid: `splash_4mm`, `mixed_2mm`, `jet_032`, `tank_h40`.

## The run

- Program of `3dba429`, one shared RTX A2000, 2026-12-20, lane `m1-118-film-sound-speed`, gq `843e7e8967`, 8 minutes. No time is judged.
- Six of six runs whole. The three at 5 m/s were stopped by the speed guard about 0.1 s after the first release, which the rules allow; exit 1 of every run is the program's own film check, which fails because oil came off.
- Figures: [summary.json](summary.json) (the judge's result.json, with the SHA-256 of every raw file), [table.md](table.md). Raw output: data folder, `validation/runs/M1-118/film_sound_speed`.
- Figure again: `python3 draw.py RAW FILM_CAUSES_RAW` with the two folders of raw records.
