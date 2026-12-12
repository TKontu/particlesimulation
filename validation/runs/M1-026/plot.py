#!/usr/bin/env python3
"""M1-026 figure from summary.json and the M1-021 histories -> impulse.png. LLM-built (R25/A9). Usage: plot.py"""
import json
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from score import load

HERE = Path(__file__).resolve().parent
INK, MUTED, BLUE, GREY, GREEN = "#1a1a19", "#6b6a66", "#2a78d6", "#d9d8d3", "#1baf7a"
S = json.loads((HERE / "summary.json").read_text())
LO, HI = S["reference_mb_s"]["range_fig24"]
G = [("dp5_c50", "5 mm\nc0 50"), ("dp333_c50", "3.33 mm\nc0 50"), ("dp25_c50", "2.5 mm\nc0 50"), ("dp5_c80", "5 mm\nc0 80")]
plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.edgecolor": GREY, "axes.spines.top": False, "axes.spines.right": False})
fig = plt.figure(figsize=(11, 7.8), facecolor="white")
gs = fig.add_gridspec(2, 4, height_ratios=[1.1, 1], hspace=0.55, wspace=0.16)


def reference(ax):
    ax.axhspan(LO, HI, color=GREEN, alpha=0.2, lw=0)
    ax.axhline(5.15, color=GREEN, lw=1.4)


for c, (k, title) in enumerate((("a", "(a) paper's definition, over rt + st around the peak [mb·s]"), ("b", "(b) ours, 88 ms from arrival [mb·s]"))):
    ax = fig.add_subplot(gs[0, 2 * c:2 * c + 2])
    reference(ax)
    if c == 0:
        ax.text(3.48, 5.25, "measured median 5.15", ha="right", va="bottom", fontsize=8, color=MUTED)
        ax.text(3.48, HI - 0.1, f"measured 2.5–97.5 %: {LO:.2f}–{HI:.2f}", ha="right", va="top", fontsize=8, color=MUTED)
    for x, (g, _) in enumerate(G):
        full = [e for e in S["runs"] if e["ensemble"] == g and e["line"]["b"]]
        for n, off, col in (("line", -0.19, BLUE), ("area", 0.19, INK)):
            v = sorted(e[n][k]["impulse"] for e in full)
            ax.plot(x + off + (np.arange(len(v)) - (len(v) - 1) / 2) * 0.045, v, "o", ms=5.5, mec=col, mew=1.3, mfc=col if n == "line" else "white")
    ax.set_xticks(range(4), [f"{l}\nn = {S['ensembles'][g]['full_window']} of {S['ensembles'][g]['runs']}" for g, l in G])
    ax.set_xlim(-0.5, 3.5); ax.set_ylim(0, 11.5); ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True)
    ax.set_title(title, loc="left", fontsize=10)
    if c == 0:
        h = [plt.Line2D([], [], marker="o", ls="", mec=m, mfc=f, ms=5.5, mew=1.3) for m, f in ((BLUE, BLUE), (INK, "white"))]
        ax.legend(h, ["line probe", "4.2 mm area probe"], frameon=False, fontsize=8, loc="upper left")
first = None
for c, (g, l) in enumerate(G):
    ax = first = fig.add_subplot(gs[1, c], sharey=first)
    reference(ax)
    for e in (e for e in S["runs"] if e["ensemble"] == g):
        t, p = load(e["run"])
        k = (t >= e["arrival_s"]) & (t <= e["arrival_s"] + 0.088)
        x, y = 1e3 * (t[k] - e["arrival_s"]), np.nan_to_num(p["line"][k]) / 100
        s = np.concatenate(([0], np.cumsum((y[1:] + y[:-1]) / 2 * np.diff(x) / 1e3)))
        ax.plot(x, s, color=BLUE, lw=1, alpha=0.75)
        if e["stopped"]:
            ax.plot(x[-1], s[-1], "o", ms=4.5, mec=BLUE, mfc="white", mew=1.2)
    ax.set_xlim(0, 88); ax.set_ylim(-2, 11.5); ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True)
    ax.set_title(l.replace("\n", ", "), loc="left", fontsize=9); ax.set_xlabel("time after arrival [ms]"); ax.tick_params(labelleft=c == 0)
    if c == 0:
        ax.set_ylabel("line-probe impulse so far [mb·s]")
        ax.text(14, -1, "open circle: run stopped", fontsize=8, color=MUTED)
fig.savefig(HERE / "impulse.png", dpi=110, bbox_inches="tight", metadata={"Software": None})
