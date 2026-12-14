> LLM-built (R26/A8, item M1-079), not expert-reviewed. Reading and a host-only prototype; no solver code was written or run. The planner decides; a change of the wall model needs a recorded decision.

# Which wall model without wall particles

## Recommendation

**Build the exact-wall map:** a density map of the true wall. For each body two fields are computed once from its geometry and looked up at each oil particle: S, the wall's part of the kernel sum, and G, its gradient. SPHinXsys, our primary reference ([decision 0013](../decisions/0013-reference-guided-scheme.md)), has this form under the name "static confinement".

- **It is right where today's walls are wrong.** Worst error of the wall's push 4 %, against 36 % for our wall particles at the disk rim ([M1-079](../../validation/runs/M1-079/NOTES.md)).
- **It is the cheapest of the two that pass.** Eight values are read per particle and body. The semi-analytic wall is more exact, but visits every triangle in reach and needs its own neighbour lists.
- **It does not by itself keep oil out of walls.** It removes the bumps and gives the right push. Whether that is enough is the first thing to test. No source read compares this form with a measurement.

Not recommended: density maps and volume maps as published. Their wall begins in front of the real one, or sits in one point. That is made for pictures, with another kernel and an incompressible solver.

## The candidates side by side

| | semi-analytic | density map (paper) | volume map (paper) | exact-wall map |
| --- | --- | --- | --- | --- |
| what is stored | triangles | distance, density | distance, volume | distance, S, G |
| worst error of S / G (limits 0.02 / 0.10) | 0.002 / 0.003 | 0.63 / 0.63 | 9.3 / 15 | 0.019 / 0.04 |
| at edges and corners | exact | start of the wall is rounded | one point and one normal | right, smoothed over half a spacing |
| thin wall | exact | too thick | one side only | right, but a weak push |
| oil past the surface | still pushed out | zero, moved back by hand | zero, moved back by hand | still pushed out, and moved back by hand |
| friction in the reference | yes, wall shear stress | not in what was read | yes, four extra points | **none** |
| compared with measurements | not in what was read | no | no | not in what was read |
| reads per oil particle | all triangles in reach, some tens | 32 nodes | 32 nodes | 8 nodes |
| code read | GPUSPH (GPL-3.0) | SPlisHSPlasH (MIT) | SPlisHSPlasH (MIT) | SPHinXsys (Apache-2.0) |

## Formulas

Notation: x the oil particle, n the wall normal into the oil, u and v_w the velocities of oil and wall, c the sound speed, r = 2h the support. S = integral of W over the wall volume. G = gradient of S, pointing into the wall. gamma = 1 - S is the open share of the kernel.

### Semi-analytic walls (Ferrand et al. 2013; read through Mayrhofer et al. 2013)

- **Idea:** divide by gamma, and replace the wall volume by an integral over its surface. Per triangle s: grad gamma_s = integral over s of W n.
- **Pressure:** a = -(1/gamma) [ sum over oil of m (p_a/rho_a² + p_b/rho_b²) grad W - sum over triangles of rho_s (p_a/rho_a² + p_s/rho_s²) grad gamma_s ]. The wall pressure p_s is the kernel mean of the oil around the triangle's corners, with the weight of the liquid column added.
- **Density:** the change of (gamma rho) equals the change of the oil's own kernel sum. It follows positions, so density does not drift. At a free surface an extra rule or density diffusion is needed.
- **Viscosity:** Morris form plus a wall term -(2/gamma) sum over triangles of tau_s |grad gamma_s|, with the laminar shear stress tau = mu u_t / z at distance z. A moving wall enters through u_t relative to it.
- **gamma** is integrated in time from grad gamma, or by quadrature. Calderon-Sanchez et al. (2025) give it as a surface integral with the singular part as a solid angle, exact for flat patches.
- **Accuracy known:** dam break over a wedge in 2D, force on the wedge close to a volume-of-fluid run and better than two older wall methods. This is code against code, not a measurement. The operators do not conserve energy exactly; noise is treated with density diffusion.
- **Force on a body:** the sum over its triangles; the moment follows from their places.
- **Flat-wall form** (Winchenbach et al. 2020, seen only through later papers): one plane at the nearest surface point, closed formula. In our prototype very good on flat and round walls, unfit at edges.

