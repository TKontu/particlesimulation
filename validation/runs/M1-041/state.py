"""M1-041: what the particles near the wall push, against the pressure they carry (LLM-built). Definitions as in RULES.md.

Pair formulas copied from kernels/wcsph.cu for these cases (pair walls, wall pressure and force pressures cut at 0, limiter on, Morris viscosity,
walls at rest). Box quantities are per region of the fluid within 10 mm of the jet axis: bins 0-7 = one spacing each from the wall, far = 40-60 mm."""
import numpy as np
from scipy.spatial import cKDTree

LX, AXIS, RHO, C0, MU, HALF = 1.61, 2.4, 997.0, 50.0, 0.00089, 0.01


def bins(dp): return [(str(k), k * dp, (k + 1) * dp) for k in range(8)] + [("far", 0.04, 0.06)]


def alpha(h): return 21 / (16 * np.pi * h ** 3)


def kernel(r, h):
    q = np.minimum(r / h, 2.0)
    return alpha(h) * (1 - q / 2) ** 4 * (2 * q + 1)


def dkernel(r, h):
    q = np.minimum(r / h, 2.0)
    return -5 * alpha(h) / h * q * (1 - q / 2) ** 3


def wall_lattice(dp, layers, reach, zs):
    """Wall particles beside the jet axis (the end wall x > LX), at heights zs."""
    n = int(round(reach / dp))
    x, y = LX + (np.arange(layers) + 0.5) * dp, AXIS + (np.arange(-n, n) + 0.5) * dp
    return np.stack(np.meshgrid(x, y, zs, indexing="ij"), -1).reshape(-1, 3)


def points(dp):
    """Sampling points per bin: cell midpoints at a quarter spacing, so that a full lattice averages to 1."""
    m = int(round(2 * HALF / dp * 4))
    y = AXIS - HALF + (np.arange(m) + 0.5) * dp / 4
    out = {}
    for n, a, b in bins(dp):
        d = a + (np.arange(int(round((b - a) / dp * 4))) + 0.5) * dp / 4
        out[n] = np.stack(np.meshgrid(LX - d, y, indexing="ij"), -1).reshape(-1, 2)
    return out


def clip(p, q, lo, hi):
    """Share of each segment p -> q (m, 2) inside the box lo..hi (x, y)."""
    t0, t1 = np.zeros(len(p)), np.ones(len(p))
    for k in range(2):
        d = q[:, k] - p[:, k]
        with np.errstate(divide="ignore", invalid="ignore"): a, b = (lo[k] - p[:, k]) / d, (hi[k] - p[:, k]) / d
        flat = np.abs(d) < 1e-14
        inside = (p[:, k] >= lo[k]) & (p[:, k] <= hi[k])
        t0 = np.maximum(t0, np.where(flat, np.where(inside, 0, 2), np.minimum(a, b)))
        t1 = np.minimum(t1, np.where(flat, 1, np.maximum(a, b)))
    return np.maximum(t1 - t0, 0)


