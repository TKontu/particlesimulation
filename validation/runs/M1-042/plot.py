#!/usr/bin/env python3
"""M1-042 figure from tracked files -> push.png (LLM-built). Usage: plot.py"""
import json, sys
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate as E
INK, MUTED, BLUE, ORANGE = "#191919", "#666666", "#257de0", "#f47230"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED, "xtick.color": MUTED,
                     "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})
S, C = json.loads((HERE / "summary.json").read_text()), E.K.constants()
fig, (ax, b) = plt.subplots(1, 2, figsize=(11, 4.8), width_ratios=[1.45, 1], constrained_layout=True)
g = np.arange(0, 88.5, 0.5)
R, P = [], []
for c, r in S["runs"].items():
    t, ser = E.series(E.table("push.csv", c), C)
    x = 1e3 * (t - r["arrival_s"])
    if x[-1] < 88: continue
    for i, out in ((0, R), (1, P)): out.append(np.interp(g, x, ser[E.MAIN][i]))
lo, hi = (E.R27.curve(c, g) for c in (E.R27.CLO, E.R27.CHI))
ax.fill_between(g, lo, hi, color="#d9d9d9", lw=0, label="measured, 95 % of tests")
ax.plot(g, E.R27.curve(E.R27.CMED, g), color=INK, lw=1.5, ls="--", label="measured median")
for out, col, lab in ((R, ORANGE, "reading (carried pressure)"), (P, BLUE, "push (sum of pair forces)")):
    ax.fill_between(g, np.min(out, 0), np.max(out, 0), color=col, alpha=0.18, lw=0)
    ax.plot(g, np.mean(out, 0), color=col, lw=2, label=f"{lab}, mean of {len(out)} runs, range shaded")
ax.axvline(10, color=MUTED, lw=1, ls=":")
ax.set(xlim=(0, 88), ylim=(0, 250), xlabel="time after arrival, ms (window: 10-88 ms)", ylabel="pressure in the 10 mm corner box at sensor 1, mb")
ax.set_title("Pressure against time (first pulse cut off)", fontsize=9, loc="left")
ax.legend(frameon=False, fontsize=8)
q, PH = S["10-88"], json.loads((HERE / "posthoc.json").read_text())["10-88"]["share_without_5mm_box"]
NAME = {"box_10mm": "10 mm box (decides)", "box_5mm": "box 5 mm high", "box_15mm": "box 15 mm high", "wall_patch_10mm": "force on the wall patch", "box_10mm_with_dissipation": "10 mm box, dissipation added",
        "line_probe": "line probe, scaled", "area_probe": "area probe, scaled"}
for i, (k, n) in enumerate(list(NAME.items())[::-1]):
    v = q["share_by_definition"][k]
    if k == E.MAIN:
        b.errorbar(v, i, xerr=q["uncertainty"], fmt="o", color=BLUE, ms=8, lw=1.2, capsize=3)
        b.errorbar(v, i, xerr=PH["uncertainty"], fmt="none", color=BLUE, lw=5, alpha=0.5)
        b.text(v, i - 0.36, f"thick: ± {PH['uncertainty']:.2f} without the 5 mm box (after the fact)", ha="center", fontsize=8, color=MUTED, bbox={"fc": "white", "ec": "none", "pad": 1})
    else: b.plot(v, i, "o", color=BLUE, ms=8, mfc="white", mew=1.6)
    b.text(v, i + 0.22, f"{v:.2f}" + (f" ± {q['uncertainty']:.2f}" if k == E.MAIN else ""), ha="center", fontsize=8)
b.axvline(0, color=INK, lw=1, ls="--"); b.axvline(0.5, color=MUTED, lw=1, ls=":")
b.set_yticks(range(len(NAME)), list(NAME.values())[::-1]); b.grid(axis="y", visible=False)
v = list(q["share_by_definition"].values()) + [q["share"] - q["uncertainty"], q["share"] + q["uncertainty"]]
b.set(xlim=(min(-0.1, min(v) - 0.1), max(1.05, max(v) + 0.1)), ylim=(-0.5, len(NAME) - 0.3), xlabel="share of the excess explained by the reading error\n(1 = all, dotted = half, 0 = none)")
b.set_title("Share of the excess, 10-88 ms", fontsize=9, loc="left")
fig.savefig(HERE / "push.png", dpi=110, metadata={"Software": None})
