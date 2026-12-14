#!/usr/bin/env python3
"""Wall part of the kernel sum (S) and of its gradient (G) for wall models without wall particles (RULES.md).
LLM-built. Host only. Lengths in spacings, so a whole kernel gives S = 1.

usage: python3 -I study.py REPO_ROOT OUT.json"""
import json
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from numpy.polynomial import Polynomial as P
from numpy.polynomial.legendre import leggauss
from scipy.interpolate import RectBivariateSpline

H, R = 1.5, 3.0                                   # smoothing length, support [spacings]
ALPHA = 21 / (16 * np.pi * H**3)
Q = P([0, 1])                                     # q = r / h
W_Q = ALPHA * (1 - Q / 2) ** 4 * (2 * Q + 1)      # Wendland C2, as kernels/wcsph.cu
M_Q = (W_Q * Q**2).integ() * H**3                 # integral of W r^2 dr from 0
N_Q = (W_Q.deriv() * Q**2).integ() * H**2         # integral of W' r^2 dr from 0
T_Q = (W_Q * Q).integ() * 2 * np.pi * H**2        # for the integral of W over a plane at distance r
D = np.arange(-0.5, 3.001, 0.25)
SITES = ("flat", "rim", "side", "disk edge", "window edge", "inner corner")
PLACES = 96


def flat(d):
    """S and |G| of a flat wall at signed distance d, closed form."""
    q = np.clip(np.abs(d) / H, 0, 2)
    g = T_Q(2.0) - T_Q(q)                         # plane integral of W
    prim = (T_Q(2.0) - T_Q).integ()
    s = H * (prim(2.0) - prim(q))
    return np.where(np.asarray(d) < 0, 1 - s, s), g


G0 = float(flat(0.0)[1])


