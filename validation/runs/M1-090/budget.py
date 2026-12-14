#!/usr/bin/env python3
"""The direct budget of the gap between carried density and spacing: budget.py WALLS.bin OUT.json pairs RUN_DIR ... | states RUN_DIR:FROM_S:TO_S:SHIFTING:DIFFUSION ... LLM-built. Host only, f64, 4 threads.

For each particle G = ln(carried density / rest) - ln(S), S = kernel sum over its value on the rest lattice. Over one step, from the states before and after it
(pair_*.bin) and without any run, dG/dt is split into what each term of the step did; the sum is compared with what the device did. Percent per second; plus = the oil ends up thinner than the solver thinks.
  shift      particles moved by the shifting, density not told
  finite     the straight step over dt against the first-order rate the density uses (time-step error)
  diffusion  density diffusion (delta 0.1)
  pressure   the pressure part of the Riemann velocity (the other density dissipation)
  ghost      no-slip wall velocity instead of the true one in the density rate (only beside walls)
  form       the density rate divides by rest volume, not by the present kernel sum
  rest       what is left against the device (f32 and rounding)"""
import os
os.environ.setdefault("NUMBA_NUM_THREADS", "4")
import json, math, pathlib, sys
import numba as nb
import numpy as np
from scipy.spatial import cKDTree
import drift as D

DP, H, RHO0, C0, G = D.DP, 1.5 * D.DP, D.RHO0, D.C0, -9.81
ALPHA, V0, M, DELTA = 21 / (16 * math.pi * H**3), D.DP**3, D.RHO0 * D.DP**3, 0.1
LAT = D.F.lattice() * ALPHA * V0
DT = 6.818181818181818e-06
TERMS = ("shift", "finite", "diffusion", "pressure", "ghost", "form", "rest")


def read_pair(p):
    b = p.read_bytes()
    n, k, t, dt = np.frombuffer(b, "<f8", 4)
    n, at, got = int(n), 32, []
    for _ in range(2):
        a = np.frombuffer(b, "<f8", 7 * n, at).reshape(7, n).T.copy()
        off = np.frombuffer(b, "<u4", n, at + 56 * n)
        at += 60 * n
        got += [a, off]
    assert at == len(b)
    return int(k), float(t), float(dt), *got


def turned(w, t):
    """Positions, velocities and normals of the walls at time t."""
    F = D.F
    x, v, n = F.walls_at(w, t), np.zeros((len(w), 3)), w[:, 4:7].copy()
    a = 0.5 * F.OMEGA * t * t / F.RAMP if t < F.RAMP else 0.5 * F.OMEGA * F.RAMP + F.OMEGA * (t - F.RAMP)
    om, m = F.OMEGA * min(t / F.RAMP, 1), w[:, 3] == 1
    v[m, 0], v[m, 1] = -om * (x[m, 1] - F.C[1]), om * (x[m, 0] - F.C[0])
    nx, ny = n[m, 0].copy(), n[m, 1].copy()
    n[m, 0], n[m, 1] = math.cos(a) * nx - math.sin(a) * ny, math.sin(a) * nx + math.cos(a) * ny
    return x, v, n


@nb.njit(cache=True)
def grid(x, lo, dim):
    """Cells of 2 h; first particle of each cell in the order, and the order."""
    n = dim[0] * dim[1] * dim[2]
    c, first = np.empty(len(x), np.int64), np.zeros(n + 1, np.int64)
    for i in range(len(x)):
        c[i] = (int((x[i, 0] - lo[0]) / (2 * H)) * dim[1] + int((x[i, 1] - lo[1]) / (2 * H))) * dim[2] + int((x[i, 2] - lo[2]) / (2 * H))
        first[c[i] + 1] += 1
    for k in range(n):
        first[k + 1] += first[k]
    at, order = first.copy(), np.empty(len(x), np.int64)
    for i in range(len(x)):
        order[at[c[i]]] = i
        at[c[i]] += 1
    return first, order


