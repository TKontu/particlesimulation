# Why the thin film comes off: combined options, spacing, or growth

Written before any run of the series. LLM-built (R26/A71), not expert-reviewed. Assignment M1-118-film-causes.

## Question

The film of `film_thin` comes off under the turning wall from 0.79 s on. [Series 2](../option_switches/RULES.md) switched five options one at a time, and it came off every time. Three
explanations are left, and each is tested by itself:

1. **A combination:** several options each disturb the film, so one takes over when another is off.
2. **The spacing:** a film thinner than one particle spacing cannot be held, and a finer one could.
3. **Growth as in theory:** the film is truly unstable without surface tension, and particle noise starts the waves.

This names causes. It is no cure and changes no limit, no scheme and no solver.

## The program

The release program of series 2, built from `3dba429` (SHA-256 `25cca6b31be96ae002d5ec8b7cea8e0c31de97fea9b697b13762ba4f055acb44`), checked against its `run.json`. Nothing is built.
`origin/main` (`93846dc`) differs from it under `crates/` and `kernels/` by the cell order of M1-115 (`reorder_every`). That is off by default and refused for these cases. The planner
compared the two and accepted the older program, because series 2 used it. This was read in the code, not run.

## The runs: 123, and at most two more

| part | case | runs |
| --- | --- | ---: |
| combinations | `film_thin` (4 mm), all 32 on/off sets of the five options of series 2, three starts | 96 |
| control | `film_thin`, locked scheme with wall suction off (`wall_pressure_non_negative`), three starts. It should be worse | 3 |
| spacing | `film_roll`, locked scheme, 2 and 1 mm, three starts. The 4 mm runs are the locked ones above | 6 |
| growth | the 1 mm runs, ended at about 0.1, 0.2, 0.3, 0.4, 0.5 and 0.6 s | 18 |
| chosen sets | `film_roll` at 0.5 mm | 0 to 2 |

- **The five options:** corner push off, shift at walls symmetric, density reset off, density diffusion off, inward damping on. Each sets exactly what it set in series 2.
- **The three starts:** flow 0.80, 0.79 and 0.81 of the largest a steady film can carry. This changes the problem a little, and the program places the particles anew. The reference moves with it:

| flow | film rising / top / falling [mm] | torque [N] | oil per length [mm²] |
| ---: | --- | ---: | ---: |
| 0.79 | 2.700 / 2.378 / 2.203 | 0.04195 | 1213 |
| 0.80 | 2.747 / 2.408 / 2.227 | 0.04380 | 1229 |
| 0.81 | 2.795 / 2.438 / 2.252 | 0.04572 | 1246 |

- **At every spacing** the film is 10 particles long along the axis, as in both film cases. The piece of film is therefore shorter at finer spacing.
- **Thrown off** means 12 mm beyond the steady film: 3 spacings at 4 mm, as in `film_thin`. The same distance is used at 2 and 1 mm.
- **The short runs** end on a whole number of time steps of the 1 mm run, so each is that run, only shorter. Without this the step would change.

## How each part is read

**A combination.** A set of options *holds* when all three starts ran to the end, threw nothing off and lost no oil. It *comes off* as soon as one start threw oil off. The word is given when
at least one set of two or more options holds, the locked scheme comes off, and every set of the same size or smaller has an answer. The smallest set is named; with several of that size, all.

**The spacing.** A finer run is *nearer to holding* when it throws nothing off, or when its first oil comes later **and** its share thrown off is smaller (0.3 s after the first). The word is
given when this is so from 4 to 2 mm and from 2 to 1 mm in all three starts, and from 1 to 0.5 mm in the start 0.80.

- **The 0.5 mm run was known before this rule:** first oil at 0.43 s and 24 % after 0.3 s, against 0.79 s and 13 % at 4 mm. Later-and-less at every step is then impossible, so **this word cannot
  come out with that record.** The runs show whether the film gets worse step by step or only at 0.5 mm.
- That run saw oil at 1.5 mm, not at 12 mm. It is given 0.032 s, the difference in free fall from rest. A film that stretches slowly takes longer, so the correction is a lower bound.

**Growth as in theory.** The figure is the *unevenness* under the cylinder: the root mean square of the film's thickness over the steady one, in waves 5 to 15 mm long, from the particles of the
last layer in the record. The fastest wave in theory is 7 mm long. The theory is that of [film_theory.py](../../../metrics/small_set/film_theory.py) (`hanging_film`): slow flow, flat wall, no
surface tension. Waves of every such length and place start equal, so the figure grows 2.1 times from 0.1 to 0.6 s; the best single wave grows 8.7 times in 1.25 s. The word is given when, in all
three starts:

1. at least three states lie 0.1 s or more before the first oil was seen thrown off (0.1 s is twice the free fall over 12 mm);
2. the rate of growth, a straight line through the logarithms, is 0.5 to 2 times that of the theory;
3. growing on as in theory to the break, the unevenness reaches a third of the thickness. A wave three times the mean one then reaches the wall.

**Cannot be told** is everything else, part by part.

## Which runs count

- A missing, refused or stopped run never counts. Exception: a film run that the program stops after oil was thrown off.
- A run that lost oil without throwing any off does not count as a film that holds.
- Each run has its own time limit. One that passes it counts as stopped and is made again with `--go-on`.

## The runs at 0.5 mm

Only if the first part says "a combination". The smallest set that holds is run; with several, first one without inward damping, then the first in the order of the table. If the chosen set needs
inward damping and another holding set does not, the smallest of those is run too. They are reported beside the answer and do not change it.

## How likely is a hit by chance

- 26 sets have two or more options. If one run held by chance with probability p, 26 p³ of them would hold three times: 0.03 at p = 10 %, 0.7 at 30 %.
- Series 2 saw 0 of 6 runs hold. That allows p up to 39 % (95 %), which gives 1.6 sets by chance. So series 2 alone does not rule chance out. The table gives p from the runs of all sets that
  do not hold, and the number expected from it. Above 0.05 a named set must be repeated with other starts before anything is built on it.
- The three starts are close to each other, so they are not fully independent.

## What this cannot show

- **A set that holds only with inward damping is a clue and no cure.** M1-099 rejected that option: it pushes incoming oil off the wall and cut the splash torque by 47 %. In `jet_032` it brings the
  force to 0.983 only because the first layer of water stands looser at the plate: the first spacing is 52 % full, against 79 % in the locked scheme.
- **Decision 0033, point 7, stays open** for every answer. It asks for the cause in both film cases and in several memory orders, and for its effect at a fast wheel. The program has one memory order
  for the film, `film_roll` gets at most two runs with one start, and nothing here turns fast.
- **Growth, limits of the figure.** Only one of ten layers is recorded. Particles are not a smooth film: if they lie at random, they alone give about 0.3, and then real growth is hidden and the rate
  reads too low. So a low rate does not disprove the theory; a rate above twice the theory does speak against it as the only cause. The waves of the theory are small and the wall is flat.
- **Growth is measured at 1 mm,** where the film is 2.2 to 2.8 spacings thick. At 4 mm a 7 mm wave is not resolved, and 0.5 mm is kept for the chosen sets.
- A wall that does not pass on the suction, or any fault that none of the five options touches, shows here as "cannot be told".
