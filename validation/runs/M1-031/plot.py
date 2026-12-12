#!/usr/bin/env python3
"""M1-031 figure from summary.json -> scores.png. LLM-built. Usage: plot.py"""
import json
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
S = json.loads((HERE / "summary.json").read_text())
B = S["bands"]
INK, MUTED, BLUE, GREY, GREEN = "#1a1a19", "#6b6a66", "#2a78d6", "#d9d8d3", "#1baf7a"
ROWS = [("lobovsky_h300", "M1-012 baseline"), ("lobovsky_h300_limiter_delta", "M1-012 limiter + delta"), ("dualsphysics", "M1-020 DualSPHysics"),
        ("dp5_c50", "M1-021 5 mm, c0 50"), ("dp333_c50", "M1-021 3.33 mm, c0 50"), ("dp25_c50", "M1-021 2.5 mm, c0 50"), ("dp5_c80", "M1-021 5 mm, c0 80")]
SETS = {s["name"]: s for s in S["sets"]}
plt.rcParams.update({"font.size": 9, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": INK,
                     "axes.edgecolor": GREY, "axes.spines.top": False, "axes.spines.right": False})


def runs(s, get):
    """One value per scored run; for the gauge run one value per gauge distance."""
    per = [r["probes"].values() if s["name"] == "dualsphysics" else [r["probes"][r["probe"]]] for r in s["per_run"] if r.get("probes")]
    return [v for ps in per for p in ps if (v := get(p)) is not None]


full = lambda k, f: lambda p: p[k].get(f) if p[k]["verdict"] in ("pass", "fail") else None
PANELS = [("1  Front speed / √(gH)", "front_speed", lambda s: [r["front"]["speed"] for r in s["per_run"] if "speed" in r["front"]], (0, 2)),
          ("2a  Impulse, paper's definition [mb s]", "impulse_mb_s", lambda s: runs(s, full("impulse", "a_mb_s")), (0, 11)),
          ("2b  Impulse, 88 ms [mb s], limits of 2a", "impulse_mb_s", lambda s: runs(s, full("impulse", "b_mb_s")), (0, 11)),
          ("3  Sensor-area peak [mb], log scale", "area_peak_mb", lambda s: runs(s, full("area_peak", "mb")), (40, 4000)),
          ("4  Mean pressure 10-88 ms / measured", "later_mean_over_measured_median", lambda s: runs(s, full("later", "mean_over_measured_median")), (0, 2))]
fig, axs = plt.subplots(2, 3, figsize=(12.5, 7.2), facecolor="white")
for i, (ax, (title, band, get, lim)) in enumerate(zip(axs.flat, PANELS)):
    if "log" in title:
        ax.set_xscale("log")
    ax.axvspan(*B[band], color=GREEN, alpha=0.3, lw=0)
    for y, (n, _) in enumerate(ROWS):
        v = get(SETS[n])
        low = [r["area_peak"]["mb"] for r in SETS[n]["per_run"] if r["area_peak"].get("lower_bound")] if "peak" in title else []
        if v:
            ax.plot(low, [y] * len(low), "o", ms=7, mfc="white", mec=BLUE, mew=1.5, zorder=3)
            v = [x for x in v if x not in low]
            ax.plot(v, [y] * len(v), "o", ms=8, mfc=BLUE, mec="white", mew=1, alpha=0.75, clip_on=False)
        else:
            ax.text(0.98, y, "not scored", transform=ax.get_yaxis_transform(), color=MUTED, fontsize=8, va="center", ha="right")
    ax.set_xlim(*lim); ax.set_ylim(len(ROWS) - 0.5, -0.5)
    ax.set_yticks(range(len(ROWS)), [l for _, l in ROWS] if i % 3 == 0 else []); ax.tick_params(length=0)
    ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True); ax.set_title(title, loc="left", fontsize=9.5)
ax = axs[1, 2]
ax.axhspan(*B["area_peak_mb"], color=GREEN, alpha=0.3, lw=0)
for n, label, col, ls in (("dp5_c80", "5 mm, c0 80", INK, "-"), ("dp5_c50", "5 mm, c0 50", BLUE, "-"), ("dp333_c50", "3.33 mm, c0 50", BLUE, "--"), ("dp25_c50", "2.5 mm, c0 50 (one run)", BLUE, ":")):
    q = SETS[n]["probes"]["area"]["peak_mb_by_mean_width_ms"]
    ax.plot([float(w) for w in q], [v["median"] for v in q.values()], color=col, ls=ls, lw=2, label=label)
ax.axvline(1.5, color=MUTED, lw=1)
ax.text(1.6, 47, "measured rise time\nstarts at 1.5 ms", fontsize=8, color=MUTED, va="bottom")
ax.set_xscale("log"); ax.set_yscale("log"); ax.set_ylim(40, 4000); ax.grid(axis="y", color=GREY, lw=0.6); ax.set_axisbelow(True)
ax.set_xticks([0.1, 1, 10], ["0.1", "1", "10"]); ax.set_yticks([100, 1000], ["100", "1000"]); ax.minorticks_off()
ax.set_title("Area peak [mb] by running-mean width [ms]\n(not a score)", loc="left", fontsize=9.5); ax.legend(frameon=False, fontsize=8, labelspacing=0.25, loc="lower left", bbox_to_anchor=(0, 0.27))
fig.suptitle("Dam-break scores, sensor 1. Green: limits for a pass. One dot per run (DualSPHysics: one per gauge distance). Open dot: stopped run, lower bound.", x=0.01, ha="left", fontsize=10.5)
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(HERE / "scores.png", dpi=110)