@nb.njit(inline="always")
def w_of(q):
    return ALPHA * (1 - 0.5 * q) ** 4 * (2 * q + 1)


@nb.njit(parallel=True, cache=True)
def sums(p, x, first, order, lo, dim):
    """Kernel sum over rest at the places p (a particle there counts itself)."""
    out = np.zeros(len(p))
    for a in nb.prange(len(p)):
        c, s = [int((p[a, k] - lo[k]) / (2 * H)) for k in range(3)], 0.0
        for i in range(c[0] - 1, c[0] + 2):
            for j in range(c[1] - 1, c[1] + 2):
                for k in range(c[2] - 1, c[2] + 2):
                    e = (i * dim[1] + j) * dim[2] + k
                    for q in order[first[e]:first[e + 1]]:
                        r = math.sqrt((x[q, 0] - p[a, 0]) ** 2 + (x[q, 1] - p[a, 1]) ** 2 + (x[q, 2] - p[a, 2]) ** 2)
                        if r < 2 * H:
                            s += w_of(r / H)
        out[a] = s * V0 / LAT
    return out


@nb.njit(parallel=True, cache=True)
def rates(ids, n_oil, x, v, rho, wn, depth, first, order, lo, dim):
    """Per particle of ids: first-order rate of S, and the parts of d(rho)/dt over rho as kernels/wcsph.cu forms them: true velocities, ghost part, pressure part, diffusion."""
    out = np.zeros((len(ids), 5))
    for a in nb.prange(len(ids)):
        i = ids[a]
        c = [int((x[i, k] - lo[k]) / (2 * H)) for k in range(3)]
        ri, pi = rho[i], C0**2 * (rho[i] - RHO0)
        for ci in range(c[0] - 1, c[0] + 2):
            for cj in range(c[1] - 1, c[1] + 2):
                for ck in range(c[2] - 1, c[2] + 2):
                    cell = (ci * dim[1] + cj) * dim[2] + ck
                    for j in order[first[cell]:first[cell + 1]]:
                        d0, d1, d2 = x[j, 0] - x[i, 0], x[j, 1] - x[i, 1], x[j, 2] - x[i, 2]
                        r = math.sqrt(d0 * d0 + d1 * d1 + d2 * d2)
                        if j == i or r >= 2 * H or r < 1e-12 * H:
                            continue
                        q = r / H
                        f = ALPHA / H * 5 * q * (1 - 0.5 * q) ** 3                          # -dW/dr
                        near = ((v[i, 0] - v[j, 0]) * d0 + (v[i, 1] - v[j, 1]) * d1 + (v[i, 2] - v[j, 2]) * d2) / r
                        out[a, 0] += V0 * f * near / LAT
                        if j < n_oil:
                            vj, rb, hyd = M / rho[j], 0.5 * (ri + rho[j]), G * d1
                            out[a, 1] += vj * f * near
                            out[a, 3] -= vj * f * (pi - C0**2 * (rho[j] - RHO0) + rb * hyd) / (rb * C0)
                            out[a, 4] += DELTA * H * C0 * 2 * ((rho[j] - ri) - RHO0 * hyd / C0**2) * vj * f / r / ri
                        else:
                            k = j - n_oil
                            di = -(d0 * wn[k, 0] + d1 * wn[k, 1] + d2 * wn[k, 2]) - depth[k]
                            out[a, 1] += V0 * f * near
                            out[a, 2] += V0 * f * near * depth[k] / max(di, 0.5 * DP)             # ghost - true = -(d_j / d_i) (u_i - v_w)
    return out


