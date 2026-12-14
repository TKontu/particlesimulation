#!/usr/bin/env python3
"""M1-087 premises, host only, before any solver code (LLM-built). Lengths in spacings, density and gravity 1.

1. Weight of the liquid beside the wall. A lattice of oil at rest feels gravity, its neighbours' hydrostatic pressure and the wall. What is left over of
   gravity is the unsupported part. The pressure of the particle itself is set to 0 here: its share (particle pressure times the mismatch between a lattice and
   a smooth wall) is made up by a small shift of the layer, the weight is not. Wall integrals are summed over cubes of 0.05 spacings, cut ones by share.
   Weight term: +b . T with T_kl = integral over the wall of d_k d_l |W'|/r, d = y - x, b = a_wall - g. Six numbers, T is symmetric.
2. Surface point from the map: distance d at nodes half a spacing apart, linear in between, and the slope of that same interpolation. Oil behind the true
   surface is put to x - (d - margin) n, n = slope of d, up to four times. Where does it land?
3. (file and line in the solver: NOTES.md) Wall acceleration of a turning disk taken at the oil particle against taken at every wall point.
usage: python3 -I premises.py OUT.json"""
import json, sys
import numpy as np

H, R, CELL = 1.5, 3.0, 0.05
A = 21 / (16 * np.pi * H**3)
dw = lambda r: A * 5 * (r / H) * (1 - r / (2 * H)) ** 3 / H * (r < R)                 # |W'|
AX = np.arange(-R + CELL / 2, R, CELL)
CUBES = np.stack(np.meshgrid(AX, AX, AX, indexing="ij"), -1).reshape(-1, 3)
CUBES = CUBES[(CUBES**2).sum(1) < R * R]
G = np.array([0.0, -1.0, 0.0])
RAD, HALF = 40.25, 6.25                                                               # disk of the splash case at 2 mm


# --- shapes: signed distance, negative in the wall (the formulas of wall_map.rs)
def box(p, lo, hi):
    q = np.maximum(lo - p, p - hi)
    return np.sqrt((np.maximum(q, 0) ** 2).sum(-1)) + np.minimum(q.max(-1), 0)


def outside(lo, hi): return lambda p: -box(p, np.array(lo, float), np.array(hi, float))


def disk(p):
    q = np.stack([np.hypot(p[..., 0], p[..., 1]) - RAD, abs(p[..., 2]) - HALF], -1)
    return np.hypot(*np.moveaxis(np.maximum(q, 0), -1, 0)) + np.minimum(q.max(-1), 0)


def windowed(lo, hi, a, b):
    lo, hi, a, b = (np.array(v, float) for v in (lo, hi, a, b))
    def f(p):
        o, i = box(p, lo, hi), box(p, a, b)
        near, l, h = np.full(p.shape[:-1], np.inf), lo.copy(), hi.copy()
        for k in range(3):
            for s, t in ((l[k], a[k]), (b[k], h[k])):
                if t > s:
                    m, n = l.copy(), h.copy(); m[k], n[k] = s, t
                    near = np.minimum(near, box(p, m, n))
            l[k], h[k] = a[k], b[k]
        return np.where((o < 0) & (i > 0), np.maximum(o, -i), near)
    return f


def volumes(shape, x):
    y = x + CUBES
    s = shape(y)
    v = (s < 0).astype(float)
    cut = abs(s) < CELL
    sub = (np.arange(6) + 0.5) / 6 - 0.5
    v[cut] = np.mean([shape(y[cut] + CELL * np.array([a, b, c])) < 0 for a in sub for b in sub for c in sub], axis=0)
    k = v > 0
    return CUBES[k], v[k] * CELL**3


def left_over(shape, x, oil):
    """Acceleration of a particle at x with pressure 0 in oil at rest: without and with the weight in the wall."""
    d = oil - x
    r = np.linalg.norm(d, axis=1)
    d, r = d[(r > 1e-9) & (r < R)], r[(r > 1e-9) & (r < R)]
    a = -((d @ G) * dw(r) / r) @ d + G
    c, v = volumes(shape, x)
    q = np.linalg.norm(c, axis=1)
    return a, a - ((c @ G) * v * dw(q) / q) @ c


