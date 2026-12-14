# M1-079: rules, fixed before the numbers

LLM-built (R26/A8 executor), not expert-reviewed. A later change needs a dated note at the end. Host only, no solver run.
Question: how well does each wall model without wall particles give the wall's part of the kernel sum and of its gradient, compared with today's wall particles?

## Not blind

The papers and codes in [wall-model-comparison.md](../../../docs/research/wall-model-comparison.md) were read first. From the formulas we expect: volume maps off near the surface, because all wall volume sits in one point; density maps off in front of the wall, because their wall starts before the surface; flat-wall formulas off at edges. From [M1-059](../M1-059/NOTES.md) we know that wall particles read 4 to 7 % too dense in places. No number of this study was computed when the limits were set.

## What is measured

Our kernel (Wendland C2), h = 1.5 spacings, support 2h = 3 spacings. For an oil particle at x:

- **S** = integral of W over the wall volume. A whole kernel gives 1, so an error of 0.01 in S is 1 % of density.
- **G** = gradient of S with respect to x, a vector into the wall. Its largest value, G0, is the one at the surface of a flat wall. The pressure force of the wall is proportional to G. Errors of G are the length of the difference vector over G0, so a wrong direction counts too.

Signed distance d to the surface in spacings, positive in the oil: from 3 to -0.5 in steps of 0.25.

| site | line | from the case files |
| --- | --- | --- |
| flat | normal to the housing floor | floor at y = 0 |
| rim | radial, between the sides | disk, radius 80.5 mm, 25 mm wide, centre y 0.1364 m (4 mm) and 0.1384 m (2 mm) |
| side | normal to the side of the disk, 40 mm from the axis | the same |
| disk edge | 45 degrees between rim and side | the same |
| window edge | 45 degrees between front face and opening, middle of the long edge | tank wall, window 95 x 40 mm, 12 mm wall beside it |
| inner corner | 45 degrees between floor and housing wall | an addition: the only concave place |

At an edge d is still the distance to the nearest surface. Each point is repeated at many places along the surface (at least 64), because wall particles and grid cells sit differently at each. The worst place counts.

## What is compared

1. **Reference:** for every direction from x the parts of the ray inside the wall are found exactly and the kernel is integrated along them in closed form. Only the sum over directions is numerical. Converged means: (a) doubling the directions both ways changes S by less than 1e-4 and G by less than 1e-4 G0 at every point; (b) the flat wall agrees with its closed formula to the same limit; (c) a surface integral, a different formula in separate code, agrees within 5e-4 at the disk.
2. **Wall particles** at 4 and 2 mm: the solver's own placing, all layers, volume one cubic spacing.
3. **Semi-analytic:** surface integral over flat triangles of about one spacing.
4. **Flat-wall formula** with the true distance and normal (the planar form of Winchenbach et al. 2020).
5. **Density map**, paper form (linear start one support before the surface) and the form in today's SPlisHSPlasH (a fifth of that). G from the derivative of the map.
6. **Exact-wall map:** S and G of the true wall, both stored (the form of SPHinXsys "static confinement").
7. **Volume map**, paper form (volume at the nearest surface point) and the form in SPlisHSPlasH (that point pushed back).

Density and volume maps use the 32-node cubic cells of the papers, 2 spacings wide; the exact-wall map uses plain linear interpolation, nodes half a spacing apart. Node values are converged, so what is seen is the model and the interpolation. Each map also gets one finer and one coarser grid, reported only.

## Limits

| | limit | why |
| --- | --- | --- |
| S, d from 0.5 up | error at most 0.02 | the bath may spread by 2 % (M1-064 rules). More would be a false pressure if S is used for density |
| G, d from 0.5 up, worst | at most 0.10 G0 | twice the next one, for single places |
| G, d from 0.5 up, root mean square of a site | at most 0.05 G0 | the jet's wall force may be off by 5 % (M1-055) |
| G along the normal, d from -0.5 to 0.25 | at least half of the reference everywhere | oil that has come too close or in must still be pushed out; half of the push still doubles with twice the pressure |

- **Unfit:** misses one of the first three at any site, at either spacing.
- **Needs a guard:** misses only the last one.
- **Fit:** meets all four.

Wall particles are judged by the same limits. They are the yardstick: a candidate that meets a limit which they miss is an improvement.

This says nothing about flow, stability or no-slip. It is a necessary test, not a sufficient one. The recommendation may also use cost, moving bodies and edges; then it says so.

## Notes added later

- 2026-12-13, after the first numbers. No limit and no place, distance or model of the list was changed.
  - The reference first missed its own limit at one point (1.9e-4 G0 against 1e-4) and was given more directions; now 2.1e-5.
  - The fields that the maps read come from a table 0.1 spacings wide, off by up to 1.7e-4 in S and 7e-5 G0. This is not the reference.
  - The flat triangles are evaluated as the solid they enclose, with the ray formula. So the errors shown for the semi-analytic form are those of the facets only, not of a quadrature on them. At the disk 24 places per distance were used for it, elsewhere 96.
  - Added, reported only: the exact-wall map in 32-node cells, and a flat wall moved back to make up for the early start of the density maps.
