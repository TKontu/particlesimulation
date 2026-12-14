#!/usr/bin/env python3
"""Where the shift thins the oil, mean over the stored states of 0.30 to 1.0 s every 0.02 s: where.py WALLS.bin RAW_OF_M1_085/long -> where.png. LLM-built."""
import pathlib, sys
import numpy as np
import budget as B

D = B.D
w, long = np.fromfile(sys.argv[1], "<f8").reshape(-1, 8), pathlib.Path(sys.argv[2])
E = (np.linspace(0, 0.394, 99), np.linspace(0, 0.1, 26))                              # 4 mm cells, seen along the shaft
mid = lambda x: np.abs(x[:, 2] - D.F.C[2]) < D.F.WID / 2                               # the slice as wide as the disk
made, thin, n = 0, 0, 0
for k in range(60, 201, 4):
    t, a = D.F.state(long / f"state_{k:03}.bin")
    x, v, rho = a[:, :3], a[:, 3:6], D.RHO0 + a[:, 6] / D.C0**2
    X = np.vstack([x, B.turned(w, t)[0]])
    g = B.sort(X)
    s = B.shifts(len(x), X, np.linalg.norm(v, axis=1), np.r_[rho, np.zeros(len(w))], 2.0, B.DT, *g, B.LO, B.DIM)
    Y = np.vstack([x + s, X[len(x):]])
    i = np.flatnonzero(mid(x) & (x[:, 1] < 0.1))
    S0, S1 = B.sums(X[i], X, *g, B.LO, B.DIM), B.sums(Y[i], Y, *B.sort(Y), B.LO, B.DIM)
    h = lambda q: np.histogram2d(x[i, 0], x[i, 1], E, weights=q)[0]
    n, made, thin = n + h(np.ones(len(i))), made - 100 * h(np.log(S1 / S0)) / B.DT, (thin if k > 60 else 0) + (h(1 - S0) if k >= 180 else 0)
    last = (last if k > 180 else 0) + h(np.ones(len(i))) if k >= 180 else 0
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots(2, 1, figsize=(9, 5.6), sharex=True)
full = 2 * 2 * 12.5                                                                  # particles of a full cell in one state
for a, v, m, c, lim, title in ((ax[0], made, n, "RdBu_r", 30, "What shifting does to the spacing, mean 0.30 to 1.0 s [% per second; red: moves oil apart, blue: together]"),
                               (ax[1], thin, last, "Reds", 0.10, "How thin the oil is, mean 0.90 to 1.0 s [missing part of the kernel sum]")):
    q = np.where(m > 0.5 * full * (36 if c == "RdBu_r" else 6), v / np.maximum(m, 1), np.nan)
    im = a.pcolormesh(E[0] * 1e3, E[1] * 1e3, q.T, cmap=c, vmin=-lim if c == "RdBu_r" else 0, vmax=lim)
    fig.colorbar(im, ax=a, fraction=0.025, pad=0.01)
    f = np.linspace(-np.pi, 0, 200)
    a.plot(134 + 80.5 * np.cos(f), 138.4 + 80.5 * np.sin(f), "k", lw=1.2)
    a.plot([264, 264, 344, 344], [100, 0, 0, 100], "k", lw=1.2)
    a.axhline(50, color="k", lw=0.6, ls=":")
    a.set(title=title, ylabel="height [mm]", ylim=(0, 100), aspect="equal")
    a.title.set_fontsize(9.5)
ax[0].text(134, 80, "disk", ha="center")
ax[0].text(304, 50, "tank", ha="center")
ax[1].set_xlabel("[mm]")
fig.tight_layout()
fig.savefig(pathlib.Path(__file__).parent / "where.png", dpi=110, metadata=dict(Software=None))
