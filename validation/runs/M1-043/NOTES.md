# M1-043: what lets the carried density and the particle spacing drift apart

All analysis here is LLM-built (R25/A23 executor, Claude); no expert has reviewed it. Four full runs of the 5 mm free jet (c0 = 50 m/s, 2.8 m/s), one per setting; none stopped.
`RULES.md`, the program, the cases and the analysis were committed (e5c6ebf) before any full run. The states of `base` are those of M1-041 bit for bit at all 17 saved times (`baseline.json`).

## Answer

There are two gaps with two different sources.

1. **At the wall: the mirror velocity in the density equation.** A particle that nears the wall gains density twice as fast as it gets closer to the wall particles, because the solver gives the wall the velocity -u instead of 0.
   The pressure then makes the particles spread until the density fits again, so they end up too far apart. This term alone opens 10.7 % of gap per particle on its way in; shifting and the pressure-jump term take most of it back.
2. **In the whole jet: shifting.** It spreads the particles and does not change their density. It opens 2.5 % from the start to the measurement, half of it in the first 0.06 s. Without shifting this gap is gone.

No existing option takes the mirror velocity out of the density equation, so source 1 rests on the budget, not on a run without it.

## The budget of `base`

Gap = ln(carried density) minus ln(kernel-sum density), positive = the particles are sparser than their density says. Mean over 0.15-0.30 s within 10 mm of the axis. Uncertainty = half the range of three 50 ms blocks.
"Wall gap" = first two spacings minus 40-60 mm, 0.052 +-0.009. "Whole-jet gap" = at 40-60 mm, 0.021 +-0.003. Each share is of its own gap; positive opens the gap.

| candidate | share of the wall gap | word | share of the whole-jet gap | word |
| --- | --- | --- | --- | --- |
| a continuity sum on a disordered set | 0.11 +-0.00 | not the main source | -0.01 +-0.00 | works against |
| b pressure-jump (Riemann) term | -0.64 +-0.07 | works against | -0.17 +-0.03 | works against |
| c density diffusion | -0.12 +-0.01 | works against | -0.03 +-0.01 | works against |
| d shifting | -0.71 +-0.11 | works against | 0.62 +-0.15 | undecided |
| e fluid-wall pairs | 2.05 +-0.05 | **main source** | 0.00 | not the main source |
| f left from the start (before 0.06 s) | 0.31 +-0.16 | not the main source | 0.56 +-0.01 | **main source** |
| t finite time step | 0.03 +-0.00 | not the main source | 0.03 +-0.00 | not the main source |
| entry at 50 mm | -0.04 +-0.08 | | | |
| unexplained | below 0.00001 | | below 0.00001 | |

- **f in the whole jet is shifting too.** By the rules f is the main source there and d is undecided. But of the 0.0120 left from the start, shifting made 0.0122 and the other terms -0.0002. Both parts of d together are 1.19 of the gap.
  f says when the gap was made, d says what made it.
- **e is all mirror velocity.** The pressure-jump part of the wall pairs is 0 in the window: it acts only where the fluid pressure is negative, which happens during the impact.
- **f at the wall fades.** The particles that were near the wall during the impact are 48 % of the region at 0.15-0.20 s and 14 % at 0.25-0.30 s. Their part of the gap goes from 0.026 to 0.009. The wall gap goes from 0.064 to 0.046, the last two blocks agree
  (0.047, 0.046), and e stays at 0.104-0.109. So the steady gap at the wall is made all the time; it is not history.
- The budget closes to 1e-13 per particle over all 9387 steps, and every particle of the regions was followed. The gap at the particles is 0.99 (wall) and 0.95 (jet) of the one M1-041 measured at fixed points, so the shares hold for that one as well.
- A budget says what opens and closes the gap, not what would happen without a term. That b and d work against the gap at the wall means they react to it.

## Rates along the flow

From the 17 saved M1-041 states, with separate code (`offline.csv`, 1/s, + opens the gap). `rates.csv` has the same from every step of the runs.

