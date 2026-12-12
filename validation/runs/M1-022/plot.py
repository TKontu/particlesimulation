"""Pool demand per particle and tank repeatability (records/*.json) -> pool_demand.png"""
import json, os
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
here = os.path.dirname(os.path.abspath(__file__)); rec = lambda n: next(v for v in json.load(open(f"{here}/records/{n}.json")).values() if isinstance(v, dict) and "performance" in v)
INK, MUTED, BLUE, ORANGE = "#222222", "#777777", "#2a78d6", "#eb6834"
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": INK})
fig = plt.figure(figsize=(11.5, 3.9), facecolor="white"); g = fig.add_gridspec(2, 2)
top = fig.add_subplot(g[0, 1]); ax = [fig.add_subplot(g[:, 0]), top, fig.add_subplot(g[1, 1], sharex=top, sharey=top)]
cases = [("dam", "dam break, 1.2 s"), ("tank", "tank drain, 2.2 s (floods)"), ("couette", "Couette, 0.3 s"), ("two_gears", "two gears, 0.12 s")]
for i, (c, n) in enumerate(cases):
    v = rec(c + "_pooled")["performance"]["neighbour_pool"]["max_demand_per_particle"]
    ax[0].barh(i, v, height=.5, color=BLUE); ax[0].text(v + 2, i, f"{v:.1f}", va="center")
ax[0].axvline(128, color=INK, lw=1.2, ls="--"); ax[0].text(126, -.62, "pool size 128", ha="right", va="center", fontsize=9)
ax[0].set_yticks(range(4), [n for _, n in cases]); ax[0].set_ylim(3.5, -.9); ax[0].set_xlim(0, 140)
ax[0].set_title("Largest pool demand over all builds [entries per particle]", loc="left", fontsize=10)
s0 = rec("tank_stored")["samples"]
for a, c, lab, ns in [(ax[1], BLUE, "stored, 2 repeats", ("stored_r2", "stored_r3")), (ax[2], ORANGE, "pooled, 2 runs", ("pooled", "pooled_r2"))]:
    for n, ls in zip(ns, ("-", ":")):
        s = rec("tank_" + n)["samples"]; a.plot([r[0] for r in s], [r[1] - q[1] for r, q in zip(s, s0)], color=c, lw=1.8, ls=ls)
    a.text(.02, .85, lab, transform=a.transAxes, fontsize=9)
ax[1].tick_params(labelbottom=False); ax[2].set_xlabel("t [s]")
ax[1].set_title("Tank drain: active particles minus first stored run (of ~14 000)", loc="left", fontsize=10)
for a in ax:
    a.grid(color="#eeeeee", lw=.8); a.set_axisbelow(True)
    for e in ("top", "right"): a.spines[e].set_visible(False)
ax[0].grid(False, axis="y"); fig.tight_layout(); fig.savefig(f"{here}/pool_demand.png", dpi=110)
