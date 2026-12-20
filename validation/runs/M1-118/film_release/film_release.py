#!/usr/bin/env python3
"""What holds the outermost row of a hanging film, and why it lets go (M1-118). LLM-built (R26/A74), not expert-reviewed.
Host only, one thread, needs numpy and numba; rules: RULES.md. All of it is calculated except "recorded", which is read from the raw records of film_causes.

usage: film_release.py [--raw FOLDER] [--workers 1|2]     writes summary.json, about 10 minutes with two workers
       film_release.py --figure                           writes slices.png, about a minute

Axes: z = away from the wall (the way gravity pulls), x = along the wall's motion, y = along the cylinder; both periodic."""
import argparse
import json
import math
import multiprocessing
import os
from pathlib import Path

os.environ.setdefault("NUMBA_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np
from numba import njit

HERE = Path(__file__).resolve().parent
RAW = Path("/work/particlesimulation-data/validation/runs/M1-118/film_causes")
RHO, GRAV, NU, U, R, C0 = 885.0, 9.81, 0.002, 0.1, 0.08, 10.0                                # cases/couette/film_roll.json and film_thin.json
MU = RHO * NU
FLOWS, NX, NY, OUT_M = (0.79, 0.80, 0.81), 20, 10, 0.012
JUMP, DIFFUSION, RESET, SHIFT, DISSIPATION, SUCTION = range(6)                               # what can be switched off
NAMES = {"pressure jump in the density rate": (JUMP,), "density diffusion": (DIFFUSION,), "density reset": (RESET,), "particle shift": (SHIFT,),
         "dissipation in the pair pressure": (DISSIPATION,), "pressure jump and density diffusion": (JUMP, DIFFUSION)}


def thickness(flow):
    """Film under the cylinder, where gravity has no part along the wall: flow over wall speed."""
    return flow * 2 / 3 * math.sqrt(U * NU / GRAV)


def alpha(h):
    return 21 / (16 * math.pi * h**3)


def wall_table(h, n=2001):
    """S, G, L, M and T (across the wall) of a flat wall at heights 0 to 2h: the integrals of wall_map.rs (radial, integrate), here over the cosine alone."""
    q = np.linspace(0, 2, n)
    x, w = np.polynomial.legendre.leggauss(64)

    def radial(q):
        q = np.minimum(q, 2.0)
        return (q**3 * (1 / 3 + q**2 * (-0.5 + q * (5 / 12 + q * (-15 / 112 + q / 64)))), q**4 * (1.25 + q * (-1.5 + q * (0.625 - q * 5 / 56))),
                q**3 * (5 / 3 + q * (-1.875 + q * (0.75 - q * 5 / 48))), q**5 * (1 + q * (-1.25 + q * (15 / 28 - q * 5 / 64))))
    out = np.zeros((n, 5))
    for i, d in enumerate(q):
        lo = d / 2
        c, v = lo + (1 - lo) * (x + 1) / 2, (1 - lo) / 2 * w * 2 * math.pi
        a, b = radial(d / c), radial(np.full(c.size, 2.0))
        s, g, l, t = ((b[k] - a[k]) * v for k in range(4))
        out[i] = s.sum(), (g * c).sum(), l.sum(), g.sum(), (t * c * c).sum()
    return out * alpha(h) * np.array([h**3, h**2, h, h**2, h**3])


def start(flow, dp):
    """Rows of film.rs (`start`) on a flat wall: every second row and layer set off by half a spacing; the outermost row gets its share, spread evenly."""
    t, at = thickness(flow), []
    for ky in range(NY):
        for k in range(math.ceil(t / dp)):
            share, total = min(1.0, t / dp - k), ((3 * ky) % NY + 0.5) / NY
            for i in range(NX):
                if share < 1:
                    total += share
                    if total < 1:
                        continue
                    total -= 1
                at.append(((i + 0.5 * ((k + ky) % 2)) * dp, (ky + 0.5) * dp, (k + 0.5) * dp, k))
    a = np.array(at)
    return a[:, :3].copy(), a[:, 3].astype(int)


@njit(cache=False)
def pairs_of(x, lx, ly, reach):
    n = x.shape[0]
    out = np.empty((n * (n - 1) // 2, 2), np.int32)
    m = 0
    for i in range(n):
        for j in range(i + 1, n):
            dz = x[j, 2] - x[i, 2]
            if abs(dz) >= reach:
                continue
            dx = x[j, 0] - x[i, 0]; dx -= lx * np.rint(dx / lx)
            dy = x[j, 1] - x[i, 1]; dy -= ly * np.rint(dy / ly)
            if dx * dx + dy * dy + dz * dz < reach * reach:
                out[m, 0] = i; out[m, 1] = j; m += 1
    return out[:m].copy()


@njit(cache=False)
def rates(x, v, rho, pairs, on, form, lx, ly, h, al, m, c0, g, table, acc, dr, density_only):
    """Pairs: kernels/wcsph.cu, wcsph_rates_impl; wall: kernels/wall_map.cu, wall_map_rates_impl. A pair is taken once and given to both sides."""
    n = x.shape[0]
    acc[:] = 0.0; dr[:] = 0.0
    for q in range(pairs.shape[0]):
        i, j = pairs[q, 0], pairs[q, 1]
        dx = x[j, 0] - x[i, 0]; dx -= lx * np.rint(dx / lx)
        dy = x[j, 1] - x[i, 1]; dy -= ly * np.rint(dy / ly)
        dz = x[j, 2] - x[i, 2]
        r = math.sqrt(dx * dx + dy * dy + dz * dz)
        if r >= 2 * h or r <= 1e-12 * h:
            continue
        s = 1 - 0.5 * r / h
        dw = al / h * (-5 * r / h) * s * s * s
        ex, ey, ez = dx / r, dy / r, dz / r
        ri, rj = rho[i], rho[j]
        pi, pj = c0 * c0 * (ri - RHO), c0 * c0 * (rj - RHO)
        a, b, c = v[i, 0] - v[j, 0], v[i, 1] - v[j, 1], v[i, 2] - v[j, 2]
        du, rbar = a * ex + b * ey + c * ez, 0.5 * (ri + rj)
        if not density_only:
            beta = min(3 * max(du, 0.0) / c0, 1.0) * on[DISSIPATION]
            p = (rj * max(pi, -1e5) + ri * max(pj, -1e5)) / (ri + rj) + 0.5 * beta * rbar * c0 * du
            k = 2 * m * dw / (ri * rj)                                                       # V_j / rho_i = m / (rho_i rho_j)
            f = 2 * MU / r * 0.5
            acc[i, 0] += k * (p * ex + f * a); acc[i, 1] += k * (p * ey + f * b); acc[i, 2] += k * (p * ez + f * c)
            acc[j, 0] -= k * (p * ex + f * a); acc[j, 1] -= k * (p * ey + f * b); acc[j, 2] -= k * (p * ez + f * c)
        jump = on[JUMP] * ((pi - pj) + rbar * g * dz) / (2 * rbar * c0)
        psi = on[DIFFUSION] * 0.1 * h * c0 * 2 * ((rj - ri) - RHO * g * dz / (c0 * c0)) / r
        if form and pi + pj < 0:                                                             # tried changes: no evening-out between pairs under suction
            jump = 0.0
            if form == 1:
                psi = 0.0
        dr[i] += (-dw) * m / rj * (2 * ri * (0.5 * du - jump) + psi)
        dr[j] += (-dw) * m / ri * (2 * rj * (0.5 * du + jump) - psi)
    top = table.shape[0] - 1
    for i in range(n):
        f = x[i, 2] / (2 * h) * top
        if f < top:
            k = max(int(f), 0); f = max(f - k, 0.0)
            G, L, M, T = [table[k, e] * (1 - f) + table[k + 1, e] * f for e in (1, 2, 3, 4)]
            ri = rho[i]
            if G > 0:
                p, into = c0 * c0 * (ri - RHO), -v[i, 2] * G
                pm = p - ri * min(T * g / G, g * 2 * h)
                pw = 0.0 if (on[SUCTION] == 0 and pm < 0) else pm
                dr[i] += 2 * ri * into - (pm - pw) / c0 * M
                if not density_only:
                    du = 2 * into / G
                    beta = min(3 * max(du, 0.0) / c0, 1.0) * on[DISSIPATION]
                    b, w = (pw, 0.0) if pw > pm else (p, 1.0)
                    acc[i, 2] += (p + b + beta * ri * c0 * du) / ri * G - w * T * g
                    f = 4 * MU / ri * L
                    acc[i, 0] -= f * (v[i, 0] - U); acc[i, 1] -= f * v[i, 1]; acc[i, 2] -= f * v[i, 2]
    if not density_only:
        acc[:, 2] += g


@njit(cache=False)
def kernel_sums(x, pairs, lx, ly, h, table):
    n, top = x.shape[0], table.shape[0] - 1
    s = np.ones(n) * alpha_(h)
    for q in range(pairs.shape[0]):
        i, j = pairs[q, 0], pairs[q, 1]
        dx = x[j, 0] - x[i, 0]; dx -= lx * np.rint(dx / lx)
        dy = x[j, 1] - x[i, 1]; dy -= ly * np.rint(dy / ly)
        dz = x[j, 2] - x[i, 2]
        r = math.sqrt(dx * dx + dy * dy + dz * dz) / h
        if r < 2:
            w = alpha_(h) * (1 - 0.5 * r)**4 * (2 * r + 1)
            s[i] += w; s[j] += w
    return s


@njit(cache=False)
def alpha_(h):
    return 21 / (16 * math.pi * h**3)


@njit(cache=False)
def shifts(x, v, rho, pairs, lx, ly, h, al, m, dp, dt, table, out):
    """ps_particle_shift_map with coefficient 2, then ps_wall_map_project_shift: next to a flat wall no part across it is left."""
    n, top = x.shape[0], table.shape[0] - 1
    gam, gg, gc = np.empty(n), np.zeros((n, 3)), np.zeros((n, 3))
    wdp = al * (1 - 0.5 * dp / h)**4 * (2 * dp / h + 1)
    for i in range(n):
        gam[i] = m / rho[i] * al
        f = x[i, 2] / (2 * h) * top
        if f < top:
            k = max(int(f), 0)
            gam[i] += table[k, 0]; gg[i, 2] -= table[k, 1]; gc[i, 2] -= table[k, 1]
    for q in range(pairs.shape[0]):
        i, j = pairs[q, 0], pairs[q, 1]
        dx = x[j, 0] - x[i, 0]; dx -= lx * np.rint(dx / lx)
        dy = x[j, 1] - x[i, 1]; dy -= ly * np.rint(dy / ly)
        dz = x[j, 2] - x[i, 2]
        r = math.sqrt(dx * dx + dy * dy + dz * dz)
        if r >= 2 * h or r <= 1e-12 * h:
            continue
        s = 1 - 0.5 * r / h
        W, k = al * s**4 * (2 * r / h + 1), al / h * (5 * r / h) * s**3 / r
        t = 1 + 0.2 * (W / wdp)**4
        for a, b, sign in ((i, j, 1.0), (j, i, -1.0)):
            vol = m / rho[b]
            gam[a] += vol * W
            e = sign * k * vol
            gg[a, 0] += e * dx; gg[a, 1] += e * dy; gg[a, 2] += e * dz
            gc[a, 0] += e * t * dx; gc[a, 1] += e * t * dy; gc[a, 2] += e * t * dz
    for i in range(n):
        out[i] = 0.0
        if gam[i] < 0.4:
            continue
        D = 2.0 * h * math.sqrt(v[i, 0]**2 + v[i, 1]**2 + v[i, 2]**2) * dt
        e = -D * gc[i]
        if gam[i] < 0.9:
            size = math.sqrt(gg[i, 0]**2 + gg[i, 1]**2 + gg[i, 2]**2)
            if size == 0:
                continue
            nn = -gg[i] / size
            e -= (e[0] * nn[0] + e[1] * nn[1] + e[2] * nn[2]) * nn
        size = math.sqrt(e[0]**2 + e[1]**2 + e[2]**2)
        if size > 0.05 * dp:
            e *= 0.05 * dp / size
        if x[i, 2] < 2 * h:
            e[2] = 0.0
        out[i] = e


@njit(cache=False)
def advance(x, v, rho, first, steps, on, form, lx, ly, dp, h, m, c0, g, dt, table, pairs, seen, skin):
    """Steps in the order of wcsph.rs (Solver::step): reset if due, forces, kick, density rate from the new velocity, drift, shift, guard."""
    al, n = alpha_(h), x.shape[0]
    acc, dr, dr0, sh = np.zeros((n, 3)), np.zeros(n), np.zeros(n), np.zeros((n, 3))
    for step in range(first, first + steps):
        far = 0.0
        for i in range(n):
            a = x[i, 0] - seen[i, 0]; b = x[i, 1] - seen[i, 1]; c = x[i, 2] - seen[i, 2]
            far = max(far, a * a + b * b + c * c)
        if far > (0.45 * skin)**2 or step == 0:
            pairs = pairs_of(x, lx, ly, 2 * h + skin)
            seen[:] = x
        if on[RESET] and step % 100 == 0:
            s = kernel_sums(x, pairs, lx, ly, h, table)
            for i in range(n):
                f = x[i, 2] / (2 * h) * (table.shape[0] - 1)
                wall = table[max(int(f), 0), 0] if f < table.shape[0] - 1 else 0.0
                rho[i] = 0.98 * rho[i] + 0.02 * RHO * max(1.0, s[i] * dp**3 + wall)          # sum on the full lattice: 1 / dp^3 to 0.1 % at h = 1.5 dp
        rates(x, v, rho, pairs, on, form, lx, ly, h, al, m, c0, g, table, acc, dr0, False)
        v += dt * acc
        rates(x, v, rho, pairs, on, form, lx, ly, h, al, m, c0, g, table, acc, dr, True)
        rho += dt * dr
        x += dt * v
        if on[SHIFT]:
            shifts(x, v, rho, pairs, lx, ly, h, al, m, dp, dt, table, sh)
            x += sh
        for i in range(n):
            if x[i, 2] < 0:
                x[i, 2] = 1e-5 * dp
                v[i, 2] = max(v[i, 2], 0.0)
    return pairs


def model(dp, flow, off=(), end=None, c0=C0, form=0, keep=(), after=0.1):
    """One run, to `after` s beyond the first particle 12 mm off the film, or to the end."""
    end = end or (1.25 if dp > 0.003 else 0.6)
    h, m = 1.5 * dp, RHO * dp**3
    x, row = start(flow, dp)
    assert len(x) <= 600
    v, rho = np.zeros_like(x), np.full(len(x), RHO)
    v[:, 0] = U
    on = np.ones(6)
    on[list(off)] = 0
    table, t_film, lx, ly = wall_table(h), thickness(flow), NX * dp, NY * dp
    limit = min(0.25 * h / (c0 + U), 0.125 * h * h / NU, 0.25 * math.sqrt(h / GRAV))          # couette.rs, derive
    look = 20
    pairs, seen, step, released, last = np.empty((0, 2), np.int32), x.copy(), 0, None, end
    out = {"particles": len(x), "dt_s": limit, "rows": np.bincount(row).tolist()}
    heights, states = [], {}
    while step * limit < last:
        pairs = advance(x, v, rho, step, look, on, form, lx, ly, dp, h, m, c0, GRAV, limit, table, pairs, seen, 0.3 * dp)
        step += look
        t = step * limit
        if not np.isfinite(x).all() or not np.isfinite(rho).all() or (released is None and np.abs(v).max() > 3):
            return out | {"answer": "unstable", "time_s": t}
        heights.append((t, x[row == row.max(), 2].mean(), x[:, 2].max()))
        for k in keep:
            if k not in states and t >= k:
                states[k] = (x.copy(), c0 * c0 * (rho - RHO))
        if released is None and x[:, 2].max() > t_film + OUT_M:
            released, last = t, t + after
    z = np.array(heights)
    near = int((x[:, 2] < 2.5 * dp).sum())
    at = lambda when: float(np.interp(when, z[:, 0], z[:, 1]) * 1e3)
    return out | {"answer": "off" if released else "holds", "released_s": released, "end_s": step * limit, "within_2.5_spacings_at_the_end": near,
                  "outermost_row_mm": {str(k): at(k) for k in (0.05, 0.1, 0.15, 0.2) if k <= z[-1, 0]}} | ({"states": states} if keep else {})


# ---- part 2: forces on the rows in their places

def rows_at_rest(dp, flow):
    """Means over each row of the pair sums; acceleration across the wall, plus = away from it."""
    h, m = 1.5 * dp, RHO * dp**3
    x, row = start(flow, dp)
    n, t = row.max() + 1, thickness(flow)
    d = x[None] - x[:, None]
    for k, period in ((0, NX * dp), (1, NY * dp)):
        d[..., k] -= period * np.rint(d[..., k] / period)
    r = np.sqrt((d**2).sum(-1))
    with np.errstate(divide="ignore", invalid="ignore"):
        slope = np.where((r > 0) & (r < 2 * h), alpha(h) / h * 5 * r / h * (1 - 0.5 * r / h)**3, 0) * dp**3   # V (-dW)
        out, in_ = np.where(r > 0, slope * d[..., 2] / r, 0), np.where(r > 0, slope / r, 0)
    member = row[:, None] == np.arange(n)
    mean = lambda a: np.array([[(a[member[:, k]][:, member[:, l]]).sum(1).mean() for l in range(n)] for k in range(n)])
    pull, rate = mean(out), mean(in_)                                                        # along z [1/m], and over the distance [1/m2]
    z = (np.arange(n) + 0.5) * dp
    tab = wall_table(h)
    S, G, L, M, T = (np.interp(z, np.linspace(0, 2 * h, len(tab)), tab[:, k], right=0) for k in range(5))
    # a_k = g (1 - T_k) + 2 p_k G_k / rho - sum_l (p_k + p_l) pull_kl / rho
    A = (np.diag(2 * G - pull.sum(1)) - pull) / RHO
    weight = GRAV * (1 - T)
    true_p = -RHO * GRAV * (t - z)
    true_p = np.minimum(true_p, 0.0)
    balance = np.linalg.solve(A, -weight)
    one = np.abs(pull).sum(1) + G
    return {"height_mm": (z * 1e3).tolist(), "filled": [float(min(1, t / dp - k)) for k in range(n)], "acceleration_at_rest_density": weight.tolist(),
            "true_pressure_pa": true_p.tolist(), "acceleration_at_true_pressure": (weight + A @ true_p).tolist(), "pressure_in_balance_pa": balance.tolist(),
            "density_deficit_in_balance_percent": (-balance / C0**2 / RHO * 100).tolist(), "pull_per_pascal": one.tolist(),
            "strength_towards_wall_per_spacing": ((G - pull.sum(1)) * dp).tolist(),
            "evening_out_jump_per_s": (C0 * np.array([slope[member[:, k]].sum(1).mean() for k in range(n)])).tolist(),
            "evening_out_diffusion_per_s": (0.2 * h * C0 * rate.sum(1)).tolist(), "friction_per_s": (2 * NU * rate.sum(1) + 4 * NU * L).tolist(),
            "reset_per_s": 0.02 / (100 * 0.25 * h / (C0 + U))}


def both_agree(dp, flow):
    """The row sums and the time model are written apart: largest difference of their accelerations across the wall [m/s2], at the balance pressures."""
    h, (x, row), q = 1.5 * dp, start(flow, dp), rows_at_rest(dp, flow)
    v, acc, n = np.zeros_like(x), np.zeros_like(x), len(x)
    v[:, 0] = U
    rho = RHO + np.array(q["pressure_in_balance_pa"])[row] / C0**2
    rates(x, v, rho, pairs_of(x, NX * dp, NY * dp, 2 * h), np.ones(6), 0, NX * dp, NY * dp, h, alpha(h), RHO * dp**3, C0, GRAV, wall_table(h), acc, np.zeros(n), False)
    return max(abs(acc[row == k, 2].mean()) for k in range(row.max() + 1))                   # the rows are in balance, so nothing should be left


# ---- the records

def recorded(raw):
    def rec(n):
        return json.loads((raw / n / "record.json").read_text())["couette"]
    s = lambda f: f"{round(100 * f):03d}"
    out = {"first_12_mm_off_s": {k: [rec(f"{n}_{s(f)}")["film"]["thrown_off"]["first_time_s"] for f in FLOWS]
                                 for k, n in {"4": "thin_none", "2": "roll_2mm", "1": "roll_1mm", "4 without wall suction": "thin_suction"}.items()}}
    under = {}
    for ms in (100, 200, 300, 400, 500, 600):
        for f in FLOWS:
            p = np.array(rec(f"grow_{s(f)}_{ms}ms")["film"]["last_layer"])
            z, a = np.hypot(p[:, 0], p[:, 1]) - R, np.degrees(np.arctan2(p[:, 1], p[:, 0])) % 360
            z = z[(a > 255) & (a < 285)] * 1e3
            under.setdefault(str(ms), []).append({"rows_1_and_2": int((z < 2).sum()), "outer": int((z >= 2).sum()), "outer_mean_mm": float(z[z >= 2].mean()) if (z >= 2).any() else None,
                                                  "highest_centre_below_2_mm": float(z[z < 2].max())})
    return out | {"under_the_cylinder_1_mm_one_layer_255_to_285_degrees": under}


def rounded(v):
    if isinstance(v, dict):
        return {k: rounded(q) for k, q in v.items()}
    if isinstance(v, (list, tuple)):
        return [rounded(q) for q in v]
    return float(f"{v:.4g}") if isinstance(v, (float, np.floating)) else v


# ---- everything

FORMS = {"no evening-out under suction": 1, "no pressure jump under suction, diffusion kept": 2}


def jobs():
    """Name of each run: what is changed, spacing, flow."""
    todo = {}
    for f in FLOWS:
        for mm in (4, 2, 1):
            todo["locked", mm, f] = {}
        todo["wall suction off", 4, f] = {"off": (SUCTION,)}
        for mm in (2, 1):
            todo |= {(n, mm, f): {"off": off} for n, off in NAMES.items()}
            todo |= {(f"sound speed {c} m/s", mm, f): {"c0": float(c)} for c in (5, 20)}
        todo |= {(n, mm, f): {"form": k} for n, k in FORMS.items() for mm in (4, 2, 1)}
    return todo


def one(job):
    (name, mm, flow), how = job
    return name, mm, flow, model(mm / 1000, flow, **how)


def judged(rows, rec):
    get = lambda name, mm: [rows[name][str(mm)][k] for k in range(3)]
    late = lambda r: r["released_s"] if r["answer"] == "off" else math.inf if r["answer"] == "holds" else math.nan
    ratio = {str(mm): [late(r) / t for r, t in zip(get("locked", mm), rec["first_12_mm_off_s"][str(mm)])] for mm in (4, 2, 1)}
    suction = [late(a) / late(b) for a, b in zip(get("locked", 4), get("wall suction off", 4))]
    stays = [r["within_2.5_spacings_at_the_end"] / (2 * NX * NY) for r in get("locked", 1)]
    gates = {"time": all(abs(q - 1) <= 0.2 for mm in ("2", "1") for q in ratio[mm]), "suction": all(q >= 1.25 for q in suction), "what falls": all(abs(q - 1) <= 0.05 for q in stays)}
    terms = {}
    for n in NAMES:
        q = {str(mm): [late(a) / late(b) for a, b in zip(get(n, mm), get("locked", mm))] for mm in (2, 1)}
        every = [v for s in q.values() for v in s]
        terms[n] = {"later_by": q, "word": "no answer" if any(math.isnan(v) for v in every) else "named" if min(every) >= 1.5 else "not named"}
    forms = {n: all(r["answer"] == "holds" for mm in (4, 2, 1) for r in get(n, mm)) for n in FORMS}
    sound = {str(mm): [late(a) / late(b) for a, b in zip(get("sound speed 20 m/s", mm), get("sound speed 5 m/s", mm))] for mm in (2, 1)}
    under = rec["under_the_cylinder_1_mm_one_layer_255_to_285_degrees"]
    drift = {"model": [r["outermost_row_mm"]["0.2"] - r["outermost_row_mm"]["0.1"] for r in get("locked", 1)],
             "recorded": [b["outer_mean_mm"] - a["outer_mean_mm"] for a, b in zip(under["100"], under["200"])]}
    return {"time_over_record": ratio, "release_at_20_over_5_m_s_sound_speed": sound, "drift_of_the_outermost_row_0.1_to_0.2_s_mm": drift, "later_with_wall_suction": suction, "left_on_the_wall_over_two_rows": stays, "gates": gates, "model_counts": all(gates.values()), "terms": terms, "change_holds_every_case": forms}


def figure():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    dp, flow, times = 0.001, 0.80, (0.1, 0.25, 0.32)
    locked = model(dp, flow, keep=times)["states"]
    without = model(dp, flow, off=(JUMP, DIFFUSION), end=0.33, keep=times)["states"]
    cmap = LinearSegmentedColormap.from_list("pressure", ["#257de0", "#d9d9d9", "#ec4647"])
    panels = [(locked[t], f"Scheme in use, {t:g} s") for t in times] + [(without[times[-1]], f"Density not evened out, {times[-1]:g} s")]
    fig, axes = plt.subplots(1, 4, figsize=(13.2, 4.3), sharey=True, constrained_layout=True)
    for ax, ((x, p), title) in zip(axes, panels):
        one = x[:, 1] < 2 * dp
        ax.axhspan(-1.2, 0, color="#c9c9c9")
        ax.text(10, -0.6, "wall", ha="center", va="center", fontsize=9, color="#191919")
        dots = ax.scatter(1000 * (x[one, 0] % (NX * dp)), 1000 * x[one, 2], c=p[one], cmap=cmap, vmin=-25, vmax=25, s=42, edgecolors="#666666", linewidths=0.4)
        ax.set(xlim=(0, 20), ylim=(13, -1.2), xlabel="along the wall [mm]")
        ax.set_title(title, fontsize=10.5, loc="left")
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("distance below the wall [mm]")
    fig.colorbar(dots, ax=axes, shrink=0.85).set_label("pressure [Pa], blue = suction", fontsize=9)
    fig.suptitle("Oil hanging under a wall, 1 mm spacing, two of ten layers. Calculated by the host model, not a card run.", fontsize=11)
    fig.savefig(HERE / "slices.png", dpi=110)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", type=Path, default=RAW, help="folder with the raw records of film_causes, read only")
    ap.add_argument("--workers", type=int, choices=(1, 2), default=2)
    ap.add_argument("--figure", action="store_true", help="draw slices.png and nothing else")
    a = ap.parse_args()
    if a.figure:
        return figure()
    apart = {str(mm): max(both_agree(mm / 1000, f) for f in FLOWS) for mm in (4, 2, 1)}
    assert max(apart.values()) < 0.02, apart
    rec, rows = recorded(a.raw), {}
    with multiprocessing.get_context("spawn").Pool(a.workers) as pool:
        for name, mm, flow, r in pool.imap(one, list(jobs().items())):
            print(f"{name:50s} {mm} mm  {flow:.2f}  {r['answer']:9s} {r.get('released_s') or r.get('time_s') or r['end_s']:.3f} s", flush=True)
            rows.setdefault(name, {}).setdefault(str(mm), []).append(r)
    out = {"note": "LLM-built (R26/A74), not expert-reviewed. Calculated by film_release.py; 'recorded' is read from the raw records of film_causes.", "flows": FLOWS,
           "recorded": rec, "rows_in_their_places": {str(mm): {f"{f:.2f}": rows_at_rest(mm / 1000, f) for f in FLOWS} for mm in (4, 2, 1)}, "left_in_balance_by_the_time_model_below_0.02_m_s2": True, "model": rows, "judged": judged(rows, rec)}
    text = json.dumps(rounded(out), indent=1).replace("Infinity", '"never"').replace("NaN", '"no answer"')
    (HERE / "summary.json").write_text(text + "\n")
    print(json.dumps(json.loads(text)["judged"], indent=1))


if __name__ == "__main__":
    main()
