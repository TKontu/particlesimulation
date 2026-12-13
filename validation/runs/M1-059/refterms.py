"""Host program of M1-059 (LLM-built): the pair terms of SPHinXsys (S) and of our solver, written from their formulas in our notation,
on any particle set, and a small time stepper for each. No source text of S is copied; file and line of each formula: docs/research/scheme-term-map.md.

e points from particle i to its neighbour j, dW <= 0, n is the wall normal into the liquid."""
import itertools
from dataclasses import dataclass, field, replace

import numpy as np
from scipy.spatial import cKDTree


def w(r, h):
    q = r / h
    return np.where(q < 2, 21 / (16 * np.pi * h**3) * (1 - q / 2) ** 4 * (2 * q + 1), 0.0)


def dw(r, h):
    q = r / h
    return np.where(q < 2, 21 / (16 * np.pi * h**4) * -5 * q * (1 - q / 2) ** 3, 0.0)


def lattice_sum(hr):
    """kernel sum of the full cubic lattice, itself included, times dp^3 (dp = 1)"""
    m = int(2 * hr) + 1
    g = np.array(list(itertools.product(range(-m, m + 1), repeat=3)), float)
    return w(np.linalg.norm(g, axis=1), hr).sum()


@dataclass
class Setup:
    x: np.ndarray           # liquid positions
    u: np.ndarray           # liquid velocities
    rho: np.ndarray
    xw: np.ndarray          # wall positions
    n: np.ndarray           # wall normals
    uw: np.ndarray          # wall velocities
    dp: float
    c: float
    rho0: float
    g: np.ndarray = field(default_factory=lambda: np.zeros(3))
    mu: float = 0.0
    period: np.ndarray = field(default_factory=lambda: np.zeros(3))  # 0 = not periodic

    def copy(self):
        return replace(self, x=self.x.copy(), u=self.u.copy(), rho=self.rho.copy())


class Pairs:
    """Directed pairs, liquid i to any j, within 2h."""

    def __init__(self, s, h):
        y = np.vstack([s.x, s.xw]) if len(s.xw) else s.x
        idx = np.arange(len(y))
        for d in range(3):
            if s.period[d] > 0:
                sh = np.zeros(3)
                sh[d] = s.period[d]
                y, idx = np.vstack([y, y + sh, y - sh]), np.tile(idx, 3)
        m = cKDTree(s.x).sparse_distance_matrix(cKDTree(y), 2 * h, output_type="ndarray")
        m = m[m["v"] > 1e-12 * h]
        m = m[np.lexsort((m["j"], m["i"]))]
        self.i, self.j, self.r, self.nf = m["i"], idx[m["j"]], m["v"], len(s.x)
        self.d = y[m["j"]] - s.x[self.i]
        self.e = self.d / self.r[:, None]
        self.W, self.dW = w(self.r, h), dw(self.r, h)
        self.wall = self.j >= self.nf
        self.k = self.j[self.wall] - self.nf  # wall index of the wall pairs

    def sum(self, v):
        if v.ndim == 1:
            return np.bincount(self.i, v, self.nf)
        return np.column_stack([np.bincount(self.i, v[:, k], self.nf) for k in range(3)])


def dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def ours(s, q, limiter=False, wall_vdens=False, near=0.0, normal_rule=False, floor=False):
    """Terms of kernels/wcsph.cu: pressure, dissipation, viscosity [m/s2]; density rate of the velocities and of the pressure jump [kg/m3/s].
    near [m]: the rule of M1-055, normal_rule: the rule of M1-056 (both on branches, not in the solver used here). Also the force on the wall [N]."""
    vol, b = s.dp**3, q.wall
    m = s.rho0 * vol
    i, j, e = q.i, np.where(b, 0, q.j), q.e
    ri = s.rho[i]
    rj = np.where(b, ri, s.rho[j])
    p = s.c**2 * (s.rho - s.rho0)
    pi = p[i]
    gd = q.d @ s.g
    pj = np.where(b, pi + ri * gd, p[j])
    if floor:
        pj = np.where(b, np.maximum(pj, 0), pj)
    vj = np.where(b, vol, m / rj)
    ui = s.u[i]
    uj = s.u[j].copy()
    uj[b] = 2 * s.uw[q.k] - ui[b]
    ul, ur = dot(ui, e), dot(uj, e)
    urd = ur.copy()
    if wall_vdens:
        vw = dot(s.uw[q.k], e[b])
        urd[b] = np.where((q.r[b] < near) & (ul[b] > vw), ur[b], vw)
    du = ul - ur
    if normal_rule:
        n = s.n[q.k]
        du[b] = dot(ui[b] - uj[b], n) * dot(n, e[b])
    beta = np.minimum(3 * np.maximum(du, 0) / s.c, 1) if limiter else 1.0
    rb = (ri + rj) / 2
    a = 2 * vj * q.dW / ri
    out = {"pressure": (a * (rj * pi + ri * pj) / (ri + rj))[:, None] * e,
           "dissipation": (a * beta * rb * s.c * du / 2)[:, None] * e,
           "viscosity": (a * s.mu / q.r)[:, None] * (ui - uj)}
    r = {k: q.sum(v) for k, v in out.items()}
    r["wall_force"] = -m * sum(v[b].sum(0) for v in out.values())
    r["drho_velocity"] = q.sum(ri * vj * (ul - urd) * -q.dW)
    r["drho_jump"] = q.sum(ri * vj * ((pi - pj) + rb * gd) / (rb * s.c) * q.dW)
    r["acc"], r["drho"] = r["pressure"] + r["dissipation"] + r["viscosity"] + s.g, r["drho_velocity"] + r["drho_jump"]
    return r


