# M1-039: which scheme option makes the layer at the wall under a steady jet

All analysis here is LLM-built (R25/A19 executor, Claude); no expert has reviewed it. Nine runs: the M1-030 free jet (5 mm, c0 = 50 m/s, 2.8 m/s), one option changed at a time, plus two follow-ups.
One run per setting, code revision 6b62a3a. `RULES.md`, the cases and the analysis were committed (02224e3) before any full run. `base` gives the committed M1-030 history exactly (`baseline.json`); its raw probe file and frames are identical too.

## Answer

- **No option that could be judged removes or reduces the layer.** Density diffusion off, negative wall pressure kept, and both together: the layer stays at 0.12-0.13 of stagnation (baseline 0.129 +-0.026).
- **Four of the six options have no level by the rules,** so this is not a full exclusion:
  - Adami and shifting off failed one condition because of two stray droplets more than 1 m from the jet. That is a fault of the condition. Outside the rules: **Adami changes nothing** (+0.005 +-0.047), **shifting off makes the layer larger** (+0.075 +-0.056).
  - Limiter off: the jet itself slows down, so there is no steady state to judge. The layer is still there.
  - Tension allowed in the fluid: the run stops at 0.22 s, also with a wider guard.
- The cause is therefore not found among these six options. It is something they share, or a combination that was not run.

## Effect per option, 0.15-0.30 s

Layer = total head in the first two spacings minus the head 40-60 mm from the wall, over stagnation pressure; it should be 0. Change +- sum of both uncertainties (half the range of three 50 ms means).

| option | word by the rules | layer | change | axis gauge minus ideal |
| --- | --- | --- | --- | --- |
| baseline | reference | 0.129 +-0.026 | | 0.164 +-0.026 |
| Adami wall pressure | no level (condition 4) | 0.133 +-0.021 | outside the rules: +0.005 +-0.047, none | 0.174 +-0.010 |
| shifting off | no level (condition 4) | 0.204 +-0.030 | outside the rules: +0.075 +-0.056, worse | 0.220 +-0.010 |
| density diffusion off | none | 0.120 +-0.022 | -0.009 +-0.048 | 0.172 +-0.025 |
| negative wall pressure kept | none | 0.128 +-0.028 | -0.001 +-0.055 | 0.172 +-0.028 |
| tension allowed in the fluid | no level, stopped at 0.216 s | | | |
| dissipation limiter off | no level (conditions 1, 2, 4) | 0.158 +-0.038 | not judged | 0.009 +-0.076 |
| follow-up: tension allowed, guard 0.3 c0 | no level, stopped at 0.221 s | | | |
| follow-up: diffusion off and negative wall pressure kept | none | 0.129 +-0.018 | +0.001 +-0.044 | 0.155 +-0.007 |
| 2.5 mm baseline (M1-030 run, for scale) | reference | 0.120 +-0.021 | | 0.142 +-0.028 |

Changes smaller than about 0.05 cannot be seen here. The last block alone gives the same words. The wording "negative wall pressure kept" is wall_pressure_non_negative false.

## Total head on the axis over stagnation, by distance from the wall

| spacings from the wall | 0-1 | 1-2 | 2-3 | 3-4 | 4-5 | 40-60 mm |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | 1.17 | 1.14 | 1.08 | 1.07 | 1.05 | 1.03 |
| Adami | 1.18 | 1.15 | 1.08 | 1.06 | 1.05 | 1.03 |
| shifting off | 1.22 | 1.10 | 0.96 | 0.93 | 0.93 | 0.96 |
| diffusion off | 1.17 | 1.14 | 1.07 | 1.06 | 1.05 | 1.03 |
| negative wall pressure kept | 1.17 | 1.15 | 1.08 | 1.07 | 1.05 | 1.03 |
| limiter off | 1.02 | 1.01 | 0.98 | 0.96 | 0.93 | 0.86 |
| diffusion off and negative wall pressure kept | 1.17 | 1.16 | 1.08 | 1.07 | 1.05 | 1.04 |
| baseline, 2.5 mm | 1.14 | 1.13 | 1.09 | 1.07 | 1.05 | 1.02 |

## Beside the layer

