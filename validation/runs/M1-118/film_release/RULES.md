# What holds the outermost row of a hanging film: rules

LLM-built (R26/A74), not expert-reviewed. Assignment M1-118-film-release. Written and committed before the first figure of this study. A desk study: no solver change, no card run.

## Question

Oil comes off the underside of the turning wall in every recorded run. Which term of the scheme, or which missing term, lets the outermost row fall? The answer ends in **one** recommendation.

## What I knew when I wrote this

- The packet, the notes of [film_causes](../film_causes/RULES.md), and the raw records, which I read for the premises:
  - first oil 12 mm beyond the film (starts 0.79, 0.80, 0.81): 2 mm 0.287, 0.293, 0.293 s; 1 mm 0.306, 0.312, 0.324 s; 4 mm 0.730, 0.792, 0.761 s; 4 mm without wall suction 0.193, 0.193, 0.187 s;
  - at 1 mm the third row, which is only partly filled, leaves between 0.2 and 0.3 s. The two full rows stay to 0.6 s.
- The code of the terms. I have calculated nothing with it.
- **My guess, from the formulas alone:** the pressure jump in the density rate evens out the pressure between rows within a millisecond. A particle that drifts outwards then cannot keep the lower density that would pull it back. No switch of the recorded series turns that term off. The guess may be wrong; the rules below do not depend on it.

## Part 1: the terms

Read in the code, with file and line. No margin.

## Part 2: forces and densities, calculated

- **State:** rows at 1/2, 3/2, ... spacings from a flat wall, outermost row filled to the share that gives the film its thickness (flow over wall speed: 2.378, 2.408, 2.438 mm). Formulas of the kernels.
- **Given:** (a) the normal acceleration of each row at rest density, and with the true pressure of a hanging film, minus density x g x depth below the surface; (b) the pressure and density deficit at which every row is in balance in its place.
- **A term can deliver the deficit** if it lowers the density of a particle that moves away from the wall. **It removes the deficit in time** if it alone brings it down by a factor e in less than 0.24 s: the earliest recorded release at 2 and 1 mm, less 0.05 s of free fall over 12 mm.

## Part 3: the host model

A flat film under a flat wall, periodic along it, 20 x 10 places per row, at most 600 particles, double precision. Pair, wall, reset, shift and guard formulas and the order of a step are those of the kernels. **Left out:** the curvature of the wall, gravity along the wall and its turning, the noise of single precision, the lattice form of the wall's kernel sum, and the surface flags (a film thinner than the reach lies wholly in the band). The start spreads the outermost row as the program does.

**The model counts only if all three hold:**

1. **Time:** the first particle is 12 mm beyond the film within **20 %** of the record of the same start, in all six cases (2 and 1 mm, three starts).
2. **Suction:** at 4 mm it comes off at least **1.25 times earlier** without wall suction than with it, in all three starts. Never by 1.25 s counts as later.
3. **What falls:** at 1 mm, 0.1 s after the release, the number of particles still within 2.5 spacings of the wall is within **5 %** of the two full rows, in all three starts.

Why 20 %: free fall from the start would take 0.05 s and a film that holds never comes off, so both fail by far. The records of three starts differ by 6 %.

Reported, not judged: the time at 4 mm against the records (there gravity along the wall piles the oil up, which the model leaves out), and the drift of the outermost row between 0.1 and 0.2 s at 1 mm against the records.

**If one fails, the model proves nothing.** Then NOTES says so first, parts 1 and 2 stand alone, and no figure of the model supports the recommendation.

## Naming a term (only with a model that counts)

Each of these is switched off alone, at 2 and 1 mm, three starts each: pressure jump in the density rate, density diffusion, density reset, shift, dissipation in the pair pressure; and the first two together.

- **Named:** without it the release comes at least **1.5 times later**, or not by 0.6 s, in all six cases. A run that becomes unstable (a speed above 3 m/s before any particle is 12 mm out, or a number that is not finite) is no answer.
- Two terms named: both are reported, none is called the cause alone. None named: "cannot be told".

## The recommendation

1. **A change**, if the model counts, a term is named, and a changed form of that term (or the missing one) holds the film to 0.6 s in all six cases of the model and at 4 mm to 1.25 s. The change must leave liquid under pressure alone or say what it does there. It is an opt-in, with formula, lines, cost and the cases that could get worse.
2. **Otherwise a card run:** the one that separates the causes left. It needs no new code, takes at most 10 minutes on one RTX A2000, and the causes must predict times that differ by more than 1.5 times, against a scatter of 6 % between starts.

Either way it is a proposal to the planner. Whatever comes out, a flat model of 2.4 mm of oil says nothing about a fast wheel.