| distance from the wall | a | b | c | d | e | sum |
| --- | --- | --- | --- | --- | --- | --- |
| 1st spacing | 0.05 | -0.55 | -0.10 | -0.78 | 1.20 | -0.19 |
| 2nd spacing | 0.07 | -0.38 | -0.07 | -0.68 | 1.44 | 0.38 |
| 3rd spacing | 0.02 | 0.41 | 0.08 | -0.01 | 0.02 | 0.52 |
| 4th-8th spacing, range | 0.00 | -0.11 to 0.02 | -0.02 to 0.00 | 0.32 to 0.44 | 0 | 0.24 to 0.43 |
| 40-60 mm | 0.00 | -0.07 | -0.01 | 0.33 | 0 | 0.24 |

The mirror velocity acts only in the first two spacings. Shifting opens the gap everywhere else and closes it at the wall, where it moves particles into the sparse layer.

## The runs

Density = space filled over the space the carried density says (as M1-041; 1 = fits). Fall = share of the gap of `base` that is gone, box values, +- sum of both half ranges.

| run | density at the wall / 40-60 mm | wall gap | fall of the wall gap | whole-jet gap | fall of the whole-jet gap | main source at the wall |
| --- | --- | --- | --- | --- | --- | --- |
| base | 0.928 / 0.978 | 0.053 | | 0.022 | | e, 2.05 +-0.05 |
| shifting off | 0.921 / 1.009 | 0.091 | -0.73 +-0.33, no | -0.009 | **1.38 +-0.21, yes** | e, 1.01 +-0.27 |
| Shepard wall velocity | 0.901 / 0.978 | 0.082 | -0.54 +-0.33, no | 0.023 | -0.01 +-0.34, no | e, 1.80 +-0.22 |
| Adami wall pressure | 0.925 / 0.976 | 0.054 | -0.03 +-0.31, no | 0.024 | -0.08 +-0.32, no | e, 1.76 +-0.10 |

- **Shifting off confirms d for the whole jet.** The particles are then 0.9 % too dense, mainly from b. The wall gap grows because the jet behind it is denser; the density at the wall itself hardly changes (0.921 +-0.006 against 0.928 +-0.006).
  That also fits M1-039, where the layer was there without shifting.
- **Shepard and Adami do not test e by removing it.** Both still add density at the wall beyond the real closing speed. With Shepard that term is larger (0.144 instead of 0.107 per particle) and the gap is larger too. This fits e, but is no proof.
- Density diffusion has a share of -0.12 at the wall and -0.03 in the jet, so by the rules it got no run. No option exists for a and b. Two of the six runs were not needed.
- In `noshift` the gap at the particles is 1.46 times the box value in the far region, outside the 0.7-1.3 of the rules. Its shares there hold for the particles only. The fall is clear by both measures.

## Proposed correction (LLM-built; the planner decides)

**One item: in the density equation, let wall pairs use the wall's real velocity instead of the mirror velocity.** As an option, default off until it passes the checks.

| question | answer |
| --- | --- |
| where in the step | the density-rate line of the rates loop, wall pairs only: u_R = v_wall.e. The viscous and dissipation forces keep the mirror velocity |
| how often | every step, as part of the rate |
| at a free surface | no change. It uses pairs, not a kernel sum, so the missing neighbours do not matter |
| at a wall | density then rises as fast as the spacing closes. Moving walls use their own velocity, as now |
| fluid at rest | the term is zero with both rules, so still water at rest cannot change. While it settles it can |
| mass | particle masses are not touched |
| cost | none to speak of: no extra loop, pass or memory |

- **What it must not break.** A particle that nears a wall then builds up pressure half as fast, so the wall stops it later. Checks: no more liquid inside the walls than now (M1-009 already finds 0.5-1.9 % there), still water (M1-029), Couette and tank regressions,
  the wall force of this jet (1.03 of the momentum flux), impact peak and impulse of the dam break.