def weight():
    n = np.arange(-4, 5)
    out = {}
    local = lambda x: x + np.stack(np.meshgrid(n, n, n, indexing="ij"), -1).reshape(-1, 3)
    corner = outside([0, 0, -np.inf], [np.inf] * 3)
    floor, side = outside([-np.inf, 0, -np.inf], [np.inf] * 3), outside([0, -np.inf, -np.inf], [np.inf] * 3)
    for name, shape, x in (("inside", side, (20.5, 0.5, 0.5)), ("side wall, first layer", side, (0.5, 0.5, 0.5)), ("side wall, second layer", side, (1.5, 0.5, 0.5)), ("floor, first layer", floor, (0.5, 0.5, 0.5)),
                           ("edge of floor and side, first particle", corner, (0.5, 0.5, 0.5)), ("edge, second along the floor", corner, (1.5, 0.5, 0.5)), ("edge, second up the side", corner, (0.5, 1.5, 0.5))):
        x = np.array(x)
        oil = local(x)
        a, b = left_over(shape, x, oil[shape(oil) > 0])
        out[name] = {"without": np.linalg.norm(a), "with": np.linalg.norm(b), "up, without": a[1], "up, with": b[1]}
    for name, pick in (("disk rim, first layer", lambda p: abs(p[:, 2]) < 2), ("disk edge, first layer", lambda p: (abs(p[:, 2]) > HALF - 0.8) & (np.hypot(p[:, 0], p[:, 1]) > RAD - 1))):
        m = np.arange(-44, 45) + 0.5
        g = np.stack(np.meshgrid(m, m, np.arange(-10, 10) + 0.5, indexing="ij"), -1).reshape(-1, 3)
        s = disk(g)
        near = g[(s > 0.49) & (s < 5)]                                                # the cases start with a clearance of 0.49
        s = disk(near)
        sites = near[(s < 1.0) & pick(near)]
        sites = sites[np.random.default_rng(1).permutation(len(sites))[:60]]
        a, b = (np.array(v) for v in zip(*(left_over(disk, x, near[(abs(near - x) < R).all(1)]) for x in sites)))
        a, b = np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1)
        out[name] = {"places": len(sites), "without, median and worst": [np.median(a), a.max()], "with, median and worst": [np.median(b), b.max()]}
    return out


def rim_in_rings():
    """The disk rim with oil laid in rings around it: no gaps between a square lattice and a round wall."""
    r = RAD + 0.5 + np.arange(5)
    oil = np.concatenate([np.stack([q * np.cos(a), q * np.sin(a), np.full_like(a, z)], 1) for q in r for z in np.arange(-4, 5) + 0.5 for a in [2 * np.pi * np.arange(round(2 * np.pi * q)) / round(2 * np.pi * q)]])
    sites = oil[(abs(np.hypot(oil[:, 0], oil[:, 1]) - r[0]) < 1e-6) & (abs(oil[:, 2] - 0.5) < 0.1)][::6]
    a, b = (np.linalg.norm(v, axis=1) for v in zip(*(left_over(disk, x, oil[(abs(oil - x) < R).all(1)]) for x in sites)))
    return {"places": len(sites), "without, median and worst": [np.median(a), a.max()], "with, median and worst": [np.median(b), b.max()]}