@nb.njit(parallel=True, cache=True)
def shifts(n_oil, x, speed, rho, coef, dt, first, order, lo, dim):
    """Displacement of one step by ps_particle_shift (double precision there too)."""
    out, w_dp = np.zeros((n_oil, 3)), w_of(DP / H)
    for i in nb.prange(n_oil):
        c = [int((x[i, k] - lo[k]) / (2 * H)) for k in range(3)]
        gam, a, b = M / rho[i] * ALPHA, np.zeros(3), np.zeros(3)
        for ci in range(c[0] - 1, c[0] + 2):
            for cj in range(c[1] - 1, c[1] + 2):
                for ck in range(c[2] - 1, c[2] + 2):
                    cell = (ci * dim[1] + cj) * dim[2] + ck
                    for j in order[first[cell]:first[cell + 1]]:
                        d = (x[j, 0] - x[i, 0], x[j, 1] - x[i, 1], x[j, 2] - x[i, 2])
                        r = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)
                        if j == i or r >= 2 * H or r <= 1e-12 * H:
                            continue
                        vj, q = M / rho[j] if j < n_oil else V0, r / H
                        w, g = w_of(q), vj * ALPHA / H * 5 * q * (1 - 0.5 * q) ** 3 / r
                        gam += vj * w
                        t = 1 + 0.2 * (w / w_dp) ** 4
                        for k in range(3):
                            a[k] += g * d[k]
                            b[k] += g * t * d[k]
        if gam < 0.4:
            continue
        e = -coef * H * speed[i] * dt * b
        if gam < 0.9:
            g = math.sqrt((a**2).sum())
            if g == 0:
                continue
            e = e - (e * a).sum() / g**2 * a
        m = math.sqrt((e**2).sum())
        out[i] = e * min(1.0, 0.05 * DP / m) if m > 0 else e
    return out


LO, DIM = np.array([-0.03, -0.03, -0.03]), np.array([78, 60, 30])


def sort(x):
    ok = ((x > LO + 0.006) & (x < LO + 2 * H * (DIM - 1))).all(1)
    assert ok.all(), x[~ok][:3]
    return grid(x, LO, DIM)


def places(x):
    """The sets of drift.py, and the oil within 3 spacings of the housing below TOP, within 10 of the dipped disk (outside the deep bath), and all oil below TOP."""
    m = D.members(x)
    r, z = np.hypot(x[:, 0] - D.F.C[0], x[:, 1] - D.F.C[1]) - D.F.RAD, np.abs(x[:, 2] - D.F.C[2]) - D.F.WID / 2
    disk = np.hypot(np.maximum(r, 0), np.maximum(z, 0))
    low, wall = x[:, 1] < D.TOP, np.minimum(x, D.F.HOUSING - x).min(1)
    return m | dict(skin_of_the_walls=low & (disk > 10 * DP) & (wall > 0) & (wall < 3 * DP), by_the_disk=low & (disk < 10 * DP) & (wall > 3 * DP), all_low=low & (wall > 0))


def points(n, seed=1):
    q = np.random.default_rng(seed).random((n, 3)) * [0.394, D.TOP, 0.104]
    return q


def one(path, w, pts, pm):
    """A stored pair: the step as the device did it."""
    k, t, dt, a, ra, b, rb = read_pair(path)
    on = (ra == 0) & (rb == 0)
    a, b = a[on], b[on]
    return dict(step=k) | split(t, dt, a[:, :3], b[:, 3:6], a[:, 6], b[:, :3] - a[:, :3] - dt * b[:, 3:6], w, pts, pm, DELTA, b[:, 6])


def of_state(path, w, pts, pm, dt, coef=2.0, delta=DELTA):
    """A stored state (f32): the step it would do next, with its own velocities; the shift from the rule of the kernel."""
    t, a = D.F.state(path)
    x, v, rho = a[:, :3], a[:, 3:6], RHO0 + a[:, 6] / C0**2
    X = np.vstack([x, turned(w, t)[0]])
    s = shifts(len(x), X, np.linalg.norm(v, axis=1), np.r_[rho, np.zeros(len(w))], coef, dt, *sort(X), LO, DIM) if coef else np.zeros_like(x)
    return split(t, dt, x, v, rho, s, w, pts, pm, delta)


