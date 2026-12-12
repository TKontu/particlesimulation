#!/usr/bin/env python3
"""M1-043 figure from summary.json and budget.csv -> budget.png (LLM-built). Usage: plot.py"""
import csv, json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path

HERE = Path(__file__).resolve().parent
INK, MUTED, BLUE, ORANGE = "#191919", "#666666", "#257de0", "#f47230"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})
R = json.loads((HERE / "summary.json").read_text())["runs"]
fig, ax = plt.subplots(1, 3, figsize=(12.5, 4.6), constrained_layout=True, width_ratios=[1, 1, 0.95])


def bars(a, items, total, title):
    """items: (label, percent, uncertainty or None)"""
    items = items + [("gap (sum)", *total)]
    for i, (n, v, u) in enumerate(items):
        last = i == len(items) - 1
        a.barh(-i, v, color=INK if last else ORANGE if v > 0 else BLUE, height=0.62)
        if u is not None: a.errorbar(v, -i, xerr=u, color=MUTED, lw=1.2, capsize=2)
        a.text(max(v, 0) + (u or 0) + 0.02 * a._span, -i, f"{v:+.1f}".replace("-0.0", "0.0").replace("+0.0", "0.0"), va="center", fontsize=8)
    a.set_yticks([-i for i in range(len(items))], [n for n, *_ in items])
    a.axvline(0, color=INK, lw=1); a.grid(axis="y", visible=False)
    a.set_title(title, fontsize=9, loc="left"); a.set_xlabel("how far it moved density and spacing apart, %")


b = R["base"]
def get(k, t, tot): s = b[k]["shares"][t]; return 100 * s["amount"], 100 * s["half_range"] * tot
w, j = b["wall_gap"], b["whole_jet_gap"]
gw, gj = w["gap"]["mean"], j["gap"]["mean"]
NAMES = {"e": "mirror velocity at the wall (e)", "f_history": "left from the start (f)", "a": "continuity sum (a)", "c": "density diffusion (c)", "b": "pressure-jump term (b)", "d": "shifting (d)"}
ax[0]._span, ax[1]._span = 16, 3.2
bars(ax[0], [(n, *get("wall_gap", t, gw)) for t, n in NAMES.items()] + [("time step, entry (t)", 100 * (w["shares"]["t"]["amount"] + w["shares"]["entry"]["amount"]), None)],
     (100 * gw, 100 * w["gap"]["half_range"]), "Extra gap at the wall, baseline")
early = j["terms_before_0.06_s"]
bars(ax[1], [("shifting, first 0.06 s (d, f)", 100 * early["d"], None), ("shifting, after that (d)", *get("whole_jet_gap", "d", gj)), ("mirror velocity (e)", *get("whole_jet_gap", "e", gj)),
             ("pressure-jump term (b)", 100 * (j["shares"]["b"]["amount"] + early["b"]), None), ("density diffusion (c)", 100 * (j["shares"]["c"]["amount"] + early["c"]), None),
             ("continuity sum, time step (a, t)", 100 * sum(j["shares"][q]["amount"] + early[q] for q in "at"), None)], (100 * gj, 100 * j["gap"]["half_range"]), "Gap of the whole jet (40-60 mm), baseline")
ax[0].set_xlim(-6, 14); ax[1].set_xlim(-0.9, 2.6)
LAB = {"base": "baseline", "noshift": "shifting off", "shepard": "Shepard wall velocity", "adami": "Adami wall pressure"}
runs = [c for c in LAB if c in R and "wall_gap" in R[c]]
for i, (k, col, lab) in enumerate((("box_density_near", ORANGE, "first two spacings at the wall"), ("box_density_far", BLUE, "40-60 mm from the wall"))):
    for n, c in enumerate(runs):
        s = R[c][k]
        ax[2].errorbar(s["mean"], -n - 0.12 + 0.24 * i, xerr=s["half_range"], fmt="o", color=col, ms=6, lw=1.5, label=lab if n == 0 else None)
        ax[2].text(s["mean"], -n - 0.12 + 0.24 * i + (0.1 if i else -0.22), f"{s['mean'] + 1e-9:.3f}", ha="center", fontsize=8)
ax[2].axvline(1.0, color=INK, lw=1, ls="--")
ax[2].set_yticks([-n for n in range(len(runs))], [LAB[c] for c in runs]); ax[2].grid(axis="y", visible=False)
ax[2].set(ylim=(-len(runs) + 0.4, 0.9), xlim=(0.89, 1.03), xlabel="space filled / space by the density")
ax[2].set_title("One option changed (1 = fits)", fontsize=9, loc="left")
ax[2].legend(frameon=False, fontsize=8, loc="upper left")
fig.suptitle("M1-043: at the wall the mirror velocity pushes the density up too fast; in the whole jet shifting spreads the particles without telling the density.", fontsize=10)
fig.savefig(HERE / "budget.png", dpi=110, metadata={"Software": None})
