#!/usr/bin/env python3
"""M1-021 figure from summary.json and histories/ -> first_impact.png. Usage: plot.py"""
import csv, gzip, json
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
INK, MUTED, BLUE, GREY = "#1a1a19", "#6b6a66", "#2a78d6", "#d9d8d3"
S = json.loads((HERE / "summary.json").read_text())
RUNS = {e["run"]: e for e in S["runs"]}
G = [("dp5_c50", "5 mm\nc0 50"), ("dp333_c50", "3.33 mm\nc0 50"), ("dp25_c50", "2.5 mm\nc0 50"), ("dp5_c80", "5 mm\nc0 80")]
plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.edgecolor": GREY, "axes.spines.top": False, "axes.spines.right": False})
fig = plt.figure(figsize=(11, 7.6), facecolor="white")
gs = fig.add_gridspec(2, 4, height_ratios=[1.15, 1], hspace=0.5, wspace=0.16)
for c, (k, title) in enumerate((("line", "Line probe: first peak per run [mb]"), ("area", "4.2 mm area probe: first peak per run [mb]"))):
    ax = fig.add_subplot(gs[0, 2 * c:2 * c + 2])
    ax.axhspan(*S["band_mb"], color="#1baf7a", alpha=0.35, lw=0)
    ax.text(3.45, S["band_mb"][1] + 25, "measured band 75–131 mb", ha="right", fontsize=8, color=MUTED)
    for x, (g, _) in enumerate(G):
        es = [RUNS[m] for m in S["ensembles"][g]["members"]]
        for i, e in enumerate(sorted(es, key=lambda e: e[k]["mb"])):
            dx = (i - (len(es) - 1) / 2) * 0.08
            ax.plot(x + dx, e[k]["mb"], "o", ms=7, mec=BLUE, mew=1.5, mfc="white" if e["stopped"] else BLUE)
        m = S["ensembles"][g][k + "_mb_all"]["mean"]
        ax.plot([x - 0.36, x + 0.36], [m, m], color=INK, lw=1.2, zorder=0)
        ax.text(x + 0.36, m - 35, f"{m:.0f}", va="top", ha="right", fontsize=8)
    ax.set_xticks(range(4), [f"{l}\n{S['ensembles'][g]['runs']} runs,\n{S['ensembles'][g]['stopped']} stopped" for g, l in G])
    ax.set_xlim(-0.5, 3.5); ax.set_ylim(0, 2700); ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True)
    ax.set_title(title, loc="left", fontsize=10)
    if c == 0:
        h = [plt.Line2D([], [], marker="o", ls="", mec=BLUE, mfc=f, ms=7, mew=1.5) for f in (BLUE, "white")] + [plt.Line2D([], [], color=INK, lw=1.2)]
        ax.legend(h, ["full window", "stopped (lower bound)", "ensemble mean"], frameon=False, fontsize=8, loc="upper left")
first = None
for c, (g, l) in enumerate(G):
    ax = first = fig.add_subplot(gs[1, c], sharey=first)
    ax.axhspan(*S["band_mb"], color="#1baf7a", alpha=0.35, lw=0)
    for m in S["ensembles"][g]["members"]:
        with gzip.open(HERE / "histories" / (m.replace("/", "__") + "_s1.csv.gz"), "rt") as f:
            r = [(1e3 * (float(a["t_s"]) - RUNS[m]["arrival_s"]), float(a["p_s1_pa"]) / 100) for a in csv.DictReader(f) if a["p_s1_pa"]]
        ax.plot(*zip(*r), color=BLUE, lw=0.8, alpha=0.6)
    ax.set_xlim(-1, 15); ax.set_ylim(-600, 2700); ax.grid(axis="y", color=GREY, lw=0.6)
    ax.set_title(l.replace("\n", ", "), loc="left", fontsize=9); ax.set_xlabel("time after arrival [ms]")
    ax.tick_params(labelleft=c == 0)
    if c == 0:
        ax.set_ylabel("line probe [mb]")
fig.savefig(HERE / "first_impact.png", dpi=110, bbox_inches="tight")
