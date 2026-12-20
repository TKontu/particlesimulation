# Why the thin film comes off: result, and what was known before the runs

LLM-built (R26/A71; result by the R26 planner), not expert-reviewed. [RULES.md](RULES.md), fixed before the runs, says what is run and how it is read.

## Result: all 123 runs are whole, all three answers are "cannot be told"

Program of `3dba429`, one RTX A2000 shared with other work, 2026-12-20, lane `m1-118-film-causes`, gq `657379d8f4`. Every figure: [table.md](table.md), [summary.json](summary.json). The full `result.json` (117 kB, with the SHA-256 of every raw file) lies with the raw output in the data folder, `validation/runs/M1-118/film_causes`; its own SHA-256 is in summary.json. No run at 0.5 mm was made, because no set was chosen.

| part | word by the rules | what was seen |
| --- | --- | --- |
| a combination of the five options | **cannot be told** | the film comes off in 96 of 96 runs, 76 to 112 of about 768 particles, first at 0.73 to 0.83 s |
| the spacing | **cannot be told** | finer is not better: first oil at 0.29 s (2 mm) and 0.31 to 0.32 s (1 mm) instead of 0.73 to 0.79 s (4 mm) |
| growth as in theory | **cannot be told** | the film broke at 0.3 s, so only two states lie before the break; the rules ask for three |
| control: wall suction off | worse, as expected | first oil at 0.19 s, 292 to 299 particles |

- **No set of these five options is a way out.** The corner push changes neither the number thrown off nor the first time in any of the 48 pairs of runs, so 16 of the 32 sets are really different.
- **A finer spacing is no way out either**, down to 0.5 mm.

## Read afterwards: it lets go suddenly

This part was read after the judge had spoken and changes no word above ([look_closer.py](look_closer.py), [release.json](release.json)).

![One layer of oil under the cylinder at 0.2, 0.3 and 0.4 s, spacing 1 mm, and the fastest particle in time at three spacings](slices_film.png)

- **At 2 and 1 mm the film turns steadily with the wall for 0.25 to 0.29 s,** then the fastest particle gains 9.76 to 9.78 m/s every second. That is free fall: nothing holds it any more.
- **At 1 mm a row of oil leaves under the cylinder,** over about 50 mm. What stays there is at most about 1.6 mm thick.
- **Waves are still very small when it lets go.** From 0.1 to 0.2 s the unevenness grows by 0.9 to 1.0 per second, about 0.6 of the theory (1.6), so the early growth fits it. But at 0.2 s it is only 3 to 4 % of the thickness, and RULES.md asks for a third at the break. From 0.2 to 0.3 s it grows by 5 to 9 per second, when the oil is already leaving. This speaks against growth as in theory as the only cause. It is no proof: two states, one layer of ten.

**Not known:** which force lets the row go. **Next:** a desk study of what holds the outermost row (R26/A74), before another series on a card.

# Before the runs

## Start

```sh
bash validation/runs/M1-118/film_causes/queue_film_causes.sh /work/particlesimulation-data/validation/runs/M1-118/film_causes
# after a stop; whole runs are kept:
bash validation/runs/M1-118/film_causes/queue_film_causes.sh --go-on /work/particlesimulation-data/validation/runs/M1-118/film_causes
```

It copies the release program of series 2 (`3dba429`, checked against its `run.json`), lets it read all 149 cases, and takes one lease of 1 GB on an RTX A2000 that others may use too. Whatever
has run is judged, also after a stop. `origin/main` has the cell order of M1-115 since then; it is off by default and refused for these cases (RULES.md).

## Card time: about 4 to 6 hours on a busy card (estimate)

| part | runs | one run, estimate | time limit of one run |
| --- | ---: | ---: | ---: |
| `film_thin` | 99 | 1.6 min | 5 min |
| 2 mm | 3 | 4 min | 15 min |
| 1 mm | 3 | 10 min | 60 min |
| 1 mm, short runs | 18 | 1 to 5 min | 40 min |
| 0.5 mm, chosen | 0 to 2 | 45 min | 180 min |

- **Basis:** trials of 0.01 s on GPU 2 beside the run `base_1.5mm`: 12.6, 13.3, 17.4 and 39 ms per step at 4, 2, 1 and 0.5 mm. The same `film_thin` took 13 s as a whole in series 2 and 3.4 s alone,
  so a quieter card is several times faster.
- The whole is ended only after 30.5 hours. That is the sum of all single limits and some room, so it never cuts a run that is within its own limit.

## Checked before the runs

- **On the host:** the program reads all 149 cases. The film checks its options only after it has opened the card.
- **On the card, before the rules were written:** `film_thin` took all 32 sets and the control, 68 of 68 steps (0.01 s) each. A repeat gave the identical last layer. A run ended at 0.49988 s followed
  the whole run: at four common times the torque agreed to about 1e-8 N/m and the top speed within 0.0001 m/s. No growth figure was worked out from it.
- **On the card, after the rules were committed:** starts 0.79 and 0.81 (758 and 779 particles; 768 at 0.80), 2 mm (3069), 1 mm (12 294) and two sets at 0.5 mm (49 169), 0.01 s each. All went to their end.
  This is no run of the series.
- **The judge reads real records:** `film_locked` and `film_inward_damping` of series 2, as series 2 read them (101 thrown off, first at 0.792 and 0.830 s).
- **The growth figure on made-up layers:** a wave of known size is read back within 0.002. At 0.01 s the real start at 1 mm reads 0.033, so the particles begin far more even than at random (about 0.3).
