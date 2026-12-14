# M1-074 step 1: a DualSPHysics-like profile, on small checks

LLM-built (R26/A3 executor, Claude); no expert has reviewed it. [Rules](RULES.md) committed before the checks (f943d85), with a dated note (e216ba6). All numbers: [summary.json](summary.json).

**The profile works and behaves like DualSPHysics, faults included. It holds liquid at rest, and it fails the ring at both spacings. DualSPHysics fails the same ring in the same way.**
So the ring fault belongs to this set of terms and not to our code. No splash run was made.

![checks](checks.png)

## Answers

| check | result | limit met |
| --- | --- | --- |
| **still water**, 1.5 s | pressure 0.8 to 1.0 % too high (limit 2 %); fastest water 7.3 mm/s at the end (limit 9.9) | **yes, narrowly**: up to 9.6 mm/s in the last 0.5 s, against 0.03 mm/s at the end with default settings. It does not come to rest |
| **still box**, lattice and 10 % disturbed | false pressure 5 and 2 Pa (limit 255), floor force right within 0.1 %, no liquid in walls; speeds 0.069 and 0.087 m/s, DualSPHysics 0.072 and 0.095 | **yes** |
| **liquid 0.3 spacings in the floor** | not pushed out within 30 ms, as in DualSPHysics. Heights differ: one particle -0.12 (D -0.19), whole layer +0.12 (D -0.01) | **yes** (same outcome), numbers not equal |
| **particle against the floor, alone** | turned back 1.46, 1.34, 1.23 spacings above the surface; D 1.46, 1.34, 1.23 | **yes**, equal |
| **particle against the floor, in still liquid** | 0.2 m/s: stays out, as D. 1 and 2 m/s: goes in and is still in at the end, as D, but **deeper: 0.69 and 0.96 spacings, D 0.30 and 0.46** | **yes** (same outcome), numbers not equal |
| **ring, 4 mm** | drag 0.48 of the exact value over 14 ms (band 0.75 to 1.25, expected 0.42 to 0.48); oil up to 2.0 spacings in the walls | **no** |
| **ring, 2 mm** | stopped at the speed limit after 5.75 ms: 10.4 m/s | **no** |

"Met" for the floor setups means the same yes-or-no outcome as DualSPHysics. It does not mean good: both let liquid into the floor.

## The ring: what happens, and is it our code?

The cylinder turns at full speed from the first step while the oil rests. The whole ring of oil then starts to swing towards and away from the cylinder, neighbouring layers against each other, under pressures from about -50 to +200 kPa.
The swing grows until oil passes through both walls.

| same ring, 28 ms | ours 4 mm | DualSPHysics 4 mm | ours 2 mm (to 5.75 ms) | DualSPHysics 2 mm |
| --- | --- | --- | --- | --- |
| deepest oil in a wall [spacings] | 1.96 | 0.59 | 0.61 | 0.71 |
| more than half a spacing from [ms] | 13.8 | 16.0 | 5.75 | 6.0 |
| fastest oil [m/s] | 7.4 | **11.6** | **10.4** | **15.3** |
| past 10 m/s from [ms] | never | 12.4 | 5.75 | 4.8 |
| mean pressure, lowest and highest [kPa] | -70, 215 | -46, 258 | -54, 171 | -54, 165 |
| drag over 14 ms, from the spin of the oil | 0.52 | 0.50 | - | 0.85 |

- By the rule fixed before that run, DualSPHysics shows the fault, so **it is the set of terms**. DualSPHysics has no speed limit that stops a run; with ours it would have stopped too, at 2 mm a millisecond earlier.
- **What starts it, most likely:** the reference lowers the wall pressure by the wall's own acceleration. For oil that turns with the wall this is right. For oil at rest it is a pull of 470 to 490 m/s² towards the cylinder in the first layer ([ring_start.json](ring_start.json), host only), against 883 that turning with the rim needs. With no Riemann dissipation little is left to damp the swing. This is a reading of the formulas and the saved states; no run without that term was made, because the profile and the rules leave no room for it.
- **At 4 mm ours lets oil go deeper** than DualSPHysics, also in the floor setups with liquid. Which remaining difference does that was not tested. Candidates: density diffusion near walls, the one-stage time step, the pressure law.
- For the splash case: the disk there takes 0.1 s to reach full speed, so the start is milder, but the same pull acts on any oil that turns slower than the rim. It might also be part of why DualSPHysics keeps more oil on the rim (M1-058). Not tested.

## The premises

1. **Normals and depths are good enough: true** ([premise.json](premise.json), oil at rest, 4 and 2 mm). The fault of M1-058, where the middle layer of the 4 mm tank wall looked into the empty side, cannot occur here: our tank is a closed shell with normals from its outside, and no tank particle has two opposite faces equally near.
2. **Edges and corners:** disk and tank particles take the normal of the nearest face, equally near faces share it; housing particles point along the diagonal to the oil. No mirror point of disk or tank lies in a solid. Of the housing, 1920 / 7680 flat particles have their point inside the tank; oil feels 256 / 544 of them, and all still have oil in reach.
   Of the wall particles that oil feels, 852 / 1651 see little oil and use the fallback; none is switched off.
