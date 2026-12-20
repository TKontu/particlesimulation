#!/usr/bin/env python3
"""Figure of the run with two sound speeds (M1-118). LLM-built, not expert-reviewed. draw.py RAW FILM_CAUSES_RAW: the folders with the raw records; writes slices.png."""
import json, sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE, RAW, TEN = Path(__file__).resolve().parent, Path(sys.argv[1]), Path(sys.argv[2])
R = 80.0
result = json.loads((HERE / "summary.json").read_text())
model = json.loads((HERE.parent / "film_release/summary.json").read_text())["model"]
couette = lambda p: json.loads((p / "record.json").read_text())["couette"]

fig, axes = plt.subplots(1, 4, figsize=(15, 4.3), constrained_layout=True, gridspec_kw={"width_ratios": [1, 1, 1, 1.15]})
for ax, (speed, folder) in zip(axes, ((5, RAW / "sound_05_080"), (10, TEN / "grow_080_400ms"), (20, RAW / "sound_20_080"))):
    c = couette(folder)
    p = np.array(c["film"]["last_layer"], float)
    dots = ax.scatter(p[:, 0] * 1e3, p[:, 1] * 1e3, c=p[:, 2], s=5, cmap="viridis", vmin=0, vmax=0.5, linewidths=0)
    ax.add_patch(plt.Circle((0, 0), R, facecolor="0.85", edgecolor="0.4"))
    ax.set(xlim=(-62, 62), ylim=(-112, -40), aspect="equal", title=f"{speed} m/s, end of the run: {c['simulated_time_s']:.2f} s", xlabel="x [mm]")
axes[0].set_ylabel("y [mm]")
fig.colorbar(dots, ax=axes[:3], label="speed [m/s]", shrink=0.8, extend="max")
ax = axes[3]
order = ("0.79", "0.8", "0.81")
seen = {5: [result["runs"][f"sound_05_{s}"]["first_thrown_off_s"] for s in ("079", "080", "081")], 10: [result["first_oil_at_10_m_s"][s] for s in order],
        20: [result["runs"][f"sound_20_{s}"]["first_thrown_off_s"] for s in ("079", "080", "081")]}
calculated = {5: model["sound speed 5 m/s"]["1"], 10: model["locked"]["1"], 20: model["sound speed 20 m/s"]["1"]}
for k, (what, colour, values) in enumerate((("card run", "#0f766e", seen), ("calculated by the host model", "#b45309", {c: [q["released_s"] for q in v] for c, v in calculated.items()}))):
    ax.plot(list(values), [np.mean(v) for v in values.values()], color=colour, lw=1.2, label=what)
    for c, v in values.items():
        ax.plot([c] * 3, v, "o" if k == 0 else "s", color=colour, ms=5, mfc="none" if k else colour)
ax.set(xlabel="sound speed [m/s]", ylabel="first oil 12 mm off [s]", xticks=(5, 10, 20), xlim=(0, 22), ylim=(0, 0.55), title="Later at a higher sound speed")
ax.legend(frameon=False, loc="lower right")
fig.savefig(HERE / "slices.png", dpi=130)
