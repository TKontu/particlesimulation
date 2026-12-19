#!/usr/bin/env python3
"""Plot of step34_summary.json: time per step and memory order over simulated time (R26 planner, LLM-built, not expert-reviewed).

usage: python3 -I step34_slowdown_plot.py       writes step34_slowdown.png beside this file"""
import json, pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = pathlib.Path(__file__).resolve().parent
RUNS = {"base_3mm": ("3 mm", "#257de0"), "base_2mm": ("2 mm", "#f47230"), "base_1.5mm": ("1.5 mm", "#00b894")}
INK, SOFT = "#191919", "#666666"
d = json.loads((HERE / "step34_summary.json").read_text())

plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.edgecolor": "#cccccc"})
fig, (a, b) = plt.subplots(1, 2, figsize=(9.6, 3.9), constrained_layout=True)
for run, (name, colour) in RUNS.items():
    t = [r for r in d["time_per_step"] if r["run"] == run]
    x, y = [(r["from_s"] + r["to_s"]) / 2 for r in t], [r["us_per_step_per_1000_particles"] for r in t]
    a.plot(x, y, color=colour, lw=2, marker="o", ms=5, mec="white", mew=1, label=name)
    a.annotate(name, (x[-1], y[-1]), xytext=(7, 0), textcoords="offset points", va="center")
    m = d["memory_order"][run]
    x, y = [r["time_s"] for r in m], [r["lines_per_particle"] for r in m]
    b.plot(x, y, color=colour, lw=2, marker="o", ms=5, mec="white", mew=1, label=name)
m = d["memory_order"]["base_2mm"]
b.plot([r["time_s"] for r in m], [r["lines_per_particle_if_in_cell_order"] for r in m], color=SOFT, lw=1.5, ls=(0, (4, 3)), label="2 mm, sorted by cell")
a.set_title("Time per step and 1000 particles [µs]", loc="left", fontsize=10.5)
b.set_title("Memory touched per particle [128-byte lines]", loc="left", fontsize=10.5)
b.legend(frameon=False, loc="upper left")
for ax in (a, b):
    ax.set(xlabel="simulated time [s]", xlim=(0, 5.2))
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", color="#e8e8e8", lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
fig.savefig(HERE / "step34_slowdown.png", dpi=150, metadata={"Software": None})