### Density maps (Koschier and Bender 2017; read through Bender et al. 2019, 2020 and the code)

- **Density:** rho_B(x) = integral over the support of ramp(distance) W. The ramp is the rest density inside and falls linearly to zero over one support *in front of* the wall. In today's code over a fifth of it.
- **Pressure** (weakly compressible form in the code): a = -rho0 (p/rho² + p/rho0²) grad(rho_B/rho0), so the wall takes the pressure of the particle. The gradient comes from the derivative of the map.
- **Viscosity:** not found for the original. **Reading it:** 32 nodes per cell, cubic. The gradient jumps between cells; the 2019 paper needed 60 cells per side for a smooth force.
- **Tube maps** (Nogina and Sellán 2026) compute the same ramped value from distance and curvature without quadrature, for smooth surfaces. They speed up the building of maps for bodies that change shape. Ours do not.

### Volume maps (Bender et al. 2019, 2020)

- **Density:** rho_B = rho0 V_B(x) W(x - x*), with V_B the wall volume in reach (cubic ramp in front of the wall) and x* the nearest surface point. The code pushes x* back, so that it is at least one particle diameter away.
- **Pressure:** the same pair form with V_B and grad W(x - x*): always along the normal and smooth.
- **Viscosity** (2020): four extra points in the surface plane, half a support from x*, each with V_B/4 and the body's velocity there.
- **Force on a body:** the opposite force at x*. **Cost (paper):** 392 kB instead of 78 MB for a unit cube; time per step on a CPU 1.79 s against 1.86 s with wall particles.

### Exact-wall map (SPHinXsys "static confinement"; level-set paper Yu et al. 2022)

- **Fields:** S and G summed over the cells of a distance grid, with the filled share of each cell. The wall is sharp.
- **Pressure:** a = -(2 p/rho) G. **Density rate:** 2 rho u.G (ghost velocity -u, so a wall at rest). **Density reset:** adds S.
- **Guard:** it runs a separate step beside these terms that puts particles back inside the shape (`ShapeSurfaceBounding`). So the reference does not rely on the push alone either.
- **Missing at the tag read:** viscosity, moving walls, the weight of the liquid column, loads on bodies. The example is a 2D dam break with a fixed obstacle.

### Pressure boundaries (Band et al. 2018)

This is not a wall model without wall particles. It keeps boundary samples and solves for their pressure together with the oil's, in an incompressible solver with a pressure equation. The gain is fewer pressure oscillations and larger time steps. We have no pressure equation, so it does not fit. Its point still holds: a wall that copies the pressure of each particle has no single pressure of its own. Band et al. also published an extrapolated wall pressure (moving least squares, 2018), which the volume-map authors name as a possible addition.

## How our own terms carry over

This is algebra on the pair formulas of `kernels/wcsph.cu`, not tested. With a third stored number, L = integral over the wall of |W'|/distance:

| term | wall pairs today | with the map |
| --- | --- | --- |
| pressure | sum over wall particles | -(2 p*/rho) G |
| approach to the wall | limited dissipation per pair | once, along n = -G/\|G\| |
| density rate | ghost velocity | 2 rho (u - v_w).G; half of it with the [M1-047](../../backlog/items/M1-047.md) rule |
| friction, no-slip | 2 v_w - u per pair | -(4 mu/rho) [ L (u - v_w(x)) - omega x G ], exact for a turning body |
| weight of the liquid column | per pair | needs six more numbers per node, or the flat-wall formula; SPHinXsys leaves it out |

**Force and torque on a body:** the opposite of these forces, booked on the body whose map was read. Pressure: moment taken at the oil particle. On the rim G points to the axis, so pressure gives no torque, as it should. Friction: moment taken at the nearest surface point. Each body has its own map in its own frame, so a turning body needs no update.

**Touching bodies:** S and G of bodies that do not overlap can simply be added. With ramped maps that counts the space in front of a joint twice.

