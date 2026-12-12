#!/usr/bin/env python3
"""M1-028 figure from summary.json and the stored histories -> history.png. LLM-built (R25/A11). Usage: plot.py"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from compare import COUNTED, HERE, OURS, load_reference, m27

INK, MUTED, BLUE, GREY, GREEN, ORANGE = "#1a1a19", "#6b6a66", "#2a78d6", "#d9d8d3", "#1baf7a", "#c2571a"
S = json.loads((HERE / "summary.json").read_text())
ARRIVAL = {e["run"]: e["arrival_s"] for e in json.loads((HERE.parent / "M1-021" / "summary.json").read_text())["runs"]}
T, RAW = load_reference()
X = T - S["arrival_ms_from_release"]
K = (X >= 0) & (X <= 88)
CURVE_X = m27.CT - m27.A0
plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.edgecolor": GREY, "axes.spines.top": False, "axes.spines.right": False})
fig, ((a1, a2), (a3, a4)) = plt.subplots(2, 2, figsize=(12.5, 8.4), facecolor="white")


def measured(ax):
    ax.axvspan(0, 10, color=GREY, alpha=0.35, lw=0)
    ax.fill_between(CURVE_X, m27.CLO, m27.CHI, color=GREEN, alpha=0.45, lw=0, zorder=3, label="measured 2.5–97.5 %")
    ax.plot(CURVE_X, m27.CMED, color=INK, lw=1.4, zorder=3, label="measured median")
    ax.set(xlim=(0, 88), ylim=(-150, 300), xlabel="time after arrival [ms]")


p = RAW[10.0][K]
a1.plot(X[K], p, color=ORANGE, lw=0.6, alpha=0.6, label="reference, 10 mm, raw")
a1.plot(X[K], m27.smooth(X[K], np.nan_to_num(p)), color=ORANGE, lw=1.8, zorder=4, label="reference, 10 mm, 5 ms mean")
measured(a1)
a1.set_ylabel("sensor 1 pressure [mb]")
a1.set_title("DualSPHysics, one run, 5 mm, 2-D (cut at −150 and 300 mb)", loc="left", fontsize=9.5)
for e in S["our_runs"]:
    x, q, _ = m27.history(e["run"], ARRIVAL[e["run"]], "line")
    a2.plot(x[x <= 88], q[x <= 88], color=BLUE, lw=0.6, alpha=0.5, label="ours, line probe" if e is S["our_runs"][0] else None)
measured(a2)
a2.set_title("ours, 10 full-window runs, 5 mm, c0 = 50 (3) and 80 (7)", loc="left", fontsize=9.5)

for w, m, mfc in (("10-30", "s", "white"), ("30-88", "o", ORANGE)):
    o = [float(k) for k in S["offsets"]]
    r = [e["windows"][w]["mean_over_measured_median"] for e in S["offsets"].values()]
    a3.plot(o, r, "-", marker=m, color=ORANGE, mfc=mfc, ms=5, lw=1, label=f"{w} ms, empty as zero")
    miss = [e["windows"][w].get("missing", {}).get("mean_over_measured_median", np.nan) for e in S["offsets"].values()]
    a3.plot(o, miss, "x", color=INK, ms=5, label="empty left out" if w == "30-88" else None)
    ours = [q[f] for g in S["windows"][w]["our_mean_ratio"].values() for q in g.values() for f in ("min", "max")]
    a3.axhspan(min(ours), max(ours), color=BLUE, alpha=0.18, lw=0)
    a3.text(20.3, max(ours) - 0.04, f"ours, {w} ms", color=BLUE, fontsize=8, ha="right", va="top")
a3.axvspan(min(COUNTED) - 0.6, max(COUNTED) + 0.6, color=GREY, alpha=0.45, lw=0, zorder=0)
a3.text(11.25, -1.1, "counted offsets", color=MUTED, fontsize=8, ha="center")
a3.axhline(1, color=INK, lw=1)
a3.set(xlim=(-0.5, 20.6), ylim=(-1.3, 2.8), xlabel="probe distance from the wall line [mm]", ylabel="window mean / measured median")
a3.set_title("the reference depends on the probe distance", loc="left", fontsize=9.5)

mid = np.array([sum(b["ms"]) / 2 for b in S["against_time"]])[3:]
for dx, key, col, lab in ((0, None, ORANGE, "reference, range over counted offsets"), (-1.2, OURS[0], BLUE, "ours, c0 = 50 (3 runs)"), (1.2, OURS[1], INK, "ours, c0 = 80 (7 runs)")):
    q = [(b["ours"][key]["line"] if key else b["reference_counted_offsets"]) for b in S["against_time"]][3:]
    a4.vlines(mid + dx, [z["min"] for z in q], [z["max"] for z in q], color=col, lw=1.2)
    a4.plot(mid + dx, [z["median"] for z in q], "o", color=col, mfc="white" if key == OURS[1] else col, ms=5, label=lab)
k = (CURVE_X >= 5) & (CURVE_X <= 88)
for c in (m27.CLO, m27.CHI):
    a4.plot(CURVE_X[k], c[k] / m27.CMED[k], color=GREEN, lw=1)
a4.axhline(1, color=INK, lw=1)
a4.set(xlim=(0, 88), ylim=(-1.6, 3.5), xlabel="time after arrival [ms]", ylabel="bin mean / measured median")
a4.set_title("ratio to the measured median against time, line probe for ours", loc="left", fontsize=9.5)
for ax in (a1, a2, a3, a4):
    ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True)
    ax.legend(frameon=ax is a1, framealpha=0.9, edgecolor="white", fontsize=8, loc="lower right" if ax in (a1, a2, a3) else "upper right")
fig.tight_layout()
fig.savefig(HERE / "history.png", dpi=110, metadata={"Software": None})