def floored():
    """Wall pressure not below 0 (an option of the ring and the jet). Pairs floor every wall point; the map floors the mean wall pressure along G and then
    drops the weight along the wall. Largest difference over particle pressures -6 to 6 (weight of 6 spacings), over gravity."""
    out = {}
    for name, shape, x in (("floor", outside([-np.inf, 0, -np.inf], [np.inf] * 3), (0, 0.5, 0)), ("side wall", outside([0, -np.inf, -np.inf], [np.inf] * 3), (0.5, 0, 0)), ("under a lid", outside([-np.inf] * 3, [np.inf, 0, np.inf]), (0, -0.5, 0)), ("rim", disk, ((RAD + 0.5) * 0.8, (RAD + 0.5) * 0.6, 1.0))):
        x = np.array(x, float)
        c, v = volumes(shape, x)
        r = np.linalg.norm(c, axis=1)
        k = v * dw(r) / r
        grad, tb = k @ c, (k * (c @ G)) @ c
        worst = (0.0, 0.0)
        for p in np.arange(-6, 6.01, 0.25):
            pairs = -(np.maximum(p + c @ G, 0) * k) @ c
            mean = p + grad @ tb / (grad @ grad)
            e = np.linalg.norm(pairs + (p * grad + tb if mean >= 0 else 0 * tb))
            worst = max(worst, (e, p))
        out[name] = {"largest difference": worst[0], "at particle pressure": worst[1]}
    return out


def unsupported_in_a_continuum():
    """Oil and wall both without grain: what the weight term leaves over is only the error of the sums."""
    out = {}
    for name, shape, x in (("side wall", outside([0, -np.inf, -np.inf], [np.inf] * 3), (0.5, 0.0, 0.0)), ("edge", outside([0, 0, -np.inf], [np.inf] * 3), (0.5, 0.5, 0.0)), ("rim", disk, ((RAD + 0.5) * 0.8, (RAD + 0.5) * 0.6, 1.0)), ("disk edge", disk, (RAD + 0.3, 0.0, HALF + 0.3))):
        x = np.array(x)
        q = np.linalg.norm(CUBES, axis=1)
        all_ = -((CUBES @ G) * CELL**3 * dw(q) / q) @ CUBES
        c, v = volumes(shape, x)
        r = np.linalg.norm(c, axis=1)
        wall = -((c @ G) * v * dw(r) / r) @ c
        out[name] = {"without": np.linalg.norm(all_ - wall + G), "with": np.linalg.norm(all_ + G)}
    return out


# --- 2. surface point
def read(shape, anchor, p):
    """Distance and its slope as the map gives them (8 nodes; periodic axes are not needed here)."""
    u = (p - anchor) / 0.5
    i = np.floor(u)
    f = u - i
    d, s = np.zeros(len(p)), np.zeros_like(p)
    for c in np.ndindex(2, 2, 2):
        c = np.array(c)
        node = np.clip(shape(anchor + 0.5 * (i + c)), -R, R)
        w = np.where(c == 1, f, 1 - f)
        d += w.prod(1) * node
        for k in range(3): s[:, k] += (2 * c[k] - 1) / 0.5 * np.delete(w, k, 1).prod(1) * node
    return d, s


def guard(shape, anchor, p, margin=1e-5):
    p = p.copy()
    d0, _ = read(shape, anchor, p)
    for _ in range(4):
        d, s = read(shape, anchor, p)
        n = np.linalg.norm(s, axis=1)
        go = (d < 0) & (d0 < 0) & (n > 1e-6)
        if not go.any(): break
        p[go] += ((margin - d) / np.maximum(n, 1e-6))[go, None] * s[go]
    return d0, p


