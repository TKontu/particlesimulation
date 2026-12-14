#!/usr/bin/env python3
"""M1-080 premises, host only: each wall term of the map form against the sum over a very fine set of wall particles. LLM-built.

Every term of kernels/wcsph.cu for a wall pair is summed over small wall cubes (0.05 spacings) and compared with its closed form in S, G, L and M, where
S = int W, G = grad S, L = int |W'|/r, M = int |W'|, all over the wall. S, G, L, M come from rays (another method than the cubes). Lengths in spacings;
density, viscosity, sound speed and pressure are plain numbers, the same on both sides.
usage: python3 -I premises.py OUT.json"""
import json
import sys

import numpy as np
from numpy.polynomial import Polynomial as P
from numpy.polynomial.legendre import leggauss

H, R, CELL = 1.5, 3.0, 0.05
ALPHA = 21 / (16 * np.pi * H**3)
Q = P([0, 1])
W = ALPHA * (1 - Q / 2) ** 4 * (2 * Q + 1)
DW = W.deriv() / H
I = {"S": (W * Q**2).integ() * H**3, "G": (DW * Q**2).integ() * H**3, "L": (DW * Q).integ() * H**2}    # M uses the G integral
RAD, HALF, OUT = 40.25, 6.25, 48.25        # disk of the splash case and outer wall of the ring at 2 mm
RHO, MU, C, PRESS = 1.3, 0.7, 11.0, 2.9
OMEGA = np.array([0.0, 0.0, 0.11])


