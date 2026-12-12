#!/usr/bin/env python3
"""M1-009 exploratory figures and plot (LLM-built, written after the 1 mm runs were seen; no verdict).
usage: explore.py <comparison.json> <records_dir> <explore.json> <plot.png>"""
import json, os, sys
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

cmp_, rec, out, png = sys.argv[1:]
d = json.load(open(cmp_)); col = {"19": "#257de0", "27": "#f47230"}; res = dict(basis=__doc__.split("\n")[0], spacings={}, wall_penetration={})
fig, ax = plt.subplots(2, 2, figsize=(11, 8), sharey="row", constrained_layout=True)
plt.rcParams.update({"font.size": 10}); INK, MUTE = "#191919", "#666666"
for j, (sp, name) in enumerate((("dp1", "1 mm"), ("dp075", "0.75 mm"))):
    e = d["spacings"][sp]["exploratory"]; r = {}; ymax = 0.9; off = []
    a = ax[0, j]; b = ax[1, j]
    a.axvspan(0.5, 2.5, color="#e8e8e8", zorder=0); a.text(2.8, ymax * .98, "shaded: start-up, always excluded", va="top", color=MUTE, fontsize=9)
    for f in e:
        C = np.array(e[f]["mean_capture_per_revolution_kg"]) * 1e3; left = np.array(e[f]["liquid_left_kg"]) * 1e3; k = np.arange(1, 25)
        n = sum(1 for q in d["runs"] if q.startswith(f"{sp}_fill{f}_"))
        for q, v in d["runs"].items():
            if q.startswith(f"{sp}_fill{f}_") and n > 1: a.plot(k, np.array(v["capture_per_revolution_kg"]) * 1e3, color=col[f], lw=.8, alpha=.5)
        a.plot(k, C, "-o", color=col[f], lw=2, ms=5, mec="white", mew=.8, label=f"{f} mm fill ({n} run{'s' if n > 1 else ''})")
        off += [f"{f} mm rev. {q + 1}: {C[q]:.2f} g" for q in range(24) if C[q] > ymax]
        mid = (left[1:] + left[:-1]) / 2
        b.plot(mid[2:], C[2:], "-o", color=col[f], lw=1.2, ms=5, mec="white", mew=.8, label=f"{f} mm fill")
        r[f] = dict(first6_g_per_rev=float(C[:6].mean()), revs_3_8=float(C[2:8].mean()), revs_9_16=float(C[8:16].mean()), revs_17_24=float(C[16:].mean()),
                    liquid_left_end_g=float(left[-1]), captured_fraction=float(1 - left[-1] / left[0]))
    if off: a.text(2.8, ymax * .92, "off scale: " + "; ".join(off).replace("; 27 mm rev. 2", ";\n27 mm rev. 2"), va="top", color=MUTE, fontsize=9)
    if len(e) == 2:
        L = {f: np.array(e[f]["liquid_left_kg"]) * 1e3 for f in e}; lo, hi = max(L["19"][-1], L["27"][-1]), min(L["19"][2], L["27"][2])
        r["shared_inventory_g_after_rev2"] = [lo, hi] if hi > lo else None
        if hi > lo:
            g = np.arange(25)
            r["mean_rate_over_shared_inventory_g_per_rev"] = {f: float((hi - lo) / (np.interp(-lo, -L[f], g) - np.interp(-hi, -L[f], g))) for f in e}
    res["spacings"][sp] = r
    a.set(title=f"{name} spacing: capture per revolution", xlabel="revolution after the collector opens", xlim=(.5, 24.5), ylim=(0, ymax)); b.set(title=f"{name} spacing: the same against liquid left (from rev. 3)", xlabel="liquid left [g]"); b.set_ylim(0); b.set_xlim(31.5, 23)
    a.legend(frameon=False, loc="center right"); b.legend(frameon=False, loc="upper right")
for a in ax.flat: a.grid(color="#e6e6e6", lw=.6); a.set_axisbelow(True); [a.spines[s].set_visible(False) for s in ("top", "right")]; a.tick_params(colors=MUTE)
for a in ax[:, 0]: a.set_ylabel("captured [g per revolution]")
for q in d["runs"]:
    g = json.load(open(os.path.join(rec, q + ".json")))["gear_sump"]; c = g["end_state"]["geometry_check_at_end_angle"]
    res["wall_penetration"][q] = dict(inside_housing_solid=c["inside_housing_solid"], inside_gear_deeper_than_spacing=c["inside_gear_deeper_than_spacing"], share_of_liquid_left=c["inside_housing_solid"] / c["fluid_particles"])
json.dump(res, open(out, "w"), indent=1); fig.savefig(png, dpi=110); print(json.dumps(res, indent=1))
