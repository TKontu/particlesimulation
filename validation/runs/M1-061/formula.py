#!/usr/bin/env python3
"""Share of the real viscosity that the viscous pair formula carries on a regular cubic lattice, in the liquid and across a flat wall. No device. LLM-built (M1-061).
Usage: formula.py -> formula.json. Central form (kernels/wcsph.cu, visc_form 1): a_i = 10 mu V dW (u_ij.e) e / (r rho), Wendland C2, steady shear u_x = g z.
- liquid: momentum flux of the pairs, over mu g.
- wall: force of the wall layers z < 0 on the liquid z > 0, over mu g, for both ghost velocities. "extrapolated" as in the Couette case, "mirror" 2 v_w - u_i as in SPHinXsys.
- numerical: what the undamped Riemann dissipation adds, over mu, for the Couette case (c0 = 0.5 m/s, mu = 1 Pa s)."""
import json, math
from pathlib import Path
import numpy as np


def slope(r, h):
    q = r / h
    return np.where(q < 2, 21 / (16 * math.pi * h**3) / h * 5 * q * np.clip(1 - 0.5 * q, 0, None) ** 3, 0.0)  # |dW/dr|


def lattice(s):
    """Spacing 1, smoothing length s."""
    n = int(2 * s) + 1
    k = np.arange(-n, n + 1)
    x = np.stack(np.meshgrid(k, k, k, indexing="ij"), -1).reshape(-1, 3).astype(float)
    x = x[(x**2).sum(1) > 0]
    r = np.sqrt((x**2).sum(1))
    return x, r, x / r[:, None], slope(r, s)


out = {}
for s in (1.3, 1.5, 1.7, 2.0, 3.0):
    x, r, e, g = lattice(s)
    liquid = 5 * (g * r * e[:, 0] ** 2 * e[:, 2] ** 2).sum()
    # axes turned by 45 degrees about y: shear along a lattice diagonal, the most different direction in the plane of shear
    a, b = (e[:, 0] + e[:, 2]) / math.sqrt(2), (e[:, 2] - e[:, 0]) / math.sqrt(2)
    turned = 5 * (g * r * a**2 * b**2).sum()
    first = (g * r * e[:, 2] ** 2).sum()  # sum V |dW| r e_z^2, 1 in the continuum
    numerical = 0.5 * (g * r * r * e[:, 0] ** 2 * e[:, 2] ** 2).sum()  # times rho c0 dp / mu
    wall = {"extrapolated": 0.0, "mirror": 0.0}
    for layer in range(int(2 * s) + 1):
        zi = layer + 0.5
        w = zi + x[:, 2] < 0
        zj = zi + x[w, 2]
        for name, uj in (("extrapolated", -(-zj / max(zi, 0.5)) * zi), ("mirror", np.full(w.sum(), -zi))):
            wall[name] += (10 * g[w] / r[w] * (zi - uj) * e[w, 0] ** 2).sum()  # u_ij.e = (u_i - u_j) e_x, force along x: e_x again
    out[f"h = {s} spacings"] = {"liquid": round(float(liquid), 4), "liquid, shear along the lattice diagonal": round(float(turned), 4),
                                **{f"wall, {k}": round(float(v), 4) for k, v in wall.items()},
                                **{f"numerical, {dp} mm": round(float(numerical * 1000 * 0.5 * dp * 1e-3), 4) for dp in (0.5, 0.25)},
                                # added after RULES.md was committed: the other choices of SPHinXsys, for RULES.md's "only if it does not close"
                                "liquid, non-central form (2 mu V dW u_ij / r)": round(float(first), 4),
                                "liquid, central form with the kernel gradient correction of SPHinXsys": round(float(liquid / first), 4)}
(Path(__file__).resolve().parent / "formula.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
