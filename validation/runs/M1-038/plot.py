#!/usr/bin/env python3
"""M1-038 figure. usage: plot.py <runs dir> <M1-009 runs dir> (reads summary.json and offline.json beside it; frames for the right panel)"""
import csv, gzip, json, sys
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

H = Path(__file__).resolve().parent
runs, old = Path(sys.argv[1]), Path(sys.argv[2])
INK, MUTED, BLUE, ORANGE, PURPLE = "#191919", "#666666", "#257de0", "#f47230", "#8e5bd0"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})
S, OFF = json.loads((H / "summary.json").read_text()), json.loads((H / "offline.json").read_text())
fig, ((a, d), (b, c)) = plt.subplots(2, 2, figsize=(11, 8.6), constrained_layout=True)


def series(fr):
    v = sorted((f["t_s"], f["inside_housing"]) for f in fr.values())
    return [t * 25 / (2 * np.pi) for t, _ in v], [n for _, n in v]


for fill, ls in ((19, "-"), (27, "--")):
    for lab, fr, col in (("as it is", OFF[f"dp1_fill{fill}_m1"], ORANGE), ("no negative wall pressure", S["full"].get(f"wallnn_fill{fill}", {}).get("frames"), BLUE)):
        if fr:
            x, y = series(fr)
            a.plot(x, y, ls, marker="o", ms=5, color=col, lw=2, label=f"{lab}, {fill} mm fill")
x, y = series(S["half"]["floor0_nb384_fill19"]["frames"])
a.plot(x, y, ":", marker="D", ms=5, color=PURPLE, lw=2, label="no pull in the force (floor0), 19 mm: thick liquid, no film")


def curve(p):
    with (gzip.open if p.suffix == ".gz" else open)(p, "rt") as f:
        v = [(float(r[0]), float(r[2]) * 1e3) for r in list(csv.reader(f))[1:]]
    return [t * 25 / (2 * np.pi) for t, _ in v], [m for _, m in v]


for fill, ls in ((19, "-"), (27, "--")):
    d.plot(*curve(H / f"../M1-009/records/dp1_fill{fill}_m1.csv"), ls, color=ORANGE, lw=2, label=f"as it is, {fill} mm fill")
    d.plot(*curve(H / f"histories/full_wallnn_fill{fill}.csv.gz"), ls, color=BLUE, lw=2, label=f"no negative wall pressure, {fill} mm fill")
d.set(xlabel="gear revolutions", ylabel="captured liquid, g", title="The setting also changes what is captured")
d.legend(frameon=False, fontsize=8, loc="upper left")
a.set(ylim=(-15, 640))
a.set(xlabel="gear revolutions", ylabel="particles inside the housing walls", title="Particles inside the walls")
a.legend(frameon=False, fontsize=8, loc="upper left")


def wall_slab(p):
    q = np.array([l[2:].split(",")[:3] for l in open(p) if l[0] == "f"], float) * 1e3
    return q[(q[:, 2] < 3) & (q[:, 0] < 30)]


for ax, p, col, t in ((b, old / "frames_dp1_fill19_m1/frame_2_end.csv", ORANGE, "As it is"), (c, runs / "full/wallnn_fill19/frames/frame_2_end.csv", BLUE, "No negative wall pressure")):
    q = wall_slab(p)
    ax.axvspan(-1, 0, color="#dddddd", lw=0)
    ax.axvline(0, color=INK, lw=1)
    i = q[:, 2] < 0
    ax.plot(q[~i, 2], q[~i, 1], ".", ms=3, color="#9a9a9a")
    ax.plot(q[i, 2], q[i, 1], "o", ms=4, color=col, mec="white", mew=0.4)
    ax.set(xlim=(-1, 3), ylim=(0, 20), xlabel="distance from the side wall z = 0, mm", ylabel="height, mm", title=f"{t}: {i.sum()} inside")
    ax.text(-0.95, 19.3, "wall", fontsize=8, va="top")
fig.suptitle("M1-038: a thin film left on the side wall sinks into it. \nBelow: 19 mm fill after 24 revolutions, liquid at x below 30 mm, seen along the wall.", fontsize=10)
fig.savefig(H / "wall_entry.png", dpi=110, metadata={"Software": None})