- **What would show it worked.** This jet with `budget/`: wall gap below half of 0.053, and the layer of 0.13 of stagnation in the reading at least halved.
- **Second, as its own item: let the density follow the shift.** Add the continuity sum of the shift displacement to the density in the shift pass. It matters for the 2 % of the whole jet, and needs one more pair sum per step, since the shifts of the neighbours must be known first.
  Do it after the first one, because shifting now helps to fill the wall layer. Sun et al. (2019), "A consistent approach to particle shifting in the delta-Plus-SPH model", doi 10.1016/j.cma.2019.01.045, adds terms with the shifting velocity to the equations for this reason.
  I read only its abstract and it was not checked by an expert.
- **Not proposed: resetting the density from the kernel sum,** as I suggested in M1-041. The sound speed turns 1 % of density into 25 000 Pa, six times the stagnation pressure. At 0.22 s a reset would change the pressure at the wall by about 150 000-190 000 Pa at once, and the
  particle-to-particle scatter alone is 9 000-16 000 Pa, against a pressure of 4 500 Pa. The plain sum is also wrong at a free surface. It would hide the two sources, not remove them.

Offline try on one saved state (`trial.json`, 0.22 s, one step, decides nothing). Rates of the gap in 1/s:

| region | now | wall correction | both corrections |
| --- | --- | --- | --- |
| 1st spacing | -0.04 | -1.37 | -0.61 |
| 2nd spacing | 0.39 | -0.87 | -0.30 |
| 40-60 mm | 0.19 | 0.19 | -0.09 |

The gap at the wall would start to close. Where it settles needs a run with the changed solver. The shift correction cancels the shift term to 2-7 % (rms), and to 13 % at the free surface of the jet. I did not find out which wall velocity published schemes use in their density equation;
a search gave no clear answer.

## How it was tested

- **0.01 s between states is too coarse** (a spacing is crossed in 1.8 ms), so `budget/` adds the terms up after every step. It is a copy of the M1-041 `dump/` program without gauges. No solver, kernel, default or probe was changed.
- **The formulas are the solver's.** With mirror and pair walls the recomputed density rate equals the solver's to 7e-12 1/s for every followed particle and step, with rates up to 61 1/s. With Shepard and Adami walls e is what is left of the solver's own rate.
- **Shift and velocity are separated exactly:** position after the step minus position before minus time step times new velocity.
- `offline.py` is separate code for the same terms and agrees with single steps to 0.003 1/s (`offline_check.json`). `analyse.py --check` finds known shares in made-up tracks.

## Departures and residuals

- After the runs I added the terms before 0.06 s for the wall region to `budget.csv`, which the rules ask for and the code had left at 0. For `base` they are b 0.017, e 0.010, d 0.006, c 0.003, a 0.002. No share changed.
- Shares that are zero but for rounding, such as d in `noshift`, still get a word in `summary.json` ("works against the gap"). Ignore it.
- One run per setting, one speed, one spacing (5 mm), one impact angle, only near the axis. Whether the same sources rule at 2.5 mm, in a corner or in the dam break is open.
- Source 1 is not confirmed by a run without it. That run needs the proposed change.
- Why shifting spreads the jet steadily was not looked into. Its step grows with the absolute speed, so a fast jet is shifted even where nothing is wrong.
- Run times 24-32 minutes on a shared card, with 4 CPU threads for the budget. Raw tracks (about 1 GB per run) are not tracked.

## Reproduce

```
python3 make_cases.py
python3 analyse.py --check
(cd budget && cargo build --release)
gq run -c gpu.a2000#2:1GB -c cpu:4 -e 120m -- ./run_jobs.sh <m1043-budget binary> <out_dir> full 4 base noshift shepard adami
python3 offline.py states <M1-041 raw base dir>                  # offline.csv
python3 offline.py pairs <out_dir of a 0.02 s smoke run>/base    # offline_check.json
python3 analyse.py same <out_dir>/base <M1-041 raw base dir>     # baseline.json
python3 analyse.py collect <out_dir>                             # budget.csv, rates.csv, box.csv, runs.json
python3 analyse.py                                               # summary.json, from tracked files only, identical on rerun
python3 trial.py <out_dir>/base/pair_t0.220.bin                  # trial.json
python3 plot.py                                                  # budget.png
```
