#!/usr/bin/env python3
"""Where the torque goes in steady shear, and what other viscosity forms would give (M1-118, R26/A72). LLM-built, not expert-reviewed. No card.
Usage: shear_torque.py [OUT.json]   (default: summary.json beside this file). Two processes of one thread each, about 1 GB, minutes. Rules and margins: RULES.md.

The steady state of the pair sums of kernels/wcsph.cu and kernels/wall_map.cu on ring particles of crates/particlesimulation/src/couette.rs. Unknown: the speed U_i of
each particle along its circle (spin form: also its spin w_i about the axis). Solved: the viscous force along the circle (and the torque on the spin) is zero for each.
Force on particle i by j, d = x_j - x_i, e = d/r, K = |dW/dr|/r, V = dp^3:
  non_central   2 mu V V K (u_j - u_i)                                  Morris et al. 1997; the locked scheme
  central      10 mu V V K ((u_j - u_i).e) e                            Monaghan 2005
  central_sum  central times (1/k_i + 1/k_j)/2, k = 5 sum V K r^2 (e.s)^2 (e.t)^2, s and t the directions of the shear: the sum M1-061 found to be 0.956
  spin          4 mu V V K [(u_j - u_i) - (w_i + w_j)/2 x d]            arXiv 2105.03177, eqs. 2, 7 and 8 with its rotational viscosity equal to mu; half of -d x F goes
                                                                        to each spin, so that angular momentum is kept pair by pair
At a wall the same pairs with the ghost speed of the program; wall map: the same integrated over the wall (fields below)."""
import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"
import json, math, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import LinearOperator, cg
from scipy.spatial import cKDTree

R1, R2, OMEGA, MU, RHO, C0 = 0.010, 0.020, 1.0, 1.0, 1000.0, 0.5       # cases/couette/couette.json
A = -OMEGA * R1**2 / (R2**2 - R1**2)
B = OMEGA * R1**2 * R2**2 / (R2**2 - R1**2)
EXACT = 4 * math.pi * MU * B                                         # torque per length
RADII = [0.012, 0.013, 0.014, 0.015, 0.016, 0.017, 0.018]
MAX_PAIRS = 8_000_000                                                # bound on every array


def slope_over_r(r, h):
    """K = |dW/dr|/r of the Wendland C2 kernel."""
    q = r / h
    return 21 / (16 * math.pi * h**3) / h**2 * 5 * np.clip(1 - 0.5 * q, 0, None) ** 3


def rings(radii, dp, nz, turned):
    """couette.rs ring_points, each ring turned by its own angle."""
    out = []
    for kz in range(nz):
        for k, r in enumerate(radii):
            n = max(round(2 * math.pi * r / dp), 1)
            th = 2 * math.pi * (np.arange(n) + (0.5 if (k + kz) % 2 else 0.0)) / n + turned(r)
            out.append(np.stack([r * np.cos(th), r * np.sin(th), np.full(n, (kz + 0.5) * dp)], 1))
    return np.concatenate(out)