def directions(n_c, n_p):
    """Directions and weights; Gauss panels in the cosine to the first axis, even steps around it."""
    c, w = leggauss(8)
    edges = np.linspace(-1, 1, n_c // 8 + 1)
    c, w = (np.concatenate([(a + b) / 2 + (b - a) / 2 * c for a, b in zip(edges, edges[1:])]),
            np.concatenate([(b - a) / 2 * w for a, b in zip(edges, edges[1:])]))
    phi = (np.arange(n_p) + 0.5) * 2 * np.pi / n_p
    s = np.sqrt(1 - c * c)
    e = np.stack([np.broadcast_to(c[:, None], (len(c), n_p)), s[:, None] * np.cos(phi), s[:, None] * np.sin(phi)], -1).reshape(-1, 3)
    return e, np.repeat(w, n_p) * 2 * np.pi / n_p


# ---- solids: sums of convex parts; a part gives the stretch [a, b] of each ray that lies inside it ----

def slab(p, e, lo, hi):
    with np.errstate(divide="ignore", invalid="ignore"):
        t1, t2 = (lo - p) / e, (hi - p) / e
    a, b = np.minimum(t1, t2), np.maximum(t1, t2)
    still, inside = np.abs(e) < 1e-14, lo < p < hi
    return np.where(still, -np.inf if inside else np.inf, a), np.where(still, np.inf if inside else -np.inf, b)


def box(x, e, lims):
    a, b = np.zeros(len(e)), np.full(len(e), R)
    for k, (lo, hi) in lims.items():
        s, t = slab(x[k], e[:, k], lo, hi)
        a, b = np.maximum(a, s), np.minimum(b, t)
    return a, b


def halfspaces(x, e, normals, offsets, a, b):
    for n, c in zip(normals, offsets):            # inside: n.y < c
        v, room = e @ n, c - n @ x
        with np.errstate(divide="ignore", invalid="ignore"):
            t = room / v
        a = np.where(v < -1e-14, np.maximum(a, t), a)
        b = np.where(v > 1e-14, np.minimum(b, t), b)
        if room < 0:
            b = np.where(np.abs(v) <= 1e-14, -1.0, b)
    return a, b


class Disk:
    """Axis along the third coordinate, centre at the origin. The table runs over (radius, height)."""
    def __init__(self, rad, half):
        self.rad, self.half = rad, half
        self.u, self.v = np.linspace(rad - 8, rad + 7, 151), np.linspace(-half - 7, half + 7, int(round((2 * half + 14) / 0.1)) + 1)

    def parts(self, x, e):
        a, b = box(x, e, {2: (-self.half, self.half)})
        A, B, C = e[:, 0]**2 + e[:, 1]**2, e[:, 0] * x[0] + e[:, 1] * x[1], x[0]**2 + x[1]**2 - self.rad**2
        disc = B * B - A * C
        root = np.sqrt(np.maximum(disc, 0))
        with np.errstate(divide="ignore", invalid="ignore"):
            a, b = np.maximum(a, (-B - root) / A), np.minimum(b, (-B + root) / A)
        return [(1.0, a, np.where(disc > 0, b, -1.0))]

    def sdf(self, y):
        a, b = np.hypot(y[..., 0], y[..., 1]) - self.rad, np.abs(y[..., 2]) - self.half
        return np.hypot(np.maximum(a, 0), np.maximum(b, 0)) + np.minimum(np.maximum(a, b), 0)

    @staticmethod
    def point(u, v): return np.array([u, 0.0, v])

    def reduce(self, y):
        r = np.hypot(y[..., 0], y[..., 1])
        return np.clip(r, self.u[0], self.u[-1]), y[..., 2], y[..., 0] / r, y[..., 1] / r


class FacetedDisk(Disk):
    """The disk as flat facets about one spacing long, corners on the true circle."""
    def parts(self, x, e):
        n = int(np.ceil(2 * np.pi * self.rad))
        step = 2 * np.pi / n
        k = np.round(np.arctan2(x[1], x[0]) / step - 0.5) + np.arange(-6, 7)
        ang = (k + 0.5) * step
        normals = np.stack([np.cos(ang), np.sin(ang), 0 * ang], -1)
        a, b = box(x, e, {2: (-self.half, self.half)})
        return [(1.0, *halfspaces(x, e, normals, np.full(len(k), self.rad * np.cos(step / 2)), a, b))]


class Flat2D:
    """Solids that do not change along the third coordinate; the table runs over the first two."""
    @staticmethod
    def point(u, v): return np.array([u, v, 0.0])

    def reduce(self, y): return y[..., 0], y[..., 1], 1.0, 0.0


class Floor(Flat2D):
    u, v = np.linspace(-7, 7, 141), np.linspace(-1, 1, 5)

    def parts(self, x, e): return [(1.0, *box(x, e, {0: (-np.inf, 0.0)}))]

    def sdf(self, y): return y[..., 0]


class Corner(Flat2D):
    u = v = np.linspace(-7, 7, 141)

    def parts(self, x, e):
        return [(1.0, np.zeros(len(e)), np.full(len(e), R)), (-1.0, *box(x, e, {0: (0.0, np.inf), 1: (0.0, np.inf)}))]

    def sdf(self, y):
        a, b = y[..., 0], y[..., 1]
        return np.where((a < 0) & (b < 0), -np.hypot(a, b), np.minimum(a, b))


class Window(Flat2D):
    """Tank wall: first coordinate into the wall from its face, second across the opening from its middle."""
    def __init__(self, open_half, outer_half):
        self.b, self.c = open_half, outer_half
        self.u, self.v = np.linspace(-7, 7, 141), open_half + np.linspace(-7, 7, 141)

    def parts(self, x, e):
        return [(1.0, *box(x, e, {0: (0.0, np.inf), 1: lim})) for lim in ((self.b, self.c), (-self.c, -self.b))]

    def sdf(self, y):
        a, b = -y[..., 0], np.abs(np.abs(y[..., 1]) - (self.b + self.c) / 2) - (self.c - self.b) / 2
        return np.hypot(np.maximum(a, 0), np.maximum(b, 0)) + np.minimum(np.maximum(a, b), 0)


def exact(solid, x, rays):
    """S and G of the true wall at x: closed form along each ray."""
    e, w = rays
    s, g = 0.0, np.zeros(3)
    for sign, a, b in solid.parts(x, e):
        a = np.clip(a, 0, R)
        b = np.clip(b, a, R)
        s += sign * w @ (M_Q(b / H) - M_Q(a / H))
        g -= sign * (w * (N_Q(b / H) - N_Q(a / H))) @ e
    return np.array([s, *g])


def cubic_ramp(d):
    q = 2 * np.clip(d / R, 0, 1)                  # cubic spline over its value at 0, support R
    return np.where(q < 1, 1 - 1.5 * q**2 + 0.75 * q**3, 0.25 * (2 - q) ** 3)


RAMPS = {"density_paper": lambda d: np.clip(1 - np.maximum(d, 0) / R, 0, 1), "density_code": lambda d: np.clip(1 - np.maximum(d, 0) * 5 / R, 0, 1), "volume": cubic_ramp}


def ball(n_r, n_c, n_p):
    e, w = directions(n_c, n_p)
    t, v = leggauss(8)
    edges = np.linspace(0, R, n_r // 8 + 1)
    r, v = np.concatenate([(a + b) / 2 + (b - a) / 2 * t for a, b in zip(edges, edges[1:])]), np.concatenate([(b - a) / 2 * v for a, b in zip(edges, edges[1:])])
    return (r[:, None, None] * e).reshape(-1, 3), np.outer(v * r**2, w).ravel(), np.repeat(W_Q(r / H), len(w))


def ramped(solid, x, quad):
    """Density-map values (both forms) and wall volume at x: the wall starts before the surface and grows to full."""
    y, w, k = quad
    d = solid.sdf(x + y)
    return np.array([(w * k) @ RAMPS["density_paper"](d), (w * k) @ RAMPS["density_code"](d), w @ RAMPS["volume"](d)])


RAYS, REF_RAYS, BALL = (160, 256), (320, 256), (24, 32, 48)


def table_rows(args):
    solid, us, vs = args
    rays, quad = directions(*RAYS), ball(*BALL)
    return np.array([[np.concatenate([exact(solid, solid.point(u, v), rays), ramped(solid, solid.point(u, v), quad)]) for v in vs] for u in us])


class Fields:
    """Converged fields of a solid on a table 0.1 spacings wide, read with cubic splines."""
    def __init__(self, solid, pool):
        chunks = np.array_split(solid.u, 16)
        t = np.concatenate(list(pool.map(table_rows, [(solid, c, solid.v) for c in chunks])))
        self.solid = solid
        self.f = [RectBivariateSpline(solid.u, solid.v, t[..., k]) for k in range(7)]   # S, G (3), density maps (2), volume

    def scalar(self, y, k):
        u, v, _, _ = self.solid.reduce(y)
        return self.f[k].ev(u, v)

    def vector(self, y):
        u, v, c, s = self.solid.reduce(y)
        if isinstance(self.solid, Disk):
            g = self.f[1].ev(u, v)
            return np.stack([g * c, g * s, self.f[3].ev(u, v)], -1)
        return np.stack([self.f[1].ev(u, v), self.f[2].ev(u, v), 0 * u], -1)


# ---- maps ----

NODES = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
                 + [[x, y, z] for x in (-1 / 3, 1 / 3) for y in (-1, 1) for z in (-1, 1)]
                 + [[x, y, z] for x in (-1, 1) for y in (-1 / 3, 1 / 3) for z in (-1, 1)]
                 + [[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1 / 3, 1 / 3)])


def shape(p):
    """Values of the 32 cubic serendipity shape functions at p in [-1, 1]^3 (textbook form)."""
    n = []
    for a in NODES:
        f = 1 + p * a
        third = np.abs(np.abs(a) - 1 / 3) < 1e-9
        if third.any():
            k = int(np.argmax(third))
            o = [m for m in range(3) if m != k]
            n.append(9 / 64 * (1 - p[..., k]**2) * (1 + 9 * p[..., k] * a[k]) * f[..., o[0]] * f[..., o[1]])
        else:
            n.append(1 / 64 * f.prod(-1) * (9 * (p**2).sum(-1) - 19))
    return np.stack(n, -1)


def cubic_map(read, x, cell, phase):
    """Value and gradient of a map with 32-node cells, its grid shifted by phase (fractions of a cell)."""
    c = (np.floor(x / cell - phase) + phase + 0.5) * cell
    p = 2 * (x - c) / cell
    nodes = read(c[..., None, :] + NODES * cell / 2)
    eps = 1e-5
    grad = [((shape(p + eps * np.eye(3)[k]) - shape(p - eps * np.eye(3)[k])) * nodes).sum(-1) / (2 * eps) * 2 / cell for k in range(3)]
    return (shape(p) * nodes).sum(-1), np.stack(grad, -1)


def cubic_exact(fields, x, cell, phase):
    """S and G of the true wall, both stored, in 32-node cells."""
    s, _ = cubic_map(lambda y: fields.scalar(y, 0), x, cell, phase)
    return s, np.stack([cubic_map(lambda y: fields.vector(y)[..., k], x, cell, phase)[0] for k in range(3)], -1)


def references(solid, x, rays):
    """S and G of the true wall at all places, computed once for places that are the same up to a turn or a shift."""
    u, v, c, s = (np.broadcast_to(q, x.shape[:-1]) for q in solid.reduce(x))
    if isinstance(solid, Disk):
        v = np.abs(v)
    key = np.round(np.stack([u, v], -1), 9).reshape(-1, 2)
    uni, back = np.unique(key, axis=0, return_inverse=True)
    t = np.array([exact(solid, solid.point(*p), rays) for p in uni])[back.ravel()].reshape(*x.shape[:-1], 4)
    if isinstance(solid, Disk):
        return np.stack([t[..., 0], t[..., 1] * c, t[..., 1] * s, t[..., 3] * np.sign(x[..., 2])], -1), uni
    return t, uni


def linear_map(fields, x, cell, phase):
    i = np.floor(x / cell - phase)
    f = x / cell - phase - i
    s, g = 0.0, 0.0
    for k in np.ndindex(2, 2, 2):
        k = np.array(k)
        w = np.where(k == 1, f, 1 - f).prod(-1)
        y = (i + k + phase) * cell
        s, g = s + w * fields.scalar(y, 0), g + w[..., None] * fields.vector(y)
    return s, g


# ---- geometry from the case files, places along each surface, and the solver's wall particles ----

def phases(n):
    return np.modf(np.outer(np.arange(1, n + 1), [0.8191725134, 0.6710436067, 0.5497004779]))[0]


def setup(case):
    sc = case["scene"]
    dp = sc["spacing_m"]
    body = {b["label"]: b["shape"] for b in sc["bodies"]}
    cyl, tank, win = body["disk"]["cylinder"], body["collector_tank"]["box"], sc["circulation"]["window"]
    assert win["body"] == "collector_tank" and win["axis_u"] == [0, 1, 0] and win["normal"] == [1, 0, 0] and win["centre_m"][2] == tank["centre_m"][2]
    assert "wall_layers" not in sc["wcsph"] and "h_ratio" not in sc["wcsph"]           # defaults: 3 layers, 1.5
    lay, n = 3, PLACES
    out = {}
    disk = Disk(cyl["radius_m"] / dp, cyl["length_m"] / 2 / dp)
    centre = np.array(cyl["centre_m"]) / dp

    def lattice(lo, hi):
        ax = [np.arange(np.floor(a), np.ceil(b) + 1) + 0.5 for a, b in zip(lo, hi)]
        return np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)

    grid = lattice(centre - [disk.rad, disk.rad, disk.half], centre + [disk.rad, disk.rad, disk.half]) - centre
    depth = -disk.sdf(grid)
    disk_walls = grid[(depth > 0) & (depth < lay)]
    k = np.arange(n)
    ang = 2 * np.pi * (k + 0.5) / n
    er = np.stack([np.cos(ang), np.sin(ang), 0 * ang], -1)
    ez = np.array([0, 0, 1.0])
    cell = phases(n)
    d = D[:, None, None]
    diag = np.where(D > 0, D, D * np.sqrt(2))[:, None, None] / np.sqrt(2)             # steps along both normals of an outer edge
    out["rim"] = (disk, disk_walls, er * (disk.rad + d) + ez * ((k % 4) / 4)[:, None])
    at = np.array([0.040 / dp, 0, 0]) + np.stack([cell[:, 0], cell[:, 1], 0 * k], -1)
    out["side"] = (disk, disk_walls, at + ez * (disk.half + d))
    out["disk edge"] = (disk, disk_walls, er * (disk.rad + diag) + ez * (disk.half + diag))

    floor = lattice([-5, -3, -5], [5, -1, 5])                                          # y is the second lattice axis
    floor = floor[floor[:, 1] < 0][:, [1, 0, 2]]
    floor = floor[floor[:, 0] > -lay]
    out["flat"] = (Floor(), floor, np.stack([0 * k, cell[:, 0], cell[:, 1]], -1) + np.array([1.0, 0, 0]) * d)

    g = lattice([-3, -3, -5], [5, 5, 5])
    g = g[(g[:, :2].min(1) < 0) & (g[:, :2].min(1) > -lay)]
    inner = np.where(D > 0, D, D / np.sqrt(2))[:, None, None]
    out["inner corner"] = (Corner(), g, np.array([0, 0, 1.0]) * cell[:, :1] + np.array([1.0, 1.0, 0]) * inner)

    c = np.array(tank["centre_m"]) / dp
    half = np.array(tank["size_m"]) / 2 / dp
    face, mid, zc = win["centre_m"][0] / dp, win["centre_m"][1] / dp, win["centre_m"][2] / dp
    b, a = win["half_extents_m"][1] / dp, win["half_extents_m"][0] / dp
    g = lattice([face - 1, mid - 6, c[2] - half[2]], [face + 6, mid + 6, c[2] + half[2]])
    depth = (half - np.abs(g - c)).min(1)
    hole = (g[:, 0] - face <= lay + 1) & (np.abs(g[:, 1] - mid) <= a) & (np.abs(g[:, 2] - zc) <= b)
    g = g[(depth > 1e-9) & (depth < lay) & ~hole]
    walls = np.stack([g[:, 0] - face, g[:, 2] - zc, g[:, 1] - mid], -1)
    out["window edge"] = (Window(b, half[2]), walls, np.array([0, b, 0]) + np.array([0, 0, 1.0]) * cell[:, :1] - np.array([1.0, 1.0, 0]) * diag)
    n_disk = int(len(disk_walls))
    return out, disk, n_disk, dp


