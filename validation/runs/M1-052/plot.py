#!/usr/bin/env python3
"""M1-052 figure from tracked files -> leak.png (LLM-built). Usage: plot.py"""
import gzip, json
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
INK, MUTED, BLUE, ORANGE = "#191919", "#666666", "#257de0", "#f47230"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})
G = json.loads((HERE / "summary.json").read_text())["gear"]
fig, ax = plt.subplots(1, 3, figsize=(12.5, 4.3), constrained_layout=True)
a = ax[0]
for c, col, lab in (("jet_off", ORANGE, "switch off"), ("jet_on", BLUE, "switch on")):
    d = np.loadtxt(gzip.open(HERE / f"histories/{c}_count.csv.gz", "rt"), delimiter=",", skiprows=1)
    a.plot(d[:, 0] / 1e3, d[:, 1], color=col, lw=2, label=lab)
for y, s in ((4, "kept: at most 4"), (48, "not kept: from 48")): a.axhline(y, color=INK, lw=1, ls="--"); a.text(0.01, y + 1.2, s, fontsize=8)
a.axvline(0.32, color=MUTED, lw=1, ls=":"); a.text(0.327, 92, "M1-047\nended here", fontsize=8, color=MUTED, va="top", ha="left")
a.set(xlim=(0, 0.96), ylim=(0, 100), xlabel="time, s", ylabel="particles beyond the wall plane"); a.set_title("Jet: liquid inside the plate (of 116 000 particles)", fontsize=9, loc="left")
a.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, 0.88))
rev = lambda t: 25.0 * max(t - 0.025, 0) / (2 * np.pi)      # 25 rad/s after a 0.05 s ramp


def line(a, run, key, **k):
    f = sorted(G[run]["frames"].values(), key=lambda r: r["t_s"])
    a.plot([rev(r["t_s"]) for r in f], [r[key] for r in f], lw=2, ms=6, clip_on=False, **k)


for run, k in (("12rev_base_19", dict(color=ORANGE, marker="s", label="switch off")), ("12rev_on_19", dict(color=BLUE, marker="o", label="switch on")),
               ("24rev_on+wallnn_19", dict(color=INK, marker="^", label="switch on, no negative wall pressure"))): line(ax[1], run, "inside_housing", **k)
ax[1].set(xlim=(0, 25), ylim=(0, 600), xlabel="revolutions", ylabel="particles inside the housing walls"); ax[1].set_title("Gear, 19 mm fill: liquid inside the housing", fontsize=9, loc="left"); ax[1].legend(frameon=False, fontsize=8, loc="upper right", bbox_to_anchor=(1.02, 0.5))
for run, k in (("24rev_wallnn_19", dict(color=ORANGE, marker="s", label="switch off, 19 mm")), ("24rev_on+wallnn_19", dict(color=BLUE, marker="o", label="switch on, 19 mm")),
               ("24rev_wallnn_27", dict(color=ORANGE, marker="s", mfc="white", ls="--", label="switch off, 27 mm")), ("24rev_on+wallnn_27", dict(color=BLUE, marker="o", mfc="white", ls="--", label="switch on, 27 mm"))):
    if G.get(run, {}).get("status") == "completed": line(ax[2], run, "closest_liquid_to_a_housing_wall_over_dp", **k)
ax[2].axhline(0, color=INK, lw=1, ls="--"); ax[2].text(0.3, 0.008, "wall surface", fontsize=8)
ax[2].set(xlim=(0, 25), xlabel="revolutions", ylabel="gap of the closest particle, spacings"); ax[2].set_title("Gear, no negative wall pressure: how close does it get?", fontsize=9, loc="left"); ax[2].legend(frameon=False)
fig.savefig(HERE / "leak.png", dpi=110, metadata={"Software": None})
