#!/usr/bin/env python3
"""Plot of summary.json (LLM-built). usage: python3 plot.py   -> errors.png"""
import json
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

here = pathlib.Path(__file__).resolve().parent
r = json.loads((here / "summary.json").read_text())
m, d = r["spacings"]["2mm"]["models"], r["d_spacings"]
SERIES = [("wall particles", "wall particles (today)", "#2a78d6", "o"), ("density map, SPlisHSPlasH", "density map, SPlisHSPlasH", "#1baf7a", "s"), ("volume map, SPlisHSPlasH", "volume map, SPlisHSPlasH", "#eda100", "^"),
          ("flat-wall formula", "flat-wall formula", "#008300", "D"), ("exact-wall map", "exact-wall map (recommended)", "#4a3aa7", "v")]
fig, axes = plt.subplots(1, 3, figsize=(12, 4.6), sharey=True, facecolor="#fcfcfb")
for ax, (site, title) in zip(axes, [("rim", "Disk rim"), ("disk edge", "Disk edge"), ("inner corner", "Inner corner")]):
    ax.set_facecolor("#fcfcfb")
    ax.axvspan(-0.5, 0, color="#e9e9e6", lw=0)
    ax.axhline(0.1, color="#52514e", lw=1, ls="--")
    for key, label, colour, mark in SERIES:
        e = m[key]["sites"][site]["G_error_worst"]
        pts = [(x, y) for x, y in zip(d, e) if y >= 1e-3]
        ax.plot(*zip(*pts), color=colour, lw=2, marker=mark, ms=5, mec="#fcfcfb", mew=0.8, label=label)
    ax.set_yscale("log")
    ax.set_ylim(1e-3, 30)
    ax.set_xlim(-0.5, 3)
    ax.set_title(title, loc="left", color="#0b0b0b", fontsize=11)
    ax.set_xlabel("distance from the surface [spacings]", color="#52514e")
    ax.grid(True, axis="y", color="#e1e0d9", lw=0.7)
    ax.tick_params(colors="#52514e")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
axes[0].set_ylabel("worst error of the wall gradient\n(1 = full push of a flat wall)", color="#52514e")
axes[0].text(0.05, 0.072, "limit, from 0.5 on", ha="left", color="#52514e", fontsize=9)
axes[0].text(-0.45, 9, "in the\nwall", color="#52514e", fontsize=9)
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=5, frameon=False, fontsize=9.5)
fig.tight_layout(rect=(0, 0.06, 1, 1))
fig.savefig(here / "errors.png", dpi=110, metadata={"Software": None})
