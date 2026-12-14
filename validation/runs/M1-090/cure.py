#!/usr/bin/env python3
"""Added after the variants were planned; no role in the words. What the density terms of the consistent delta-plus scheme would have done to the stored oil, beside what our shift did to its spacing.
cure.py WALLS.bin RAW_OF_M1_085/long -> cure.json. LLM-built. Not a run, no solver code: one step's rate on stored states.

Terms as in eqs. 12 and 29 of arXiv 2511.08700 (which takes them from Sun et al. 2019; that paper itself was not read), with our kernel gradient instead of its matrices and our shift over the step as du:
  d(rho)/dt gets - rho div(du), summed as a difference, + div(rho du), summed as a sum. On paper the two nearly cancel; as sums over particles they do not.
Percent per second of density. The shift opens the gap by `spacing`; a term closes it if it is negative and as large."""
import json, math, pathlib, sys
import budget as B                                                                       # first: it sets the number of threads
import numba as nb
import numpy as np

D, H = B.D, B.H


@nb.njit(parallel=True, cache=True)
def terms(n, x, du, rho, first, order, lo, dim):
    out = np.zeros((n, 2))
    for i in nb.prange(n):
        c = [int((x[i, k] - lo[k]) / (2 * H)) for k in range(3)]
        for ci in range(c[0] - 1, c[0] + 2):
            for cj in range(c[1] - 1, c[1] + 2):
                for ck in range(c[2] - 1, c[2] + 2):
                    cell = (ci * dim[1] + cj) * dim[2] + ck
                    for j in order[first[cell]:first[cell + 1]]:
                        d = (x[j, 0] - x[i, 0], x[j, 1] - x[i, 1], x[j, 2] - x[i, 2])
                        r = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)
                        if j == i or j >= n or r >= 2 * H or r < 1e-12 * H:
                            continue
                        q = r / H
                        f = B.M / rho[j] * B.ALPHA / H * 5 * q * (1 - 0.5 * q) ** 3 / r
                        a = b = 0.0
                        for k in range(3):
                            a += (du[j, k] - du[i, k]) * d[k]
                            b += (rho[j] * du[j, k] + rho[i] * du[i, k]) * d[k]
                        out[i, 0] -= f * a
                        out[i, 1] += f * b / rho[i]
    return out


w, long = np.fromfile(sys.argv[1], "<f8").reshape(-1, 8), pathlib.Path(sys.argv[2])
rows = []
for k in (60, 70, 80, 100, 120, 140, 160, 180, 190, 200):
    t, a = D.F.state(long / f"state_{k:03}.bin")
    x, v, rho = a[:, :3], a[:, 3:6], D.RHO0 + a[:, 6] / D.C0**2
    X = np.vstack([x, B.turned(w, t)[0]])
    g = B.sort(X)
    s = B.shifts(len(x), X, np.linalg.norm(v, axis=1), np.r_[rho, np.zeros(len(w))], 2.0, B.DT, *g, B.LO, B.DIM)
    T = 100 * terms(len(x), X, s / B.DT, rho, *g, B.LO, B.DIM)
    Y = np.vstack([x + s, X[len(x):]])
    S = B.sums(x, X, *g, B.LO, B.DIM)
    move = -100 * np.log(B.sums(Y[:len(x)], Y, *B.sort(Y), B.LO, B.DIM) / S) / B.DT
    row = dict(t_s=t)
    for n, m in B.places(x).items():
        row[n] = dict(spacing=move[m].mean(), difference_term=T[m, 0].mean(), both_terms=T[m].sum(1).mean(), one_reset_would_give_kpa=1e-3 * D.C0**2 * D.RHO0 * (S[m] - 1).mean())
    rows.append(row)
    print(round(t, 3), {n: {q: round(float(z), 2) for q, z in row[n].items()} for n in ("deep", "between", "by_the_disk", "all_low")}, flush=True)
mean = {n: {q: float(f"{np.mean([r[n][q] for r in rows]):.4g}") for q in rows[0][n]} for n in rows[0] if n != "t_s"}
(pathlib.Path(__file__).parent / "cure.json").write_text(json.dumps(dict(note="LLM-built. Ten stored states of M1-085, 0.30 to 1.0 s, mean. Percent per second; no run.", mean=mean), indent=1) + "\n")
print(json.dumps(mean, indent=0))