3. **What still acts** with dissipation, pressure jump and shifting off: pressure force, laminar viscosity, velocity part of the density rate, density diffusion between oil particles. Nothing else.

## Remaining differences from DualSPHysics

| term | ours | DualSPHysics 5.4 as in M1-058 |
| --- | --- | --- |
| pressure law | linear | exponent 7 |
| pressure between two particles | mean weighted with the densities | plain sum over the product of densities |
| viscosity | divided by the particle's own density, no softening | mean density; softened by (0.1 h)², about 2 % at one spacing and 9 % at half |
| density diffusion 0.1 | between all oil particles; linear hydrostatic part | same size (2 h x 0.1), but **off for every particle that has a wall in reach**; hydrostatic part with exponent 7 |
| time step | one stage, density from the new velocity; fixed, CFL 0.25 | symplectic, two stages; variable, CFL 0.2 |
| sound speed | 100 m/s | 168.6 m/s (100 in the ring run here) |
| fast particles | 10 m/s stops the run | no limit; particles outside density limits are taken out |
| wall values | once per step, sums in double precision | once per step, sums in single precision |
| wall particles | disk cut from the lattice, normals from the surface | disk from rings, normals from triangles |

The first three are small at our densities; the diffusion near walls and the time step are not obviously small. The diffusion form was left as it is: still water and the still box show no fault.

## How it is built

- **Case file:** `"scheme_profile": "dualsphysics_like"` in the `wcsph` block. It sets every term; a case that also sets a contradicting option is refused and the message names the option. Path: case file, `build_solver`, `Solver::from_particles`, `launch_mirror_point` in every step. The run record names the profile.
- **Memory per wall particle: 0 bytes more.** Two buffers of the older wall rules are used again.
- **Cost:** three alternating pairs, no other job on the card, against the same case with default settings. Ring 4 mm, single precision: 2.5 to 9.0 ms per step, **3.6 times**. Still water, double precision: 7.4 to 14.2 ms, **1.9 times**.
  The default does not have the second density pass either, so this is the cost of the whole profile and not of the mirror point alone. Peak memory is the same, 34 MiB.
- **Profile off:** the 4 mm ring of M1-051 with the base revision 7030c94 and with this code (01bbca6) gives the same record in every field but times, paths, revision and memory. The 18 older kernels compile to the same code ([same_kernels.json](same_kernels.json)), compared again after M1-072 was merged in, against main at 583e36d.
- **Outside the assigned files:** `neighbours.rs`. Seven fields of the cell grid became visible inside the crate, because the search around a mirror point needs them. No behaviour changes.

## Sources

- The method: English et al., modified dynamic boundary condition, Computational Particle Mechanics 2022 (doi 10.1007/s40571-021-00403-3). **The paper was not readable here.**
- So these parts come from the behaviour of DualSPHysics 5.4 (LGPL-2.1; read, not copied): the limits for the fallback (kernel sum 0.1, determinant 1e-3, condition 50), density not below rest where little liquid is near, switching off without liquid, the pressure step with gravity and wall acceleration, and the no-slip velocity with only its part along the wall.
  Files: `JSphCpu_mdbc.cpp`, `JSphGpu_mdbc_iker.cu`, `JSphCpu.cpp`, `JSphGpu_ker.cu`, `JSphGpuSingle.cpp`, `JSph.cpp`.

## Corrections for the term map

- Density diffusion of DualSPHysics (option 2) is off near walls. The map names only the form.
- Its wall pressure contains the wall's acceleration, also towards the axis of a turning wall. That matters for the disk.
- The ring values 0.42, 0.75 and 0.90 in the map are ours with the rule of M1-056; they say nothing about DualSPHysics.

## Runs, and what went wrong on the way

- **My rules had an error:** they gave 0.42 and 0.75 as DualSPHysics results. No ring had been run there. Corrected in the dated note; no limit changed.
- Still water was stopped after 15 minutes, the limit for one run, while another job used the card; no record, run again unchanged.
- The ring in DualSPHysics needed four starts: three stopped before the first step over the size of the domain in the input file. None gave numbers.
- Both ring runs were made a second time with states saved; the 2 mm run stopped at the same step and speed.
- One run per setup. Device time about 40 min on a leased RTX A2000, device tests not counted.

## Seen

`validation/runs/M1-074/summary.json` (all checks), `checks.png`, `ring_start.json`, `premise.json`, `same_kernels.json`; solver code 01bbca6. After the checks main was merged in (M1-072 and M1-073; the latter changed no kernel): the profile now also refuses its option `no_shift_at_walls`, and the kernels of the profile compile to the same code as in the checks. Raw output is not tracked.

## For the planner

- The profile, the splash cases and a [rules draft](splash/RULES-draft.md) are ready. The rules of step 1 say: find the reason for the ring before step 2. The finding is that the reference has it too. **Whether that is enough to start step 2 is your decision.**
- If step 2 runs, expect a stop: the reference passes our speed limit in the ring and did so in its splash run.
- A cheap test that would pin the cause: the ring with the wall acceleration left out, and with a slow start of 0.1 s as in the splash case. Both need a decision, since the profile is fixed.