def split(t, dt, x, v, rho, shift, w, pts, pm, delta=DELTA, rho_after=None):
    n = len(x)
    (w0, v0, n0), (w1, _, _) = turned(w, t), turned(w, t + dt)
    drift = x + dt * v                                                                  # kick first: the step moves with the new velocity
    sets = places(x)
    ids = np.flatnonzero(np.any(list(sets.values()), axis=0))
    X = [np.vstack(q) for q in ((x, w0), (drift, w1), (drift + shift, w1))]
    g = [sort(q) for q in X]
    S = [sums(q[ids], q, *e, LO, DIM) for q, e in zip(X, g)]
    R = rates(ids, n, X[0], np.vstack([v, v0]), np.r_[rho, np.zeros(len(w))], n0, w[:, 7], *g[0], LO, DIM)
    R[:, 4] *= delta / DELTA
    real = R[:, 1:].sum(1) if rho_after is None else np.log(rho_after[ids] / rho[ids]) / dt
    T = dict(shift=-np.log(S[2] / S[1]) / dt, finite=R[:, 0] / S[0] - np.log(S[1] / S[0]) / dt, diffusion=R[:, 4], pressure=R[:, 3], ghost=R[:, 2], form=R[:, 1] - R[:, 0] / S[0], rest=real - R[:, 1:].sum(1))
    field = [sums(pts, q, *e, LO, DIM) for q, e in zip(X, g)]
    move, speed = np.linalg.norm(shift, axis=1)[ids], np.linalg.norm(v, axis=1)[ids]
    near = cKDTree(x).query(x[ids], 2, workers=4)[0][:, 1] < 0.5 * DP
    out = dict(t_s=t)
    for s, m in sets.items():
        q = m[ids]
        row = {u: 100 * float(e[q].mean()) for u, e in T.items()}
        row |= dict(total=100 * float((real - np.log(S[2] / S[0]) / dt)[q].mean()), n=int(q.sum()), S_at_particles=float(S[0][q].mean()), gap_now=100 * float((np.log(rho[ids] / RHO0) - np.log(S[0]))[q].mean()),
                    shift_mm_per_s=1e3 * float(move[q].mean()) / dt, speed_m_s=float(speed[q].mean()), clumps_percent=100 * float(near[q].mean()))
        if s in pm:
            f = [z[pm[s]].mean() for z in field]
            row |= dict(S_at_points=float(f[0]), shift_carries_away=-100 * float(f[2] - f[1]) / dt, step_carries_away=-100 * float(f[1] - f[0]) / dt)
        out[s] = row
    return out


if __name__ == "__main__":
    w = np.fromfile(sys.argv[1], "<f8").reshape(-1, 8)
    pts = points(60000)
    pm = D.members(pts)
    doc = {}
    for d in sys.argv[4:]:
        rows = []
        if sys.argv[3] == "pairs":
            d = pathlib.Path(d)
            name, todo = d.name, [lambda p=p: one(p, w, pts, pm) for p in sorted(d.glob("pair_*.bin"))]
        else:
            d, lo, hi, coef, delta = d.split(":")
            name = f"{pathlib.Path(d).name} {lo}-{hi}"
            files = [p for p in sorted(pathlib.Path(d).glob("state_*.bin")) if float(lo) - 1e-4 <= np.frombuffer(p.read_bytes()[8:16], "<f8")[0] <= float(hi) + 1e-4]
            todo = [lambda p=p: of_state(p, w, pts, pm, DT, float(coef), float(delta)) for p in files]
        for f in todo:
            rows.append(f())
            print(name, round(rows[-1]["t_s"], 5), {s: {k: round(rows[-1][s][k], 2) for k in ("shift", "finite", "diffusion", "pressure", "rest", "total", "gap_now")} for s in ("deep", "between")}, flush=True)
        doc[name] = rows
    pathlib.Path(sys.argv[2]).write_text(json.dumps(doc) + "\n")