def sphinxsys(s, q, flip=False):
    """Terms of SPHinXsys: first half (pressure, density jump), second half (dissipation, density rate), viscosity. Volumes stay dp^3, as at a free surface.
    flip: the limiter with the other sign of the speed jump (the one of its InterfaceState function, and of the paper)."""
    vol, b, e, i = s.dp**3, q.wall, q.e, q.i
    j = np.where(b, 0, q.j)
    p = s.c**2 * (s.rho - s.rho0)
    pi, ui = p[i], s.u[i]
    pj = p[j].copy()
    pj[b] = pi[b] + s.rho[i][b] * q.r[b] * np.maximum(0, e[b] @ s.g)
    f = vol * q.dW / s.rho0
    uj = s.u[j].copy()
    uj[b] = 2 * s.uw[q.k] - ui[b]
    apart = -dot(ui - uj, e)                  # > 0: the pair separates
    axis = -e.copy()                          # from j to i
    nn = s.n[q.k]
    nn = np.sign(dot(nn, axis[b]))[:, None] * nn
    axis[b] = nn
    jump = apart.copy()
    jump[b] = 2 * dot(ui[b] - s.uw[q.k], nn)
    lim = np.minimum(3 * np.maximum(-jump if flip else jump, 0) / s.c, 1)
    out = {"pressure": ((pi + pj) * f)[:, None] * e,
           "dissipation": (s.rho0 * s.c * jump * lim * f)[:, None] * axis,
           "viscosity": (2 * s.mu * f / q.r)[:, None] * (ui - uj)}
    r = {k: q.sum(v) for k, v in out.items()}
    r["wall_force"] = -s.rho0 * vol * sum(v[b].sum(0) for v in out.values())
    r["drho_velocity"] = q.sum(s.rho[i] * vol * apart * q.dW)
    r["drho_jump"] = q.sum(s.rho[i] * vol * (pi - pj) / (s.rho0 * s.c) * q.dW)
    r["acc"], r["drho"] = r["pressure"] + r["dissipation"] + r["viscosity"] + s.g, r["drho_velocity"] + r["drho_jump"]
    return r


def density_sum(s, q, h):
    """S: density from the positions, walls included, over the full lattice value"""
    return s.rho0 * (w(0.0, h) + q.sum(q.W)) * s.dp**3 / lattice_sum(h / s.dp)


def run_ours(s, end, sample, reset_every=0, hr=1.5, **opt):
    """our stepper: both rates from the old state; optional reset max(sum, rho0) every so many steps"""
    h, s, t, k = hr * s.dp, s.copy(), 0.0, 0
    dt = 0.25 * h / (1.1 * s.c)
    while True:
        q = Pairs(s, h)
        if reset_every and k % reset_every == 0:
            s.rho = np.maximum(density_sum(s, q, h), s.rho0)
        r = ours(s, q, **opt)
        sample(t, s, r)
        if t >= end:
            return s
        s.u += dt * r["acc"]
        s.rho += dt * r["drho"]
        s.x += dt * s.u
        t, k = t + dt, k + 1


def run_sphinxsys(s, end, sample, reset=True, hr=1.3, u_ref=None, flip=False):
    """S: density reset and neighbour list once per advection step; inside it density, position, velocity, position, density in half steps"""
    h, s, t = hr * s.dp, s.copy(), 0.0
    u_ref = u_ref or s.c / 10
    acc, dr, dt = np.tile(s.g, (len(s.x), 1)).astype(float), np.zeros(len(s.x)), 0.0
    diss = np.zeros_like(s.x)
    while True:
        q = Pairs(s, h)
        a2 = 4 * h * np.linalg.norm(acc, axis=1)
        big = 0.25 * h / max(np.sqrt(np.maximum(dot(s.u, s.u), a2).max()), u_ref)
        if reset:
            s.rho = np.maximum(density_sum(s, q, h), s.rho0)
        visc = sphinxsys(s, q)["viscosity"]
        rel = 0.0
        while rel < big:
            s.rho += dr * dt / 2
            s.x += s.u * dt / 2
            a = sphinxsys(s, q, flip)
            acc = a["pressure"] + diss + visc + s.g
            s.u += acc * dt
            s.x += s.u * dt / 2
            b = sphinxsys(s, q, flip)
            diss, dr = b["dissipation"], b["drho_velocity"] + a["drho_jump"]
            s.rho += dr * dt / 2
            sample(t, s, {**b, "pressure": a["pressure"], "acc": acc, "wall_force": a["wall_force"]})
            if t >= end:
                return s
            dt = 0.6 * h / (s.c + np.linalg.norm(s.u, axis=1).max())
            rel += dt
            t += dt
