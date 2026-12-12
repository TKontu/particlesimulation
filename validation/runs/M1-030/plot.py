#!/usr/bin/env python3
"""M1-030 figure from histories/, summary.json -> jet.png (LLM-built). Usage: plot.py"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import ideal
from analyse import HERE, MB, OFF, T0, T1, B, load, running

INK, MUTED = "#191919", "#666666"
COL = {"dp5_c50": "#257de0", "dp5_c80": "#f47230", "dp25_c50": "#00b894"}
NAME = {"dp5_c50": "5 mm, c0 50 m/s", "dp5_c80": "5 mm, c0 80 m/s", "dp25_c50": "2.5 mm, c0 50 m/s"}
MARK = {"dp5_c50": "o", "dp5_c80": "s", "dp25_c50": "^"}
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.grid": True, "grid.color": "#e8e8e8", "grid.linewidth": 0.6})
S = json.loads((HERE / "summary.json").read_text())["runs"]
fig, ax = plt.subplots(2, 2, figsize=(10, 7), constrained_layout=True)
for j, (flow, main, title) in enumerate((("floor", "p_s1_pa", "Floor jet, probe s1 in the corner"), ("free", "p_c_pa", "Free jet, probe on the axis"))):
    a, d = ax[0, j], ax[1, j]
    a.axvspan(T0 * 1e3, T1 * 1e3, color="#efefef", lw=0)
    for g, c in COL.items():
        r = S[f"{flow}_{g}"]
        t, p, _ = load(f"{flow}_{g}")
        z = np.where(np.isfinite(p[main]), p[main], 0.0) / MB
        a.plot(t * 1e3, z, color=c, lw=0.4, alpha=0.35)
        a.plot(t * 1e3, running(t, z), color=c, lw=2, label=NAME[g])
        if not r["probes"]: continue
        line = {n: q for n, q in r["probes"].items() if n.startswith("p_")}
        y = [OFF[n.split("_")[1]] * 1e3 for n in line]
        m = [q["mean_mb"] / r["stagnation_mb"] for q in line.values()]
        e = [q["half_range"] for q in line.values()]
        d.errorbar(y, m, yerr=e, fmt=MARK[g], color=c, ms=7, mec="white", mew=1, lw=1.2, label=NAME[g])
    ps = np.mean([S[f"{flow}_{g}"]["stagnation_mb"] for g in COL])
    a.axhline(ps, color=INK, lw=1.2, ls="--")
    a.text(312, ps + (4 if flow == "floor" else -10), "0.5 rho u²", color=INK, fontsize=8, ha="right")
    a.set(title=title, xlabel="time, ms (shaded: steady window)", ylabel="pressure, mb", xlim=(0, 320), ylim=(-60, 160))
    y = np.linspace(0, 90, 60)
    pi = ideal.pressure(0 * y, y / 1e3, 2 * B)
    d.fill_between(y, pi - 0.1, pi + 0.1, color="#efefef", lw=0, label="tolerance ±0.10")
    d.plot(y, pi, color=INK, lw=1.2, ls="--", label="ideal planar jet")
    d.set(xlabel="distance from the jet axis along the wall, mm", ylabel="window mean / stagnation pressure", ylim=(0, None))
    d.legend(frameon=False, fontsize=8)
ax[0, 0].legend(frameon=False, fontsize=8, loc="upper right")
fig.suptitle("M1-030: wall pressure under a jet of 2.8 m/s. Thin: raw, thick: 5 ms mean. First impact pulse cut off, not judged.", fontsize=10)
fig.savefig(HERE / "jet.png", dpi=110, metadata={"Software": None})
