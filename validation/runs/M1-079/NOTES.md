# M1-079: how well each wall model gives the wall's part of the kernel

LLM-built (R26/A8 executor, Claude), not expert-reviewed. Host only: no solver run, no GPU, no flow. Rules: [RULES.md](RULES.md), committed before the numbers (3fe735f), with dated notes. What it means for the choice: [wall-model-comparison.md](../../../docs/research/wall-model-comparison.md).

## Answer

- **Two forms meet every limit: the semi-analytic wall and the exact-wall map.** Both describe the true wall, without a soft start in front of it.
- **Today's wall particles miss the limits**, at the disk and, for the kernel sum, in the inner corner. At the rim the push of the wall is off by up to 36 % of a full push at 4 mm and 33 % at 2 mm, depending on where the oil sits between the particles. At the flat floor they are good (3 %).
- **The density map and the volume map of the papers miss them everywhere**, with our kernel and spacing. The density map's wall starts too early. The volume map pushes up to 11 times too hard at a flat wall.
- **The flat-wall formula is enough away from edges, on the round rim too** (1.2 %), and fails at edges and corners (40 to 64 %).

seen: [summary.json](summary.json).

![Worst error of the wall gradient against distance at the disk rim, the disk edge and an inner corner, 2 mm. Only the exact-wall map stays below the limit at all three](errors.png)

## All errors

Worst over distances from 0.5 to 3 spacings and 96 places along the surface. Each cell: **kernel sum S / gradient G**. S: a whole kernel is 1. G: 1 is the full push of a flat wall at its surface. Limits 0.02 / 0.10. The last column is the smallest share of the right push between 0.25 above and 0.5 below the surface (limit 0.5).

| model | flat | rim | side | disk edge | window edge | inner corner | push when close or inside | verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| wall particles, 4 mm | 0.017 / 0.03 | 0.171 / 0.36 | 0.065 / 0.11 | 0.060 / 0.17 | 0.008 / 0.02 | 0.028 / 0.05 | 0.66 | **unfit** |
| wall particles, 2 mm | 0.017 / 0.03 | 0.158 / 0.33 | 0.110 / 0.20 | 0.078 / 0.25 | 0.008 / 0.02 | 0.028 / 0.05 | 0.52 | **unfit** |
| semi-analytic, flat facets | 0 / 0 | 0.002 / 0.003 | 0 / 0 | 0.001 / 0.002 | 0 / 0 | 0 / 0 | 1.00 | **fit** |
| exact-wall map, nodes 0.5 apart | 0.011 / 0.03 | 0.011 / 0.03 | 0.011 / 0.03 | 0.005 / 0.01 | 0.005 / 0.01 | 0.019 / 0.04 | 0.95 | **fit** |
| flat-wall formula | 0 / 0 | 0.006 / 0.01 | 0 / 0 | 0.160 / 0.41 | 0.157 / 0.40 | 0.196 / 0.64 | 0.68 | **unfit** |
| density map, paper | 0.56 / 0.59 | 0.56 / 0.59 | 0.56 / 0.59 | 0.60 / 0.55 | 0.60 / 0.55 | 0.63 / 0.63 | 0.08 | **unfit** |
| density map, SPlisHSPlasH | 0.14 / 0.28 | 0.17 / 0.33 | 0.14 / 0.29 | 0.13 / 0.28 | 0.12 / 0.30 | 0.19 / 0.30 | 0 | **unfit** |
| volume map, paper | 7.0 / 11 | 7.0 / 11 | 7.0 / 11 | 5.0 / 7.8 | 5.1 / 7.9 | 9.3 / 15 | wrong way | **unfit** |
| volume map, SPlisHSPlasH | 3.9 / 11 | 3.9 / 11 | 3.9 / 11 | 2.8 / 8.0 | 2.9 / 8.1 | 5.1 / 15 | 0 | **unfit** |

- Where 4 and 2 mm differ for the models without particles, the larger error is shown. They differ little.
- 0 in the last column: at the surface and inside, SPlisHSPlasH sets the wall's part to zero and moves the particle back by hand.
- The third limit (root mean square of G, 0.05) changes no verdict. Wall particles: 0.02 flat, 0.09 rim, 0.07 and 0.12 side.
- Semi-analytic: only the error of the facets. "0" means the facets are the wall itself there.

## Reading the numbers

- **Why wall particles fail at the disk.** The disk is cut out of a square lattice. Its first particles lie anywhere from 0 to about 1 spacing below the true rim, and 0.63 (4 mm) or 0.75 (2 mm) below the sides. A finer lattice does not cure it: the steps shrink with the spacing, and so does everything else.
- **They also push sideways at the rim,** by up to 0.35 of a full push at 4 mm and 0.27 at 2 mm. Oil that slides along the rim meets bumps. The exact-wall map gives 0.0015 and the true wall 0. Whether the bumps drive the stops of the splash runs was not tested.
- **The volume map figure, by hand:** all wall volume sits in one point. At the surface the kernel there is 0.124, times at least half of the ball of 113 spacings cubed, gives 7 or more, where the true value is 0.5. In a solver the oil would settle further out until the sum fits. The papers show a force that rises faster, not this factor.
- **The density map of SPlisHSPlasH can be repaired at a flat wall** by moving the wall back 0.3 spacings: then 0.012 in G and 0.005 in S. That gets close to the true wall by two errors that cancel. The paper form stays bad (0.22) with the best shift, 1.4. Neither was tried at edges.
- **Map width matters.** The exact-wall map with nodes one spacing apart misses the limits (0.043 / 0.11 at a flat wall); 0.25 apart gives 0.003 / 0.006. The inner corner passes just (0.019 of 0.02). With 32-node cells one spacing wide the worst is 0.004 / 0.012 at about the same memory, but 32 values are read instead of 8; cells of two spacings fail at the rim.
- **At an outer edge the right push is weak.** Half a spacing off the disk edge the true wall gives 0.42 of a full push, a flat wall 0.83. An exact model does not stop oil that cuts across an edge.

## Is the reference converged?

| check | S | G | limit |
| --- | --- | --- | --- |
| twice the directions both ways | 3.3e-6 | 2.1e-5 | 1e-4 |
| flat wall against its closed formula | 1.4e-6 | 2.9e-5 | 1e-4 |
| surface integral over the disk, other formula and code | 3.2e-5 | 1.4e-5 | 5e-4 |
| table that the maps read | 1.7e-4 | 6.9e-5 | none set |
| node values of the density maps, twice the points | 3.0e-4 | not looked at | none set |

## Limits

- Necessary, not sufficient. A lattice of oil beside an exact wall is not the same as a lattice beside wall particles: they differ by 0.033 in G at a flat wall. At 78 mm depth and 2 mm that is about 13 m/s2, more than gravity, so resting oil will settle in a slightly different place, by about 0.05 spacings. Still water has to show it.
- Maps were read with the true distance and normal. A real map has an error there too.
- The window was treated as a long straight edge; its corners were not looked at.
- Friction was not measured here.

## Reproduce

Runs of 10 to 12 minutes on 4 cores. Two runs gave identical files.

```sh
python3 -I validation/runs/M1-079/study.py . validation/runs/M1-079/summary.json
python3 validation/runs/M1-079/plot.py
```
