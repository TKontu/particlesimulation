#!/usr/bin/env python3
"""step1.png from sets/. LLM-built (M1-032). Usage: plot.py"""
import csv, gzip, json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from analyse import HERE, NAMES, SETS, STILL, cmp

INK, MUTED = "#191919", "#666666"
COLOUR = {"A": "#257de0", "B": "#f47230", "C": "#00b894", "limiter": "#6a4ce2", "shifting": "#ee7fac", "m1029_options": "#191919"}
plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#bbbbbb", "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#e8e8e8", "axes.axisbelow": True})
fig, (a, c) = plt.subplots(1, 2, figsize=(12, 4.8), layout="constrained")
for n in SETS:
    d = HERE / "sets" / n
    label = NAMES[n]
    for f in sorted(d.glob("dam_break_*.csv.gz")):
        with gzip.open(f, "rt") as h:
            rows = list(csv.DictReader(h))[::20]
        t = [float(r["t_s"]) for r in rows]
        x = [float(r["front_x_m"] or "nan") for r in rows]
        a.plot(t, x, color=COLOUR[n], lw=1.6, ls="--" if n == "B" else "-", label=label)
        stopped = json.loads((d / f.name.replace(".csv.gz", ".json")).read_text()).get("stopped")
        if stopped:
            a.plot(t[-1], x[-1], "x", color=COLOUR[n], ms=9, mew=2.2)
        label = None
a.axhline(cmp.dam.LX, color=MUTED, lw=1, ls="--"); a.text(0, cmp.dam.LX + 0.01, "far wall", color=MUTED, va="bottom")
a.text(0.62, 0.9, "A and B lie on each other", color=MUTED)
a.set(title="Dam break: front position (x: run stopped)", xlabel="time, s", ylabel="m")
for n in SETS + STILL:
    r = json.loads((HERE / "sets" / n / "hydrostatic.json").read_text())
    if not r.get("stopped"):
        h = r["wcsph"]["max_speed_history_m_s"]
        c.plot([t for t, _ in h], [1e3 * v for _, v in h], color=COLOUR[n], lw=1.6, label=NAMES[n], ls="-" if n in SETS else (0, (5, 1.5)))
c.axhline(1e3 * cmp.REST_SPEED, color="#ec4647", lw=1.2, ls="--"); c.text(0.4, 1e3 * cmp.REST_SPEED * 1.1, "limit 9.9 mm/s", color=MUTED)
c.axvline(1.0, color=MUTED, lw=1, ls=":"); c.text(1.02, 0.3, "damping off", color=MUTED)
c.set(title="Still water: fastest particle", xlabel="time, s", ylabel="mm/s", yscale="log")
for ax in (a, c):
    ax.legend(frameon=False, fontsize=8, loc="lower right" if ax is a else (0.08, 0.34))
fig.savefig(HERE / "step1.png", dpi=110, metadata={"Software": None})