class WallFields:
    """What the wall map holds for a round wall about z, as a function of the distance to the axis: integrals over the wall of K times
    1 (L), r_vec (G, into the wall), e e (radial, along the circle), r_vec r_vec in the plane (T), and r^2 e_r^2 e_t^2 (for central_sum).
    The integral along z is done first, then the arc of each circle about the particle that lies in the wall, in closed form."""

    def __init__(self, radius, inside, dp, h):
        self.R, self.inside, self.dp, self.h = radius, inside, dp, h
        reach = 2 * h
        gx, gw = np.polynomial.legendre.leggauss(48)
        s = 0.5 * reach * (gx + 1); sw = 0.5 * reach * gw
        half = np.sqrt(reach**2 - s**2)
        z = half[:, None] * 0.5 * (gx + 1); zw = half[:, None] * gw                       # both halves of z
        rho = np.sqrt(s[:, None] ** 2 + z**2)
        k = slope_over_r(rho, h) * zw
        self.s, self.sw = s, sw
        self.k0, self.k2, self.k4 = k.sum(1), (k * s[:, None] ** 2 / rho**2).sum(1), (k * s[:, None] ** 4 / rho**2).sum(1)
        self.n = int(math.ceil((radius + reach) / (dp / 2))) + 3                          # nodes half a spacing apart about the axis
        g = np.arange(-self.n, self.n + 1) * dp / 2
        X, Y = np.meshgrid(g, g, indexing="ij")
        r = np.hypot(X, Y); r1 = np.where(r > 0, r, 1.0)
        L, G, krr, ktt, T, _ = self.radial(r.ravel())
        cx, cy = (X / r1).ravel(), (Y / r1).ravel()
        d = (r - radius if inside else radius - r).ravel()
        self.nodes = np.stack([L, G * cx, G * cy, krr * cx * cx + ktt * cy * cy, (krr - ktt) * cx * cy, krr * cy * cy + ktt * cx * cx, T, d], 1).reshape(2 * self.n + 1, 2 * self.n + 1, 8)

    def radial(self, r):
        """L, G along r, K_rr, K_tt, T_xx + T_yy, sum for central_sum at the distances r. A particle in the wall is not read here."""
        out = np.zeros((6, len(r)))
        near = np.abs(r - self.R) < 2 * self.h + self.dp
        x = r[near][:, None]
        s, sw = self.s[None], (self.sw * self.s)[None]
        # angle from the direction towards the wall at which the circle of radius s leaves the wall
        c = (x**2 + s**2 - self.R**2) / (2 * x * s) if self.inside else (self.R**2 - x**2 - s**2) / (2 * x * s)
        a = np.arccos(np.clip(c, -1, 1))
        sign = -1.0 if self.inside else 1.0
        cc = a + np.sin(a) * np.cos(a)
        out[0, near] = (sw * self.k0 * 2 * a).sum(1)
        out[1, near] = sign * (sw * s * self.k0 * 2 * np.sin(a)).sum(1)
        out[2, near] = (sw * self.k2 * cc).sum(1)
        out[3, near] = (sw * self.k2 * (2 * a - cc)).sum(1)
        out[4, near] = (sw * s**2 * self.k0 * 2 * a).sum(1)
        out[5, near] = (sw * self.k4 * (a / 4 - np.sin(4 * a) / 16)).sum(1)
        return out

    def read(self, x, y):
        """The nodes around a place, linear, as map_read. Out of reach: nothing."""
        q = np.stack([x, y], 1) / (self.dp / 2) + self.n
        i = np.clip(np.floor(q).astype(int), 0, 2 * self.n - 1); f = q - i
        v = sum((f[:, 0] if a else 1 - f[:, 0])[:, None] * (f[:, 1] if b else 1 - f[:, 1])[:, None] * self.nodes[i[:, 0] + a, i[:, 1] + b] for a in (0, 1) for b in (0, 1))
        return v * (np.abs(np.hypot(x, y) - self.R) < 2 * self.h + self.dp)[:, None]


def places(case):
    dp, nz, t, kind = case["dp"], case["nz"], case["t"], case["places"]
    outer = case.get("film_to", R2)
    ng = round((outer - R1) / dp)
    speed = (lambda r: OMEGA) if "film_to" in case else (lambda r: A + B / r**2)
    x = rings([R1 + (k + 0.5) * dp for k in range(ng)], dp, nz, lambda r: speed(r) * t)
    if kind == "rings":
        return x
    rng = np.random.default_rng(case["seed"])
    lz, h, free = nz * dp, 1.5 * dp, "film_to" in case

    def hold(x):
        r = np.hypot(x[:, 0], x[:, 1]); to = np.maximum(r, R1 + dp / 4) if free else np.clip(r, R1 + dp / 4, R2 - dp / 4)
        x[:, :2] *= (to / r)[:, None]; x[:, 2] %= lz
        return x
    x = hold(x + rng.normal(0, (0.1 if kind == "moved" else 0.2) * dp, x.shape))
    if kind == "evened":
        walls = [WallFields(R1, True, dp, h)] + ([] if free else [WallFields(R2, False, dp, h)])
        for _ in range(20):
            i, j, d, r = pairs(x, lz, 2 * h)
            f = (slope_over_r(r, h) * dp**3)[:, None] * d
            g = np.stack([np.bincount(i, f[:, k], len(x)) - np.bincount(j, f[:, k], len(x)) for k in range(3)], 1)
            for w in walls:
                g[:, :2] += w.read(x[:, 0], x[:, 1])[:, 1:3]
            step = -0.2 * h * h * g
            size = np.linalg.norm(step, axis=1)
            x = hold(x + step * np.minimum(1, 0.1 * dp / np.maximum(size, 1e-30))[:, None])
    return x


