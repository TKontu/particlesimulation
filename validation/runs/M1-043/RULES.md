# M1-043: rules, fixed before any full run and before any budget number was read (R25/A23)

LLM-built (R25/A23 executor, Claude); no expert has reviewed it. Question: what lets the density the particles carry and the space between them drift apart in the steady jet (M1-041: the particles fill 0.928
of the space near the wall and 0.978 at 40-60 mm)? No fix is made here.

## Known when this was written

- All M1-030, M1-039 and M1-041 results. Reading the kernel gives one expectation: at a wall at rest the solver takes the mirror velocity -u for the wall particle, so an approaching particle gains density at twice the
  rate at which its kernel sum with the wall grows. I expect the wall pairs (e) to matter near the wall. The shares are unknown.
- Premise 1: the M1-041 raw states give all 612 densities of its `push.csv`, to the printed digits.
- Premise 2: in a smoke run of 0.02 s (590 steps, impact included) the pair formulas give the solver's density rate for every particle at every step to 7e-12 1/s, with rates up to 53 1/s.
  The terms below add up to the change of the gap to 1e-14. Only these two errors were read, not the terms.
- Those errors are for all particles the smoke run followed. `offline.py` agrees with single steps of `budget/` to 0.003 1/s (the program uses the logarithm of a finite step). That check also printed the largest single-particle
  size of each term at 0, 0.01 and 0.02 s (up to 57 1/s, during the impact). No mean, sum or share was read.
- Premise 3: `dam_break` takes shifting off, density diffusion off, `wall_velocity` shepard and `wall_pressure` adami (M1-039 and M1-041 ran them). It refuses `wall_velocity` extrapolated.

## The gap and its budget

For particle i: **g = ln(rho_i / rho0) - ln(S_i / L)**, S_i = dp^3 times the kernel sum over fluid and wall particles and itself, L = its value on a full lattice (1.0031). g is 0 if the spacing fits the density,
positive if the space is emptier than the density says. Each step changes g by exactly these terms, each as it enters g (+ = opens the gap):

| term | what it is |
| --- | --- |
| a | the plain continuity sum (fluid pairs, and wall pairs with the wall's real velocity 0), minus the rate of ln S from the same velocities |
| b | the Riemann pressure-jump part of the density equation, fluid pairs |
| c | the density diffusion |
| d | the change of ln S by the shift; the density is not changed by it |
| e ghost | what the mirror velocity adds to the wall pairs beyond the real wall velocity |
| e jump | the pressure-jump part of the wall pairs (only where the fluid pressure is negative, since the wall pressure is cut at 0). With Adami walls only the sum of both e parts is meant |
| t | the rest: finite step, and the positions move with the new velocity while the density uses the old one |

b and c have no counterpart in the particle motion, so they enter in full. In the second order a also holds the factor 1/S.
The shift is separated exactly: after a step the positions are x + dt v_new + shift, and v_new is known.

0.01 s between the M1-041 states is too coarse: a particle crosses one spacing in 1.8 ms. `budget/` is a copy of the M1-041 `dump/` program without gauges. It reads the state back after **every** step and adds the terms up per particle.
It follows the particles that have stayed within 25 mm of the axis; the regions end at 10 mm. First step, offline: `offline.py` computes the rates of all terms from the saved M1-041 states with its own code (numpy, no shared
formulas with `budget/`), and is checked against single steps of `budget/`. It gives rates per distance and decides nothing.

## Regions, window

As M1-041: within 10 mm of the axis; **near** = first two spacings (10 mm) from the wall, **far** = 40-60 mm. Window 0.15-0.30 s, every 1 ms, three 50 ms blocks. Uncertainty = half the range of the block means.

- **Whole-jet gap** G = mean g of the particles in the far region. Budget: g at time 0, then the terms from 0 to 0.06 s (the start), then the terms from 0.06 s to now.
  0.06 s = the impact at 7 ms plus one sound run through the 1.2 m block and back.
- **Wall gap** D = mean g near minus mean g far, same time. Budget per particle: from its last passage of 50 mm from the wall to now. A particle that passed before 0.06 s, or never, is counted from 0.06 s: it was there during the start.

Shares, of G and of D separately:

- a, b, c, d, e (both parts), t: mean of the added-up term over the particles in the region, over the mean gap.
- **f, history**: for G, the mean g at 0.06 s. For D, (g at 0.06 s minus the far mean) of the particles counted from 0.06 s, times their part of the region. The terms up to 0.06 s are shown beside.
- **entry** (D only): the same for the other particles, at their passage of 50 mm. It should be near 0.
- **unexplained** = 1 minus all shares. It should be 0 but for particles that left the 25 mm strip and came back; if more than 2 % of a region is not followed, this is reported.

**The main source** of a gap: the share s with uncertainty u has s - u >= 0.5. If several pass, the larger is the main source and the other is named too. s + u < 0.5: not the main source; below -u: works against the gap. Otherwise undecided.
A term can be an answer to another one: the pressure lets the particles spread until the density fits, so the gap grows as fast as the sources add density. The budget shows what drives it at a given state, and the runs test what happens without it.

**Link to M1-041.** Its density is taken at fixed points, g at the particles. ln(density far / density near) and -ln(density far) of the same run are compared with D and G. If the ratio D or G over that value is outside 0.7-1.3,
the shares are stated for g only, and the rest is called an effect of the arrangement.

## Runs, at most six

`base` first. Its states must be those of M1-041 bit for bit, else stop and report. Then, for each gap, the options that act on a term with a share of at least 0.25:

| term | run |
| --- | --- |
| d | `noshift` |
| c | `nodelta` |
| e | `shepard` (other ghost velocity), then `adami` (other wall pressure, changes e jump) |
| d and c both | also `noshift+nodelta` |
| a, b, t, f | no option exists; say so |

An option confirms a term if the gap it makes (box density as in M1-041, and g) falls by at least half, uncertainty = sum of both half ranges over the gap of `base`, with the same words as above. If the gap stays, the budget of that run says
which term took over. The early time 0-0.15 s of `base` is shown for f. A stopped run is counted and not repeated.

## Correction

Proposed only for a named source. It must say where it acts in the step, how often, what it does at a free surface and at a wall, which mass and still-water checks it must pass, and its cost. An offline try on one saved state decides nothing.

These rules are not changed after this commit; a departure is logged in NOTES.md.
