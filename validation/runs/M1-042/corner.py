"""M1-042: what the particles in a wet corner push on the wall, against the pressure they carry (LLM-built). Definitions as in RULES.md.

Coordinates: d = distance from the side wall into the fluid, y = height above the floor, z periodic. The same code serves the right corner (sensor 1) and, for a
check, the left one. Pair formulas as in ../M1-041/state.py (copied from kernels/wcsph.cu), with gravity in the wall pressure added. Forces are per slab depth area."""
import sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "M1-041"))
from state import kernel, dkernel, density2, clip, read_state  # noqa: E402,F401

LX, RHO, C0, MU, G = 1.61, 997.0, 50.0, 0.00089, 9.81
DP, H, LAYERS, NZ = 0.005, 0.0075, 3, 10
LZ, MASS = NZ * DP, RHO * DP ** 3
RD, RY = 0.1, 0.08                                         # region kept: d < RD, y < RY
DEPTH, HEIGHTS = 0.010, (0.005, 0.010, 0.015)              # boxes at the wall
CONTROL = ((0.040, 0.010), (0.040, 0.040))                 # boxes of the momentum balance (length, height)
BAND = 0.010                                               # band over which a momentum flux through a face is averaged


def walls():
    d, y, z = (np.arange(-LAYERS, int(RD / DP)) + 0.5) * DP, (np.arange(-LAYERS, int(RY / DP)) + 0.5) * DP, (np.arange(NZ) + 0.5) * DP
    w = np.stack(np.meshgrid(d, y, z, indexing="ij"), -1).reshape(-1, 3)
    return w[(w[:, 0] < 0) | (w[:, 1] < 0)]


def within(v, lo, hi):
    """1 inside lo..hi, 1/2 on an edge (a pair through the corner line counts half for each wall), 0 outside."""
    return 0.5 * ((v > lo + 1e-9).astype(float) + (v > lo - 1e-9)) * 0.5 * ((v < hi - 1e-9).astype(float) + (v < hi + 1e-9))