class State:
    def __init__(s, x, v, rho, dp, h, layers, nz, shepard=False):
        s.dp, s.h, s.lz = dp, h, nz * dp
        k = (x[:, 0] > LX - 0.1) & (np.abs(x[:, 1] - AXIS) < 0.07)
        s.ids, s.nf = np.flatnonzero(k), int(k.sum())
        w = wall_lattice(dp, layers, 0.07, (np.arange(nz) + 0.5) * dp)
        s.x = np.vstack([x[k], w])
        s.x[:, 2] %= s.lz
        s.v, s.rho = v[k], rho[k]
        s.p = C0 ** 2 * (s.rho - RHO)
        s.vol = np.r_[RHO * dp ** 3 / s.rho, np.full(len(w), dp ** 3)]
        tree = cKDTree(s.x - [LX - 1, AXIS - 1, 0], boxsize=[0, 0, s.lz])
        q = tree.query_pairs(2 * h, output_type="ndarray")
        q.sort(axis=1)
        q = q[q[:, 0] < s.nf]                      # i fluid, j fluid or wall
        s.i, s.j = q[:, 0], q[:, 1]
        s.wall = s.j >= s.nf
        d = s.x[s.j] - s.x[s.i]
        d[:, 2] -= s.lz * np.rint(d[:, 2] / s.lz)
        s.r = np.linalg.norm(d, axis=1)
        s.d, s.e = d, d / s.r[:, None]
        jf = np.where(s.wall, 0, s.j)
        if shepard:                                # one ghost velocity per wall particle
            W, n = kernel(s.r, h)[s.wall], len(s.x)
            sw = np.bincount(s.j[s.wall], W, n)
            g = -np.stack([np.bincount(s.j[s.wall], W * s.v[s.i[s.wall], c], n) for c in range(3)], 1) / np.maximum(sw, 1e-300)[:, None]
            s.vj = np.where(s.wall[:, None], g[s.j], s.v[jf])
        else: s.vj = np.where(s.wall[:, None], -s.v[s.i], s.v[jf])
        ri, rj = s.rho[s.i], np.where(s.wall, s.rho[s.i], s.rho[jf])
        pi = np.maximum(s.p[s.i], 0)
        pj = np.where(s.wall, pi, np.maximum(s.p[jf], 0))
        du = np.einsum("ij,ij->i", s.v[s.i] - s.vj, s.e)
        c = 2 * s.vol[s.i] * s.vol[s.j] * -dkernel(s.r, h)            # force = c p*, pushing apart
        s.fp = c * (rj * pi + ri * pj) / (ri + rj)
        s.fd = c * 0.5 * np.minimum(3 * np.maximum(du, 0) / C0, 1) * 0.5 * (ri + rj) * C0 * du

    def acceleration(s):
        """Acceleration of each fluid particle of the region from the same pairs, viscosity added. Only valid 2h inside the region."""
        f = -(s.fp + s.fd)[:, None] * s.e - 2 * MU * (s.vol[s.i] * s.vol[s.j] * -dkernel(s.r, s.h) / s.r)[:, None] * (s.v[s.i] - s.vj)
        n, ff = len(s.x), ~s.wall
        a = np.stack([np.bincount(s.i, f[:, c], n) - np.bincount(s.j[ff], f[ff, c], n) for c in range(3)], 1)[: s.nf]
        return a / (RHO * s.dp ** 3)

    def measure(s):
        """-> {bin: n, p, u2, push, dissipation, density}, wall strip push. push and dissipation: x stress of the pair forces, volume mean over the box."""
        out, dist, strip = {}, LX - s.x[: s.nf, 0], np.abs(s.x[: s.nf, 1] - AXIS) < HALF
        near = cKDTree(s.x[:, :2])
        P, Q = s.x[s.i, :2], s.x[s.j, :2]
        for n, a, b in bins(s.dp):
            m = strip & (dist >= a) & (dist < b)
            f = clip(P, Q, (LX - b, AXIS - HALF), (LX - a, AXIS + HALF)) * s.r * s.e[:, 0] ** 2 / ((b - a) * 2 * HALF * s.lz)
            out[n] = {"n": int(m.sum()), "p": s.p[m].mean() if m.any() else np.nan, "u2": (s.v[m] ** 2).sum(1).mean() if m.any() else np.nan,
                      "push": (s.fp * f).sum(), "dissipation": (s.fd * f).sum(), "density": density2(near, s.x[:, :2], s.vol / s.lz, points(s.dp)[n], s.h).mean()}
        t = (LX - P[:, 0]) / np.where(s.wall, Q[:, 0] - P[:, 0], 1)
        y = P[:, 1] + t * (Q[:, 1] - P[:, 1])
        k = s.wall & (np.abs(y - AXIS) < HALF)
        return out, {n: (f[k] * s.e[k, 0]).sum() / (2 * HALF * s.lz) for n, f in (("wall_push", s.fp), ("wall_dissipation", s.fd))}


_T = {}
def density2(tree, xy, weight, pts, h):
    """Kernel sum of volumes over their carried volume, with the kernel integrated along z: 1 where the particles fill the space as their density says."""
    if h not in _T:
        z = (np.arange(400) + 0.5) / 400 * 2 * h
        R = np.linspace(0, 2 * h, 2001)
        _T[h] = (R, np.array([2 * kernel(np.hypot(r, z), h).sum() * (z[1] - z[0]) for r in R]))
    R, T = _T[h]
    return np.array([(np.interp(np.hypot(*(xy[k] - p).T), R, T) * weight[k]).sum() for p, k in ((p, np.asarray(tree.query_ball_point(p, 2 * h), int)) for p in pts)])


def slice_density(a, dp, h, layers):
    """The density part alone from a frame (x, y, speed, p of the fluid with z < dp): the slab is taken as uniform along z, so each particle stands for
    a line of particles one spacing apart. -> {bin: density}"""
    k = (a[:, 0] > LX - 0.1) & (np.abs(a[:, 1] - AXIS) < 0.07)
    w = wall_lattice(dp, layers, 0.07, [0.0])[:, :2]
    xy = np.vstack([a[k, :2], w])
    weight = np.r_[RHO * dp ** 2 / (RHO + a[k, 3] / C0 ** 2), np.full(len(w), dp ** 2)]
    t = cKDTree(xy)
    return {n: float(density2(t, xy, weight, p, h).mean()) for n, p in points(dp).items()}


def read_state(f):
    b = np.fromfile(f, "<f8")
    n, t, dt = int(b[0]), b[1], b[2]
    s = b[3: 3 + 7 * n].reshape(n, 7)
    return s[:, :3], s[:, 3:6], s[:, 6], b[3 + 7 * n:].reshape(n, 3), t, dt
