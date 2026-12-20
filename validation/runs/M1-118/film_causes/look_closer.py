#!/usr/bin/env python3
"""Where and how the thin film lets go, read after the judge had spoken (M1-118, R26/A71; LLM-built, not expert-reviewed).

  look_closer.py RAW     RAW: the raw folder of the series; writes release.json and slices_film.png beside this file

It changes no word of RULES.md. The letting go is dated from the fastest particle: a straight line of slope g through the samples
between 0.3 and 2.5 m/s, followed back to the speed the film had before.
"""
import json
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import film_causes

HERE, RAW, G, R = Path(__file__).resolve().parent, Path(sys.argv[1]), 9.81, 0.08
STARTS = {"080": 0.80, "079": 0.79, "081": 0.81}
ROLLS = {"4 mm": "thin_none", "2 mm": "roll_2mm", "1 mm": "roll_1mm"}


def couette(name):
    return json.loads((RAW / name / "record.json").read_text())["couette"]


def release(name):
    c = couette(name)
    t, v = np.array([row[:2] for row in c["history"]], float).T
    before = float(np.median(v[(t > 0.05) & (v < 0.2)]))
    fall = (v > 0.3) & (v < 2.5)
    slope = float(np.polyfit(t[fall], v[fall], 1)[0])
    return {"steady_speed_m_s": before, "fall_m_s2": slope, "lets_go_s": float(np.mean(t[fall] - (v[fall] - before) / G)),
            "first_12mm_off_s": c["film"]["thrown_off"]["first_time_s"], "samples_in_fall": int(fall.sum())}


def growth(start, flow):
    runs = json.loads((RAW / "result.json").read_text())["runs"]
    u = {ms: runs[f"grow_{start}_{ms}ms"]["unevenness"] for ms in (100, 200, 300)}
    early, late = film_causes.growth_in_theory(flow, [0.1, 0.2])
    return {"unevenness": u, "rate_100_200_per_s": math.log(u[200] / u[100]) / 0.1, "rate_100_200_in_theory_per_s": math.log(late / early) / 0.1,
            "rate_200_300_per_s": math.log(u[300] / u[200]) / 0.1}


out = {"note": "LLM-built, not expert-reviewed; read after the judge had spoken, changes no word of RULES.md",
       "release": {size: {str(q): release(f"{stem}_{s}") for s, q in STARTS.items()} for size, stem in ROLLS.items()},
       "growth_1mm": {str(q): growth(s, q) for s, q in STARTS.items()}}
(HERE / "release.json").write_text(json.dumps(out, indent=1) + "\n")

fig, axes = plt.subplots(1, 4, figsize=(15, 4.3), constrained_layout=True, gridspec_kw={"width_ratios": [1, 1, 1, 1.15]})
for ax, ms in zip(axes, (200, 300, 400)):
    p = np.array(couette(f"grow_080_{ms}ms")["film"]["last_layer"], float)
    dots = ax.scatter(p[:, 0] * 1e3, p[:, 1] * 1e3, c=p[:, 2], s=5, cmap="viridis", vmin=0, vmax=0.5, linewidths=0)
    ax.add_patch(plt.Circle((0, 0), R * 1e3, facecolor="0.85", edgecolor="0.4"))
    ax.set(xlim=(-62, 62), ylim=(-112, -40), aspect="equal", title=f"{ms / 1000:.1f} s", xlabel="x [mm]")
axes[0].set_ylabel("y [mm]")
fig.colorbar(dots, ax=axes[:3], label="speed [m/s]", shrink=0.8, extend="max")
ax = axes[3]
for (size, stem), colour in zip(ROLLS.items(), ("#b45309", "#0f766e", "#1d4ed8")):
    t, v = np.array([row[:2] for row in couette(f"{stem}_080")["history"]], float).T
    ax.plot(t, v, color=colour, label=size)
    t0, v0 = out["release"][size]["0.8"]["lets_go_s"], out["release"][size]["0.8"]["steady_speed_m_s"]
    ax.plot([t0, t0 + 0.2], [v0, v0 + 0.2 * G], "k:", lw=1.2, label="free fall" if size == "4 mm" else None)
ax.set(xlabel="time [s]", ylabel="fastest particle [m/s]", ylim=(0, 2.5), title="Steady, then falling")
ax.legend(frameon=False)
fig.savefig(HERE / "slices_film.png", dpi=130)
print(json.dumps(out, indent=1))
