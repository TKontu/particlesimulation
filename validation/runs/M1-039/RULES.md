# M1-039: rules, fixed before any full run (R25/A19)

LLM-built (R25/A19 executor, Claude); no expert has reviewed it. Question: which existing scheme option makes the layer of about four particles at the wall
in which the steady free jet of M1-030 reads 14-18 % of stagnation too high? No option is adopted here, and a better jet level alone is not a reason to adopt one.

## Runs

`make_cases.py`: the M1-030 case `free_dp5_c50` with one line changed. One run each, 5 mm, c0 = 50 m/s.

| case | change | what the code does (read in kernels/wcsph.cu) |
| --- | --- | --- |
| base | none | pair wall pressure, wall and fluid pressures cut at 0 in the force |
| adami | wall_pressure adami | one pressure per wall particle, averaged over the fluid near it. Also sets the wall density from that pressure and so changes the velocity term of the density equation at the wall |
| noshift | particle_shifting 0 | no shift step, for all fluid |
| nodelta | density_diffusion_delta 0 | no density diffusion, fluid pairs only |
| wallneg | wall_pressure_non_negative false | coupled with the tension cut: that cut still removes negative wall pressure from the force. With pair walls only the density equation changes, and only where the fluid pressure is negative |
| nofloor | tensile_pressure_floor_pa absent | fluid pairs may pull. Coupled: the wall side stays at 0 or above, but the fluid side of a wall pair may now be negative, so the clamped force below is only approximate |
| nolimiter | riemann_dissipation_limiter false | full acoustic dissipation in every pair, wall pairs included |

Neither wallneg nor nofloor acts directly where the pressure is positive, as it is in the layer. An effect there would come through the first impact or the sheets.

## Known when this was written

- The M1-030 results and raw output. The analysis was tried on them: layer 0.129 +-0.026 (5 mm) and 0.120 +-0.021 (2.5 mm); the limits below were chosen with these numbers in view.
- Smoke runs of 0.02 s of the six options: none stopped; the run records differ from the baseline only in the option named; the time step is the same. nolimiter lowers the fastest
  particle from 5.8 to 3.8 m/s and the first peak from about 1.4-1.5 to 1.0 bar; nofloor reads 52 mb instead of 181 mb on the axis just before 0.02 s. No steady level was seen.

## Baseline

base must give the committed M1-030 history of `free_dp5_c50` exactly (`baseline.json`). If not, stop and report.

## Window and conditions for a level

Window 0.15-0.30 s, three 50 ms blocks, as in M1-030. A run has a level only if all hold:

1. the record reaches 0.30 s; the tail is then at least 350 mm from the wall; the core speed varies by at most 1 % (M1-030 conditions 1 and 2);
2. each block mean of the axis probe is within 5 % of stagnation of the window mean;
3. the same for the **clamped** wall force (negative gauge readings set to zero), 5 % of the momentum flux;
4. the mean pressure of the fluid 250-350 mm ahead of the wall, over the frames of the window, is within 5 % of stagnation of zero. This is the check that the negative pressure of the first impact has gone.

Otherwise **no level**, and no statement on the layer. The window is not moved.

## Quantities

All over the stagnation pressure 0.5 rho u^2 of the same run. Uncertainty = half the range of the three block means. One run each, so no run-to-run spread.

- **Layer** = total head (pressure + 0.5 rho speed^2) within 10 mm of the jet axis, mean of the first two spacings at the wall, minus the head 40-60 mm from the wall. Should be 0.
- **Axis excess** = axis gauge minus the ideal value as the gauge reads it (M1-030).
- Beside them, never changing a word: head per spacing, head at 40-60 mm, clamped force over momentum flux, oscillation, share of area filled by particles and spread of the
  nearest-neighbour distance near the wall and at 40-60 mm, run cost.

## Words, from the layer

The change against the baseline counts as an **effect** when it is larger than 0.03 and larger than the sum of both uncertainties. The block means all fall slowly, so this sum is a cautious limit (about 0.05).

| word | condition |
| --- | --- |
| removes | effect, and the layer is within +-0.03 of zero |
| reduces | effect, lower, but above 0.03 |
| reverses | effect, below -0.03 |
| worse | effect, higher |
| none | change at most 0.03 |
| unresolved | change above 0.03 but within the uncertainty |
| no level | the conditions fail, or the run stopped early |

Also stated: whether the axis excess moves the same way by an effect (if not, the error has only moved), and whether the last block alone (0.25-0.30 s) agrees. If it does not, the word is called dependent on the window.

## Stopped runs

A run that stops on the speed guard is counted and listed as **stopped, no level**. It may be repeated once with the guard at 0.3 c0 and the same time step (`guard03`); the repeat is a separate run and is named as such.

## Follow-up runs, at most four

In this order:

1. `guard03` repeats of stopped options, at most two, in the order of the table.
2. The 2.5 mm repeat (`dp25`) of the option whose layer change is the largest effect downwards; if there is none, of the largest effect upwards; if no option has an effect, none.
   It is compared with the M1-030 run `free_dp25_c50` (called ref_dp25), which is not run again.
3. One 5 mm combination of the two options with the largest drop of the layer, effect or not, among those with a level. Not run if one option alone removes or reverses the layer, or if fewer than two lower it.

Nothing beyond that. If no option or combination removes the layer, the answer is that none of them does.
These rules are not changed after this commit; a departure is logged in NOTES.md.
