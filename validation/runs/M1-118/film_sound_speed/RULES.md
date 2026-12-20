# Does the evening-out of density let the film go? Two sound speeds: rules

Written and committed before the script and before any run. LLM-built (R26/A75), not expert-reviewed. Assignment M1-118-film-sound-speed.

## Question

The desk study [film_release](../film_release/NOTES.md) calculates that the outermost row of a hanging film is held only by a slight suction, and that two terms of the scheme even that suction out: the
pressure jump in the density rate and the density diffusion. If so, the film must come off later when the sound speed is higher. One short card run tests that.

## The runs: six

`film_roll` at 1 mm, locked scheme, starts 0.79, 0.80 and 0.81, each at **5 and 20 m/s**. They are the cases `roll_1mm_079`, `_080`, `_081` of [film_causes](../film_causes/RULES.md) with three values changed:

| value | at 10 m/s | here | why |
| --- | ---: | ---: | --- |
| `sound_speed_m_s` | 10 | 5 and 20 | the question |
| `wcsph.end_time_s` | 1.25 | 0.6 | all known releases lie before it |
| `average_from_s` | 1.0 | 0.5999 | must lie below the end; so late that it adds one look only |

The program is that of film_causes, built from `3dba429` (SHA-256 `25cca6b31be96ae002d5ec8b7cea8e0c31de97fea9b697b13762ba4f055acb44`), checked against the `run.json` beside it. Nothing is built.

## The time between two looks at the film

- **`end_time_s` sets it, not `sample_every_steps`.** The program looks 200 times over the whole run (`film.rs`: every `steps / 200` steps). `sample_every_steps` counts steps, but only from
  `average_from_s` on. With 0.5999 that is one look more, just before the end.
- **So the looks are 2.94 ms apart at 5 m/s and 2.98 ms at 20 m/s.** The 6.2 ms of the 10 m/s record belong to its end at 1.25 s. They cannot be had with an end at 0.6 s.
- **The times at 10 m/s are therefore taken from `grow_079_600ms`, `_080_`, `_081_`** of film_causes: the same runs with the same time step, ended at 0.6 s, with looks 2.97 ms apart.

| start | first oil at 10 m/s, looks 6.24 ms apart | **the same, looks 2.97 ms apart (used here)** |
| ---: | ---: | ---: |
| 0.79 | 0.306 s | **0.303 s** |
| 0.80 | 0.312 s | **0.309 s** |
| 0.81 | 0.324 s | **0.324 s** |

A time is seen up to one look too late. That is 1 % of the release time, against 35 % and 12 % in the limits below.

## Prediction

Time of the first oil 12 mm beyond the film, at 20 m/s over that at 5 m/s:

- **Evening-out of density: 1.57 to 1.68** (calculated by the host model of film_release: 0.262, 0.265, 0.284 s at 5 m/s; 0.412, 0.421, 0.475 s at 20 m/s).
- **True growth of waves, clumping under suction, viscous creep: about 1** (by argument: no sound speed in them; not calculated).

## Reading

| time at 20 over time at 5 m/s | word |
| --- | --- |
| 1.35 or more in all three starts | **for the evening-out** |
| from 0.89 (1 / 1.12) to 1.12 in all three starts, and the time at 10 m/s within the factor 1.12 of both others | **against the evening-out** |
| anything else | **cannot be told** |

- **For a "for", the time at 10 m/s must lie between the other two, start by start** (equal counts as between). Otherwise "cannot be told".
- **A ratio below 0.89 is no "against".** Then something else that depends on the sound speed acts, and it may hide the effect.
- **No release by 0.6 s counts as later than 0.6 s.** The ratio is then only known from one side, and that side must meet the limit by itself. If neither speed lets go, that start tells nothing.
- **A stop by the speed guard after the first release is valid,** one before it is not. The limit is 1.5 m/s at 5 m/s and 6 m/s at 20 m/s; the first oil 12 mm off moves at about 0.5 m/s. Oil that is
  seen off the film only in the look after the stop does not count as a release before it.
- A run that is missing, refused, over its time limit, or that lost oil without any being thrown off gives no time. One such run makes the answer "cannot be told".

**Changed by the planner on 2026-12-20, before any run,** on two points. First, the time at 10 m/s had to lie between the others for every word. If the sound speed changes nothing, the order of three nearly equal times is
chance, so a clear "against" could hardly be given. Second, every ratio of 1.12 or less counted as "against", also one far below 1.

## What else changes with the sound speed

| what | at 5 / 10 / 20 m/s | which way it pushes the ratio |
| --- | --- | --- |
| density reset, 2 % every 100 steps | removes suction with a time constant of 0.36 / 0.18 / 0.09 s | **down:** it removes suction faster at 20 m/s. It can hide the effect, not fake it |
| number of steps to 0.6 s, and rounding in single precision | 8 160 / 16 160 / 32 160 | **unknown.** Four times more roundings at 20 m/s |
| length of a step | 0.074 / 0.037 / 0.019 ms | **unknown,** expected small: every step is below the limits for viscosity and gravity |
| compressibility: stretch that gives the 11 Pa of suction the row needs | 0.05 / 0.013 / 0.003 % | **up:** softer oil stretches more at 5 m/s. Small: 0.5 micrometre per spacing. It can add to the effect, not make it alone |

The particle shift and the dissipation below its limiter do not depend on the sound speed (read in `wcsph.cu`: the shift goes with speed times step, the limiter cancels the sound speed).

## What the answer does not show

- **Jump or diffusion:** both scale in the same way with the sound speed, so "for" names the two together.
- **4 mm:** there the film is one broken row, and a second cause is open.
- **Real oil:** the run tests the scheme. It does not show that a real film would stay, and surface tension is not in the program.
- **Fast wheels:** the wall moves at 0.1 m/s. Decision 0033, point 7, stays open.
- The three starts are close to each other and not fully independent. There is one memory order.
- "For" is no cure and no reason to change the sound speed of any case. They pass or fail no case of the small set.

## Pictures

The record holds the positions of one layer of ten, **at the end of the run only**: at the stop by the speed guard, or at 0.6 s. Slices can be drawn from it, but the runs may have ended at different times. No run is added for pictures.
