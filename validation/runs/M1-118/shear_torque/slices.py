#!/usr/bin/env python3
"""One layer of the calculated steady state of couette_050: speed, and the torque the viscosity makes out of nothing (M1-118, R26/A72). LLM-built, not expert-reviewed.
Usage: slices.py   (writes slices_shear_torque.png beside this file; below a minute, one thread, no card). Not a run: the recorded run saved no particle places."""
import pathlib
import shear_torque as st                                     # sets one thread before numpy is loaded
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DP, NZ = 0.0005, 10
h, V, lz = 1.5 * DP, DP**3, NZ * DP
plain, found = st.cg, {}


def keep(*a, **k):                                            # solve() gives totals only; the speeds are taken from its solver
    found["u"], bad = plain(*a, **k)
    return found["u"], bad


st.cg = keep


def state(form):
    case = {"dp": DP, "nz": NZ, "places": "rings", "walls": "map", "form": form, "t": 0.24}
    total = st.solve(case)
    x, u = st.places(case), found["u"]
    r = np.hypot(x[:, 0], x[:, 1])
    v = u[:, None] * np.stack([-x[:, 1], x[:, 0]], 1) / r[:, None]
    i, j, d, dist = st.pairs(x, lz, 2 * h)
    k, dv = st.slope_over_r(dist, h), v[j] - v[i]
    e = d[:, :2] / dist[:, None]
    f = 2 * st.MU * V * V * k[:, None] * dv if form == "non_central" else 10 * st.MU * V * V * (k * (dv * e).sum(1))[:, None] * e
    made = -(d[:, 0] * f[:, 1] - d[:, 1] * f[:, 0])           # moment of one pair, half to each particle
    per = 0.5 * (np.bincount(i, made, len(x)) + np.bincount(j, made, len(x)))
    assert abs(per.sum() / lz - total["made_in_liquid"]) < 1e-9 * st.EXACT
    return x, u, 100 * per * len(x) / (lz * st.EXACT), 100 * total["inner"] / st.EXACT, 100 * total["made_in_liquid"] / st.EXACT


locked, central = state("non_central"), state("central")
print("torque at the inner wall and made in the liquid, % of the exact torque:", [tuple(round(q, 2) for q in s[3:]) for s in (locked, central)])
fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.9), constrained_layout=True)
panels = [(axes[0], locked, 1000 * locked[1], "viridis", (0, 10), "Speed, form in use today", "speed [mm/s]"),
          (axes[1], locked, locked[2], "plasma", (0, 50), f"Form in use today: inner wall reads {locked[3]:.0f} %", None),
          (axes[2], central, central[2], "plasma", (0, 50), f"Proposed form: inner wall reads {central[3]:.0f} %", "torque made from nothing [% of the true torque,\nscaled so that the average is the total]")]
for ax, s, c, cmap, lim, title, label in panels:
    one = s[0][:, 2] < DP
    dots = ax.scatter(1000 * s[0][one, 0], 1000 * s[0][one, 1], c=c[one], s=4.5, cmap=cmap, vmin=lim[0], vmax=lim[1], linewidths=0)
    for radius in (st.R1, st.R2):
        ax.add_patch(plt.Circle((0, 0), 1000 * radius, fill=False, color="#333", lw=1.6))
    ax.annotate("", xy=(4.5, 2.6), xytext=(4.5, -2.6), arrowprops={"arrowstyle": "->", "connectionstyle": "arc3,rad=0.45", "color": "#333"})
    ax.text(0, 0, "turns", ha="center", va="center", fontsize=9, color="#333")
    ax.set(aspect="equal", xlim=(-21, 21), ylim=(-21, 21), xlabel="x [mm]", ylabel="y [mm]" if ax is axes[0] else "")
    ax.set_title(title, fontsize=10.5)
    if label:
        fig.colorbar(dots, ax=ax, shrink=0.82).set_label(label, fontsize=9)
fig.suptitle("Steady shear between a turning and a fixed cylinder, one layer of particles, 0.5 mm. Calculated state, not a run.", fontsize=11)
fig.savefig(pathlib.Path(__file__).resolve().parent / "slices_shear_torque.png", dpi=110)
