# M1-090: what makes the bath thinner than the solver thinks?

LLM-built (R26/A19 executor), not expert-reviewed. Diagnosis only: no cure built, nothing compared with a measurement. Rules: [RULES.md](RULES.md), committed before the runs and before any budget was read.

## Answer

**By the rules: cannot be told, for shifting and for density diffusion.** The budget names shifting, but switching it off for 0.05 to 0.2 s did not take half of the drift away. What can be said:

- **Shifting is the only term of the solver that makes oil under the surface thinner.** Below 50 mm it adds 2.1 % per second (mean 0.30 to 1.0 s). Every other term is below 0.1 or works against it (walls: -0.4).
- **It is not the only source.** Thin oil also comes down from above 50 mm: 1.5 of the 3.2 % per second by which the oil below 50 mm thins.
- **Without shifting, oil no longer thins on its way** (-0.2 to -0.3 % per second, with shifting +2.1). But the space between disk and tank went on losing particles as fast as before from 0.40 to 0.50 s: 15.2 against 15.3 % per second.
- **Density diffusion does nothing here:** 11.3 against 11.2 % per second early. The time step, the pressure part and the suction floor are no cause either.
- **So curing the shifting alone will probably not be enough for M1-035.** It should come first all the same: it is the larger and the better known part.

seen: [summary.json](summary.json), [follow.json](follow.json), [source.json](source.json), [resume_check.json](resume_check.json).

![Left: between disk and tank the gap grows from 0.8 to 3.3 % by 0.50 s in the stored run and to 2.8 % with shifting off; with density diffusion off it lies on the stored run to 0.40 s. Middle: in the whole deep bath from 0.95 s the three runs stay close together. Right: of all terms only shifting makes the oil below 50 mm thinner, by about 2 % per second](drift.png)

## The two ways do not agree, and why

| | stored | shifting off | diffusion off | smallest change that counts |
| --- | --- | --- | --- | --- |
| **between disk and tank, 0.30-0.40 s** [% per s] | 11.2 | 8.4 (25 % less) | 11.3 | 2.5 / 2.6 |
| **whole deep bath, 0.95-1.00 s** [% per s] | 3.1 | 2.5 (20 % less, **not seen**) | 2.9 (not seen) | 0.9 |
| budget: share of shifting / diffusion, early | | 103 % | 0 % | |
| budget: share of shifting / diffusion, late | | 136 % | -3 % | |
| third run: between disk and tank, 0.40-0.50 s [% per s] | 15.3 | **15.2 (99 % left)** | | |

- The budget counts what is done to the oil **while it is in** a place. The runs count what the place loses, **also when thin oil flows in**. The rules did not foresee this difference; it was found after the first variant and written down before the third run.
- Counted particles also react to layers at the walls breaking up. By the kernel sum, which is smoother, 74 % of the growth is left in the third run, not 99 %. That is still more than half, so the reading "a second source is there" stands.
- The late stretch is too short for a word: twice its error is 0.9, a quarter of the rate 0.8.
- No variant stopped or clumped (at most 0.02 % of the deep oil). With shifting off the nearest neighbours move closer, from 0.75 to 0.71 spacings in 0.1 s. A long run without shifting is no cure.

## The budget, all oil below 50 mm

Growth of the gap between carried density and kernel sum, percent per second. It closes against what the device did to 0.0002.

| | 0.30-0.40 s | 0.95-1.00 s | 0.30-1.00 s |
| --- | --- | --- | --- |
| **shifting** | **2.09** | **1.78** | **2.12** |
| no-slip velocity at walls | -0.26 | -0.50 | -0.37 |
| form of the density rate | 0.00 | -0.11 | -0.06 |
| pressure part of the density rate | 0.01 | 0.03 | 0.02 |
| density diffusion | 0.00 | 0.00 | 0.00 |
| time-step error | 0.00 | 0.00 | 0.00 |
| sum, made below 50 mm | 1.85 | 1.19 | 1.69 |
| **brought from above 50 mm** | **-0.57** | **1.29** | **1.47** |
| growth seen | 1.28 | 2.48 | 3.17 |

