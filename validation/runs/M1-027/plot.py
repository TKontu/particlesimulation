#!/usr/bin/env python3
"""M1-027 figure from summary.json, fig20_curves.csv and the M1-021 histories -> history.png. LLM-built (R25/A10). Usage: plot.py"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from compare import A0, BINS, CHI, CLO, CMED, CT, HERE, history

INK, MUTED, BLUE, GREY, GREEN = "#1a1a19", "#6b6a66", "#2a78d6", "#d9d8d3", "#1baf7a"
S = json.loads((HERE / "summary.json").read_text())
G = [("dp5_c50", "5 mm, c0 50"), ("dp333_c50", "3.33 mm, c0 50"), ("dp25_c50", "2.5 mm, c0 50"), ("dp5_c80", "5 mm, c0 80")]
plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.edgecolor": GREY, "axes.spines.top": False, "axes.spines.right": False})
fig, axs = plt.subplots(2, 4, figsize=(12.5, 7.4), sharex=True, sharey="row", height_ratios=[1.35, 1], facecolor="white")
for c, (g, title) in enumerate(G):
    ax, ens = axs[0, c], S["ensembles"][g]
    ax.axvspan(0, 10, color=GREY, alpha=0.35, lw=0)
    for e in (e for e in S["runs"] if e["ensemble"] == g):
        x, p, _ = history(e["run"], e["arrival_ms_from_release"] / 1e3, "line")
        k = x <= 88
        ax.plot(x[k], p[k], color=BLUE, lw=0.7, alpha=0.6)
        if e["stopped"] and e["recorded_after_arrival_ms"] < 88:
            ax.plot(x[k][-1], np.clip(p[k][-1], -45, 295), "o", ms=4.5, mec=BLUE, mfc="white", mew=1.2, zorder=4)
    ax.fill_between(CT - A0, CLO, CHI, color=GREEN, alpha=0.45, lw=0, zorder=3)
    ax.plot(CT - A0, CMED, color=INK, lw=1.4, zorder=3)
    ax.set_ylim(-50, 300); ax.set_xlim(0, 88); ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True)
    ax.set_title(f"{title}\n{ens['full_window']} of {ens['runs']} runs reach 88 ms", loc="left", fontsize=9.5)
    ax = axs[1, c]
    ax.axvspan(0, 10, color=GREY, alpha=0.35, lw=0); ax.axhline(1, color=INK, lw=1.2)
    for a in (CLO, CHI):  # the band relative to the measured median, where it is governed by pressure
        k = (CT - A0 >= 5) & (CT - A0 <= 88)
        ax.plot(CT[k] - A0, a[k] / CMED[k], color=GREEN, lw=1)
    for n, col, mfc in (("line", BLUE, BLUE), ("area", INK, "white")):
        r = [b["full_window_runs"] for b in ens[n]["ratio_to_measured_median_against_time"]]
        x = np.array([(a + b) / 2 for a, b in zip(BINS, BINS[1:])])[3:]
        y = [q["median"] for q in r][3:]
        ax.vlines(x + (1 if n == "area" else -1), [q["min"] for q in r][3:], [q["max"] for q in r][3:], color=col, lw=1)
        ax.plot(x + (1 if n == "area" else -1), y, "o", ms=5, mec=col, mfc=mfc, mew=1.2, label={"line": "line probe", "area": "4.2 mm area probe"}[n])
    ax.set_ylim(-2.8, 4.2); ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True); ax.set_xlabel("time after arrival [ms]")
axs[0, 0].set_ylabel("sensor 1 pressure, line probe [mb]"); axs[1, 0].set_ylabel("our bin mean / measured median")
axs[0, 0].text(24, 282, "first peaks are cut off\n(1047–2531 mb)", fontsize=8, color=MUTED, va="top")
h = [plt.Line2D([], [], color=BLUE, lw=1), plt.Line2D([], [], marker="o", ls="", mec=BLUE, mfc="white"), plt.Line2D([], [], color=INK, lw=1.4), plt.Rectangle((0, 0), 1, 1, color=GREEN, alpha=0.45, lw=0)]
axs[0, 3].legend(h, ["our runs", "run stopped", "measured median", "measured 2.5–97.5 %"], frameon=False, fontsize=8, loc="upper right")
axs[1, 0].legend(frameon=False, fontsize=8, loc="lower right")
fig.tight_layout()
fig.savefig(HERE / "history.png", dpi=110, metadata={"Software": None})
