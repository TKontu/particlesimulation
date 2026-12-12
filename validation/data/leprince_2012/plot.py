#!/usr/bin/env python3
"""Plot of our digitised measured flows (flow_measured.csv) -> flow.png. LLM-built."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

here = Path(__file__).parent
rows = [r for r in csv.DictReader(open(here / "flow_measured.csv"))
        if r["quantity"] == "flow_mL_s" and r["L_mm"] == "130" and r["h_over_Rp"] == "0.25" and r["fluid"] == "oil" and r["T_C"] == "20"]
second = {r["id"]: float(r["value"]) for r in csv.DictReader(open(here / "second_reading.csv"))}
style = {"10": ("#5ba0ee", "D"), "20": ("#257de0", "s"), "30": ("#1757a5", "^"), "40": ("#0c2f5c", "o")}   # one hue, darker = higher window
plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#666666", "xtick.color": "#666666", "ytick.color": "#666666",
                     "text.color": "#191919", "axes.labelcolor": "#666666"})
fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.6), sharey=True, facecolor="white")
for ax, body, title in zip(axes, ("disk1", "gear2"), ("Smooth disc, 161 mm × 25 mm", "Spur gear 2, 165 mm × 24 mm")):
    for h, (color, mark) in style.items():
        p = sorted((int(r["N_rpm"]), float(r["value"])) for r in rows if r["body"] == body and r["H_mm"] == h and r["role"] == "primary")
        if not p:
            continue
        ax.plot(*zip(*p), color=color, lw=2, marker=mark, ms=7, mec="white", mew=1, label=f"H = {h} mm", zorder=3)
    for r in rows:
        if r["body"] == body and r["id"] in second:
            ax.plot(int(r["N_rpm"]), second[r["id"]], "o", ms=13, mfc="none", mec="#666666", mew=1, zorder=2)
    ax.plot([], [], "o", ms=11, mfc="none", mec="#666666", mew=1, ls="none", label="checked by second reading")
    ax.set_title(title, loc="left", fontsize=11)
    ax.set_xlabel("rotational speed, rpm")
    ax.set_xlim(0, 3800)
    ax.set_ylim(0, 205)
    ax.grid(axis="y", color="#e7e7e7", lw=.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="lower left" if body == "disk1" else "upper right", fontsize=9)
axes[0].set_ylabel("measured flow into the collector, mL/s")
axes[0].annotate("recommended first point\n177.5 mL/s at 1000 rpm", (1030, 179), (1500, 190), fontsize=9, va="center",
                 arrowprops=dict(arrowstyle="-", color="#666666"))
axes[0].plot(2500, 157.1, "s", ms=7, mfc="white", mec="#257de0", mew=1.5, zorder=3)
axes[0].annotate("thesis plots 157 here,\nthe paper 147", (2560, 158), (2760, 168), fontsize=9, va="center",
                 arrowprops=dict(arrowstyle="-", color="#666666"))
fig.text(.01, .012, "Values read by us from Leprince et al. 2012 (Figs. 5, 6) and the 2011 thesis (Figs. III-11, III-14). Oil at 20 °C, "
         "immersion h/Rp = 0.25, L = 130 mm.\nH: lower edge of the window above the shaft axis. Reading error ±1 to 1.5 mL/s; "
         "repeatability of the tests: standard deviation 4.9 mL/s on average.", fontsize=8, color="#666666")
fig.tight_layout(rect=(0, .07, 1, 1))
fig.savefig(here / "flow.png", dpi=130, metadata={"Software": None})
