#!/usr/bin/env python3
"""M1-047 figure from tracked files -> effect.png (LLM-built). Usage: plot.py"""
import csv, json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

HERE = Path(__file__).resolve().parent
INK, MUTED, BLUE, ORANGE = "#191919", "#666666", "#257de0", "#f47230"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})
S = json.loads((HERE / "summary.json").read_text())
fig, ax = plt.subplots(1, 3, figsize=(12.5, 4.5), constrained_layout=True)
x = [2.5 + 5 * k for k in range(8)] + [50]
for c, col, mark, lab in (("base", ORANGE, "s", "before"), ("walldens", BLUE, "o", "option on")):
    p = S["jet"][c]["pairs"]["by_spacing"]
    for a, k in ((ax[0], "density"), (ax[1], "head")): a.plot(x, p[k], color=col, marker=mark, ms=6, lw=2, label=lab, clip_on=False)
for a, t, y in ((ax[0], "Jet: do the particles fill the space?\n(1 = as full as the density says)", "space filled / space by the density"), (ax[1], "Jet: total head read near the wall\n(should be level)", "head / stagnation")):
    a.axhline(1, color=INK, lw=1, ls="--"); a.set_title(t, fontsize=9, loc="left"); a.set(xlabel="distance from the wall, mm", ylabel=y); a.legend(frameon=False)
ax[0].set_ylim(0.9, 1.01); ax[1].set_ylim(0.95, 1.2)
D, rows = S["dam_break"], []
for c, r in D.items():
    if "10-87" in r["after"]["windows"]: rows.append((c, {k: {v: r[v]["windows"]["10-87"]["over_measured_median"]["box_10mm"][k] for v in ("before", "after")} for k in ("reading", "push")}))
a = ax[2]
for i, (c, q) in enumerate(rows):
    for j, k in enumerate(("reading", "push")):
        y = -(i + j * (len(rows) + 0.6))
        b, n = q[k]["before"], q[k]["after"]
        a.plot([b, n], [y, y], color="#bbbbbb", lw=2, zorder=1)
        a.plot(b, y, "s", color=ORANGE, ms=7); a.plot(n, y, "o", color=BLUE, ms=7)
        a.text(b, y + 0.16, f"{b:.2f}", ha="center", fontsize=8); a.text(n, y - 0.32, f"{n:.2f}", ha="center", fontsize=8)
a.axvline(1, color=INK, lw=1, ls="--"); a.text(1.01, 0.62, "tests", fontsize=8, color=MUTED)
a.set_yticks([-(i + j * (len(rows) + 0.6)) for j in range(2) for i in range(len(rows))], [f"{k}, {c}" for k in ("reading", "push") for c, _ in rows])
a.grid(axis="y", visible=False); a.set(xlim=(0, 2), ylim=(-2 * len(rows) - 0.2, 0.9), xlabel="pressure / measured median")
a.set_title("Dam break, sensor 1, 10-87 ms after arrival\n(push = what the particles press with)", fontsize=9, loc="left")
fig.savefig(HERE / "effect.png", dpi=110, metadata={"Software": None})
