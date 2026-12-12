#!/usr/bin/env python3
"""M1-043 step 1 (LLM-built): rate of each term of RULES.md from one saved state, with its own pair code (numpy). Pairs from M1-041 state.py.
offline.py states <M1-041 raw base dir>   -> offline.csv: rates per bin, 1/s
offline.py pairs <dir with pair_t*.bin>   -> prints the largest difference from the single steps of budget/ (offline_check.json)"""
import csv, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "M1-041")]
import state as S
TERMS = ["a", "b", "c", "d", "e_ghost", "e_jump"]
DP, H, NZ, LAYERS, DELTA, SHIFT = 0.005, 0.0075, 10, 3, 0.1, 2.0


def rates(x, v, rho, v1, dt, delta=DELTA, shift=SHIFT):
    """-> State, {term: 1/s per fluid particle of the region}. Valid from 2h inside the region (for d: 4h)."""
    s = S.State(x, v, rho, DP, H, LAYERS, NZ)
    i, j, w, r, n = s.i, s.j, s.wall, s.r, len(s.x)
    f = ~w
    def both(q, sign=1):            # value for i from every pair, and for j (fluid) with the given symmetry
        return np.bincount(i, q, n) + sign * np.bincount(j[f], q[f], n)
    g, v0 = -S.dkernel(r, H), DP ** 3
    vel = np.vstack([s.v, np.zeros((n - s.nf, 3))])
    du = np.einsum("ij,ij->i", vel[i] - vel[j], s.e)               # real wall velocity 0
    W = S.kernel(r, H)
    sumw = v0 * (S.alpha(H) + both(W))
    vol = np.r_[s.vol[: s.nf], np.full(n - s.nf, v0)]
    plain = np.bincount(i, vol[j] * du * g, n) + np.bincount(j[f], (vol[i] * du * g)[f], n)
    ns = v0 * both(du * g) / sumw
    ghost = np.bincount(i[w], (vol[j] * du * g)[w], n)             # mirror: twice the real closing speed
    jf = np.where(w, 0, j)
    rb = 0.5 * (s.rho[i] + s.rho[jf])
    jump = (s.p[i] - s.p[jf]) / (rb * S.C0) * g
    b = np.bincount(i[f], (-vol[j] * jump)[f], n) + np.bincount(j[f], (vol[i] * jump)[f], n)
    psi = 2 * delta * H * S.C0 * (s.rho[jf] - s.rho[i]) * g / r
    c = np.bincount(i[f], (psi * vol[j] / s.rho[i])[f], n) - np.bincount(j[f], (psi * vol[i] / s.rho[jf])[f], n)
    ej = np.bincount(i[w], (-v0 * np.minimum(s.p[i], 0) / (s.rho[i] * S.C0) * g)[w], n)
    out = {"a": plain - ns, "b": b, "c": c, "e_ghost": ghost, "e_jump": ej}
    rate = (plain + ghost + b + c + ej)[: s.nf]
    if not shift: return s, {k: q[: s.nf] for k, q in out.items()} | {"d": np.zeros(s.nf)}
    # the shift, from the positions after the drift and the new density
    u1, rho1 = v1[s.ids], s.rho * (1 + dt * rate)
    move = np.vstack([dt * u1, np.zeros((n - s.nf, 3))])
    d = s.d + move[j] - move[i]
    r = np.linalg.norm(d, axis=1)
    vol = np.r_[S.RHO * v0 / rho1, np.full(n - s.nf, v0)]
    W, g = S.kernel(r, H), -S.dkernel(r, H) / r
    tt = 1 + 0.2 * (W / S.kernel(DP, H)) ** 4
    def grad(q): return np.stack([np.bincount(i, vol[j] * q * d[:, k], n) - np.bincount(j[f], (vol[i] * q * d[:, k])[f], n) for k in range(3)], 1)
    gam = vol * S.alpha(H) + np.bincount(i, vol[j] * W, n) + np.bincount(j[f], (vol[i] * W)[f], n)
    gg, gc = grad(g), grad(g * tt)
    e = -(SHIFT * H * dt * np.r_[np.linalg.norm(u1, axis=1), np.zeros(n - s.nf)])[:, None] * gc
    surf = gam < 0.9
    nn = -gg / np.maximum(np.linalg.norm(gg, axis=1), 1e-300)[:, None]
    e[surf] -= ((e * nn).sum(1)[:, None] * nn)[surf]
    e[gam < 0.4] = 0
    m = np.linalg.norm(e, axis=1)
    e *= np.minimum(1, 0.05 * DP / np.maximum(m, 1e-300))[:, None]
    def ln_s(d): return np.log(S.alpha(H) + both(S.kernel(np.linalg.norm(d, axis=1), H)))
    out["d"] = -(ln_s(d + e[j] - e[i]) - ln_s(d)) / dt
    return s, {k: q[: s.nf] for k, q in out.items()}


def regions(s):
    dist, strip = S.LX - s.x[: s.nf, 0], np.abs(s.x[: s.nf, 1] - S.AXIS) < S.HALF
    return {n: strip & (dist >= a) & (dist < b) for n, a, b in S.bins(DP)}


def read_pair(f):
    q = np.fromfile(f, "<f8")
    n, t, dt = int(q[0]), q[1], q[2]
    a, b = q[3: 3 + 14 * n].reshape(2, n, 7)
    return a, b, q[3 + 14 * n:].reshape(n, 7), t, dt


if __name__ == "__main__":
    d = Path(sys.argv[2])
    if sys.argv[1] == "states":
        rows = []
        for f in sorted(d.glob("state_t*.bin")):
            x, v, rho, v1, _, dt = S.read_state(f)
            s, q = rates(x, v, rho, v1, dt)
            for n, m in regions(s).items(): rows.append(["base", f.stem[7:], n, int(m.sum())] + [f"{q[k][m].mean():.6g}" if m.any() else "nan" for k in TERMS])
        with open(HERE / "offline.csv", "w") as o: csv.writer(o, lineterminator="\n").writerows([["case", "t_s", "bin", "n"] + TERMS] + rows)
    else:
        res = {}
        for f in sorted(d.glob("pair_t*.bin")):
            a, b, one, t, dt = read_pair(f)
            s, q = rates(a[:, :3], a[:, 3:6], a[:, 6], b[:, 3:6], dt)
            if not s.nf: continue
            m = (S.LX - s.x[: s.nf, 0] < 0.06) & (np.abs(s.x[: s.nf, 1] - S.AXIS) < S.HALF)
            res[f.stem[6:]] = {k: [float(f"{np.abs(q[k][m] - one[s.ids][m][:, c] / dt).max():.1e}"), float(f"{np.abs(one[s.ids][m][:, c] / dt).max():.1e}")] for c, k in enumerate(TERMS)} if m.any() else None
        (HERE / "offline_check.json").write_text(json.dumps({"what": "largest difference and largest value, 1/s, offline.py against one step of budget/", "times": res}, indent=1) + "\n")
        print(json.dumps(res, indent=1))
