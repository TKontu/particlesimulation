#!/usr/bin/env python3
"""M1-029 still-water figure from histories/ and summary.json -> still_water.png. LLM-built (R25/A12). Usage: plot.py"""
import json
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from analyse import HERE, TOL, WINDOW, load

INK, MUTED, GREY = "#1a1a19", "#6b6a66", "#d9d8d3"
COL = {"c50": "#2a78d6", "c80": "#eb6834"}
LAB = {"c50": "c0 = 50 m/s", "c80": "c0 = 80 m/s"}
S = json.loads((HERE / "summary.json").read_text())["runs"]
plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.edgecolor": GREY, "axes.spines.top": False, "axes.spines.right": False})
fig, axs = plt.subplots(1, 3, figsize=(12, 3.9), facecolor="white", constrained_layout=True)
for ax, start, title in ((axs[0], "flat", "Start without pressure: sensor-1 height"), (axs[1], "hyd", "Start at hydrostatic density: sensor-1 height")):
    for c in COL:
        r = S.get(f"{c}_{start}")
        if not r: continue
        head, a = load(f"{c}_{start}")
        g = r["gauges"]["s1_line"]
        ax.plot(a[:, 0], (a[:, head.index("p_s1_pa")] - g["expected_reading_pa"]) / 100, color=COL[c], lw=0.9, label=LAB[c])
        ax.axvspan(r["end_s"] - WINDOW, r["end_s"], ymax=0.03, color=COL[c], alpha=0.6, lw=0)
    b = TOL * g["reference_pa"] / 100
    ax.axhspan(-b, b, color=GREY, alpha=0.6, lw=0, zorder=0)
    ax.set_title(title, loc="left", fontsize=10); ax.set_xlabel("time [s]"); ax.set_xlim(0)
    ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True)
axs[0].set_ylabel("line probe minus known pressure [mb]"); axs[0].legend(frameon=False, loc="upper right", fontsize=8)
axs[1].set_ylabel("line probe minus known pressure [mb]")
ax = axs[2]
ax.axvspan(-100 * TOL, 100 * TOL, color=GREY, alpha=0.6, lw=0, zorder=0); ax.axvline(0, color=MUTED, lw=0.8)
for n, r in S.items():
    c, start = n.split("_")
    v = [g for k, g in r["gauges"].items() if k.endswith("_line") and "deviation_of_reference" in g]
    ax.plot([100 * g["deviation_of_reference"] for g in v], [1e3 * g["y_m"] for g in v], "o-" if start == "hyd" else "s--", color=COL[c], mfc=COL[c] if start == "hyd" else "white", ms=6, lw=1,
            label=f"{LAB[c]}, {'hydrostatic' if start == 'hyd' else 'no-pressure'} start")
ax.set_title("Level in the last 0.25 s, by height", loc="left", fontsize=10); ax.set_xlabel("deviation [% of local ρg(H − y)]"); ax.set_ylabel("height above the floor [mm]")
ax.set_xlim(-3, 3); ax.legend(frameon=False, fontsize=7.5, loc="upper left", bbox_to_anchor=(0, 1)); ax.set_ylim(0, 300)
fig.savefig(HERE / "still_water.png", dpi=110, metadata={"Software": None})
