# M1-041: rules, fixed before any full run and before the H1 and H4 numbers were read (R25/A20)

LLM-built (R25/A20 executor, Claude); no expert has reviewed it. Question: why does the steady free jet (M1-030, M1-039) read about 13 % of stagnation too much total head in the
first two particle spacings at the wall, while the total push is right to about 3 %? Four candidate causes, each judged by its share of that layer. No fix is tried here.

## Known when this was written

- All M1-030 and M1-039 results. In particular the particles fill 0.93 of the area near the wall and 0.99 at 40-60 mm. Pair stress goes with density squared, so (0.99 / 0.93)^2 = 1.13:
  I expected H1 to fit before writing this. The decisive number for H1 is therefore not that ratio but the push summed pair by pair (below), which nobody has computed.
- Premise 1: the raw M1-039 frames give the committed `profile.csv` exactly, all runs, and the 2.5 mm run too.
- Premise 2: `wall_velocity` shepard and `h_ratio` 1.2 and 1.8 are accepted; smoke runs of 0.02 s did not stop. Peak device memory 136 MB (base, h12), 239 MB (h18) and 271 MB (shepard).
- Premise 3: the M1-039 analysis functions are imported, not copied. Their result on the new `base` must equal the M1-039 one.
- The frames hold x, y, speed and pressure of the particles with z below one spacing. The pressure gives the carried density exactly. **Two things are missing:** z, and the direction of the velocity.
  With shifting on, the particles leave their z layers after the impact (about evenly spread in z in the old stop dumps), so the missing layers cannot be rebuilt from one.
  So from the old frames only the density part of H1 can be tested. H4 cannot.
- Therefore `dump/`, a small program that links the unmodified library, runs the same start, step and gauges as the CLI and writes the full state. No code of the project is changed.
  On smoke states at 0.01 s the pair sums of `state.py` give the solver's own accelerations to 1e-6 m/s2 of up to 320 m/s2, in all four cases. Nothing else was read from those states.

## Runs, at most six

5 mm, c0 = 50 m/s, 2.8 m/s, one run each, full state at 0.15, 0.16 ... 0.30 s.

| case | change | coupled with |
| --- | --- | --- |
| base | none | must give the raw M1-039 `base` probe file and frames byte for byte; if not, stop and report |
| shepard (H2) | wall_velocity shepard: one ghost velocity per wall particle instead of per pair | - |
| h12 (H3) | h_ratio 1.2 | the time step, the shifting step and the density diffusion all scale with h |
| h18 (H3) | h_ratio 1.8 | the same; also 4 wall layers, 11 slab layers and 320 neighbour slots, needed for the larger support |

A stopped run is counted as stopped. It may be repeated once with the guard at 0.3 c0 and the same time step (`guard03`), in the order of the table, as long as the total stays at six. Nothing else is run.

## Window, level, layer

As M1-039 (`../M1-039/RULES.md`): window 0.15-0.30 s, three 50 ms blocks, uncertainty = half the range of the block means, conditions 1-3 for a level, the words, and the limit 0.03 for an effect.
**Condition 4 and the incoming speed** use only fluid within 60 mm of the jet axis (the jet-only reading proposed by M1-039).
**Layer** = head (pressure + 0.5 rho speed^2) in the first two spacings within 10 mm of the axis, minus the head at 40-60 mm, over stagnation. For h12 and h18 it stays two particle spacings.

## H1: the particles are sparser than their density says

In one box near the wall and one at 40-60 mm, over the window, from the full state of `base`:

- **push**: the x stress of the pressure part of all pair forces that cross the box (volume mean), divided by its value on a full lattice at the same pressure. This is the pressure the fluid really passes on.
- **share of H1** = the part of the layer that goes away when the carried pressure is replaced by the push. It is 1 if the push has no layer, 0 if the push is as high as the reading.
- **density**: sum of the particle volumes (mass / carried density, wall particles included) times the kernel at fixed points in the box, 1 on a full lattice, below 1 if the space is emptier than the density says.
- H1 also needs the density near the wall to be lower than at 40-60 mm by more than the sum of both uncertainties. If the push takes the layer away without that, H1 is undecided.
- Beside it: **share by density alone**, the same with pressure x density^2 instead of the push. The kernel sum also sees the full wall and is smoothed over 2h, so it understates a thin gap.
  It shows how much is plain sparseness and how much is how the particles are arranged.
- First step, offline: the same density and share by density alone for the M1-039 runs and the 2.5 mm run from their frames. The slab is taken as uniform along z: each particle stands for
  a line of particles one spacing apart, and the kernel is integrated along z (periodic, so no ends). This is unbiased for the mean, but noisier. It decides no verdict.

## H4: the dissipation term

Same box stress for the dissipation part of the pair forces, 0.5 beta rho c (u_L - u_R). The gauge does not read this term. Where it pushes particles apart it carries part of the push, and the pressure
needed is **lower**. So its signed share is minus the difference near - far, over the layer. A positive share raises the reading. The opposite sign cannot explain the layer, whatever the size.

Check on H1 and H4 together: the layer left in push + dissipation. It should be near 0 if the momentum balance holds; what is left is reported as not explained.

## H2 and H3: a changed run

Share = the drop of the layer against `base` over the layer of `base`. Uncertainty = sum of both half ranges over the layer of `base`, probably about 0.4, so a small share cannot be seen.
H3 gets the verdict of each value; it explains the layer only if one of them does. If the layer grows, the share is negative. Shares of different causes need not add up to 1.
The H1 and H4 numbers of the changed runs are given beside, and decide nothing.

## Verdicts

| verdict | condition, s = share, u = uncertainty |
| --- | --- |
| explains at least half | s - u >= 0.5 |
| not the main cause | s + u < 0.5 |
| undecided | otherwise |
| not testable | no level, stopped, or data missing; the reason is named |

## Link to the dam break

M1-021 and M1-027 keep gauge histories only, no particle positions, so a corrected reading of sensor 1 cannot be computed from them. If a cause explains at least half, name the run that would show it.

These rules are not changed after this commit; a departure is logged in NOTES.md.
