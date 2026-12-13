"""Pictures of M1-058, called by analyse.py. LLM-built."""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
from make_case import R, WALL, geometry

BLUE, ORANGE, VIOLET, INK = "#257de0", "#f47230", "#7a5cc4", "#52514e"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK,
                     "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})


def side(a, g, dp, x, u):
    """side view in mm from the axis: only oil within the width of the disk"""
    (ax, ay, az), ((x0, _), (x1, _)), (_, (wz0, wz1)) = g["axis"], g["tank"], g["window"]
    cut = np.abs(x[:, 1] - ay) < 0.0125
    q = (x[cut][:, [0, 2]] - [ax, az]) * 1e3
    w, h = g["size"][0] * 1e3, g["size"][2] * 1e3
    lo, hi = -az * 1e3, h - az * 1e3
    a.add_patch(Rectangle((-ax * 1e3, lo), w, h, fc="none", ec=INK, lw=1))
    a.add_patch(Rectangle(((x0 - ax) * 1e3, lo), (x1 - x0) * 1e3, h, fc="#d9d8d1", ec=INK, lw=1, zorder=0))
    a.add_patch(Rectangle(((x0 + WALL - ax) * 1e3, lo), (x1 - x0 - 2 * WALL) * 1e3, h, fc="#fcfcfb", ec=INK, lw=0.6, zorder=0))
    a.add_patch(Rectangle(((x0 - ax) * 1e3, (wz0 - az) * 1e3), WALL * 1e3, (wz1 - wz0) * 1e3, fc="#fcfcfb", ec="none", zorder=0.5))
    a.plot([(x0 - ax) * 1e3] * 2, [(wz0 - az) * 1e3, (wz1 - az) * 1e3], color=ORANGE, lw=3, solid_capstyle="butt")
    a.add_patch(Circle((0, 0), R * 1e3, fc="#d9d8d1", ec=INK, lw=1.2))
    m = a.scatter(*q.T, c=u[cut], s=3.0 * (dp / 0.004) ** 1.5, cmap="Blues", vmin=-2, vmax=8.43, linewidths=0)
    a.set(xlim=(-ax * 1e3 - 2, w - ax * 1e3 + 2), ylim=(lo - 2, hi + 2), aspect="equal")
    return m


def draw(S, K, here):
    D, O = S["dualsphysics"], {**S["ours_m1_051"], **S["ours_m1_056"]}
    cols = [("splash_mdbc_4mm", ("opt_4mm", "new_4mm"), 0.004, 0.15), ("splash_mdbc_2mm", ("opt_2mm", "new_2mm"), 0.002, 0.15)]
    cols = [c for c in cols if c[0] in D and D[c[0]]["end_time_s"] > c[3] - 0.002]
    if cols:
        fig, ax = plt.subplots(3, len(cols), figsize=(5.0 * len(cols), 10.4), squeeze=False, constrained_layout=True)
        for j, (d, o, dp, t) in enumerate(cols):
            for i, (n, who) in enumerate(((d, "DualSPHysics"), (o[0], "ours, M1-051"), (o[1], "ours, new wall rule (M1-056)"))):
                tt = min(K[n], key=lambda v: abs(v - t))
                m = side(ax[i][j], geometry(dp), dp, *K[n][tt])
                f = min((D if i == 0 else O)[n]["frames"], key=lambda q: abs(q["t_s"] - tt))
                ax[i][j].set_title(f"{who}, {dp * 1e3:g} mm, t = {tt:.2f} s\nthrown free above the axis: {f['above_axis_free_mL']:.3g} mL", fontsize=10.5)
                if i == 2:
                    ax[i][j].set_xlabel("from the axis [mm]")
            ax[0][j].annotate("window", (130, 67), (-6, 0), textcoords="offset points", ha="right", va="center")
        for i in (0, 1, 2):
            ax[i][0].set_ylabel("above the axis [mm]")
        fig.colorbar(m, ax=ax, label="oil speed [m/s]", shrink=0.4, boundaries=np.linspace(0, 8.43, 100), ticks=[0, 2, 4, 6, 8])
        fig.savefig(here / "splash.png", dpi=100)
    fig, ax = plt.subplots(1, 3, figsize=(14, 4), constrained_layout=True)
    style = {"splash_mdbc_4mm": ("DualSPHysics 4 mm", BLUE, "--"), "splash_mdbc_2mm": ("DualSPHysics 2 mm", BLUE, "-"), "splash_dbc_4mm": ("DualSPHysics 4 mm, old wall model", VIOLET, "--")}
    for n, (label, c, ls) in style.items():
        if n in D:
            f = D[n]["frames"]
            t = [q["t_s"] for q in f]
            ax[0].plot(*zip(*D[n]["window_series"]), color=c, ls=ls, lw=2, label=label)
            ax[1].plot(t, [q["above_axis_free_mL"] for q in f], color=c, ls=ls, lw=2)
            ax[2].plot(t, [q["nearest_oil_spacings"] for q in f], color=c, ls=ls, lw=2)
    for n, label, c, ls, mk in (("new_4mm", "ours 4 mm, new wall rule", ORANGE, "--", "o"), ("new_2mm", "ours 2 mm, new wall rule", ORANGE, "-", "s"), ("opt_2mm", "ours 2 mm, M1-051", INK, ":", "^")):
        f = O[n]["frames"]
        t = [q["t_s"] for q in f]
        ax[0].plot(*zip(*O[n]["window_series"]), color=c, ls=ls, lw=2, label=label)
        ax[1].plot(t, [q["above_axis_free_mL"] for q in f], color=c, marker=mk, ms=7, ls=ls, lw=1)
        ax[2].plot(t, [q["nearest_oil_spacings"] for q in f], color=c, marker=mk, ms=7, ls=ls, lw=1)
    for a, title, y in zip(ax, ("Oil through the window", "Oil thrown free above the axis", "Nearest oil to the disk"), ("mL", "mL", "spacings")):
        a.set(title=title, xlabel="time [s]", ylabel=y, xlim=(0, 0.31), ylim=(0, None))
        a.grid(axis="y", color="#e8e7e1", lw=0.8)
    ax[2].axhline(1, color=INK, lw=1)
    ax[2].annotate("above this line: gap", (0.005, 1), (0, 4), textcoords="offset points", fontsize=9)
    ax[0].legend(frameon=False, loc="upper left", fontsize=9)
    fig.savefig(here / "history.png", dpi=100)
