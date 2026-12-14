"""Two pictures of M1-091, called by analyse91.py. LLM-built."""
import pathlib, sys
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "M1-086"))
from pictures import BLUE, Circle, INK, MUTED, RED, plt

NAMES = {"ours": "ours", "without": "DualSPHysics, option off", "with": "DualSPHysics, option on"}
STYLE = {"ours": (BLUE, "-"), "without": (MUTED, "--"), "with": (INK, "-")}


def draw(here, run, R, load_state, CENTRE):
    rows = [("fixed", 100, "dipped rim covered,\nfirst layer [%]"), ("sinking_without_missing_oil_mm", -1, "bath on the entry side against\nrest, without missing oil [mm]"),
            ("in_the_disk_mL", 1, "oil in the disk [mL]"), ("clumps_near_the_disk", 100, "clumps near the disk [%]")]
    fig, ax = plt.subplots(len(rows), 2, figsize=(11, 11), constrained_layout=True, sharex=True, sharey="row")
    for j, dp in enumerate((0.002, 0.004)):
        for i, (key, f, label) in enumerate(rows):
            for who, (col, ls) in STYLE.items():
                q = R[who, dp]
                ax[i][j].plot([1e3 * r["t"] for r in q], [f * r[key] for r in q], color=col, ls=ls, lw=1.8, label=NAMES[who])
            ax[i][0].set_ylabel(label)
        ax[0][j].axhline(50, color=RED, lw=1, ls=":")
        ax[0][j].set(title=f"{1e3 * dp:.0f} mm", xlim=(40, 300))
        ax[-1][j].set_xlabel("time [ms] (full speed from 100)")
    for i in (0, 2, 3):
        ax[i][0].set_ylim(0, None)
    ax[0][1].legend(frameon=False, fontsize=9)
    fig.savefig(here / "cover.png", dpi=80)
    plt.close(fig)

    fig, ax = plt.subplots(2, 2, figsize=(13, 8), constrained_layout=True, sharex=True, sharey=True)
    for k, who, want in ((ax[0][0], "without", 0.155), (ax[0][1], "with", 0.155), (ax[1][0], "ours", 0.28), (ax[1][1], "with", 0.28)):
        f, t = min(run[who, 0.002], key=lambda q: abs(q[1] - want))
        p, v = load_state(f)
        q = 1e3 * (p - [0.134, CENTRE[0.002], 0.052])
        c = np.abs(q[:, 2]) < 2
        k.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = k.scatter(q[c, 0], q[c, 1], c=np.linalg.norm(v[c], axis=1), s=7, cmap="Blues", vmin=-2, vmax=9, linewidths=0.15, edgecolors=MUTED)
        k.axhline(-60.4, color=RED, lw=1, ls=":")
        k.set(aspect="equal", xlim=(-134, 130), ylim=(-140, -20), title=f"{NAMES[who]}, 2 mm, {1e3 * t:.0f} ms")
    for k in ax[:, 0]:
        k.set_ylabel("above the axis [mm]")
    for k in ax[1]:
        k.set_xlabel("from the axis [mm]; the rim enters the oil on the left")
    fig.colorbar(dots, ax=ax, label="speed [m/s]", shrink=0.6)
    fig.savefig(here / "cut.png", dpi=80)
    plt.close(fig)
