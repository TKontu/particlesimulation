"""Two pictures of M1-089, called by analyse.py. LLM-built."""
import sys, pathlib
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "M1-086"))
from pictures import BLUE, Circle, INK, MUTED, RED, plt

NAMES = dict(ours="ours", dualsphysics="DualSPHysics")


def draw(here, run, R, B, load_state, CENTRE):
    fig, ax = plt.subplots(2, 2, figsize=(13, 8), constrained_layout=True, sharex=True, sharey=True)
    for row, (dp, want) in zip(ax, ((0.002, 0.155), (0.004, 0.28))):
        for k, who in zip(row, NAMES):
            f, t = min(run[who, dp], key=lambda q: abs(q[1] - want))
            p, v = load_state(f)
            q = 1e3 * (p - [0.134, CENTRE[dp], 0.052])
            c = np.abs(q[:, 2]) < 1e3 * dp
            k.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
            dots = k.scatter(q[c, 0], q[c, 1], c=np.linalg.norm(v[c], axis=1), s=7 if dp < 0.003 else 22, cmap="Blues", vmin=-2, vmax=9, linewidths=0.15, edgecolors=MUTED)
            k.axhline(-60.4, color=RED, lw=1, ls=":")
            k.set(aspect="equal", xlim=(-134, 130), ylim=(-140, -20), title=f"{NAMES[who]}, {1e3 * dp:.0f} mm, {1e3 * t:.0f} ms")
        row[0].set_ylabel("above the axis [mm]")
    for k in ax[1]:
        k.set_xlabel("from the axis [mm]; the rim enters the oil on the left")
    fig.colorbar(dots, ax=ax, label="speed [m/s]", shrink=0.6)
    fig.savefig(here / "cut.png", dpi=80)

    fig, ax = plt.subplots(3, 2, figsize=(11, 9.5), constrained_layout=True, sharey="row")
    for j, dp in enumerate((0.002, 0.004)):
        for who, col, ls in (("ours", BLUE, "-"), ("dualsphysics", INK, "--")):
            r = R[who, dp]
            t = [1e3 * q["t"] for q in r]
            ax[0][j].plot(t, [100 * q["fixed"] for q in r], color=col, ls=ls, lw=2, label=NAMES[who])
            ax[1][j].plot(t, [-q["sinking_without_missing_oil_mm"] for q in r], color=col, ls=ls, lw=2, label=NAMES[who])
        ax[0][j].axhline(50, color=RED, lw=1, ls=":")
        ax[0][j].set(title=f"{1e3 * dp:.0f} mm", xlim=(40, 300))
        ax[1][j].set(xlabel="time [ms] (full speed from 100)", xlim=(40, 300))
    ax[0][0].set(ylabel="dipped rim covered [%]", ylim=(0, None))
    ax[1][0].set_ylabel("bath on the entry side against rest,\nwithout missing oil [mm]")
    ax[0][1].legend(frameon=False, fontsize=9)
    for k in ax[2]:
        k.remove()
    k = fig.add_subplot(ax[0][0].get_gridspec()[2, :])
    r = B["long"]
    t = [q["t"] for q in r]
    for key, col, ls, lab in (("loss", INK, "-", "missing from the fixed region"), ("surface", BLUE, "-", "of it: surface has fallen below 60 mm"), ("spread", RED, "-", "of it: particles further apart"), ("rest", MUTED, "--", "not explained")):
        k.plot(t, [100 * q[key] for q in r], color=col, ls=ls, lw=2, label=lab)
    k.axhline(2, color=RED, lw=1, ls=":")
    k.set(xlabel="time [s], ours at 2 mm (M1-081 and M1-085); dotted: limit", ylabel="share of the region [%]")
    k.legend(frameon=False, fontsize=9)
    fig.savefig(here / "series.png", dpi=85)
