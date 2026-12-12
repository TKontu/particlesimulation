"""Tank-drain repeats before (../M1-022/records) and after the fixed drain order (records/) -> tank_repeats.png"""
import json, os
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
here = os.path.dirname(os.path.abspath(__file__))
def samples(f): return next(v for v in json.load(open(f"{here}/{f}.json")).values() if isinstance(v, dict) and "samples" in v)["samples"]
INK, MUTED, BLUE, ORANGE = "#222222", "#777777", "#2a78d6", "#eb6834"
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": INK})
fig, ax = plt.subplots(1, 2, figsize=(10.5, 3.2), sharex=True, sharey=True, facecolor="white")
old, new = "../M1-022/records/tank_", "records/tank_"
for a, title, ref, runs in [
    (ax[0], "Before: slots freed in scheduling order", old + "stored", [(old + "stored_r2", "stored, repeat 2", BLUE, "-"), (old + "stored_r3", "stored, repeat 3", BLUE, ":"), (old + "pooled", "pooled", ORANGE, "-")]),
    (ax[1], "Now: slots freed in descending order", new + "stored_r1", [(new + "stored_r2", "stored, repeat 2", BLUE, "-"), (new + "pooled", "pooled", ORANGE, "--")])]:
    s0 = samples(ref)
    for f, lab, c, ls in runs:
        s = samples(f); assert len(s) == len(s0)
        a.plot([r[0] for r in s], [r[1] - q[1] for r, q in zip(s, s0)], color=c, ls=ls, lw=1.8, label=lab)
    a.set_title(title, loc="left", fontsize=10); a.set_xlabel("t [s]"); a.legend(frameon=False, fontsize=9, loc="upper left")
    a.grid(color="#eeeeee", lw=.8); a.set_axisbelow(True)
    for e in ("top", "right"): a.spines[e].set_visible(False)
ax[0].set_ylabel("active particles minus\nfirst stored run"); fig.tight_layout(); fig.savefig(f"{here}/tank_repeats.png", dpi=110)