def particles(walls, x):
    s, g = np.zeros(x.shape[:-1]), np.zeros(x.shape)
    for i in np.ndindex(s.shape):
        r = walls - x[i]
        l = np.sqrt((r * r).sum(1))
        m = l < R
        r, l = r[m], np.maximum(l[m], 1e-12)
        s[i] = W_Q(l / H).sum()
        g[i] = -(W_Q.deriv()(l / H) / H / l) @ r
    return s, g


def normal(solid, x):
    eps = 1e-6                                     # on a line where two faces are equally near: the mean, as a map gives
    g = np.stack([solid.sdf(x + eps * np.eye(3)[k]) - solid.sdf(x - eps * np.eye(3)[k]) for k in range(3)], -1)
    return g / np.maximum(np.linalg.norm(g, axis=-1, keepdims=True), 1e-30)


def one_face(solid, x):
    """Normal of one nearest face, also where two are equally near (the planar form picks one)."""
    return normal(solid, x + np.array([2.1e-4, 1.3e-4, -1.7e-4]))


def surface_check(disk, x, n=0.0125):
    """S and G at x from integrals over the true surface of the disk (divergence theorem), midpoint rule."""
    F = lambda r: -(M_Q(2.0) - M_Q(r / H)) / r**3   # div(y F) = W away from the origin
    s, g = 0.0, np.zeros(3)
    ph = np.arange(-4 / disk.rad, 4 / disk.rad, n / disk.rad) + n / disk.rad / 2
    phi0 = np.arctan2(x[1], x[0])
    nz = int(round(2 * disk.half / n))
    z = (np.arange(nz) + 0.5) * 2 * disk.half / nz - disk.half
    A, Z = np.meshgrid(ph + phi0, z, indexing="ij")
    rr = np.arange(disk.rad - 5 + n / 2, disk.rad, n)
    B, Rr = np.meshgrid(ph + phi0, rr, indexing="ij")
    faces = [(np.stack([disk.rad * np.cos(A), disk.rad * np.sin(A), Z], -1), np.stack([np.cos(A), np.sin(A), 0 * A], -1), n * 2 * disk.half / nz + 0 * A)]
    for sg in (-1, 1):
        faces.append((np.stack([Rr * np.cos(B), Rr * np.sin(B), 0 * B + sg * disk.half], -1), np.stack([0 * B, 0 * B, 0 * B + sg], -1), n / disk.rad * Rr * n))
    for y, nn, da in faces:
        v = y - x
        r = np.linalg.norm(v, axis=-1)
        m = r < R
        s += ((v[m] * nn[m]).sum(-1) * F(r[m]) * da[m]).sum()
        g -= (nn[m] * (W_Q(r[m] / H) * da[m])[:, None]).sum(0)
    return np.array([s + (disk.sdf(x) < 0), *g])


