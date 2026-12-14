"""The measure of M1-090 for the cases of M1-083: carried density against kernel sum. Host only, f64, 4 threads. LLM-built.

S = kernel sum at an oil particle over its value on the rest lattice, walls counted with their particles. gap = mean of carried density / rest - mean of S. Plus = thinner than the solver thinks.
Sets: all oil; `inner` = farther than 3 spacings (the kernel's reach) from every wall particle, so no wall enters its sum."""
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
    y = np.vstack([x, walls])
    if period > 0:                                                              # copies across the periodic side, for the search only
        y = np.vstack([y] + [y[np.abs(y[:, 2] - e) < 2 * h] + [0, 0, s] for e, s in ((0, period), (period, -period))])
    tree = cKDTree(y)
    out = np.zeros(len(x))
    for a in range(0, len(x), 20000):
        near = tree.query_ball_point(x[a:a + 20000], 2 * h, workers=4)
        first = np.r_[0, np.cumsum([len(n) for n in near])]
        out[a:a + 20000] = kernel_sums(x[a:a + 20000], y, first, np.concatenate(near).astype(np.int64), h, 0.0)
    oil = np.ones(len(x), bool)
    z = np.vstack([x, y[len(x) + len(walls):]]) if period > 0 else x
    nearest = cKDTree(z).query(x, k=2, workers=4)[0][:, 1]
    wall = cKDTree(y[len(x):]).query(x, workers=4)[0] if len(y) > len(x) else np.full(len(x), np.inf)
    return out / lattice(h, dp), nearest, wall


def read(run, pick=None):
    """One row per stored state of a run folder of m1083-watch."""
    run = pathlib.Path(run)
    r = json.loads((run / "run.json").read_text())
    rho0, dp, h, c0 = r["mass_kg"] / r["spacing_m"] ** 3, r["spacing_m"], r["h_m"], r["c0_m_s"]
    rows = []
    for f in sorted(run.glob("state_*.bin"))[::pick or 1]:
        t, a, w = state(f)
        S, near, wall = sums(a[:, :3], w, h, dp, r["period_z_m"])
        rho, inner = a[:, 6] / rho0, wall > 3 * dp
        p = c0**2 * (a[:, 6] - rho0)
        row = dict(t_s=t, fastest_m_s=float(np.linalg.norm(a[:, 3:6], axis=1).max()), clumped=float((near < 0.5 * dp).mean()), nearest_mean=float(near.mean() / dp), volume_change=float((1 / rho).mean() - 1),
                   pressure_mean_pa=float(p.mean()), pressure_scatter_pa=float(p.std()), pressure_lowest_pa=float(p.min()), pressure_highest_pa=float(p.max()))
        for n, m in (("all", np.ones(len(a), bool)), ("inner", inner)):
            row[n] = dict(particles=int(m.sum()), carried=float(rho[m].mean()), kernel_sum=float(S[m].mean()), gap=float(rho[m].mean() - S[m].mean()), gap_rms=float(np.sqrt(((rho[m] - S[m]) ** 2).mean())))
        rows.append(row)
    return r, rows


if __name__ == "__main__":
    import sys
    for d in sys.argv[2:]:
        r, rows = read(d, int(sys.argv[1]))
        print(d.rsplit("/", 1)[-1], "stopped:", r["stopped"], f"{r['ms_per_step']:.2f} ms/step")
        for q in rows:
            print(f"{q['t_s']:.3f} u {q['fastest_m_s']:6.2f} clump {100*q['clumped']:.2f}% p {q['pressure_mean_pa']:10.0f} +- {q['pressure_scatter_pa']:8.0f} | all {100*(q['all']['carried']-1):7.3f} {100*(q['all']['kernel_sum']-1):7.3f} gap {100*q['all']['gap']:7.3f} | inner {100*(q['inner']['carried']-1):7.3f} {100*(q['inner']['kernel_sum']-1):7.3f} gap {100*q['inner']['gap']:7.3f} ({q['inner']['particles']})")