| case | clamped force / momentum flux | axis standard deviation raw / 5 ms mean, mb | area filled near / 40-60 mm | spread of neighbour distance near / 40-60 mm | run time, s |
| --- | --- | --- | --- | --- | --- |
| baseline | 1.03 +-0.00 | 1.3 / 1.1 | 0.93 / 0.99 | 0.14 / 0.08 | 358 |
| Adami | 1.03 +-0.00 | 1.0 / 0.7 | 0.94 / 0.98 | 0.14 / 0.07 | 348 |
| shifting off | 1.15 +-0.03 | 3.8 / 1.8 | 0.95 / 1.01 | 0.12 / 0.18 | 289 |
| diffusion off | 1.03 +-0.01 | 1.4 / 1.0 | 0.92 / 0.97 | 0.12 / 0.09 | 333 |
| negative wall pressure kept | 1.02 +-0.00 | 1.3 / 1.1 | 0.92 / 0.99 | 0.13 / 0.07 | 360 |
| limiter off | 1.26 +-0.01 | 2.3 / 2.3 | 0.93 / 0.97 | 0.11 / 0.09 | 314 |
| diffusion off and negative wall pressure kept | 1.04 +-0.01 | 0.8 / 0.6 | 0.93 / 0.94 | 0.13 / 0.09 | 317 |
| baseline, 2.5 mm | 1.01 +-0.01 | 1.0 / 1.0 | 0.93 / 0.99 | 0.18 / 0.09 | 5457 |
| tension allowed, guard 0.2 c0 / 0.3 c0 | no level | | | | 224 / 228 until the stop |

- Particles at the wall fill about 4-7 % less area than the jet 50 mm away and their spacing is less even, in most runs. No option changes this clearly.
- **Shifting off** also raises the force to 1.15 and lowers the head outside the layer to 0.96, and the layer is then about two spacings thick instead of four. So shifting shapes the layer, but taking it away does not remove the layer.
- **Limiter off is a warning:** its axis gauge reads right on average (0.009), but the layer is there (0.158), the block slows from 2.76 to 2.45 m/s between 0.05 and 0.29 s, and the force is 1.26. Two errors cancel.
  A better jet level alone is not a reason to adopt an option.
- **Tension allowed:** the stops happen in the side sheets about 1 m from the axis, at strongly negative pressure. In the one block before the stop (0.15-0.20 s) the layer is 0.122 against 0.163 in the baseline. One block gives no uncertainty, so this is open.

## Couplings found in the code

- Negative wall pressure kept: the tension cut still removes it from the force. Only the density equation at the wall changes, and only where the fluid pressure is negative.
- Tension allowed: the wall side stays at 0 or above, but the fluid side of a wall pair may pull.
- Adami also sets the wall density and so the velocity term of the density equation at the wall.
- All options can be set from the case file; the run records differ only in the option named, and the time step is the same. For the two stopped runs there is no run record; there the 0.02 s smoke record was compared.

## What it means for M1-032 (proposal, LLM-built; the planner decides)

1. **No reason here to change the order** (density diffusion, Adami, shifting). None of these steps should be expected to fix the wall layer, so do not hold one back or prefer it for that.
2. Shifting off looks worse in the jet, outside the rules and in one run. That fits having shifting in the final stack. It does not say it should come first: these runs remove one option from the full set, they do not add one to the defaults.
3. Name the limiter and the tension cut in the M1-032 list. Without the limiter the jet is braked; without the tension cut this case does not finish.
4. The layer needs its own item. Not tested here: the ghost velocity rule at the wall, the smoothing length ratio, and the pair term of the limiter at the wall. If the planner wants the shifting result confirmed, the 2.5 mm jet with shifting off takes about 90 minutes.

## Departures and faults of the rules

- No departure from `RULES.md`; the words above follow it.
- **Condition 4 was badly written by me.** It averages all fluid 250-350 mm ahead of the wall at any height, so two isolated droplets at -2600 mb (Adami) or -970 mb (shifting off) fail it. The jet itself is within 1 % of zero there.
  `posthoc.py`, written after the results, repeats the analysis with the fluid within 60 mm of the axis (`posthoc.json`). The other words do not change.
- With that correction, shifting off would have been an effect, and follow-up rule 2 would have asked for its 2.5 mm repeat. I did not run it, since the rules were fixed.
- The combination run was chosen by rule 3 from two options that each change almost nothing, so it adds little.

## Residuals

- One run per setting, one speed, one spacing for the options. No run-to-run spread.
- Four options without a level by the rules, two of them readable only after the fact.
- Frames hold one particle layer of the slab. The first impact is not judged.

## Reproduce

```
python3 make_cases.py
python3 make_cases.py nofloor_guard03 nofloor guard03
python3 make_cases.py nodelta+wallneg nodelta+wallneg
python3 analyse.py --check
gq run -c gpu.a2000#2:1GB -e 50m -- ./run_jobs.sh <binary> <out_dir> full base adami noshift nodelta wallneg nofloor nolimiter nofloor_guard03 nodelta+wallneg
python3 compact.py <out_dir> <M1-030 raw free_dp25_c50>   # histories/, incoming.csv, profile.csv, order.csv, runs.json, baseline.json
python3 analyse.py                  # summary.json, from tracked files only, byte-identical on rerun
python3 posthoc.py <out_dir>        # posthoc.json
python3 plot.py                     # layer.png
```