def judge(ref, s, g):
    """Errors of one model at one site over all distances and places."""
    gr = ref[..., 1:]
    es, eg = np.abs(s - ref[..., 0]), np.linalg.norm(g - gr, axis=-1) / G0
    size = np.linalg.norm(gr, axis=-1)
    along = (g * gr).sum(-1) / np.maximum(size, 1e-30)
    side = np.linalg.norm(g - along[..., None] * gr / np.maximum(size, 1e-30)[..., None], axis=-1) / G0
    out, close = D >= 0.5, D <= 0.25
    r = lambda v: float(f"{float(v):.4g}")
    return {"S_worst": r(es[out].max()), "G_worst": r(eg[out].max()), "G_rms": r(np.sqrt((eg[out] ** 2).mean())), "push_share_min": r((along[close] / size[close]).min()),
            "sideways_worst": r(side[out].max()), "S_worst_close": r(es[close].max()), "G_worst_close": r(eg[close].max()),
            "S_error_mean": [r(v) for v in (s - ref[..., 0]).mean(1)], "G_error_worst": [r(v) for v in eg.max(1)], "push_mean": [r(v) for v in along.mean(1) / G0]}


def shifted_flat(quad):
    """Added after the first numbers: can moving the wall back make up for the early start of a density map? Flat wall, no interpolation."""
    d, step = D[D >= 0.5], 0.05
    grid = np.round(np.arange(0.0, 6.001, step), 3)
    t = np.array([ramped(Floor(), np.array([v, 0.0, 0.0]), quad)[:2] for v in grid])
    s0, g0 = flat(d)
    out = {}
    for k, key in enumerate(("density map, paper", "density map, SPlisHSPlasH")):
        best = None
        for j in range(0, 51):
            at = np.round((d + j * step) / step).astype(int)
            v, g = t[at, k], (t[at - 1, k] - t[at + 1, k]) / (2 * step)
            e = (float(np.abs(g - g0).max() / G0), float(np.abs(v - s0).max()), j * step)
            best = e if best is None or e < best else best
        out[key] = {"shift_spacings": round(best[2], 2), "G_worst": float(f"{best[0]:.3g}"), "S_worst": float(f"{best[1]:.3g}")}
    return out


