"""Two pictures of M1-086, called by analyse.py. LLM-built."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle

INK, MUTED, BLUE, RED = "#52514e", "#8b8a84", "#257de0", "#c0392b"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})


def draw(here, two, four, rows2, rows4, out):
    fig, ax = plt.subplots(3, 1, figsize=(9, 10), constrained_layout=True)
    p = out["cover_by_angle"]
    x = np.array(p["from_degrees"]) + 7.5
    ax[0].plot(x, 100 * np.array(p["before"]), color=MUTED, lw=2, ls="--", marker="o", ms=4, label="before (0.10 to 0.145 s)")
    ax[0].plot(x, 100 * np.array(p["after"]), color=BLUE, lw=2, marker="o", ms=4, label="after (0.165 to 0.30 s)")
    ax[0].axvspan(-41.4, 41.4, color=MUTED, alpha=0.13, lw=0)
    ax[0].set(xlabel="degrees from the lowest point (the rim moves to the right; grey: below the level at rest)", ylabel="rim covered [%]", ylim=(0, None), xlim=(-180, 180), xticks=range(-180, 181, 45))
    ax[0].legend(frameon=False, loc="upper left", fontsize=9)
    late = [q for q in rows2 if q["t"] > 0.04]
    t = [1e3 * q["t"] for q in late]
    ax[1].plot(t, [100 * q["fixed"] for q in late], color=BLUE, lw=2, label="2 mm")
    ax[2].plot(t, [q["left_mean_mm"] for q in late], color=BLUE, lw=2, label="2 mm")
    late = [q for q in rows4 if q["t"] > 0.04]
    t = [1e3 * q["t"] for q in late]
    ax[1].plot(t, [100 * q["fixed"] for q in late], color=MUTED, lw=1.5, ls="--", label="4 mm")
    ax[2].plot(t, [q["left_mean_mm"] for q in late], color=MUTED, lw=1.5, ls="--", label="4 mm")
    ax[1].axhline(50, color=RED, lw=1, ls=":")
    ax[1].set(ylabel="rim below the level\nat rest covered [%]", ylim=(0, None))
    ax[2].set(ylabel="bath on the side where the rim\nenters, against rest [mm]", xlabel="time [ms] (full speed from 100; past 300: run of M1-085)")
    ax[1].legend(frameon=False, loc="upper right", fontsize=9)
    fig.savefig(here / "where.png", dpi=100)

    fig, ax = plt.subplots(3, 1, figsize=(9, 11.5), constrained_layout=True, sharex=True)
    for k, want in zip(ax, (0.10, 0.17, 0.28)):
        i = int(np.argmin(np.abs(two.t - want)))
        q, v = 1e3 * two.x[i], two.a[i][:, 3:6]
        cut = np.abs(q[:, 2]) < 2
        k.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = k.scatter(q[cut, 0], q[cut, 1], c=np.linalg.norm(v[cut], axis=1), s=7, cmap="Blues", vmin=-2, vmax=9, linewidths=0.15, edgecolors=MUTED)
        k.axhline(-60.4, color=RED, lw=1, ls=":")
        k.set(aspect="equal", xlim=(-134, 130), ylim=(-140, -20), ylabel="above the axis [mm]", title=f"{1e3 * two.t[i]:.0f} ms")
    ax[2].set(xlabel="from the axis [mm]; the rim enters the oil on the left")
    fig.colorbar(dots, ax=ax, label="speed [m/s]", shrink=0.5)
    fig.savefig(here / "bath.png", dpi=80)
