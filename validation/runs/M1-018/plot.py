"""Per-body loads of the two_gears run (records/head_two_gears.json) -> body_loads.png"""
import json, os
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
here = os.path.dirname(os.path.abspath(__file__))
rec = json.load(open(f"{here}/records/head_two_gears.json")); s = rec["scene"]
INK, MUTED = "#222222", "#777777"
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED})
fig, ax = plt.subplots(1, 2, figsize=(11, 3.9), facecolor="white")
ax[0].plot([h[0] for h in s["history"]], [h[2][1] for h in s["history"]], color=MUTED, lw=2, ls="--", label="both bodies (old record)")
for b, c in zip(s["body_loads"]["bodies"], ("#2a78d6", "#eb6834")):
    t = [r[0] for r in b["series"]]
    ax[0].plot(t, [r[1][1] for r in b["series"]], color=c, lw=2, label=b["label"])
    ax[1].plot(t, [1e3 * r[2] for r in b["series"]], color=c, lw=2, label=b["label"])
ax[0].set_title("Vertical fluid force [N]", loc="left"); ax[1].set_title("Fluid torque about each body's own axis (+z) [mN m]", loc="left")
for a in ax:
    a.axhline(0, color="#bbbbbb", lw=.8, zorder=0); a.grid(color="#eeeeee", lw=.8); a.set_axisbelow(True); a.set_xlabel("t [s]")
    for e in ("top", "right"): a.spines[e].set_visible(False)
    a.legend(frameon=False, fontsize=9)
fig.tight_layout(); fig.savefig(f"{here}/body_loads.png", dpi=110)