def cost(case):
    """Particles of the case by the solver's placing, and wall area in square metres."""
    sc = case["scene"]
    dp, lay = sc["spacing_m"], 3
    size = np.array(sc["housing"]["size_m"])
    n = np.floor(size / dp * (1 + 1e-9)).astype(int)
    tank = next(b["shape"]["box"] for b in sc["bodies"] if b["label"] == "collector_tank")
    cyl = next(b["shape"]["cylinder"] for b in sc["bodies"] if b["label"] == "disk")
    t = np.array(tank["size_m"])
    area = 2 * (size[0] * size[1] + size[1] * size[2] + size[0] * size[2]) + 2 * (t[0] * t[1] + t[1] * t[2]) + 2 * np.pi * cyl["radius_m"] * (cyl["radius_m"] + cyl["length_m"])
    return {"housing_wall_particles": int((n + 2 * lay).prod() - n.prod()), "wall_area_m2": round(float(area), 4)}


LIMITS = {"S_worst": 0.02, "G_worst": 0.10, "G_rms": 0.05, "push_share_min": 0.5}


def verdict(sites):
    far = all(v[k] <= LIMITS[k] for v in sites.values() for k in ("S_worst", "G_worst", "G_rms"))
    return "unfit" if not far else "fit" if all(v["push_share_min"] >= LIMITS["push_share_min"] for v in sites.values()) else "needs a guard"


