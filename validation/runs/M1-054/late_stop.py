#!/usr/bin/env python3
"""The second kind of stop: tensile floor without shifting, 55 mL/s, steps 6024-6119 (sets LF, LDF). LLM-built (M1-054). Usage: late_stop.py RAW_DIR -> late_stop.json
The pressure jump in the density rate (u* in kernels/wcsph.cu) smooths density explicitly: rho += -dt K rho, K_ij from dt c0 rho_i V_j |dW/dr| / rho_mean.
Such a step is stable only while the largest eigenvalue of dt K is below 2. Here: that eigenvalue for the falling jet as saved, and for the same positions at 1000 kg/m3."""
import csv, json, math, sys
from pathlib import Path
import numpy as np

raw, HERE = Path(sys.argv[1]), Path(__file__).resolve().parent
h, c0, dt, m = 0.003, 15.0, 6 / 132000, 8e-6
alpha = 21 / (16 * math.pi * h**3)


def largest(x, rho, delta=0.0):
    r = np.sqrt(((x[None] - x[:, None]) ** 2).sum(2)); np.fill_diagonal(r, 9.0)
    s = r / h
    g = np.where(s < 2, alpha / h * 5 * s * (1 - 0.5 * s) ** 3, 0.0)
    k = dt * c0 * rho[:, None] * (m / rho[None]) * g / (0.5 * (rho[:, None] + rho[None]))
    k += dt * delta * h * c0 * 2 * (m / rho[None]) * g / r  # density diffusion adds to it
    return float(np.linalg.eigvals(np.diag(k.sum(1)) - k).real.max())


out = {}
for name, files in (("LF_tank_q55", ("state_m100", "state_m050", "state_m020")), ("LDF_tank_q55", ("state_m100", "state_m050", "state_m020")), ("L_tank_q55", ("state_m020",))):
    d = 0.1 if "D" in name.split("_")[0] else 0.0
    for f in files:
        rows = [r for r in csv.DictReader(q for q in open(raw / "replay" / name / f"{f}.csv") if q[0] != "#") if float(r["z"]) > 0.05]
        x, rho = np.array([[float(r[k]) for k in "xyz"] for r in rows]), np.array([float(r["rho"]) for r in rows])
        out[f"{name}/{f}"] = {"particles_above_50_mm": len(rows), "density_kg_m3": [round(float(v), 1) for v in (rho.min(), np.median(rho), rho.max())],
                              "largest_eigenvalue": round(largest(x, rho, d), 3), "same_positions_at_1000_kg_m3": round(largest(x, np.full(len(rho), 1000.0), d), 3), "stable_below": 2}
(HERE / "late_stop.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
