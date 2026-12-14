#!/usr/bin/env python3
"""Plot M1-093 results -> folded.png. Host only. LLM-built.

Usage: plot.py DIR_WITH_CSV_AND_JSON OUT_PNG
"""
import csv, json, pathlib, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def load_series(p):
    out = {"shift": {}, "noshift": {}}
    with pathlib.Path(p).open() as f:
        r = csv.DictReader(f)
        for col in r.fieldnames:
            if col != "run":
                out["shift"][col] = []
                out["noshift"][col] = []
        for row in r:
            d = out[row["run"]]
            for k, v in row.items():
                if k == "run":
                    continue
                d[k].append(float(v) if v != "" else np.nan)
    for k in out:
        for c in out[k]:
            out[k][c] = np.asarray(out[k][c], dtype=float)
    return out


def main():
    d = pathlib.Path(sys.argv[1])
    out_png = pathlib.Path(sys.argv[2])
    ser = load_series(d / "series.csv")
    summ = json.loads((d / "summary.json").read_text())
    rst = json.loads((d / "reset_check.json").read_text())

    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.3), constrained_layout=True)

    # Panel 1: Gap G (%) vs time for surf and never, noshift vs shift
    ax = axes[0]
    for x0, x1 in ((0.20, 0.50), (1.50, 2.00)):
        ax.axvspan(x0, x1, color="#e8edf2", zorder=0)
    ax.axhline(0, color="#666", lw=0.8, ls=":")
    s, ns = ser["shift"], ser["noshift"]
    ax.plot(ns["t"], ns["surf_G"], color="#c0392b", lw=2.0, label="noshift: folded from surface")
    ax.plot(ns["t"], ns["never_G"], color="#2980b9", lw=2.0, label="noshift: never at surface")
    ax.plot(s["t"], s["surf_G"], color="#c0392b", lw=1.5, ls="--", alpha=0.85, label="shift: folded from surface")
    ax.plot(s["t"], s["never_G"], color="#2980b9", lw=1.5, ls="--", alpha=0.85, label="shift: never at surface")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Density gap G [%] (+ = thinner than carried)")
    ax.set_title("Clean deep oil: folded vs never at surface")
    ax.set_xlim(0, 2.0)
    ax.legend(fontsize=8, frameon=True, loc="upper right")
    ax.grid(alpha=0.25)

    # Panel 2: Folded-surface excess Delta_fold = G(surf) - G(never) and RMS speed
    ax = axes[1]
    for x0, x1 in ((0.20, 0.50), (1.50, 2.00)):
        ax.axvspan(x0, x1, color="#e8edf2", zorder=0)
    ax.axhline(0, color="#666", lw=0.8, ls=":")
    ax.plot(ns["t"], ns["surf_G"] - ns["never_G"], color="#c0392b", lw=2.0, label="noshift: Delta_fold [pp]")
    ax.plot(s["t"], s["surf_G"] - s["never_G"], color="#e67e22", lw=1.6, ls="--", label="shift: Delta_fold [pp]")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Folded excess G(surf) - G(never) [pp]")
    ax.set_title("Folded-surface excess & bath calming")
    ax.set_xlim(0, 2.0)
    ax.grid(alpha=0.25)
    ax2 = ax.twinx()
    ax2.plot(ns["t"], ns["rms_u"], color="#2c3e50", lw=1.2, alpha=0.65, ls=":", label="noshift RMS speed [m/s]")
    ax2.set_ylabel("RMS oil speed [m/s]", color="#2c3e50")
    ax2.tick_params(axis="y", labelcolor="#2c3e50")
    ax2.set_ylim(0, max(1.0, float(np.nanmax(ns["rms_u"])) * 1.15))
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=8, frameon=True, loc="upper right")

    # Panel 3: Two-sided reset pressure & Marrone surface-region flag (noshift, peak hole & calm)
    ax = axes[2]
    pk = rst["noshift"].get("peak_hole", rst["noshift"]["early_025"])["classes"]
    cm = rst["noshift"]["calm_175"]["classes"]
    cats = [
        ("Open\nsurface\n(peak)", pk.get("open_surface", {})),
        ("Hole\nsurface\n(peak)", pk.get("hole_surface", {})),
        ("Folded\ndeep\n(1.75 s)", cm.get("deep_folded_surf", {})),
        ("Never\ndeep\n(1.75 s)", cm.get("deep_never_surf", {})),
    ]
    labels = [c[0] for c in cats]
    press_kpa = [c[1].get("p_reset_mean_pa", 0.0) / 1000.0 if c[1].get("n", 0) > 0 else 0.0 for c in cats]
    flagged = [c[1].get("marrone_region_pct", 0.0) if c[1].get("n", 0) > 0 else 0.0 for c in cats]
    x = np.arange(len(cats))
    bars = ax.bar(x, press_kpa, color=["#7f8c8d", "#8e44ad", "#c0392b", "#2980b9"], width=0.58)
    ax.axhline(0, color="#666", lw=0.8)
    for b, p_v, f_v, (_, info) in zip(bars, press_kpa, flagged, cats):
        n_c = info.get("n", 0)
        y_txt = p_v - 15 if p_v < -50 else p_v + 12
        va = "top" if p_v < -50 else "bottom"
        ax.text(b.get_x() + b.get_width() / 2, y_txt, f"{p_v:.0f} kPa\nflag {f_v:.0f}%\n(n={n_c})",
                ha="center", va=va, fontsize=7.5)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.5)
    ax.set_ylabel("Mean two-sided reset pressure [kPa]")
    ax.set_title("What a two-sided reset would set (noshift)")
    ymin = min(press_kpa) * 1.28 - 40 if min(press_kpa) < 0 else -50
    ymax = max(press_kpa) * 1.25 + 60 if max(press_kpa) > 0 else 80
    ax.set_ylim(ymin, ymax)
    ax.grid(axis="y", alpha=0.25)

    fig.suptitle(f"M1-093: Oil folded from the surface (4 mm, 2.0 s) — verdict: {summ['verdict']}", fontsize=11, fontweight="bold")
    fig.savefig(out_png, dpi=150)
    plt.close(fig)
    print(f"wrote {out_png}")


if __name__ == "__main__":
    main()