class Corner:
    def __init__(s, x, v, rho, left=False, gravity=G):
        pos, vel = x.copy(), v.copy()
        if left: pass
        else: pos[:, 0], vel[:, 0] = LX - x[:, 0], -v[:, 0]
        k = (pos[:, 0] < RD) & (pos[:, 1] < RY)
        s.ids, s.nf, s.g = np.flatnonzero(k), int(k.sum()), gravity
        w = walls()
        s.x = np.vstack([pos[k], w]); s.x[:, 2] %= LZ
        s.v, s.rho = vel[k], rho[k]
        s.p = C0 ** 2 * (s.rho - RHO)
        s.vol = np.r_[MASS / s.rho, np.full(len(w), DP ** 3)]
        q = cKDTree(s.x + [1, 1, 0], boxsize=[0, 0, LZ]).query_pairs(2 * H, output_type="ndarray")
        q.sort(axis=1)
        q = q[q[:, 0] < s.nf]                              # i fluid, j fluid or wall
        s.i, s.j = q[:, 0], q[:, 1]
        s.wall = s.j >= s.nf
        e = s.x[s.j] - s.x[s.i]
        e[:, 2] -= LZ * np.rint(e[:, 2] / LZ)
        s.r = np.linalg.norm(e, axis=1)
        s.e = e / s.r[:, None]
        jf = np.where(s.wall, 0, s.j)
        vj = np.where(s.wall[:, None], -s.v[s.i], s.v[jf])
        ri, rj = s.rho[s.i], np.where(s.wall, s.rho[s.i], s.rho[jf])
        pj = np.where(s.wall, s.p[s.i] - ri * gravity * e[:, 1], s.p[jf])   # gravity points down
        du = np.einsum("ij,ij->i", s.v[s.i] - vj, s.e)
        c = 2 * s.vol[s.i] * s.vol[s.j] * -dkernel(s.r, H)                  # force = c p*, pushing apart
        s.fp = c * (rj * np.maximum(s.p[s.i], 0) + ri * np.maximum(pj, 0)) / (ri + rj)
        s.fd = c * 0.5 * np.minimum(3 * np.maximum(du, 0) / C0, 1) * 0.5 * (ri + rj) * C0 * du
        s.fv = -(c * MU / s.r)[:, None] * (s.v[s.i] - vj)                   # on i
        s.P, s.Q = s.x[s.i, :2], s.x[s.j, :2]

    def on_i(s): return -(s.fp + s.fd)[:, None] * s.e + s.fv

    def acceleration(s):
        """In (d, y, z). Valid 2h inside the region."""
        f, n, ff = s.on_i(), len(s.x), ~s.wall
        a = np.stack([np.bincount(s.i, f[:, c], n) - np.bincount(s.j[ff], f[ff, c], n) for c in range(3)], 1)[: s.nf] / MASS
        a[:, 1] -= s.g
        return a

    def face(s, axis, at, lo, hi):
        """Signed share of each pair crossing the face {x_axis = at, lo < other < hi}: +1 if i is on the side of larger x_axis."""
        a, b, o = s.P[:, axis] - at, s.Q[:, axis] - at, 1 - axis
        k = np.flatnonzero((a > 0) != (b > 0))
        t = a[k] / (a[k] - b[k])
        w = np.zeros(len(a))
        w[k] = np.where(a[k] > 0, 1, -1) * within(s.P[k, o] + t * (s.Q[k, o] - s.P[k, o]), lo, hi)
        return w

    def patch(s, height):
        """Force per area on the side wall (d = 0) between the floor and height: pressure, dissipation, viscous part. Both edges are blurred over half a spacing up
        and down (mean of 5 x 5 edges), so that a particle row on an edge, or the diagonal pairs through the corner line, do not switch in or out as a whole."""
        o = DP * np.array([-0.4, -0.2, 0, 0.2, 0.4])
        w = np.mean([s.face(0, 0.0, a, b) for a in o for b in height + o], 0) / (height * LZ)
        return (w * s.fp * -s.e[:, 0]).sum(), (w * s.fd * -s.e[:, 0]).sum(), -(w * s.fv[:, 0]).sum()

    def box(s, height, depth=DEPTH):
        """Means over the box 0 < d < depth, 0 < y < height."""
        m = (s.x[: s.nf, 0] < depth) & (s.x[: s.nf, 1] < height) & (s.x[: s.nf, 0] >= 0) & (s.x[: s.nf, 1] >= 0)
        f = clip(s.P, s.Q, (0.0, 0.0), (depth, height)) * s.r / (depth * height * LZ)
        q = DP / 4
        pts = np.stack(np.meshgrid((np.arange(round(depth / q)) + 0.5) * q, (np.arange(round(height / q)) + 0.5) * q, indexing="ij"), -1).reshape(-1, 2)
        den = density2(cKDTree(s.x[:, :2]), s.x[:, :2], s.vol / LZ, pts, H)
        return {"n": int(m.sum()), "reading": s.p[m].mean() if m.any() else 0.0, "push": (s.fp * f * s.e[:, 0] ** 2).sum(), "push_yy": (s.fp * f * s.e[:, 1] ** 2).sum(),
                "dissipation": (s.fd * f * s.e[:, 0] ** 2).sum(), "density": den.mean(), "empty": float((den < 0.5).mean())}

    def control(s, length, height):
        """Momentum in d of the box 0 < d < length, 0 < y < height: content and forces on it, per area of the wall patch. wall + far + top + floor = sum of m a."""
        f = s.on_i()[:, 0]
        x, v, A = s.x[: s.nf], s.v, height * LZ
        m = (x[:, 0] > 0) & (x[:, 0] < length) & (x[:, 1] > 0) & (x[:, 1] < height)
        far = (np.abs(x[:, 0] - length) < BAND / 2) & (x[:, 1] > 0) & (x[:, 1] < height)
        top = (np.abs(x[:, 1] - height) < BAND / 2) & (x[:, 0] > 0) & (x[:, 0] < length)
        return {"momentum": MASS * v[m, 0].sum() / A, "wall": (f * s.face(0, 0.0, 0.0, height)).sum() / A, "far": -(f * s.face(0, length, 0.0, height)).sum() / A,
                "floor": (f * s.face(1, 0.0, 0.0, length)).sum() / A, "top": -(f * s.face(1, height, 0.0, length)).sum() / A,
                "flux_far": -MASS * (v[far, 0] ** 2).sum() / BAND / A, "flux_top": -MASS * (v[top, 0] * v[top, 1]).sum() / BAND / A,
                "sum_ma": MASS * s.acceleration()[m, 0].sum() / A}


def lattice(pressure, stretch=1.0, vel=None, gravity=G):
    """Regular particles filling the corner, pressure(y). stretch > 1: spacing along d larger than the density says."""
    d, y, z = (np.arange(int(0.12 / DP / stretch)) + 0.5) * DP * stretch, (np.arange(20) + 0.5) * DP, (np.arange(NZ) + 0.5) * DP
    x = np.stack(np.meshgrid(d, y, z, indexing="ij"), -1).reshape(-1, 3)
    return Corner(x, np.zeros_like(x) if vel is None else vel(x), RHO + pressure(x[:, 1]) / C0 ** 2, left=True, gravity=gravity)


def constants():
    """Push of a full lattice at pressure 1 over 1, per box and patch: every push is divided by it."""
    s = lattice(lambda y: 0 * y + 1.0, gravity=0.0)
    return {h: (s.box(h)["push"], s.patch(h)[0]) for h in HEIGHTS}
