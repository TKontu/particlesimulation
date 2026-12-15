"""The measure of M1-090 for M1-095: carried density against kernel sum. Host only, f64, 4 threads. LLM-built.

S = kernel sum at an oil particle over its value on the rest lattice, walls counted with their particles.
gap = mean of carried density / rest - mean of S. Plus = thinner than the solver thinks.
Sets: all oil; `inner` = farther than 3 spacings (2h) from every wall (from wall particles when present, or
from the cylinder radii when exact_wall_map is used on the ring), so no wall enters its sum."""
import os
os.environ.setdefault("NUMBA_NUM_THREADS", "4")
import json, math, pathlib
import numba as nb
import numpy as np
from scipy.spatial import cKDTree


def state(p):
    b = np.fromfile(p, "<f8")
    n, w = int(b[0]), int(b[1])
    return float(b[2]), b[3:3 + 7 * n].reshape(n, 7), b[3 + 7 * n:].reshape(w, 3)


@nb.njit(parallel=True, cache=True)
def kernel_sums(x, y, first, near, h, period):
    """Sum of W / W(0) over the neighbours listed for each x."""
    out = np.zeros(len(x))
    for i in nb.prange(len(x)):
        s = 0.0
        for j in near[first[i]:first[i + 1]]:
            a, b, c = y[j, 0] - x[i, 0], y[j, 1] - x[i, 1], y[j, 2] - x[i, 2]
            if period > 0:
                c -= period * round(c / period)
            q = math.sqrt(a * a + b * b + c * c) / h
            if q < 2:
                s += (1 - 0.5 * q) ** 4 * (2 * q + 1)
        out[i] = s
    return out


def lattice(h, dp):
    m = int(2 * h / dp) + 1
    g = np.stack(np.meshgrid(*[np.arange(-m, m + 1) * dp] * 3), -1).reshape(-1, 3)
    q = np.minimum(np.linalg.norm(g, axis=1) / h, 2)
    return ((1 - 0.5 * q) ** 4 * (2 * q + 1)).sum()


def sums(x, walls, h, dp, period):
    """(S of every oil particle, distance to the nearest oil particle, distance to the nearest wall particle)."""
    y = np.vstack([x, walls]) if len(walls) > 0 else x
    if period > 0:
        y = np.vstack([y] + [y[np.abs(y[:, 2] - e) < 2 * h] + [0, 0, s] for e, s in ((0, period), (period, -period))])
    tree = cKDTree(y)
    out = np.zeros(len(x))
    for a in range(0, len(x), 20000):
        near = tree.query_ball_point(x[a:a + 20000], 2 * h, workers=4)
        first = np.r_[0, np.cumsum([len(n) for n in near])]
        out[a:a + 20000] = kernel_sums(x[a:a + 20000], y, first, np.concatenate(near).astype(np.int64), h, 0.0)
    z = np.vstack([x, y[len(x) + len(walls):]]) if period > 0 else x
    nearest = cKDTree(z).query(x, k=2, workers=4)[0][:, 1]
    wall = cKDTree(y[len(x):len(x) + len(walls)]).query(x, workers=4)[0] if len(walls) > 0 else np.full(len(x), np.inf)
    return out / lattice(h, dp), nearest, wall


def box_penetration_spacings(pos, dp):
    """Deepest penetration into housing [0,0.24]x[0,0.24]x[0,0.104] or disk cylinder (spacings, >= 0)."""
    box_hi = np.array([0.24, 0.24, 0.104])
    pen_housing = np.maximum((-pos).max(axis=1), (pos - box_hi).max(axis=1))
    r_disk = np.hypot(pos[:, 0] - 0.12, pos[:, 1] - 0.12)
    pen_disk = np.minimum(0.0805 - r_disk, np.minimum(pos[:, 2] - (0.052 - 0.0125), (0.052 + 0.0125) - pos[:, 2]))
    return max(float(pen_housing.max()), float(pen_disk.max()), 0.0) / dp


def read(run, pick=None, ring_bounds=None, is_box=False):
    """One row per stored state of a run folder of m1083-watch."""
    run = pathlib.Path(run)
    r = json.loads((run / "run.json").read_text())
    rho0, dp, h, c0 = r["mass_kg"] / r["spacing_m"] ** 3, r["spacing_m"], r["h_m"], r["c0_m_s"]
    rows = []
    for f in sorted(run.glob("state_*.bin"))[::pick or 1]:
        t, a, w = state(f)
        S, near, wall = sums(a[:, :3], w, h, dp, r["period_z_m"])
        rho = a[:, 6] / rho0
        if len(w) > 0:
            inner = wall > 3 * dp
        elif ring_bounds is not None:
            r_in, r_out, dp_r = ring_bounds
            rad = np.hypot(a[:, 0], a[:, 1])
            inner = (rad > r_in + 3 * dp_r) & (rad < r_out - 3 * dp_r)
        else:
            inner = np.ones(len(a), bool)
        p = c0 ** 2 * (a[:, 6] - rho0)
        row = dict(
            t_s=t,
            fastest_m_s=float(np.linalg.norm(a[:, 3:6], axis=1).max()),
            clumped=float((near < 0.5 * dp).mean()),
            nearest_mean=float(near.mean() / dp),
            volume_change=float((1 / rho).mean() - 1),
            pressure_mean_pa=float(p.mean()),
            pressure_scatter_pa=float(p.std()),
            pressure_lowest_pa=float(p.min()),
            pressure_highest_pa=float(p.max()),
        )
        if is_box:
            row["deepest_in_wall_spacings"] = box_penetration_spacings(a[:, :3], dp)
        for n, m in (("all", np.ones(len(a), bool)), ("inner", inner)):
            row[n] = dict(
                particles=int(m.sum()),
                carried=float(rho[m].mean()),
                kernel_sum=float(S[m].mean()),
                gap=float(rho[m].mean() - S[m].mean()),
                gap_rms=float(np.sqrt(((rho[m] - S[m]) ** 2).mean())),
            )
        rows.append(row)
    return r, rows