def surface_point():
    rng = np.random.default_rng(2)
    tank = windowed([0, 0, 0], [40, 133, 32], [0, 78.2, 6], [8, 125.7, 26])           # collector tank of the splash case at 2 mm, window in the face x = 0
    off = windowed([0, 0, 0], [40.3, 133.2, 32.7], [0, 78.2, 6.4], [8.1, 125.7, 26.3])
    cases = {"tank, faces on the nodes": (outside([0, 0, 0], [20, 20, np.inf]), (0, 0, 0), [(0, 10, 10), (0, 0, 10), (0, 0, 0), (20, 20, 5)]),
             "housing, faces between the nodes": (outside([0, 0, 0], [20.2, 20.3, 20.1]), (0, 0, 0), [(20.2, 10, 10), (20.2, 20.3, 10), (20.2, 20.3, 20.1)]),
             "box, outer edges and corners": (off, (0, 0, 0), [(40.3, 60, 10), (40.3, 133.2, 10), (40.3, 133.2, 32.7), (0, 0, 0)]),
             "disk rim": (disk, (0, 0, -HALF), [(RAD * np.cos(a), RAD * np.sin(a), 0) for a in (0.1, 0.9, 2.2, 4.0)]),
             "disk edge": (disk, (0, 0, -HALF), [(RAD * np.cos(a), RAD * np.sin(a), z) for a in (0.1, 0.9, 2.2, 4.0) for z in (-HALF, HALF)]),
             "window, its edges": (tank, (0, 0, 0), [(0, 78.2, 16), (0, 125.7, 16), (0, 100, 6), (0, 78.2, 6)])}
    out = {}
    for name, (shape, anchor, at) in cases.items():
        p = np.concatenate([np.array(a, float) + rng.uniform(-1.5, 1.5, (40000, 3)) for a in at])
        t = shape(p)
        near = p[(t < 0) & (t > -1)]
        d0, q = guard(shape, np.array(anchor, float), near)
        land, moved, deep = shape(q), np.linalg.norm(q - near, axis=1), -shape(near)
        free = p[t > 0]
        f0, _ = read(shape, np.array(anchor, float), free)
        out[name] = {"behind the surface, up to 1 deep": len(near), "not seen by the map": float((d0 >= 0).mean()), "deepest not seen": float(deep[d0 >= 0].max(initial=0)),
                     "still behind after the guard, deepest": float(max(0, -land.min())), "in front after the guard, farthest": float(max(0, land.max())), "moved beyond the shortest way, most": float((moved - deep)[d0 < 0].max()),
                     "free oil taken for oil in the wall": float((f0 < 0).mean()), "farthest such oil in front of the wall": float(shape(free[f0 < 0]).max(initial=0))}
    mouth = np.stack([rng.uniform(-2, 8, 200000), rng.uniform(78.2, 125.7, 200000), rng.uniform(6, 26, 200000)], 1)
    d, _ = read(tank, np.zeros(3), mouth)
    side = np.minimum.reduce([mouth[:, 1] - 78.2, 125.7 - mouth[:, 1], mouth[:, 2] - 6, 26 - mouth[:, 2]])
    out["oil passing through the window"] = {"points in front of and in the hole": len(mouth), "stopped by the guard": float((d < 0).mean()), "farthest from the rim of the hole where one is stopped": float(side[d < 0].max(initial=0)), "away from the rim by 0.5, stopped": int(((d < 0) & (side > 0.5) & (mouth[:, 0] < 7)).sum())}
    return out


# --- 3. acceleration of a turning wall
def turning():
    out = {}
    for s in (0.25, 0.5, 1.0, 2.0):
        x = np.array([0.8, 0.6, 0.0]) * (RAD + s)
        c, v = volumes(disk, x)
        r = np.linalg.norm(c, axis=1)
        k = v * dw(r) / r
        flat = lambda p: p * np.array([1, 1, 0])
        each = -((c * -flat(x + c)).sum(1) * k) @ c * -1
        one = -((c @ -flat(x)) * k) @ c * -1
        out[s] = {"at the particle over at every wall point": np.linalg.norm(one) / np.linalg.norm(each), "difference": np.linalg.norm(one - each) / np.linalg.norm(each)}
    return out


clean = lambda v: {k: clean(q) for k, q in v.items()} if isinstance(v, dict) else [clean(q) for q in v] if isinstance(v, list) else v if isinstance(v, int) else round(float(v), 4) + 0.0
res = {"made_by": "LLM-built, not expert-reviewed", "unit": "spacings, gravity", "weight, oil on a lattice": clean(weight() | {"disk rim, oil laid in rings": rim_in_rings()}), "weight with the wall pressure floored at 0": clean(floored()), "weight, oil and wall without grain": clean(unsupported_in_a_continuum()),
       "surface point from the map": clean(surface_point()), "wall acceleration of the disk": clean(turning())}
open(sys.argv[1], "w").write(json.dumps(res, indent=1) + "\n")
print(json.dumps(res, indent=1))
