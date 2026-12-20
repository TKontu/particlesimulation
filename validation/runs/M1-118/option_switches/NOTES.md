# One option at a time: result, and what was known before the runs

LLM-built (R26/A69; result by the R26 planner), not expert-reviewed. [RULES.md](RULES.md), fixed before the runs, says what is run and how it is read.

## Result: all 25 runs are whole

Programs of `3dba429`, one RTX A2000 shared with another run, 2026-12-20, lane `m1-118-option-switches`, gq `34887063af`. Every figure: [table.md](table.md), [result.json](result.json) with the SHA-256 of the raw files. Raw output: data folder, `validation/runs/M1-118/option_switches`.

| part | word by the rules | what was seen |
| --- | --- | --- |
| still water | **one option: the corner push** | fastest particle, mean after 1.0 s: 84 to 324 mm/s with it, 17.5 to 18.9 without it |
| jet on a plate | **one option: inward damping** | force read at the plate 0.983 of the exact one instead of 1.323 |
| thin film | **cannot be told** | oil falls in all six runs, 99 to 105 of 768 particles, from 0.79 to 0.83 s |

**Still water: the cause is named, the limit is not met.** In five of five orders in memory the corner push (`wall_map_corner_exact_normal`) drives the motion, in edges and corners. Without it 15.7 to 22.7 mm/s are left at the end, limit 9.9, and the fastest particle may be anywhere. So there is a second, smaller cause. The push was made for sharp outer corners (M1-106) and cannot simply be dropped.

![Still water with and without the corner push: one layer beside a wall at 1.40 s, and the fastest particle in time](slices_still.png)

**Jet: the option is a clue, not a cure.** Two reasons:

- The water then stands looser at the plate: the first spacing is 52 % full instead of 79 % ([plate_layer.json](plate_layer.json), by [look_closer.py](look_closer.py), read after the judge had spoken). In the locked scheme only the layer at the plate reads too high, as the picture shows.
- [M1-099](../../M1-099/NOTES.md) tested it as a scheme and rejected it: it pushed the jet off the plate and cut the torque of the splash by 47 %.

So the excess sits in the first layer, where the water meets the wall map. It is one run; by the rules it has to be repeated before anything is changed. Switching the density reset, the pull of the wall or the tension floor changes how many readings are negative, not the excess.

![Jet on a plate, locked scheme and inward damping, coloured by pressure](slices_jet_wall.png)

**Film:** none of the five options alone is the cause. Combinations, the spacing and the growth of small waves are tested next (R26/A71).

`jet_dissipation_along_the_normal` repeats the locked run in every figure, as expected: the wall map does not read that option.

# Before the runs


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