Minus in the line "brought": early on, more thin oil leaves upwards than comes down.

## Where

**Around the dipped disk, then carried away. Not everywhere.**

| place, below 50 mm, 0.30-1.0 s | share of the oil | shifting thins it by [% per s] | share of all thinning by shifting |
| --- | --- | --- | --- |
| within 10 spacings of the disk | 2 % | 26 | 25 % |
| 10 to 25 spacings from the disk | 23 % | 3.2 | 35 % |
| within 3 spacings of the housing | 27 % | 1.8 | 23 % |
| deep, 3 to 8 spacings from a wall | 29 % | 0.0 | 0 % |
| rest of the deep bath | 14 % | 0.6 | 4 % |

- The oil in front of the tank is the thinnest, but it is **not made thin there**. From about 0.7 s on shifting even pushes it together again.
- The shift grows with speed, so it acts where the rim drags the oil.

![Cut as wide as the disk. Top: shifting moves oil apart along the dipped rim and in the wave behind it, and together in front of the tank. Bottom: from 0.90 to 1.0 s the thin oil lies along the rim and above all in front of the tank, where the flow carries it](where.png)

## The second source: thin oil from above

Shifting off from 0.30 to 0.50 s, the same oil followed:

- Between disk and tank, 15 % of the oil at 0.50 s had been above 50 mm at 0.30 s. It makes 0.90 of the 1.12 % gap there.
- A quarter of the gap is oil from above the level at rest: 2 % of the oil, 14 % too thin on average when it has come down.
- **Likely reason, not tested:** at a surface a particle rightly has few neighbours and rest density. When it is folded under, it takes that density along. Nothing tells the solver that there is still room around it.
- **Cannot be told:** how much of this oil had been thinned by shifting before 0.30 s. Then it would be the same fault, only older. A run without shifting from 0 s would tell.

## Which cure fits

