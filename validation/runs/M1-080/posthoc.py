#!/usr/bin/env python3
"""M1-080, after the still-water run (LLM-built, host only, nothing here is in the solver): what pushes still water that stands on its lattice?
Spacing, density and gravity are 1, so an unsupported particle has acceleration -1. Pressure is hydrostatic; the surface is far above. Three walls:
wall particles with the weight of the liquid beside the wall (today's rule), the map, and the map plus that weight, -(g . T) with T = integral over the
wall of (y - x) grad W, summed over cubes of 0.05 spacings. usage: posthoc.py OUT.json"""
import json, sys
import numpy as np

H, R, DEPTH, CELL = 1.5, 3.0, 30.0, 0.05
A = 21 / (16 * np.pi * H**3)
dw = lambda r: A * 5 * (r / H) * (1 - r / (2 * H)) ** 3 / H               # |W'|
AX = np.arange(-R + CELL / 2, R, CELL)
CUBES = np.stack(np.meshgrid(AX, AX, AX, indexing="ij"), -1).reshape(-1, 3)
CUBES = CUBES[(CUBES**2).sum(1) < R * R]
NB = np.array([(a, b, c) for a in range(-3, 4) for b in range(-3, 4) for c in range(-3, 4) if 0 < a * a + b * b + c * c < 9], float)


def first_acceleration(i, j):
    """Particle (i + 1/2, j + 1/2) of a lattice in x > 0, y > 0; x: across the side wall, y: up from the floor."""
    x = np.array([i + 0.5, j + 0.5, 0.0])
    p = DEPTH - x[1]
    def pairs(d, v, q):
        r = np.linalg.norm(d, axis=1)
        return -((p + q) * v * dw(r) / r) @ d
    behind = lambda y: (y[:, 0] < 0) | (y[:, 1] < 0)
    w = behind(x + NB)
    oil = pairs(NB[~w], 1.0, DEPTH - (x + NB[~w])[:, 1])
    cubes = CUBES[behind(x + CUBES)]
    g = np.array([0, -1.0, 0])
    return {"wall particles": oil + pairs(NB[w], 1.0, p - NB[w][:, 1]) + g, "map": oil + pairs(cubes, CELL**3, p) + g, "map and weight": oil + pairs(cubes, CELL**3, p - cubes[:, 1]) + g}


places = {"inside": (20, 15), "side wall, first layer": (0, 15), "side wall, second layer": (1, 15), "floor, first layer": (20, 0), "floor, second layer": (20, 1), "edge of floor and side": (0, 0)}
res = {"made_by": "LLM-built, not expert-reviewed", "unit": "gravity; x away from the side wall, y up", "first_acceleration": {n: {k: [round(float(a), 3) + 0.0 for a in v[:2]] for k, v in first_acceleration(*ij).items()} for n, ij in places.items()}}
open(sys.argv[1], "w").write(json.dumps(res, indent=1) + "\n")
for n, v in res["first_acceleration"].items(): print(f"{n:28s}", v)