def pairs(x, lz, reach):
    tree = cKDTree(x, boxsize=[0, 0, lz])
    p = tree.query_pairs(reach, output_type="ndarray")
    if len(p) > MAX_PAIRS:
        sys.exit(f"{len(p)} pairs, above the bound")
    p = p[np.lexsort((p[:, 1], p[:, 0]))]
    i, j = p[:, 0], p[:, 1]
    d = x[j] - x[i]; d[:, 2] -= lz * np.round(d[:, 2] / lz)
    return i, j, d, np.linalg.norm(d, axis=1)


def solve(case):
    dp, nz, form, film = case["dp"], case["nz"], case["form"], "film_to" in case
    lz, h, V = nz * dp, 1.5 * dp, dp**3
    x = places(case); n = len(x)
    rad = np.hypot(x[:, 0], x[:, 1])
    er = np.stack([x[:, 0] / rad, x[:, 1] / rad], 1); et = np.stack([-er[:, 1], er[:, 0]], 1)
    i, j, d, r = pairs(x, lz, 2 * h)
    K = slope_over_r(r, h); e = d[:, :2] / r[:, None]
    m, spin = len(i), form == "spin"
    walls = [(WallFields(R1, True, dp, h), OMEGA)] + ([] if film else [(WallFields(R2, False, dp, h), 0.0)])

    share = np.ones(n)
    if form == "central_sum":
        k = np.zeros(n)
        for a, b in ((i, j), (j, i)):
            k += np.bincount(a, 5 * V * K * r**2 * ((e * er[a]).sum(1) * (e * et[a]).sum(1)) ** 2, n)
        for w, _ in walls:
            k += 5 * w.radial(rad)[5]
        share = 1 / np.maximum(k, 0.5)                                                    # at a free surface half of the sum is missing

    # liquid pairs as rows g: force on i = c g, torque on each spin = c/2 (z x d).g; the matrix is sum c g^T g
    rows = np.arange(m)
    ti, tj = et[i], et[j]
    if form in ("non_central", "spin"):
        c = (4 if spin else 2) * MU * V * V * K
        s = np.stack([-d[:, 1], d[:, 0]], 1)
        blocks = []
        for q in (0, 1):
            col, val = [i, j], [-ti[:, q], tj[:, q]]
            if spin:
                col += [n + i, n + j]; val += [-0.5 * s[:, q]] * 2
            blocks.append(sp.csr_matrix((np.concatenate(val), (np.tile(rows, len(col)), np.concatenate(col))), (m, (2 if spin else 1) * n)))
        G = sp.vstack(blocks, "csr"); C = np.tile(c, 2)
        if case.get("full_dissipation"):
            G2 = sp.csr_matrix((np.concatenate([-(e * ti).sum(1), (e * tj).sum(1)]), (np.tile(rows, 2), np.concatenate([i, j]))), (m, n))
            G = sp.vstack([G, G2], "csr"); C = np.concatenate([C, RHO * C0 * V * V * K * r])
    else:
        c = 10 * MU * V * V * K * 0.5 * (share[i] + share[j])
        if case.get("full_dissipation"):
            c = c + RHO * C0 * V * V * K * r
        G = sp.csr_matrix((np.concatenate([-(e * ti).sum(1), (e * tj).sum(1)]), (np.tile(rows, 2), np.concatenate([i, j]))), (m, n)); C = c
    N = G.shape[1]
    diag = np.asarray(G.multiply(G).T @ C).ravel()
    rhs = np.zeros(N)
    cross = np.zeros(n)
    wall_torque = []                                                                      # functions of the solution

    if case["walls"] == "map":
        for w, om in walls:
            v = w.read(x[:, 0], x[:, 1])
            L, gx, gy, kxx, kxy, kyy, T, dist = v.T
            along = gx * er[:, 0] + gy * er[:, 1]                                          # (z x G).t = G.r
            vw = om * rad
            if form == "non_central":
                diag[:n] += 4 * MU * V * L; rhs[:n] += 4 * MU * V * (L * vw + om * along)
                size = np.hypot(gx, gy); to = np.where(size > 0, dist / np.where(size > 0, size, 1), 0)
                sx, sy = x[:, 0] + to * gx, x[:, 1] + to * gy

                def torque(u, L=L, gx=gx, gy=gy, om=om, sx=sx, sy=sy, vw=vw):             # kernels/wall_map.cu:182-189, friction at the nearest place of the surface
                    rel = (u[:n] - vw)[:, None] * et
                    fx = -4 * MU * V * (L * rel[:, 0] + om * gy); fy = -4 * MU * V * (L * rel[:, 1] - om * gx)
                    return -(sx * fy - sy * fx).sum(), (2 * MU * V * om * (sx * gx + sy * gy)).sum()
            elif form in ("central", "central_sum"):
                ktt = kxx * et[:, 0] ** 2 + 2 * kxy * et[:, 0] * et[:, 1] + kyy * et[:, 1] ** 2
                cw = 20 * MU * V * ktt * share
                diag[:n] += cw; rhs[:n] += cw * vw

                def torque(u, cw=cw, vw=vw):                                              # the pair force points from particle to wall: the arm is that of the particle
                    return (rad * cw * (u[:n] - vw)).sum(), 0.0
            else:
                # in the frame of the wall the ghost has speed -u and the same spin, so a solid rotation with the wall gives no force
                diag[:n] += 8 * MU * V * L; diag[n:] += 2 * MU * V * T; cross += 4 * MU * V * along
                rhs[:n] += 4 * MU * V * (2 * L * vw + om * along); rhs[n:] += 2 * MU * V * (2 * along * vw + om * T)

                def torque(u, L=L, along=along, T=T, om=om, vw=vw):
                    rel = u[:n] - vw
                    f = 4 * MU * V * (-2 * L * rel + (om - u[n:]) * along)
                    return -(rad * f + 2 * MU * V * (-2 * along * rel + (om - u[n:]) * T)).sum(), 0.0
            wall_torque.append(torque)
    else:
        for (w, om), radii in zip(walls, ([R1 - (k + 0.5) * dp for k in range(3)], [R2 + (k + 0.5) * dp for k in range(3)])):
            y = rings(radii, dp, nz, lambda r: om * case["t"])
            near = np.flatnonzero(np.abs(rad - w.R) < 2 * h)
            tree = cKDTree(y, boxsize=[0, 0, lz])
            hit = tree.query_ball_point(np.column_stack([x[near, :2], x[near, 2] % lz]), 2 * h)
            a = np.repeat(near, [len(q) for q in hit]); b = np.concatenate([np.sort(q) for q in hit]).astype(int)
            dd = y[b] - x[a]; dd[:, 2] -= lz * np.round(dd[:, 2] / lz)
            rr = np.linalg.norm(dd, axis=1); kk = slope_over_r(rr, h); ee = dd[:, :2] / rr[:, None]
            rb = np.hypot(y[b, 0], y[b, 1]); nb = y[b, :2] / rb[:, None] * (1 if w.inside else -1)
            deep = np.abs(rb - w.R)
            ratio = deep / np.maximum(-(dd[:, :2] * nb).sum(1) - deep, dp / 2) if case["walls"] == "extrapolated" else 1.0   # wcsph.cu, wall_mode 2 and 0
            vb = om * np.stack([-y[b, 1], y[b, 0]], 1)
            cn = (2 * MU * V * V * kk * (1 + ratio)) if form == "non_central" else 0 * kk
            cc = (0 if form == "non_central" else 10 * MU) * V * V * kk * (1 + ratio) + (RHO * C0 * V * V * kk * rr * (1 + ratio) if case.get("full_dissipation") else 0)
            ea, ev = (ee * et[a]).sum(1), (ee * vb).sum(1)
            diag[:n] += np.bincount(a, cn + cc * ea**2, n)
            rhs[:n] += np.bincount(a, cn * (vb * et[a]).sum(1) + cc * ea * ev, n)

            def torque(u, a=a, b=b, y=y, cn=cn, cc=cc, ea=ea, ev=ev, ee=ee, vb=vb):       # kernels/wcsph.cu:297-302, arm of the wall particle
                f = cn[:, None] * (vb - u[a][:, None] * et[a]) + (cc * (ev - ea * u[a]))[:, None] * ee
                return -(y[b, 0] * f[:, 1] - y[b, 1] * f[:, 0]).sum(), 0.0
            wall_torque.append(torque)

    body = diag - np.asarray(G.multiply(G).T @ C).ravel()

    def apply(u):
        out = G.T @ (C * (G @ u)) + body * u
        if spin:
            out[:n] += cross * u[n:]; out[n:] += cross * u[:n]
        return out
    u, bad = cg(LinearOperator((N, N), matvec=apply), rhs, rtol=1e-10, maxiter=20000, M=LinearOperator((N, N), matvec=lambda q: q / diag))
    if bad:
        sys.exit(f"no solution: {case}")
    U = u[:n]
    got = [t(u) for t in wall_torque]
    # moment the liquid pairs make out of nothing: sum of x_i x F + x_j x (-F) = -d x F, with what the spins take up put against it
    f = np.zeros((m, 2))
    if form in ("non_central", "spin"):
        gu = (G[: 2 * m] @ u).reshape(2, m).T
        f = (C[:m])[:, None] * gu
        if case.get("full_dissipation"):
            f = f + (C[2 * m:] * (G[2 * m:] @ u))[:, None] * e
    else:
        f = (C * (G @ u))[:, None] * e
    made = -(d[:, 0] * f[:, 1] - d[:, 1] * f[:, 0]).sum() * (0.0 if spin else 1.0)
    out = {"particles": n, "inner": -got[0][0] / lz, "made_in_liquid": made / lz, "inner_read_only": -got[0][1] / lz}
    if film:
        top = rad > case["film_to"] - dp
        out["surface_speed_over_solid"] = float((U[top] / rad[top]).mean() / OMEGA)
    else:
        out["outer"] = got[1][0] / lz
        err = []
        for q in RADII:
            b = np.abs(rad - q) <= dp
            err.append(float((U[b] - (A * rad[b] + B / rad[b])).mean() / (OMEGA * R1)))
        out["profile"] = max(err, key=abs)
        if form == "central_sum":
            mid = (rad > R1 + 2 * h) & (rad < R2 - 2 * h)
            out["kernel_sum"] = float((1 / share[mid]).mean())
    return out


