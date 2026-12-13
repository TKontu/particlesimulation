#!/usr/bin/env python3
"""Added after the 4 mm runs (not in RULES.md): force of a sliding flat wall on one oil particle, from the pair formulas of kernels/wcsph.cu. LLM-built.

Wall: 3 layers on a cubic lattice, mirror ghost velocity 2 v_w - u_i, particle pressure 0. Mean over positions along the lattice.
usage: wall_push.py -> wall_push.json"""
import json, pathlib
import numpy as np

NU, C0, SLIP = 0.103545 / 885, 100.0, 8.43    # oil at rest, wall at rim speed


def acceleration(dp, height, limiter, slip=SLIP):
    """(away from the wall, along its motion by the Riemann term, along it by the real viscosity), m/s^2."""
    h = 1.5 * dp
    g = (np.arange(8) + 0.5) / 8 - 0.5
    a = np.zeros(3)
    for ox in g:
        for oy in g:
            i = np.arange(-4, 5)
            x, y, k = np.meshgrid((i + ox) * dp, (i + oy) * dp, -(np.arange(3) + 0.5) * dp, indexing="ij")
            d = np.stack([x, y, k - height], -1).reshape(-1, 3)     # r_j - r_i
            r = np.linalg.norm(d, axis=1)
            d, r = d[r < 2 * h], r[r < 2 * h]
            q = r / h
            dw = 21 / (16 * np.pi * h**3) / h * (-5 * q) * (1 - q / 2) ** 3
            du = -2 * slip * d[:, 0] / r                            # (u_i - u_ghost).e, u_ghost = 2 v_w
            beta = np.minimum(3 * np.maximum(du, 0) / C0, 1) if limiter else 1.0
            f = beta * C0 * du * dp**3 * dw                         # 2 p* V dW / rho, p* = beta rho c du / 2
            a += [(f * d[:, 2] / r).sum(), (f * d[:, 0] / r).sum(), (2 * NU * dp**3 * dw / r * -2 * slip).sum()]
    return a / len(g) ** 2


out = dict(note="LLM-built, added after the 4 mm runs. Oil at rest, wall sliding at 8.43 m/s; m/s^2; gravity is 9.81.",
           columns=["height_over_spacing", "away_from_wall", "dragged_by_riemann_term", "dragged_by_real_viscosity"])
for dp in (4, 2, 1.5):
    for name, lim in (("limiter", True), ("no_limiter", False)):
        rows = out[f"{name}_{dp}mm"] = []
        for q in (0.5, 1.0, 1.5, 1.7, 2.0, 2.25):
            a = acceleration(dp / 1e3, q * dp / 1e3, lim)
            rows.append([q, *[float(f"{v:.3g}") if abs(v) > 1e-6 else 0.0 for v in a]])
(pathlib.Path(__file__).parent / "wall_push.json").write_text(json.dumps(out, indent=1) + "\n")
