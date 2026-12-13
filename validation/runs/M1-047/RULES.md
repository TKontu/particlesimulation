# M1-047: rules, fixed before any full run (R25/A27)

LLM-built (R25/A27 executor, Claude); no expert has reviewed it. Question: with `wall_density_prescribed_velocity` on (density rate at wall pairs from the wall's prescribed velocity, forces unchanged), does the gap at the wall of the
jet close, and does anything get worse? The option stays off by default whatever the answer. No default is changed here.

## Known when this was written

- All M1-041, M1-042 and M1-043 results, so every "before" number below except the hydrostatic, Couette and tank ones (I know that M1-007 and M1-011 ran those flows).
- Premise 1: the new device test failed before the kernel change with exactly twice the closing rate (172178 against 86089 kg/m3/s). Premise 2: the pressure jump is kept (device test). Premise 3: fluid at rest gives the same rate with both (device test).
- Read from the old raw files before writing the limits: in the M1-043 `base` run at most 1 of 48000 particles is beyond a wall plane at any of 321 saved times (0.08 mm, at 0.31 s; 5 times in all). In the three M1-042 runs none is, at 95 saved times each.
- `identity.json`: option off gives the output of the start revision. The end time changes the time step a little, so the jet part is compared with the M1-043 smoke run of the same end time (0.0201 s).
- Smoke runs of 0.02 s (jet on and off; regressions and dam break on). Read from the jet ones: run time, closing error of the budget (9e-15), largest difference between its formulas and the solver (6e-12 1/s), and, printed with them for the impact
  itself: largest density rate 53 1/s off and 27 on, highest speed 5.84 and 5.66 m/s, nearest fluid 2.6 and 1.8 mm inside the wall plane. No gap, layer or force was read.

## Runs, one at a time, one per setting

| run | before | after |
| --- | --- | --- |
| jet (5 mm, c0 = 50 m/s, 2.8 m/s) | M1-043 and M1-041 `base`, same states | `walldens` through `budget/` |
| dam break `nom` (5 mm, 50 m/s) | M1-042 `nom` | the same case with the option, through the unmodified `../M1-041/dump` |
| dam break `p1e-6`, then `m2e-5` | M1-042 | only if they can start within 5 hours of the first full run |
| hydrostatic, Couette, tank 55 and 160 mL/s | run here, all options off | the same with the option on |

A stopped run is a result. It is counted and never repeated with another setting.

## Words

**kept**, **not kept** or **cannot be told**, for each criterion. v = value after, u = half the range of the three 50 ms blocks of 0.15-0.30 s (M1-043).

| criterion | value v | limit | kept | not kept |
| --- | --- | --- | --- | --- |
| wall gap | box value of M1-043, ln(density at 40-60 mm / density in the first two spacings). Before: 0.053 | 0.0265, half of 0.053 | abs(v) + u <= limit | abs(v) - u > limit |
| pressure layer | M1-041 layer: head in the first two spacings minus head at 40-60 mm, over stagnation. Before: 0.129 | 0.065, half of 0.13 | the same | the same |
| wall force | clamped gauge force over the incoming momentum flux, minus 1 (M1-039). Before: 0.025 | 0.05, the limit M1-039 uses for this force | the same | the same |
| liquid inside walls, jet | most particles beyond a wall plane at any saved time (every 1 ms, whole run) | 0.01 % of the fluid (4 particles) | at most the limit | 0.1 % (48) or more |
| hydrostatic, Couette, tank | each check of `../../metrics/scheme_change` with its limits | README there | every check passes after | a check that passed before fails or stops after |

- Everything in between is "cannot be told". A large value with the wrong sign does not count as kept.
- Layer and force need a steady level by the M1-039 conditions 1-4; without one they cannot be told, and the failed condition is named. If the jet stops before 0.30 s, gap, layer and force are "not kept".
- A regression check that fails both before and after cannot be told. Their own end checks count particles lost through walls; they stand for "liquid inside walls" in those flows.
- The 55 mL/s tank verdict (it floods) is shown and not judged, as in the README.

**Overall:** the option did what it was made for only if gap and layer are both kept. It may be proposed for a default only if every word is "kept". One "not kept" is reported as such, in the first lines of NOTES.md.

## Dam break: reported, no word but one

Reading and push in the M1-042 boxes over the measured median, 0-10 and 10-88 ms after arrival, side by side, before and after, with the density of the 10 mm box, the arrival and the momentum balance. The number beyond a wall gets a word with the jet limits
(0.01 and 0.1 % of 72000). The accepted peak metric has failed and stays failed. With one or two runs no difference smaller than the spread between the three M1-042 runs is called a change.

## Beside the criteria, deciding nothing

The budget terms of the jet (e must be near 0 with the option on), the whole-jet gap, push and dissipation, the closest distance of fluid to the wall, run stops, the highest speed, time per step (shared card, no clean measurement).

These rules are not changed after this commit; a departure is logged in NOTES.md.
