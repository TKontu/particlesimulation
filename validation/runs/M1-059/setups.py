"""Particle sets of M1-059 and the bridge to our solver (LLM-built). z is up; walls are three lattice layers, the surface at z = 0."""
import json
import os
import subprocess
from pathlib import Path

import numpy as np

from refterms import Setup

RAW = Path(os.environ.get("M1059_RAW", "raw"))
DP, C, RHO = 0.005, 50.0, 1000.0
G = np.array([0.0, 0.0, -9.81])
NX, NZ = 10, 10  # liquid columns per side and layers of the box


def grid(*axes):
    return np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3).astype(float)


def still(x, dp=DP, g=G, depth=NZ * DP, c=C):
    return RHO + np.where(x[:, 2] < depth, -RHO * g[2] * (depth - np.maximum(x[:, 2], 0)) / c**2, 0)


def box(jitter=0.0, seed=0):
    """open box of still liquid, 10 x 10 x 10 particles, with hydrostatic density"""
    r = np.arange(-3, NX + 3) + 0.5
    a = grid(r, r, np.arange(-3, NZ + 4) + 0.5)
    inside = (a[:, 0] > 0) & (a[:, 0] < NX) & (a[:, 1] > 0) & (a[:, 1] < NX) & (a[:, 2] > 0)
    x, xw = a[inside & (a[:, 2] < NZ)], a[~inside]
    q = np.clip(xw, 0, [NX, NX, 99])             # nearest point of the inner surface
    n = q - xw
    n /= np.linalg.norm(n, axis=1)[:, None]
    x = (x + np.random.default_rng(seed).uniform(-jitter, jitter, x.shape)) * DP
    return Setup(x, np.zeros_like(x), still(x), xw * DP, n, np.zeros_like(xw), DP, C, RHO, g=G.copy(), mu=1e-3)


def layer_in(kind, depth=0.3):
    """liquid inside the floor, `depth` spacings deep, all speeds zero. Returns the set and the ids of the liquid inside.
    one / one_between: a single particle, over a wall particle or between four; its old place is empty
    layer: the whole lowest layer, its old place is empty.  followed: the same layer, and the liquid behind has filled its place"""
    s = box()
    k = np.round(s.x / DP - 0.5).astype(int)
    if kind.startswith("one"):
        i = np.flatnonzero((k == [5, 5, 0]).all(1))
        s.x[i, 2] = -depth * DP
        if kind == "one_between":
            s.x[i, :2] -= DP / 2
    else:
        i = np.flatnonzero(k[:, 2] == 0)
        if kind == "followed":
            new = s.x[i].copy()
            s = Setup(np.vstack([s.x, new]), np.zeros((len(s.x) + len(i), 3)), np.zeros(0), s.xw, s.n, s.uw, DP, C, RHO, g=s.g, mu=s.mu)
            i = np.arange(len(s.x) - len(i), len(s.x))
        s.x[i, 2] = -depth * DP
    s.rho = still(s.x)
    return s, i


def plate(dp=DP, half=6, c=C, rho0=RHO, mu=0.0):
    """flat wall, no liquid yet, no gravity"""
    r = np.arange(-half, half) + 0.5
    xw = grid(r, r, [-2.5, -1.5, -0.5]) * dp
    e = np.zeros((0, 3))
    return Setup(e, e.copy(), np.zeros(0), xw, np.tile([0.0, 0, 1], (len(xw), 1)), np.zeros_like(xw), dp, c, rho0, mu=mu)


def with_liquid(s, x, u):
    s = s.copy()
    s.x, s.u = np.atleast_2d(np.asarray(x, float)).copy(), np.atleast_2d(np.asarray(u, float)).copy()
    s.rho = np.full(len(s.x), s.rho0)
    return s


def job(name, s, steps=0, every=1, track=(), body=None, **opt):
    """the same particles for our solver; opt: fields of its "wcsph" block"""
    y = np.vstack([s.x, s.xw]) if len(s.xw) else s.x
    pad = 8 * s.dp
    lo, hi = y.min(0) - pad, y.max(0) + pad
    if s.period[2]:
        lo[2], hi[2] = 0, s.period[2]
    return dict(name=name, fluid=s.x.tolist(), vel=s.u.tolist(), rho=s.rho.tolist(), walls=s.xw.tolist(), normals=s.n.tolist(), dp=s.dp, c0=s.c, rho0=s.rho0,
                gravity=s.g.tolist(), min=lo.tolist(), max=hi.tolist(), period_z=float(s.period[2]), body=body, steps=steps, every=every, track=[int(i) for i in track],
                options=dict(viscosity_pa_s=s.mu, damping_time_s=0.0, speed_guard_fraction=0.3, **opt))


def solver(name, jobs):
    """run the jobs in our solver (m1059-ours), once; later calls read the stored answer if the jobs are the same"""
    RAW.mkdir(parents=True, exist_ok=True)
    a, b = RAW / f"{name}.jobs.json", RAW / f"{name}.out.json"
    text = json.dumps(jobs)
    if not (b.exists() and a.exists() and a.read_text() == text):
        a.write_text(text)
        b.unlink(missing_ok=True)
        subprocess.run([os.environ["M1059_OURS"], str(a), str(b)], check=True)
    return json.loads(b.read_text())
