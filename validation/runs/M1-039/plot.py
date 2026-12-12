#!/usr/bin/env python3
"""M1-039 figure from summary.json -> layer.png (LLM-built). Usage: plot.py"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from analyse import HERE, LAYER_MIN

INK, MUTED, GREY = "#191919", "#666666", "#b5b5b5"
PALETTE = ["#257de0", "#f47230", "#00b894", "#8e5bd0"]
NAME = {"base": "baseline", "adami": "Adami wall pressure", "noshift": "shifting off", "nodelta": "density diffusion off", "wallneg": "negative wall pressure kept",
        "nofloor": "tension allowed in the fluid", "nolimiter": "dissipation limiter off", "ref_dp25": "baseline, 2.5 mm (M1-030)"}
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})


def name(c):
    if c in NAME: return NAME[c]
    parts = c.replace("_dp25", "").replace("_guard03", "").split("+")
    return " +\n".join(NAME.get(p, p) for p in parts) + (", 2.5 mm" if "dp25" in c else "") + (", guard 0.3 c0" if "guard03" in c else "")


S = json.loads((HERE / "summary.json").read_text())["runs"]
first = [c for c in NAME if c in S and c != "ref_dp25"]
order = first + [c for c in S if c not in first and "dp25" not in c] + [c for c in S if "dp25" in c]
fig, (a, b) = plt.subplots(1, 2, figsize=(11, 5.6), constrained_layout=True, width_ratios=[1, 1])
a.axvspan(-LAYER_MIN, LAYER_MIN, color="#efefef", lw=0)
for i, c in enumerate(order):
    r, y = S[c], len(order) - 1 - i
    word = r.get("effect_on_layer", {}).get("word", "reference")
    if "layer" not in r:
        a.text(0.04, y, f"stopped at {r['last_time_s']:.2f} s", va="center", fontsize=8, color=MUTED)
        a.text(1.02, y, "no level", transform=a.get_yaxis_transform(), va="center", fontsize=8); continue
    for key, mark, col in (("layer", "o", PALETTE[0]), ("axis_excess", "D", PALETTE[1])):
        a.errorbar(r[key]["mean"], y + (0.12 if key == "layer" else -0.12), xerr=r[key]["half_range"], fmt=mark, color=col, ms=6, mfc=col if r["level"] else "white", mec="white" if r["level"] else col, mew=1, lw=1.4,
                   label={"layer": "layer: head at the wall minus head at 40-60 mm", "axis_excess": "gauge on the axis minus ideal"}[key] if c == "base" else None)
    a.text(1.02, y, word, transform=a.get_yaxis_transform(), va="center", fontsize=8)
a.axvline(0, color=INK, lw=1, ls="--")
a.set_yticks(range(len(order)), [name(c) for c in order][::-1])
a.grid(axis="y", visible=False)
a.set(xlabel="share of the stagnation pressure (0 is right; shaded: counts as removed)", ylim=(-0.6, len(order) - 0.4))
fig.legend(*a.get_legend_handles_labels(), frameon=False, fontsize=8, loc="outside lower left", ncols=2)
x = np.arange(8) + 0.5
LINES = {"adami": PALETTE[0], "noshift": PALETTE[1], "nolimiter": PALETTE[3]}   # no level by the rules: dashed
for c in order:
    if "head_by_spacing" not in S[c] or "dp25" in c: continue
    h = S[c]["head_by_spacing"]
    if c == "base": b.plot(x, h, "o-", color=INK, lw=2, ms=5, label=name(c), zorder=4)
    elif S[c]["level"]: b.plot(x, h, "-", color=GREY, lw=1.2, label="options with a level")
    else: b.plot(x, h, "--", color=LINES.get(c, GREY), lw=1.6, label=name(c) + " (no level)")
b.axhline(1, color=INK, lw=1, ls=":")
h, l = b.get_legend_handles_labels()
u = dict(zip(l, h)); b.legend(u.values(), u.keys(), frameon=False, fontsize=8)
b.set(xlabel="distance from the wall, particle spacings (5 mm)", ylabel="total head on the axis / stagnation pressure")
fig.suptitle("M1-039: excess head at the wall under a steady jet, one scheme option changed at a time.\nBars: half the range of three 50 ms means. Hollow: the run has no level by the rules, shown for information.", fontsize=10)
fig.savefig(HERE / "layer.png", dpi=110, metadata={"Software": None})
