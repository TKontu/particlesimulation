#!/usr/bin/env python3
"""Growth of the pressure swing between the second and third layer (33-39 ms, 55 mL/s, limiter alone). LLM-built (M1-054). Usage: growth.py   jet_pressure.csv, jet_model.csv -> growth.json
Forward Euler multiplies a sound wave of angular frequency w by sqrt(1 + (w dt)^2) per step, so the rate is about w^2 dt / 2, less the damping that is left."""
import csv, json, math
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
h, out = {}, {}
for f in ("jet_pressure.csv", "jet_model.csv"):
    for r in csv.DictReader(open(HERE / f)):
        h.setdefault(r["run"], []).append((float(r["t_s"]), float(r["largest_pressure_pa"])))
for n, v in h.items():
    t, p = np.array([x for x in v if 0.033 <= x[0] <= 0.0392]).T
    k = [i for i in range(1, len(p) - 1) if p[i] > p[i - 1] and p[i] >= p[i + 1]]  # |p| peaks twice a period
    out[n] = {"rate_1_s": round(float(np.polyfit(t[k], np.log(p[k]), 1)[0]), 1), "peaks": len(k), "period_ms": round(2e3 * float(np.mean(np.diff(t[k]))), 3)}
w = 2 * math.pi / (1e-3 * out["L_q55"]["period_ms"])
dt = 6 / 132000
out["forward_euler_prediction_without_damping_1_s"] = {n: round(w * w * dt * f / 2, 1) for n, f in (("L_q55", 1), ("L_q55_cfl0.125", 0.5), ("L_q55_cfl0.0625", 0.25))}
(HERE / "growth.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