## Cost and memory

Estimates, not measured. Single precision, nodes half a spacing apart, band of 4.5 spacings around the surface, five numbers per node (distance, S, G). With L it is a fifth more. Sparse blocks may need 1.3 to 2 times as much. Today: 755 bytes per particle (M1-014).

| | splash case, 2 mm (0.48 m²) | large housing, 2 mm (6 m²) | large housing, 1 mm |
| --- | --- | --- | --- |
| wall particles | 0.36 million, 0.27 GB | 4.5 million, 3.4 GB | 18 million, 14 GB |
| **exact-wall map** | **0.09 GB** | **1.1 GB** | **4.3 GB** |
| map only within 3 spacings of edges, formula elsewhere | not worth it | far less, depends on the edges | the same |

- Large housing: 1.0 x 0.6 x 0.6 m, inner area doubled for built-in parts. Assumed, not a given case.
- The wall no longer costs time per wall particle: no neighbour search, no list entries.
- Semi-analytic, rough: 0.5 million triangles per m² at 2 mm, so 3 million for the housing. The triangles take about 0.2 GB, the lists of oil near walls more.
- For 1 mm housings the last row matters ([decision 0006](../decisions/0006-target-system-design-constraints.md)). The formula was good to 1.2 % on the rim. This is a later step.
- Building a map needs only a distance to the surface, so triangle meshes of imported housings fit. A part thinner than half a spacing falls between the nodes.

## Edges, thin walls and oil past the surface

- **Outer edges** are the weak place of every exact model. Half a spacing off the edge the right push is half that of a flat wall.
- **Thin walls.** From the flat-wall formula: a plate one spacing thick gives 0.63 of the push of a thick wall at half a spacing, and none at its middle. Oil can pass. Walls should be at least 3 spacings thick; thinner ones need a guard.
- **Oil inside** is still pushed along G, as long as its pressure is positive. Under suction the same term pulls it in. So the limits on suction matter as much as before.
- **A guard stays needed as a backstop**, as decision 0016 allows: counted, with its momentum booked. Distance and normal come from the map. The rules of SPlisHSPlasH set the velocity to zero or give it 0.05 m/s outwards and book no force; they should not be taken over.

## First checks, in this order

Limits are to be fixed before the runs. The proposals use limits the project already has.

1. **Formulas on the host:** one particle over a flat wall and over the disk, each term against the sum over a very fine set of wall particles. Sliding along the rim: no push.
2. **Still water** (`tank_h40`): pressure within 2 %, fastest oil at most 9.9 mm/s, mass kept. It shows whether the weight of the column can be left out, and where the first layer settles.
3. **Ring drag** of M1-056: 0.75 to 1.25 at 2 mm, oil at most 0.5 spacings inside. It tests friction and the moving wall. The DualSPHysics-like profile failed here.
4. **Jet of M1-055**, 0.96 s: at most 4 particles in the plate, wall gap below 0.0265, pressure layer below 0.065, force 1 ± 0.05. First without a guard, then with it.

Only then the splash case. **Stop** if still water or the jet fails without a guard for a reason that the formulas do not explain; the semi-analytic wall is then next.

## Places in the solver it touches

- `scene.rs`: a distance function per body (it exists for cylinder and box) and a window cut-out; no wall particles placed for bodies with a map.
- A new builder and buffers for the maps, and a lookup in the kernel.
- `wcsph_rates_impl` in `kernels/wcsph.cu`: the wall branch of the pair loop becomes one step per body. The second pass for the density rate likewise.
- `wall_loads` and `wall_loads_by_body`: same output, other source.
- Kernel sum, density reset, no-suction rule and particle shifting: each reads wall particles today and needs S or G.
- Saved states and frames that hold wall particles; the neighbour search and its lists.
- Opt-in, with the present path unchanged. Tanks and gears keep wall particles at first.

## What happens to earlier rules

