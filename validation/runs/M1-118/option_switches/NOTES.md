# One option at a time: before the runs

LLM-built (R26/A69), not expert-reviewed. No run of the series has been made. [RULES.md](RULES.md) says what is run and how it is read.

## Start

```sh
bash validation/runs/M1-118/option_switches/queue_option_switches.sh /work/particlesimulation-data/validation/runs/M1-118/option_switches
# after a stop, with the same programs; whole runs are kept:
bash validation/runs/M1-118/option_switches/queue_option_switches.sh --go-on /work/particlesimulation-data/validation/runs/M1-118/option_switches
```

It builds both programs, lets them read all 25 cases, and then takes one lease of 1 GB on an RTX A2000 that others may use too. Whatever has run is judged, also after a stop.

| part | runs | time of one run | basis | time limit of one run |
| --- | ---: | ---: | --- | ---: |
| film | 6 | about 4 s | first run, card alone | 5 min |
| jet | 9 | 4 to 10 min | 3.6 min with the card alone; the rest is a guess for a shared card | 30 min |
| still water | 10 | 8 to 14 min | eight runs of the first series, shared card | 30 min |

- **Card time: 2 to 4 hours (estimate).** The whole is ended only after 10.2 hours. That is the sum of all single limits and some room, so it never cuts a run that is within its own limit.
- A jet leaves 0.41 GB of states, the series about 3.8 GB. A jet takes 0.13 GB of the card.

## Checked before the runs

- **On the host:** the release program reads all film and jet cases, the tool all tank cases. The jet and the tank check the combination of options there. The film does so only after it has
  opened the card; its option blocks pass the same check when they stand in the tank.
- **On the card,** after the rules were committed: the solver takes all six film cases, 68 of 68 steps each. They ran for 0.01 s instead of 1.25 s, too short to see oil come off. This is
  no run of the series.
- **The judges read real records,** not only made-up ones: those of the first runs of `film_thin` (101 thrown off, first at 0.792 s), `jet_032` (1.3232) and `tank_h40` (376.9 mm/s).
