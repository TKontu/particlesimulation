# M1-061: rules fixed before the runs (R25/A40)

LLM-built (R25/A40 executor, Claude); no expert has reviewed it. Two questions: does the 4.6 % that the viscous torque lacks at the Couette wall shrink with the spacing (part A), and
does the 160 mL/s tank run with a sound speed that covers emitter speed plus fall (part B)? No kernel, default or limit changes. The 3 % Couette limit stays.

## Already known: this is not blind

- M1-054: viscous share 95.4 % at 0.5 mm, limiter on or off; numerical dissipation adds 4.1 % with the limiter off.
- **Formula, no run** ([formula.json](formula.json)): on a regular cubic lattice with h = 1.5 spacings the central pair form carries 93.3 % of the viscosity, in the liquid and across a flat wall alike, with our ghost
  velocity and with that of SPHinXsys. The value depends on h over the spacing and on the arrangement, not on the spacing itself.
- **Old record** (M1-054, set L): the measured velocity profile between 12 and 18 mm has 99.7 % of the exact shear, so the liquid carries only 95.7 % of its viscosity there, not only the wall.
- So the expectation is: **it does not close**, and the wall pair is not the cause.

## Part A: Couette, limiter on, all other options off

Measured with `probe/` (the torque tool of M1-054, terms unchanged), on one RTX A2000. Runs: the M1-054 case again (0.5 mm, 6 mm long); then 0.5 and 0.25 mm, both 5 mm long. The shorter length keeps 0.25 mm below
max_particles; the solver needs at least 3 supports (4.5 mm) at 0.5 mm. h stays 1.5 spacings. Samples are at the same times.

**A run counts** if it finishes, its total agrees with the solver's own wall load within 1e-6 of the exact torque at every sample, and the viscous share in the two halves of the window differs by less than 0.002. The
shorter length counts as harmless if it changes the viscous share at 0.5 mm by less than 0.002. A run that does not count leaves "cannot be told".

Error E = |1 - viscous share|, both 5 mm long:

| E at 0.25 mm over E at 0.5 mm | verdict |
| --- | --- |
| at most 0.5 | closes with the spacing |
| at least 0.8 | does not close |
| between | cannot be told |

**Where the gap sits.** Viscosity carried in the liquid = viscous share over the measured shear (fit u = A r + B / r, 12 to 18 mm, over the exact B).

- In the liquid, if 1 minus that value is at least two thirds of E, in both 5 mm runs.
- At the wall, if 1 minus the measured shear is at least two thirds of E, in both. Otherwise: cannot be told.
- Reported beside it, without a verdict: the kernel sum on the positions in the run.

**Time.** A piece of 300 steps at 0.25 mm gives the time per step and the memory (must stay below 1 GB). The first choice whose 0.25 mm run needs at most 3.5 h is taken, for both 5 mm runs:

1. to 0.30 s, averaged from 0.20 s (as in the case); 2. to 0.15 s from 0.10 s; 3. to 0.10 s from 0.06 s (M1-002: steady from about 0.05 s). If none fits, the 0.25 mm run is not made.

## Part B: tank at 160 mL/s, sound speed 18 m/s

One run each, 4 s planned; the tank stops itself when it floods.

- **Today's defaults: passes** if the record is written, its five integrity checks hold and the verdict is "flooding" (limits of `scheme_change/compare.py`). Otherwise it fails, with the reason.
- **Limiter on: set LSF** (limiter, shifting 2.0, tensile floor 0). Reason: the free-fall stop of M1-054 was seen only in the four sets with shifting and floor; the limiter alone stops earlier, in the first
  layers of the jet, and cannot show it. LSF has the fewest options of the four.
  - **Free-fall stop gone**: the run passes 0.099 s and does not stop later on a particle in free fall.
  - **Not gone**: the first too-fast particle is in the falling jet, above the liquid, and its speed is within 2 % of sqrt(v_e^2 + 2 g drop) with v_e the emitter speed when it left.
  - A stop for another reason is a result: reported with step and place (the same case again in the M1-054 probe, a diagnosis only). The update order is M1-060.

## All runs

One at a time, below 1 GB, under a gq lease, at most 5 h of device time. No run is repeated to get another result. A run ended from outside (lease, kill, memory) may be repeated once with the same case, and that is logged.