Read at second hand: the density terms of the delta-plus scheme as printed in [arXiv 2511.08700](https://arxiv.org/abs/2511.08700), eqs. 12 and 29, which takes them from Sun et al. 2019. **That paper itself was still not read.** It is a related particle method with other gradient operators; we used our kernel gradient. In both parts the particle mass stays constant.

What they would have done to our stored oil in one step ([cure.py](cure.py), [cure.json](cure.json); mean of ten states, no run, added later):

| percent per second | all below 50 mm | near the disk | deep bath |
| --- | --- | --- | --- |
| shifting opens the gap by | 2.0 | 26 | 1.2 |
| **first term alone** (-density x divergence of the shift) closes | **1.9** | **25** | **1.3** |
| **both terms, as published** close | **0.3** | **10** | **0.3** |

- **The published pair would close about a seventh of it,** because its second term gives most of the first one back. The first term alone tells the density what the shift did to the spacing. Using it alone is a difference from the reference and needs a recorded decision.
- This is one step on oil that grew without the terms. With them the oil may arrange itself differently, and the paper does report much less false growth of volume with both terms.
- **The reset of SPHinXsys does not fit as it is:** it keeps the larger of kernel sum and rest density, so thin oil stays unseen.
- **A reset that also acts on thin oil** is the only one of the three that would reach the second source. But it must not be switched on in a bath that is already thin: at 1.0 s it would set -200 000 Pa in the deep bath on average. It has to run from the start, and it needs a rule for the surface, where few neighbours are right.

## Proposals (LLM-built; the planner decides)

1. **Change M1-083.** Its question was fast oil and momentum. Put the density part first and on its own; test three forms: first term alone, both as published, none. The momentum term stays a later, separate step. Read Sun et al. 2019 before building.
2. **First small case: a disk turning wholly under oil in a closed, full box,** 4 mm, no surface. There only shifting can thin the oil. Measure: kernel sum against carried density, as here. Pass: less than a tenth of the drift without the term, still water unchanged.
3. **Second small case: a wave or a falling block of oil folding into a bath, shifting off and on.** It tests the second source alone. Only if it shows there too: a reset that acts on thin oil.
4. **M1-035 stays blocked** until the 2 mm case has been run again with the cure.

## Premises

- The drift shows in 0.10 s: true. The resume repeats the stored run bit for bit, two stretches, 9 states: true. No deep-bath oil near the suction floor: true, the lowest pressure is -197 Pa.
- The case is that of M1-085, every setting equal but the end time.

## Limits

- One run per setting, 2 mm only, variants of 0.05 to 0.2 s from a bath that had already drifted.
- The kernel sum at a particle also changes when oil gets more or less regular, not only when it thins. At chance points shifting gives nearly the same rate (deep bath 1.13 against 1.25).
- 50 mm is a chosen border. "From above" includes the thin layer beside the disk above it.
- The test was not blind for the stored run. [follow.py](follow.py), [source.py](source.py) and [cure.py](cure.py) came after the first variant and have no part in the words.
- **Forecast:** 80 to 100 % for shifting, wrong in the runs (20 to 25 %); time-step error 5 to 20 %, wrong (none); third run "a third to a half left", wrong (99 %). Right: diffusion does nothing in the budget.

## Cost

2.67 device hours on RTX A2000 cards shared with other runs: check 0.29, shifting off 1.19, diffusion off 1.19.

## Raw data, not in git

Records, states and steps of all runs: names and SHA-256 in [raw_sha256.txt](raw_sha256.txt). They lie with the raw outputs of this item in the round ([RAW_OUTPUTS.md](../../RAW_OUTPUTS.md)). Read besides: the raw data of [M1-081](../M1-081/raw_sha256.txt) and [M1-085](../M1-085/raw_sha256.txt); case both_2mm.json of M1-073, SHA-256 `cccc72b1567045286a7244b2bcd18d88fd870d106a48c1c87ddac957badfcd6d`.

## Reproduce

```sh
# LIB: a clean checkout of 376c090; CASE: both_2mm.json of M1-073; FROM, LONG: raw folders from/ and long/ of M1-085
python3 validation/runs/M1-090/make_watch.py LIB WATCH_SRC && (cd WATCH_SRC && cargo build --release)
WATCH walls CASE WALLS.bin
# each under a gq lease on an RTX A2000: setting, last step, pair interval, device hours
R=validation/runs/M1-090/run.sh
$R WATCH CASE FROM/full.state_0000043999.bin RAW/check_030 none 46934 100 0.3
$R WATCH CASE LONG/full.state_0000139346.bin RAW/check_095 none 142267 100 0.3
python3 validation/runs/M1-090/check.py LONG RAW/check_030 RAW/check_095
$R WATCH CASE FROM/full.state_0000043999.bin RAW/noshift_030 particle_shifting=0 58667 500 1.0
$R WATCH CASE LONG/full.state_0000139346.bin RAW/noshift_095 particle_shifting=0 146667 500 0.6
$R WATCH CASE LONG/full.state_0000139346.bin RAW/nodiff_095 density_diffusion_delta=0 146667 500 0.6
$R WATCH CASE FROM/full.state_0000043999.bin RAW/nodiff_030 density_diffusion_delta=0 58667 500 1.0
# CASE_0: CASE with particle_shifting 0, because the state belongs to that case
$R WATCH CASE_0 RAW/noshift_030/full.state_0000051338.bin RAW/noshift_035 none 73334 500 0.8
validation/runs/M1-090/read.sh WALLS.bin RAW_OF_M1_081/both_2mm RAW_OF_M1_085 RAW BUDGET_DIR
```

The whole reading was run twice from the raw data, with identical summaries and pictures.