def mean(values):
    v = np.array(values, float)
    return float(v.mean()), float(v.max() - v.min())


def percent(v):
    return round(100 * v, 2) + 0.0                                                         # no -0.0


def main():
    start = time.time()
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "summary.json"
    window = lambda a, b, k: [float(q) - 0.01 for q in np.linspace(a, b, k)]               # the ramp of 0.02 s counts half
    base = {"dp": 0.0005, "nz": 10, "places": "rings", "walls": "map"}
    recorded = {                                                                          # run, error inner and outer [%], largest profile error, margin
        "M1-002 non-central": (dict(base, nz=12, form="non_central", walls="extrapolated", full_dissipation=True), window(0.1, 0.15, 5), -35.502, 2.266, -2.29, 1.0, True),
        "M1-061 central 0.5 mm": (dict(base, form="central", walls="extrapolated"), window(0.2, 0.3, 5), -4.613, None, None, 0.5, True),
        "M1-061 central 0.25 mm": (dict(base, dp=0.00025, nz=8, form="central", walls="extrapolated"), window(0.2, 0.3, 2), -4.457, None, None, 0.5, True),
        "M1-118 locked": (dict(base, form="non_central"), window(0.2, 0.3, 5), -37.707, 0.946, -0.74, 1.0, True),
        "M1-002 central": (dict(base, nz=12, form="central", walls="extrapolated", full_dissipation=True), window(0.2, 0.3, 5), -0.519, -0.517, -0.23, 0.5, False),
        "M1-002 central, mirror": (dict(base, nz=12, form="central", walls="mirror", full_dissipation=True), window(0.1, 0.15, 5), -0.098, -0.104, -0.11, 0.5, False),
    }
    jobs, key = [], []
    for name, (case, times, *_) in recorded.items():
        for t in times:
            jobs.append(dict(case, t=t)); key.append(("recorded", name))
    forms = ("non_central", "central", "central_sum", "spin")
    for form in forms:
        for kind in ("rings", "moved", "evened"):
            for q, t in enumerate(window(0.2, 0.3, 5 if kind == "rings" else 3)):
                jobs.append(dict(base, form=form, places=kind, t=t, seed=q)); key.append(("forms", form, kind))
        for kind in ("rings", "moved", "evened"):
            for q in range(1 if kind == "rings" else 3):
                jobs.append(dict(base, form=form, places=kind, t=0.0, seed=q, film_to=0.0125)); key.append(("film", form, kind))
    for form in forms:                                                                    # the same gap at other spacings
        jobs.append(dict(base, dp=0.001, form=form, t=0.24)); key.append(("spacing", form, "1.0 mm"))
        jobs.append(dict(base, dp=0.00025, nz=8, form=form, t=0.24)); key.append(("spacing", form, "0.25 mm"))
    jobs.append(dict(base, nz=12, form="non_central", walls="extrapolated", t=0.115)); key.append(("control",))   # the run of M1-002 without its dissipation
    order = sorted(range(len(jobs)), key=lambda q: jobs[q]["dp"])                          # the long ones first
    with ProcessPoolExecutor(2) as pool:
        done = dict(zip(order, pool.map(solve, [jobs[q] for q in order])))
    group = {}
    for q, k in enumerate(key):
        group.setdefault(k, []).append(done[q])

    def couette(rs):
        (a, sa), (b, sb) = mean([r["inner"] / EXACT - 1 for r in rs]), mean([r["outer"] / EXACT - 1 for r in rs])
        o = {"arrangements": len(rs), "torque_error_inner_pct": percent(a), "spread_inner": percent(sa), "torque_error_outer_pct": percent(b), "spread_outer": percent(sb),
             "largest_profile_error_pct": percent(max((r["profile"] for r in rs), key=abs)), "moment_made_in_liquid_pct_of_exact": percent(mean([r["made_in_liquid"] / EXACT for r in rs])[0])}
        o["arm_at_the_walls_pct_of_exact"] = percent(b - a - mean([r["made_in_liquid"] / EXACT for r in rs])[0])
        if "kernel_sum" in rs[0]:
            o["kernel_sum_in_the_gap"] = round(mean([r["kernel_sum"] for r in rs])[0], 4)
        return o
    res = {"note": "LLM-built (R26/A72), not expert-reviewed; calculated steady states, no runs; errors against the exact torque",
           "exact_torque_per_length_n": EXACT, "recorded": {}, "forms_with_wall_map": {}, "film_turning_like_a_solid": {}, "torque_error_inner_pct_by_spacing": {}}
    for name, (case, times, inner, outer, prof, margin, counts) in recorded.items():
        c = couette(group[("recorded", name)])
        c.update(recorded_inner_pct=inner, recorded_outer_pct=outer, recorded_profile_pct=prof, margin_points=margin, named_in_the_packet=counts,
                 inner_inside=abs(c["torque_error_inner_pct"] - inner) <= margin, outer_inside=None if outer is None else abs(c["torque_error_outer_pct"] - outer) <= margin)
        res["recorded"][name] = c
    res["script_gives_the_four_back"] = all(c["inner_inside"] for c in res["recorded"].values() if c["named_in_the_packet"])
    control = group[("control",)][0]
    res["m1_002_non_central_without_dissipation"] = {"torque_error_inner_pct": percent(control["inner"] / EXACT - 1), "torque_error_outer_pct": percent(control["outer"] / EXACT - 1)}
    unit = 2 * math.pi * MU * OMEGA * R1**2
    for form in forms:
        res["forms_with_wall_map"][form] = {k: couette(group[("forms", form, k)]) for k in ("rings", "moved", "evened")}
        res["film_turning_like_a_solid"][form] = {k: {"torque_pct_of_2_pi_mu_omega_r2": percent(mean([r["inner"] / unit for r in group[("film", form, k)]])[0]),
                                                      "surface_speed_over_solid": round(mean([r["surface_speed_over_solid"] for r in group[("film", form, k)]])[0], 4)} for k in ("rings", "moved", "evened")}
        res["torque_error_inner_pct_by_spacing"][form] = {"1.0 mm": percent(group[("spacing", form, "1.0 mm")][0]["inner"] / EXACT - 1),
                                                          "0.5 mm": res["forms_with_wall_map"][form]["rings"]["torque_error_inner_pct"],
                                                          "0.25 mm": percent(group[("spacing", form, "0.25 mm")][0]["inner"] / EXACT - 1)}
    # friction of the wall map on layers at 0.5, 1.5, 2.5 spacings from a wall that is flat to 1 part in 100, in a liquid sheared evenly: 1 would be no slip
    far = WallFields(0.05, True, 0.0005, 0.00075)
    z = (np.arange(3) + 0.5) * 0.0005
    f = far.radial(0.05 + z)
    res["wall_map_friction_over_exact"] = {"non_central": round(float(4 * (f[0] * z).sum() * 0.0005), 3), "central": round(float(20 * (f[3] * z).sum() * 0.0005), 3)}
    # correcting only the torque that is read: the term mu omega x n of the wall, 2 mu V omega x G per particle
    res["read_only_correction_of_non_central"] = {
        "couette_torque_error_inner_pct": percent(mean([(r["inner"] + r["inner_read_only"]) / EXACT - 1 for r in group[("forms", "non_central", "rings")]])[0]),
        "film_torque_pct_of_2_pi_mu_omega_r2": percent(mean([(r["inner"] + r["inner_read_only"]) / unit for r in group[("film", "non_central", "rings")]])[0])}
    # by formula: the missing part on a wetted round rim is mu omega per area
    rim = lambda mu, om, r, b: 2 * math.pi * mu * om * r * r * b
    splash = rim(0.103545, 104.71975511965977, 0.0805, 0.025)
    wheel, pinion = rim(0.864 * 95e-3, 2734 * math.pi / 30, 0.0592, 0.014), rim(0.864 * 95e-3, 4101 * math.pi / 30, 0.04125, 0.014)
    arc = math.acos((0.1364 - 0.076) / 0.0805) / math.pi                                  # share of the rim below the level at rest
    res["by_formula"] = {"splash_rim_below_level_at_rest": round(arc, 4), "splash_share_below_level_pct": percent(arc * splash / 0.1447), "splash_disk_rim_fully_wet_nm": round(splash, 6), "splash_4mm_recorded_torque_nm": 0.1447, "splash_share_pct": percent(splash / 0.1447),
                         "fzg_op11_rims_fully_wet_w": round(wheel * 2734 * math.pi / 30 + pinion * 4101 * math.pi / 30, 4), "fzg_op11_measured_w": 98.9}
    out.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1)); print(f"{time.time() - start:.0f} s", file=sys.stderr)


if __name__ == "__main__":
    main()
