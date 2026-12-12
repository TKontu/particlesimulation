#!/usr/bin/env python3
"""M1-041 figure from summary.json -> cause.png (LLM-built). Usage: plot.py"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path

HERE = Path(__file__).resolve().parent
INK, MUTED, BLUE, ORANGE = "#191919", "#666666", "#257de0", "#f47230"
NAME = {"base": "baseline", "shepard": "ghost velocity Shepard", "h12": "h = 1.2 spacings", "h18": "h = 1.8 spacings"}
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})
S = json.loads((HERE / "summary.json").read_text())["runs"]
fig = plt.figure(figsize=(11, 5.6), constrained_layout=True)
left, right = fig.subfigures(1, 2, width_ratios=[1.25, 1])
ax = left.subplots(2, 2, sharex=True, sharey=True)
x = np.r_[np.arange(8) + 0.5, 10]
for a, (c, n) in zip(ax.flat, NAME.items()):
    q = S[c]["pairs"]["by_spacing"]
    for k, col, mark, lab in (("head", ORANGE, "o", "as read (carried pressure)"), ("head_by_push", BLUE, "D", "as pushed (sum of pair forces)")):
        a.plot(x[:8], q[k][:8], "-", color=col, lw=1.8, marker=mark, ms=4.5, label=lab)
        a.plot(x[8:], q[k][8:], mark, color=col, ms=4.5)
    a.axhline(1, color=INK, lw=1, ls=":")
    a.set_title(n, fontsize=9, loc="left")
    a.set_xticks([0, 2, 4, 6, 8, 10], ["0", "2", "4", "6", "8", "40-60\nmm"])
left.supxlabel("distance from the wall, particle spacings (5 mm)", fontsize=9, color=MUTED)
left.supylabel("total head on the axis / stagnation pressure", fontsize=9, color=MUTED)
left.legend(*ax[0, 0].get_legend_handles_labels(), frameon=False, fontsize=8, loc="outside upper center", ncols=2)
b = right.subplots()
p = S["base"]["pairs"]
R = [("H1 sparser particles:\nby the push (decides)", p["H1"]["share_by_push"], p["H1"]["verdict"]), ("H1, by density alone", p["H1"]["share_by_density_alone"], "beside"),
     ("H2 ghost velocity Shepard", S["shepard"]["share_removed"], S["shepard"]["share_removed"]["verdict"]), ("H3 h = 1.2 spacings", S["h12"]["share_removed"], S["h12"]["share_removed"]["verdict"]),
     ("H3 h = 1.8 spacings", S["h18"]["share_removed"], S["h18"]["share_removed"]["verdict"]), ("H4 dissipation term", p["H4"]["signed_share"], p["H4"]["verdict"])]
for i, (n, s, v) in enumerate(R[::-1]):
    b.errorbar(s["mean"], i, xerr=s.get("half_range", s.get("uncertainty")), fmt="o", color=BLUE, ms=6, lw=1.6)
    b.text(s["mean"], i + 0.2, v, ha="center", fontsize=8, bbox={"fc": "white", "ec": "none", "pad": 1})
b.axvline(0, color=INK, lw=1, ls="--"); b.axvline(0.5, color=MUTED, lw=1, ls=":")
b.set_yticks(range(len(R)), [r[0] for r in R][::-1]); b.grid(axis="y", visible=False)
b.set(xlabel="share of the layer explained\n(1 = all, dotted = half, negative = grows)", ylim=(-0.5, len(R) - 0.4), xlim=(-1.1, 1.6))
fig.suptitle("M1-041: steady jet on a wall. The excess head at the wall is in the pressure reading, not in the push of the particles.", fontsize=10)
fig.savefig(HERE / "cause.png", dpi=110, metadata={"Software": None})