| rule | with the map |
| --- | --- |
| [M1-056](../../backlog/items/M1-056.md), dissipation only along the normal | built in. There is one normal per particle and body, so the small push left on round walls goes too. Remove the option with the wall particles |
| [M1-069](../../backlog/items/M1-069.md), no-penetration | stays as the backstop, off at first. One test on distance and normal replaces the search for the nearest wall particle |
| [M1-073](../../backlog/items/M1-073.md), no-slip by extrapolation | does not carry over directly: it uses the depth of each wall particle. Start with the mirror form above. A shear form like tau = mu u_t / z is the next choice if the ring drag is too low. The suction floor carries over unchanged |
| M1-055 and M1-047, density rate at walls | choose again on the jet. With S known, a density reset no longer depends on where wall particles sit |
| M1-074, mirror-point walls | not combined with the map |

## Not known

- **Whether the bumps of today's wall are what lets oil in or speeds it up.** The prototype shows they exist, not what they do. If suction between oil particles is the main cause, a better wall alone will not make the 2 mm run live.
- Whether oil stays out without a guard. The map still works on the density rate; slow oil can creep in at rest density, as in M1-055.
- How still water settles beside a smooth wall.
- Whether friction in this form holds oil on a fast disk.
- Accuracy against measurements, for any of the candidates.
- Time per step on a GPU, and the true memory of the sparse blocks.

## Sources

Read on 2026-12-13. Papers are cited only; no text or file of them is in the repository. No code was copied or run.

| read in full text or in the relevant parts | used for |
| --- | --- |
| Bender, Kugelstadt, Weiler, Koschier 2019, Volume Maps, [doi 10.1145/3359566.3360077](https://doi.org/10.1145/3359566.3360077) | volume maps, density maps |
| Bender et al. 2020, Implicit Frictional Boundary Handling for SPH, [authors' copy](https://animation.rwth-aachen.de/publication/0567/) | friction |
| Mayrhofer, Rogers, Violeau, Ferrand 2013, [arXiv 1304.3692](https://arxiv.org/abs/1304.3692) | semi-analytic walls, 2D |
| Calderon-Sanchez, Cercos-Pita, Duque 2025, [arXiv 2501.08212](https://arxiv.org/abs/2501.08212) | gamma as a surface integral |
| Nogina and Sellán 2026, Tube Maps, [doi 10.1145/3799902.3811118](https://doi.org/10.1145/3799902.3811118) | tube maps, the flat-wall form |
| Band et al. 2018, Pressure Boundaries, [doi 10.1145/3180486](https://doi.org/10.1145/3180486) | abstract, introduction and first comparison only |
| Yu et al. 2022, [arXiv 2209.04424](https://arxiv.org/abs/2209.04424) | opened for the origin of the static confinement; formulas are from the code |

| code | version read | licence |
| --- | --- | --- |
| [SPlisHSPlasH](https://github.com/InteractiveComputerGraphics/SPlisHSPlasH) | commit 043c3730 (`TimeStep.cpp`, `TimeStepWCSPH.cpp`, `SimulatorBase.cpp`) | MIT; its map library Discregrid: MIT |
| [SPHinXsys](https://github.com/Xiangyu-Hu/SPHinXsys) | tag v1.5_update_sycl_2000 (`shape_confinement.cpp`, `level_set_transformation.hpp`) | Apache-2.0 |
| [GPUSPH](https://github.com/GPUSPH/gpusph) | commit 08ffd94d (`gamma.cuh`, parts of `forces_kernel.def`) | GPL-3.0, read only |

**Not read, no open copy found or download failed:**

- Koschier and Bender 2017, the original density maps. Its formulas are taken from the 2019 and 2020 papers by the same group and from the code.
- Ferrand et al. 2013, the original semi-analytic walls, abstract only. Mayrhofer et al. 2015, its extension to 3D (Numer. Algorithms 68, 15-34).
- Chiron et al. 2019 (Comput. Phys. Commun. 234, 93-111), surface integrals in 3D; Winchenbach et al. 2020 (ACM Trans. Graph. 39, 173).
- A search result names a semi-analytic study checked against a measured dam break with a wall (Mirauda et al.). It could not be opened. Comparisons with measurements may exist in these papers; this is a gap of the reading, not a finding.