def directions(nc=640, nf=512):
    c, w = leggauss(8)
    e = np.linspace(-1, 1, nc // 8 + 1)
    c, w = np.concatenate([(a + b) / 2 + (b - a) / 2 * c for a, b in zip(e, e[1:])]), np.concatenate([(b - a) / 2 * w for a, b in zip(e, e[1:])])
    f = (np.arange(nf) + 0.5) * 2 * np.pi / nf
    s = np.sqrt(1 - c * c)
    return np.stack([np.broadcast_to(c[:, None], (nc, nf)), s[:, None] * np.cos(f), s[:, None] * np.sin(f)], -1).reshape(-1, 3), np.repeat(w, nf) * 2 * np.pi / nf


E, WE = directions()


def slab(p, e, lo, hi):
    with np.errstate(divide="ignore", invalid="ignore"):
        a, b = (lo - p) / e, (hi - p) / e
    return np.minimum(a, b), np.maximum(a, b)


def circle(x, r):
    A, B, D = E[:, 0]**2 + E[:, 1]**2, E[:, 0] * x[0] + E[:, 1] * x[1], x[0]**2 + x[1]**2 - r * r
    d = B * B - A * D
    q = np.sqrt(np.maximum(d, 0))
    return np.where(d > 0, (-B - q) / A, np.inf), np.where(d > 0, (-B + q) / A, -np.inf)


def floor(x): return [(1, *slab(x[1], E[:, 1], -np.inf, 0.0))]


def disk(x):
    a, b = circle(x, RAD)
    c, d = slab(x[2], E[:, 2], -HALF, HALF)
    return [(1, np.maximum(a, c), np.minimum(b, d))]


def ring_outer(x): return [(1, np.full(len(E), -np.inf), np.full(len(E), np.inf)), (-1, *circle(x, OUT))]


SOLIDS = {"floor": (floor, lambda y: y[:, 1] < 0), "disk": (disk, lambda y: (y[:, 0]**2 + y[:, 1]**2 < RAD**2) & (abs(y[:, 2]) < HALF)),
          "ring outer wall": (ring_outer, lambda y: y[:, 0]**2 + y[:, 1]**2 > OUT**2)}


def fields(parts, x):
    s = l = m = 0.0
    g = np.zeros(3)
    for k, a, b in parts(x):
        a = np.clip(a, 0, R); b = np.clip(b, a, R)
        f = {n: v(b / H) - v(a / H) for n, v in I.items()}
        s += k * WE @ f["S"]; g -= k * (WE * f["G"]) @ E; l -= k * WE @ f["L"]; m -= k * WE @ f["G"]
    return s, g, l, m


AX = np.arange(-R + CELL / 2, R, CELL)
CUBES = np.stack(np.meshgrid(AX, AX, AX, indexing="ij"), -1).reshape(-1, 3)
CUBES = CUBES[(CUBES**2).sum(1) < R * R]


def wall_set(inside, x):
    """Small wall cubes around x; cut ones count by the share of 4^3 sub-points inside."""
    y = x + CUBES
    n = sum(inside(y + CELL / 2 * np.array(c)).astype(int) for c in np.ndindex(2, 2, 2) for c in [2 * np.array(c) - 1])
    v = np.where(n == 8, 1.0, 0.0)
    cut = (n > 0) & (n < 8)
    sub = (np.arange(4) + 0.5) / 4 - 0.5
    v[cut] = np.mean([inside(y[cut] + CELL * np.array([a, b, c])) for a in sub for b in sub for c in sub], axis=0)
    k = v > 0
    return y[k], v[k] * CELL**3


def compare(name, site, x, normal, u, motion):
    """Pair sums of the solver (mirror ghost velocity 2 v_w - u, wall pressure = oil pressure) against the map form."""
    parts, inside = SOLIDS[name]
    S, G, L, M = fields(parts, x)
    y, V = wall_set(inside, x)
    d = y - x
    r = np.linalg.norm(d, axis=1)
    e = d / r[:, None]
    dw = DW(r / H)
    w, v0 = motion
    vw = v0 + np.cross(w, y)
    vx = v0 + np.cross(w, x)
    ghost = 2 * vw - u
    du = u - ghost
    ul_ur = (du * e).sum(1)
    pair = {"pressure": ((2 * PRESS * V * dw / RHO)[:, None] * e),
            "friction": (2 * MU * V * dw / (r * RHO))[:, None] * du}
    n = normal
    approach = (du @ n) * (e @ n)                                   # M1-056 form
    for lim in (False, True):
        beta = np.clip(3 * np.maximum(approach, 0) / C, 0, 1) if lim else 1.0
        pair["dissipation, limiter" if lim else "dissipation"] = (beta * C * approach * V * dw)[:, None] * e
    rate = (2 * RHO * V * 0.5 * ul_ur * -dw).sum()                  # ghost velocity
    rate_wall = (2 * RHO * V * 0.5 * ((u - vw) * e).sum(1) * -dw).sum()   # M1-047
    jump = (2 * RHO * V * (-0.5 * PRESS / (RHO * C)) * -dw).sum()   # dP = PRESS: wall pressure floored below that of the oil (sign turned)
    grad, f = 4 * MU / RHO, {}
    f["pressure"] = -(2 * PRESS / RHO) * G
    f["friction"] = -grad * (L * (u - vx) - np.cross(w, G))
    nn = -G / np.linalg.norm(G)
    cl = -2 * ((u - vx) @ nn)
    for lim in (False, True):
        b = min(max(3 * cl, 0) / C, 1) if lim else 1.0
        f["dissipation, limiter" if lim else "dissipation"] = -b * C * cl * G
    full = np.linalg.norm(f["pressure"]) or 1
    out = {"site": site, "S": S, "G": np.linalg.norm(G), "L": L, "M": M}
    for k in ("pressure", "friction"):
        a = pair[k].sum(0)
        # Over the same term of a flat wall touched by the particle; and over its own size here, which is next to nothing far from the wall.
        out[k + " error"] = float(np.linalg.norm(a - f[k]) / (2 * PRESS / RHO * G0 if k == "pressure" else grad * (L0 * np.linalg.norm(u - vx) + np.linalg.norm(w) * G0)))
        out[k + " error, own size"] = float(np.linalg.norm(a - f[k]) / max(np.linalg.norm(f[k]), 1e-9 if k == "pressure" else grad * L * 0.02))
    for k in ("dissipation", "dissipation, limiter"):
        a, b = pair[k].sum(0), f[k]
        out[k + ": pairs over map"] = float(a @ b / (b @ b)) if b @ b > 1e-12 else None
        out[k + ": pairs when map gives none"] = float(np.linalg.norm(a)) if b @ b <= 1e-12 else None
    want = 2 * RHO * (u - vx) @ G
    scale = 2 * RHO * np.linalg.norm(u - vx) * G0 or 1.0
    out["density rate error"] = float(abs(rate - want) / scale)
    out["density rate error, M1-047"] = float(abs(rate_wall - want / 2) / scale)
    out["density jump error"] = float(abs(jump + PRESS / C * M) / (PRESS / C * M0))
    t = np.array([normal[1], -normal[0], 0.0]) if abs(normal[2]) < 0.9 else np.array([1.0, 0, 0])
    out["sideways share of pressure"] = float(abs(f["pressure"] @ t) / full)
    # loads: force and moment on the body, per unit of oil mass; moments about the axis
    for k in ("pressure", "friction"):
        a = pair[k].sum(0)
        tz = lambda p, q: float(np.cross(p, q)[..., 2].sum())
        surface = x - normal * max(DIST[site], 0)
        out[k + " torque on body"] = {"wall particles": tz(y, -pair[k]), "map": tz(x if k == "pressure" else surface, -f[k]), "opposite of the oil's": -tz(x, f[k])}
    return out


if __name__ == "__main__":
    still, slide, turn = (np.zeros(3), np.zeros(3)), (np.zeros(3), np.array([4.0, 0, 1.0])), (OMEGA, np.zeros(3))
    ang = np.array([np.cos(0.7), np.sin(0.7), 0.0])
    tang = np.array([-ang[1], ang[0], 0.0])
    ez = np.array([0, 0, 1.0])
    _, G0, L0, M0 = fields(floor, np.array([0.0, 1e-9, 0.0]))
    G0 = np.linalg.norm(G0)
    DIST, rows = {}, []
    for d in (0.25, 0.5, 1.0, 1.5, 2.5):
        places = [("floor", f"floor {d}", np.array([0.0, d, 0.0]), np.array([0, 1.0, 0])),
                  ("disk", f"rim {d}", ang * (RAD + d), ang),
                  ("disk", f"disk edge {d}", ang * (RAD + d / 2**0.5) + ez * (HALF + d / 2**0.5), (ang + ez) / 2**0.5),
                  ("ring outer wall", f"ring outer wall {d}", ang * (OUT - d), -ang)]
        for body, site, x, n in places:
            DIST[site] = d
            for what, u, m in [("wall at rest, oil closing", -0.5 * n + 0.3 * tang, still), ("wall sliding", np.zeros(3), slide), ("wall turning, oil at rest", np.zeros(3), turn),
                               ("turning with the wall", np.cross(OMEGA, x), turn), ("wall turning, oil closing", np.cross(OMEGA, x) * 0.6 - 0.5 * n, turn)]:
                if body == "floor" and m is turn: continue
                if m is slide and body != "floor": continue
                rows.append({"distance": d, "case": what, **compare(body, site, x, n, u, m)})
    top = lambda k, f=lambda r: True: max(r[k] for r in rows if f(r) and r[k] is not None)
    far = lambda r: True
    s = {"cells": CELL, "worst error": {k: top(k) for k in ("pressure error", "friction error", "pressure error, own size", "friction error, own size", "density rate error", "density rate error, M1-047", "density jump error", "sideways share of pressure")},
         "dissipation, pairs over map, flat floor, closing": {r["distance"]: [r["dissipation: pairs over map"], r["dissipation, limiter: pairs over map"]] for r in rows if r["site"].startswith("floor") and "closing" in r["case"]},
         "rim, wall turning, oil at rest: torque on the disk": {r["distance"]: {k: r[k + " torque on body"] for k in ("pressure", "friction")} for r in rows if r["site"].startswith("rim") and r["case"] == "wall turning, oil at rest"}}
    clean = lambda v: {k: clean(q) for k, q in v.items()} if isinstance(v, dict) else [clean(q) for q in v] if isinstance(v, list) else float(f"{v:.4g}") if isinstance(v, float) else v
    json.dump({"made_by": "LLM-built, not expert-reviewed", "summary": clean(s), "rows": [clean(r) for r in rows]}, open(sys.argv[1], "w"), indent=1)
    print(json.dumps(clean(s), indent=1))
