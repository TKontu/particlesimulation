# Where the torque goes in steady shear, and the viscosity form to build (M1-118, R26/A72)

LLM-built (R26/A72 executor), not expert-reviewed. Desk study: no card, no solver change. Margins and choice rules were committed first ([RULES.md](RULES.md)). Figures: [summary.json](summary.json), from [shear_torque.py](shear_torque.py). "Calculated" means by that script, "recorded" means a run.

## Answer

1. **The missing 38 % is made inside the liquid by the viscosity form, not lost at the wall.** The locked form keeps momentum but not angular momentum.
2. **The script gives all recorded figures back** within 0.1 points (margins 0.5 and 1.0).
3. **Build one opt-in: the central viscosity form for the wall map.** Expected in `couette_050`: torque within 1 % (limit 3 %), profile 1.5 to 2.1 % off (limit 3 %, today 0.74 %).
4. **That small torque error is two errors that partly cancel.** At 0.25 mm the same form is 2.5 % low. It passes the case; it is not exact.
5. **Splash and FZG carry the same error, but small:** at most 7.6 % and 4.4 % of the torque by formula, not 38 %.

## 1. Why a right profile goes with a wrong torque

- **Pair force, locked form:** 2 mu V (dW/dr)/r (u_i - u_j), along the speed difference, not along the line between the two particles (`kernels/wcsph.cu:288`, `:294`). Each pair therefore makes a moment -d x F out of nothing. The central form (`:290-292`) points along the line and makes none.
- **In the liquid both forms give mu times the Laplacian of u.** With the wall speeds given, the profile is the same. It says nothing about the torque.
- **Across the wall** the locked form carries mu du/dn. The true stress is mu (du/dn - omega x n). In the ring: mu du/dr instead of mu (du/dr - u/r).
- **Ratio at radius r: (1 + r^2/R2^2)/2,** so 0.625 at the inner and 1.0 at the outer wall. Hence -37.5 % and 0 %.
- **For any body that turns in a full bath** the missing torque is 2 mu omega times its volume (our derivation; it needs no slip and no change of volume).
- Published for other particle methods: the extra stress is proportional to omega ([arXiv 0709.1600](https://arxiv.org/abs/0709.1600), eq. 3; [arXiv 1810.00354](https://arxiv.org/abs/1810.00354), eqs. 5 and 6). Both show the same flow with a wrong torque.

**How the torque is summed:** with wall particles, arm of the wall particle times the pair force (`kernels/wcsph.cu:297-302`). With the map, friction 4 mu/rho [L (u - v_w) - omega x G] (`kernels/wall_map.cu:157`, `:182`), booked at the nearest place of the surface (`:185-189`). Then `couette.rs:263` and `:301-305`. No mistake was found in these sums.

**Balance, locked form with the map** (calculated, % of the exact torque):

| inner wall | made by liquid pairs | arm between particle and surface | outer wall |
| ---: | ---: | ---: | ---: |
| 62.4 | 34.1 | 4.5 | 101.0 |

![One layer of particles between the cylinders, calculated: speed; torque made out of nothing with the form in use, 34 % of the true torque in all; none with the proposed form](slices_shear_torque.png)

Calculated state, not a run; drawn by [slices.py](slices.py). The recorded run saved no particle places.

## 2. The recorded figures

| run | inner, recorded | inner, calculated | margin | outer, recorded | outer, calculated |
| --- | ---: | ---: | ---: | ---: | ---: |
| M1-002, non-central, wall particles | -35.50 % | -35.50 % | 1.0 | +2.27 % | +2.27 % |
| M1-061, central, 0.5 mm | -4.61 % | -4.62 % | 0.5 | - | -4.62 % |
| M1-061, central, 0.25 mm | -4.46 % | -4.46 % | 0.5 | - | -4.46 % |
| M1-118, locked, wall map | -37.71 % | -37.64 % | 1.0 | +0.95 % | +1.01 % |
| beside it: M1-002, central, full dissipation | -0.52 % | -0.51 % | 0.5 | -0.52 % | -0.51 % |
| beside it: the same, mirror | -0.10 % | -0.09 % | 0.5 | -0.10 % | -0.09 % |

- The largest profile error also agrees: -0.72 % against -0.74 % recorded for the locked scheme.
- **The 2.2 points between the two non-central runs** are two effects (calculated): the full dissipation of M1-002 adds 4.1 (without it -39.6 %), the wall map reads 2.0 higher than the wall particles.

## 3. The forms with the wall map

Calculated at 0.5 mm: rings as in the case, particles moved at random by 0.1 spacings, and moved by 0.2 and evened out.

| form | torque error, rings / moved / evened | largest profile error | by spacing 1.0 / 0.5 / 0.25 mm | fit by the rules |
| --- | ---: | ---: | ---: | --- |
| non-central (locked) | -37.6 / -38.0 / -38.0 % | -0.7 % | -37.9 / -37.6 / -37.6 % | no |
| **central** | **-0.8 / -0.4 / +0.8 %** | **+2.1 %** | +2.3 / -0.8 / -2.5 % | **yes** |
| central over its own kernel sum | +3.8 / +3.1 / +2.8 % | +2.1 % | +6.9 / +3.8 / +1.9 % | no |
| with a spin per particle | +4.8 / +4.2 / +4.2 % | +2.8 % | +9.6 / +4.8 / +2.3 % | no |

- **Two errors, opposite in sign.** The liquid carries 95.6 % of its viscosity (M1-061; 98.2 % on evened places). The map's friction is 17 % too strong on the first three layers, because particles half a spacing apart sample a smooth integral (12 % for the locked form). The second error shrinks with the spacing, the first does not.
- **So the two corrected forms miss only because of the wall.** They get better with a finer spacing. If the wall friction is ever repaired, the central form needs its kernel sum too. That is a second step, not this one.
- **The spin form** is ours, after the equations in [arXiv 2105.03177](https://arxiv.org/abs/2105.03177) (eqs. 2, 7, 8), with its rotational viscosity equal to mu and a wall rule of our own.

**Correcting only the torque that is read is not a way out.** Adding the missing term to the load gives +0.5 % in the ring. But the locked form also does wrong at a free surface: a film that should turn with its wall like a solid, with no torque, lags by 22 % at its surface and drags with 19 % of 2 pi mu omega R^2 (film a quarter of the radius thick). The correction makes that 121 %. The three other forms give 0.

## 4. Splash disk and FZG

| | missing torque if the whole rim is wet | recorded or measured | share |
| --- | ---: | ---: | ---: |
| `splash_4mm` | 0.0110 N m | 0.1447 N m (our run) | 7.6 %; 1.75 % for the part below the level at rest |
| FZG OP-11, both gears as full disks | 4.3 W | 98.9 W (published) | 4.4 % |

- **By formula:** the term grows with omega, the real friction with the speed difference over a thin layer. Fast disks therefore lose a small share, the slow ring a large one. Flat end faces lose nothing.
- **Oil carried round as a film** errs the other way: too much drag, about film thickness over radius times the same quantity.
- **Needs a run:** how the splash itself changes with another form. The share above assumes the same flow. Drops and films that spin are braked by the locked form, and no formula here says how much that matters.

## 5. The opt-in to build

**`viscosity_form: monaghan_central` together with `exact_wall_map`.** Today this is refused (`wall_map.rs:737`). The scheme file and the defaults stay as they are.

- **Liquid:** nothing new, `visc_form = 1` exists (`kernels/wcsph.cu:290-292`).
- **Wall:** friction -(20 mu/rho) K (u - v_w) with K = integral over the wall of (|W'|/r) e e. The turning term drops out, because e.(omega x e) = 0. The force acts along lines through the particle, so its moment is taken at the particle, not at the surface.

| place | change |
| --- | --- |
| `wall_map.rs:205`, `:244` | the same rays also sum K, 6 numbers per node |
| `wall_map.rs:765-788` | host check of the new friction |
| `wall_map.rs:737` | allow the form |
| `kernels/wall_map.cu:182`, `:186-189` | new friction and arm, in entry points of their own, so that the locked path stays as it is |
| `wcsph.rs:1899` | hand the second table to the kernel |

- **Memory:** 24 more bytes per node beside 56 (arithmetic), in a separate table. `base_2mm`: 956 MB of maps become about 1.37 GB.
- **Time per step:** no new pass over neighbours, one more table read in one of the five map launches. I expect a few per cent at most (estimate, not measured).
- **Step length:** the central form needs `viscous_cfl` 0.05; 0.125 blew up (M1-002). Splash and FZG: no change, sound sets the step. `film_roll`: 1.32 times as many steps (arithmetic).
- **Source** (decision 0013): the central form is the optional one of SPHinXsys (`viscous_dynamics.hpp:62-84`, read in [M1-061](../../M1-061/NOTES.md)). Its wall version there multiplies by the viscosity twice; do not copy it. The wall integral is ours.

**Checks of the small set that could get worse**

- `couette_050` profile: from 0.74 to about 2.1 %, limit 3 %.
- `splash_4mm` torque: may rise by up to 7.6 %, more than the parity tolerance of 5 %. `mixed_2mm`: the same, tolerance 2 %. A change there is expected and does not mean a fault.
- `ring_2mm` drag, `film_roll`, `film_thin`: the viscous stress at wall and surface changes.
- `tank_h40`, `rest_edges_4mm`: the form also resists volume change (slide 42 of the talk below), so sound is damped more. Direction not known.

**Runs that would judge it** (one A2000, about 15 minutes together, estimate):

1. `couette_050`. Prediction: inner and outer torque equal within 0.1 %, error -0.8 % (margin 1.0), profile +2.0 % at 12 mm (margin 0.5).
2. The same at 1.0 mm. Prediction: +2.3 %. This tests the claim of two opposite errors.
3. `film_thin`, `ring_2mm`, `splash_4mm`, `two_rollers`, `tank_h40`, each beside the locked scheme.

**Keep it** if run 1 passes both limits and no other check that passes today fails. **Drop it** if run 1 misses its prediction, because then this study is wrong.

**Overlaps:** #300 is merged and does not touch the wall map. #288 and #292 both change `wall_map.cu` and `wall_map.rs`, so build after them. #288: its test (L, S and G zero) also covers K, because the trace of K is L. #292: the second table needs its own half-float copy or stays in single precision.

## Limits

- Steady states, not runs: radial and axial motion are held, the limiter is left out (0.011 %, M1-061), pressure is not solved.
- "Moved" and "evened" places are made up. The places of the recorded run were not saved.
- One ring, one Reynolds number, h = 1.5 spacings. Edges and corners of a wall were not tested.
- While testing, before the first full run, I corrected the wall rule of the spin form: it gave a force in solid rotation. The margins were not changed.

## Sources

Read: arXiv 0709.1600, 1810.00354, 2105.03177 (the parts named above); A. Souto-Iglesias, [keynote at the 5th DualSPHysics workshop](https://dual.sphysics.org/5thusersworkshop/user/pages/02.workshop/07.programme/Souto_5DUW_Keynote.pdf), slides 23, 24, 36 and 42: the locked form does not keep angular momentum exactly and does not converge to the exact dissipation at a free surface.
**Not read, no open copy:** Monaghan 2005; Hu and Adams 2006; Müller, Fedosov and Gompper 2015 (the spin form, known here only through 2105.03177).

## Run it again

```sh
# about 5 minutes, 2 threads, no card; writes summary.json
gq run -c cpu:2 -e 8m -n "M1-118 shear torque" -- python3 validation/runs/M1-118/shear_torque/shear_torque.py
```