def main():
    root, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    result = {"note": "LLM-built, not expert-reviewed. S: kernel sum of the wall, whole kernel = 1. G in units of G0, the gradient at the surface of a flat wall. Lists run over d. See RULES.md",
              "G0_per_spacing": G0, "d_spacings": D.tolist(), "places_per_site": PLACES, "limits": LIMITS, "spacings": {}}
    rays, ref_rays, fine = directions(*RAYS), directions(*REF_RAYS), directions(*(2 * v for v in REF_RAYS))
    quad, big_quad = ball(*BALL), ball(*(2 * v for v in BALL))
    with ProcessPoolExecutor(4) as pool:
        for size in ("4mm", "2mm"):
            case = json.loads((root / f"validation/runs/M1-074/splash/profile_{size}.json").read_text())
            sites, disk, n_disk, dp = setup(case)
            facets = FacetedDisk(disk.rad, disk.half)
            fields, conv, models = {}, {"doubling_S": 0.0, "doubling_G": 0.0, "table_S": 0.0, "table_G": 0.0, "surface_integral_S": 0.0, "surface_integral_G": 0.0, "flat_formula_S": 0.0, "flat_formula_G": 0.0,
                                        "density_map_nodes_S": 0.0, "volume_nodes_share": 0.0}, {}
            top = lambda k, v: conv.__setitem__(k, max(conv[k], float(v)))
            for name in SITES:
                solid, walls, x = sites[name]
                if id(solid) not in fields:
                    fields[id(solid)] = Fields(solid, pool)
                f = fields[id(solid)]
                full, uni = references(solid, x, ref_rays)
                ref = full[:, 0]
                for p in (solid.point(*q) for q in uni):
                    r1, r2, f0 = exact(solid, p, ref_rays), exact(solid, p, fine), np.concatenate([[f.scalar(p, 0)], f.vector(p)])
                    top("doubling_S", abs(r1[0] - r2[0])), top("doubling_G", np.linalg.norm(r1[1:] - r2[1:]) / G0)
                    top("table_S", abs(f0[0] - r2[0])), top("table_G", np.linalg.norm(f0[1:] - r2[1:]) / G0)
                    m1, m2 = ramped(solid, p, quad), ramped(solid, p, big_quad)
                    top("density_map_nodes_S", np.abs(m1[:2] - m2[:2]).max()), top("volume_nodes_share", abs(m1[2] - m2[2]) / (4 / 3 * np.pi * R**3))
                for i in range(len(D)):
                    if name in ("flat", "side"):
                        s, g = flat(D[i])
                        top("flat_formula_S", abs(ref[i, 0] - s)), top("flat_formula_G", abs(np.linalg.norm(ref[i, 1:]) - g) / G0)
                    if name in ("rim", "disk edge") and D[i] != 0:
                        c = surface_check(disk, x[i, 0])
                        top("surface_integral_S", abs(c[0] - ref[i, 0])), top("surface_integral_G", np.linalg.norm(c[1:] - ref[i, 1:]) / G0)
                cell, dist = phases(PLACES), np.broadcast_to(D[:, None], x.shape[:-1])
                add = lambda key, s, g: models.setdefault(key, {}).__setitem__(name, judge(full, s, g))
                add("wall particles", *particles(walls, x))
                if name in ("rim", "disk edge"):
                    v = np.array([[exact(facets, p, rays) for p in row[:24]] for row in x])
                    t = dict(judge(full[:, :24], v[..., 0], v[..., 1:]))
                    models.setdefault("semi-analytic, flat facets", {})[name] = t
                else:
                    add("semi-analytic, flat facets", full[..., 0], full[..., 1:])
                s, g = flat(dist)
                add("flat-wall formula", s, -g[..., None] * one_face(solid, x))
                for key, k, gone in (("density map, paper", 4, -9.0), ("density map, SPlisHSPlasH", 5, 0.05)):
                    for tag, width in (("", 2.0), (", cells 1", 1.0), (", cells 3", 3.0)):
                        s, g = cubic_map(lambda y: f.scalar(y, k), x, width, cell)
                        on = dist > gone                       # SPlisHSPlasH: nothing at or below a tenth of a particle radius
                        add(key + tag, np.where(on, s, 0), np.where(on[..., None], g, 0))
                for tag, width in (("", 0.5), (", nodes 0.25", 0.25), (", nodes 1", 1.0)):
                    add("exact-wall map" + tag, *linear_map(f, x, width, cell))
                for tag, width in ((", cubic cells 1", 1.0), (", cubic cells 2", 2.0)):
                    add("exact-wall map" + tag, *cubic_exact(f, x, width, cell))
                nrm = normal(solid, x)
                for tag, width in (("", 2.0), (", cells 1", 1.0), (", cells 3", 3.0)):
                    vol, _ = cubic_map(lambda y: f.scalar(y, 6), x, width, cell)
                    r = np.abs(dist)
                    slope = np.where(r < R, W_Q.deriv()(np.minimum(r, R) / H) / H, 0.0) * vol * np.sign(dist)
                    add("volume map, paper" + tag, np.where(r < R, W_Q(np.minimum(r, R) / H), 0) * vol, slope[..., None] * nrm)
                    r = np.maximum(dist + 0.25, 1.0)           # particle radius = half a spacing
                    on = (dist > 0) & (r < R)
                    q = np.minimum(r, R) / H
                    add("volume map, SPlisHSPlasH" + tag, np.where(on, W_Q(q) * vol, 0), np.where(on, W_Q.deriv()(q) / H * vol, 0)[..., None] * nrm)
                result["spacings"].setdefault(size, {}).setdefault("reference", {})[name] = {"S": [round(float(v), 5) for v in ref[:, 0]], "G_over_G0": [round(float(v), 5) for v in np.linalg.norm(ref[:, 1:], axis=1) / G0]}
            result["spacings"][size] |= {"spacing_m": dp, "disk_wall_particles": n_disk, **cost(case), "convergence": {k: float(f"{v:.2g}") for k, v in conv.items()},
                                         "models": {k: {"verdict": verdict(v), "sites": v if not any(t in k for t in (" cells ", " nodes ")) else
                                                        {n: {a: b for a, b in q.items() if not isinstance(b, list)} for n, q in v.items()}} for k, v in models.items()}}
            print(size, json.dumps(result["spacings"][size]["convergence"]), flush=True)
            for k, v in models.items():
                print(f"{k:38s} {verdict(v):14s}", " ".join(f"{n[:6]}:{q['S_worst']:.3f}/{q['G_worst']:.3f}/{q['G_rms']:.3f}/{q['push_share_min']:.2f}" for n, q in v.items()), flush=True)
    result["added_after_the_first_numbers"] = {"flat_wall_moved_back": shifted_flat(big_quad)}
    print(json.dumps(result["added_after_the_first_numbers"]))
    both = result["spacings"]
    result["verdict"] = {k: max((both[s]["models"][k]["verdict"] for s in both), key=["fit", "needs a guard", "unfit"].index) for k in both["4mm"]["models"]}
    out.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
