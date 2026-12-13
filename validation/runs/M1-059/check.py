"""Known answers for the host program (LLM-built), before any comparison. Writes check.json.
1. uniform lattice: kernel sum, gradient sum, density rate of a uniform expansion. 2. our formulas against our solver. 3. our stepper against our solver."""
import json
from pathlib import Path

import numpy as np

import refterms as rt
import setups as st

out = {"basis": "LLM-built; rel = largest difference over the largest value"}
rel = lambda a, b: float(np.abs(np.asarray(a) - np.asarray(b)).max() / np.abs(np.asarray(b)).max())

# 1. full lattice, periodic, 8^3
x = st.grid(*[np.arange(8) + 0.5] * 3) * st.DP
e = np.zeros((0, 3))
lat = rt.Setup(x, np.zeros_like(x), np.full(512, 1000.0), e, e, e, st.DP, st.C, st.RHO, period=np.full(3, 8 * st.DP))
for hr in (1.3, 1.5):
    q = rt.Pairs(lat, hr * st.DP)
    grad = q.sum((q.dW * st.DP**3)[:, None] * q.e) * st.DP
    out[f"lattice_h{hr}"] = {"S density minus rho0 [kg/m3]": float(np.abs(rt.density_sum(lat, q, hr * st.DP) - 1000).max()),
                             "kernel sum, 1 is exact": rt.lattice_sum(hr), "gradient sum, 0 is exact": float(np.abs(grad).max()),
                             "neighbours": len(q.i) // 512}
    # uniform expansion du/dx = 1 /s in x (pair velocities e.(dx)): rate must be -rho to the kernel's lattice error
    d = q.d[:, 0] * q.e[:, 0]
    out[f"lattice_h{hr}"]["density rate of a unit expansion over -rho, 1 is exact"] = float(q.sum(st.DP**3 * d * -q.dW)[0])
    rest = lat.copy()
    log = []
    rt.run_sphinxsys(rest, 0.005, lambda t, s, r: log.append(np.abs(s.u).max()), hr=hr)
    out[f"lattice_h{hr}"]["S stepper, lattice at rest for 5 ms, fastest [m/s]"] = float(max(log))

# 2. our formulas against our solver: disturbed box, random speeds and densities, every option of the solver used here
s = st.box(0.1, 1)
g = np.random.default_rng(2)
s.u = g.uniform(-0.5, 0.5, s.x.shape)
s.rho = s.rho + g.uniform(-5, 5, len(s.x))
opts = {"defaults": ({}, {}), "limiter": (dict(limiter=True), dict(riemann_dissipation_limiter=True)),
        "v_w": (dict(wall_vdens=True), dict(wall_density_prescribed_velocity=True)),
        "limiter, floor": (dict(limiter=True, floor=True), dict(riemann_dissipation_limiter=True, wall_pressure_non_negative=True))}
jobs = [st.job(k, s, **o[1]) for k, o in opts.items()]
runs = {"defaults": ({}, {}), "limiter, v_w": (dict(limiter=True, wall_vdens=True), dict(riemann_dissipation_limiter=True, wall_density_prescribed_velocity=True))}
s3 = st.box(0.1, 3)
jobs += [st.job("run " + k, s3, steps=200, every=200, track=range(len(s3.x)), **o[1]) for k, o in runs.items()]
res = st.solver("check", jobs)
q = rt.Pairs(s, 1.5 * st.DP)
for k, o in opts.items():
    r = rt.ours(s, q, **o[0])
    out[f"ours, host against solver: {k}"] = {a: rel(r[b], res[k][c]) for a, b, c in
                                              (("acceleration", "acc", "acc"), ("density rate", "drho", "drho"), ("force on wall", "wall_force", "wall_force"))}
for k, o in runs.items():
    dt = 0.25 * 1.5 * st.DP / (1.1 * st.C)
    f = rt.run_ours(s3, 199.5 * dt, lambda *a: None, **o[0])
    r = res["run " + k]
    out[f"ours, stepper against solver after 200 steps: {k}"] = {"position, in spacings": float(np.abs(f.x - r["end_pos"]).max() / st.DP), "density [kg/m3]": float(np.abs(f.rho - r["end_rho"]).max()),
                                                                 "fastest particle [m/s]": float(np.linalg.norm(f.u, axis=1).max())}
Path(__file__).with_name("check.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
