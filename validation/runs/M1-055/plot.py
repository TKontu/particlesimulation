#!/usr/bin/env python3
"""M1-055 figure from tracked files -> near.png (LLM-built). Usage: plot.py"""
import gzip, json
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
INK, MUTED = "#191919", "#666666"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})
J = json.loads((HERE / "summary.json").read_text())["jet"]
SETS = [s for s in (("jet_off", "#f47230", "old rule", "../M1-052/histories/jet_off_count.csv.gz", "s"), ("within_1.25", "#7a4fc0", "new, within 1.25 spacings", "histories/jet_1.25_count.csv.gz", "D"),
                    ("within_1.0", "#14927a", "new, within 1 spacing", "histories/jet_1.0_count.csv.gz", "^"), ("jet_on", "#257de0", "M1-047 rule", "../M1-052/histories/jet_on_count.csv.gz", "o")) if s[0] in J]
fig, ax = plt.subplots(1, 3, figsize=(12.5, 4.3), constrained_layout=True, gridspec_kw={"width_ratios": [1.7, 1, 1]})
a = ax[0]
for k, col, lab, f, m in SETS:
    d = np.loadtxt(gzip.open(HERE / f, "rt"), delimiter=",", skiprows=1)
    a.plot(d[:, 0] / 1e3, d[:, 1], color=col, lw=2, label=lab)
    a.plot(d[-1, 0] / 1e3, d[-1, 1], m, color=col, ms=7, clip_on=False)
for y, s in ((4, "kept: at most 4"), (48, "not kept: from 48")): a.axhline(y, color=INK, lw=1, ls="--"); a.text(0.01, y + 1.2, s, fontsize=8)
a.set(xlim=(0, 0.97), ylim=(0, 100), xlabel="time, s", ylabel="particles beyond the wall plane")
a.set_title("Liquid inside the plate (of 116 000 particles)", fontsize=9, loc="left")
h, l = a.get_legend_handles_labels()
a.legend(h[::-1], l[::-1], frameon=False, loc="upper left", bbox_to_anchor=(0, 0.98))
for a, key, limit, title in ((ax[1], "wall_gap", 0.0265, "Density gap at the wall, ln"), (ax[2], "pressure_layer", 0.065, "Pressure layer, share of stagnation")):
    for i, (k, col, lab, _, m) in enumerate(SETS):
        v = J[k]["wall"][key]
        a.errorbar(v["mean"], i, xerr=v["half_range"], fmt=m, color=col, ms=8, lw=2, capsize=3)
        a.text(v["mean"], i + 0.17, f"{v['mean']:.3f}", ha="center", fontsize=8)
    a.axvline(limit, color=INK, lw=1, ls="--"); a.text(limit, len(SETS) - 0.42, " limit", fontsize=8)
    a.axvline(0, color=MUTED, lw=0.8)
    a.set(ylim=(-0.5, len(SETS) - 0.2), yticks=range(len(SETS)), xlabel="0.15-0.30 s, mean and half range")
    a.set_yticklabels([s[2].replace("new, ", "") for s in SETS] if a is ax[1] else [])
    a.set_title(title, fontsize=9, loc="left"); a.grid(axis="y", visible=False)
fig.savefig(HERE / "near.png", dpi=110, metadata={"Software": None})
