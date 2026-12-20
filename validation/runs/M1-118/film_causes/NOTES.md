# Why the thin film comes off: before the runs

LLM-built (R26/A71), not expert-reviewed. No run of the series has been made. [RULES.md](RULES.md) says what is run and how it is read.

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
