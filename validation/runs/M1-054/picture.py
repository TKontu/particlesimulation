#!/usr/bin/env python3
"""failure.png: the jet at the first failure, and its pressure swing over time. LLM-built (M1-054).
Usage: picture.py --collect RAW   raw exploration runs -> jet_state.csv, jet_pressure.csv (the jet only)
       picture.py                 these files and jet_model.csv -> failure.png"""
import csv, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = {"L_q55": "time step as in the case", "L_q55_cfl0.125": "half the time step", "L_q55_cfl0.0625": "a quarter"}


def collect(raw):
    out = ["run,slot,x_mm,z_mm,u_m_s,w_m_s,p_pa"]
    for n in ("L_q55", "L_flood"):
        for r in csv.DictReader(line for line in open(raw / f"explore/{n}/state_m001.csv") if line[0] != "#"):
            if float(r["z"]) > 0.05:
                out.append(f"{n},{r['slot']},{1e3 * float(r['x']):.4f},{1e3 * float(r['z']):.4f},{float(r['u']):.4f},{float(r['w']):.4f},{225 * (float(r['rho']) - 1000):.1f}")
    (HERE / "jet_state.csv").write_text("\n".join(out) + "\n")
    out = ["run,t_s,largest_pressure_pa"]
    for n in RUNS:
        for k, r in enumerate(csv.DictReader(open(raw / f"explore/{n}/steps.csv"))):
            p = max(-float(r["above_level_pmin"]), float(r["above_level_pmax"]))
            if float(r["t_s"]) <= 0.07 and int(r["emitted_layers"]) and k % {"L_q55": 1, "L_q55_cfl0.125": 2, "L_q55_cfl0.0625": 4}[n] == 0:
                out.append(f"{n},{float(r['t_s']):.6e},{p:.4e}")
    (HERE / "jet_pressure.csv").write_text("\n".join(out) + "\n")


def envelope(t, p, w=0.0012):
    """Largest value within a window, so that the swing is a line and not a band."""
    return [max(q for s, q in zip(t, p) if abs(s - x) <= w / 2) for x in t]


def draw():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    INK, MUTED = "#191919", "#666666"
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#bbbbbb", "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True})
    fig, ax = plt.subplots(1, 3, figsize=(14, 5), layout="constrained", width_ratios=[1, 1, 1.7])
    cmap = LinearSegmentedColormap.from_list("p", ["#1c5cab", "#d9d9d6", "#c8322f"])
    rows = list(csv.DictReader(open(HERE / "jet_state.csv")))
    for a, n, first, title in ((ax[0], "L_q55", "2408", "55 mL/s, step 930"), (ax[1], "L_flood", "6007", "160 mL/s, step 560")):
        r = [q for q in rows if q["run"] == n]
        x, z, p = ([float(q[k]) for q in r] for k in ("x_mm", "z_mm", "p_pa"))
        im = a.scatter(x, z, c=[v / 1e3 for v in p], cmap=cmap, vmin=-15, vmax=15, s=95, edgecolor="white", lw=0.8)
        a.quiver(x, z, [float(q["u_m_s"]) for q in r], [float(q["w_m_s"]) for q in r], angles="xy", scale_units="xy", scale=0.8, width=0.005, color=INK)
        f = next(q for q in r if q["slot"] == first)
        a.plot(float(f["x_mm"]), float(f["z_mm"]), "o", ms=17, mfc="none", mec=INK, mew=2)
        a.axhline(90, color=MUTED, lw=1, ls="--"); a.text(22.2, 90.15, "emitter", color=MUTED, va="bottom")
        a.set(title=f"Jet from the side, {title}", xlabel="x, mm", xlim=(22, 38), ylim=(80.5, 91.5), aspect="equal")
    ax[0].set_ylabel("height, mm")
    fig.colorbar(im, ax=ax[1], label="pressure, kPa", shrink=0.75)
    b = ax[2]
    h = {}
    for f in ("jet_pressure.csv", "jet_model.csv"):
        for r in csv.DictReader(open(HERE / f)):
            h.setdefault(r["run"], []).append((1e3 * float(r["t_s"]), float(r["largest_pressure_pa"]) / 1e3))
    for n, c, ls, lw, label in (("L_q55", "#257de0", "-", 3.2, "solver"), ("model_old", INK, (0, (3, 2)), 1.3, "model of the jet alone, same update order"), ("L_q55_cfl0.125", "#f47230", "-", 1.8, "solver, half the time step"),
                                ("L_q55_cfl0.0625", "#00b894", "-", 1.8, "solver, a quarter of the time step"), ("model_new", "#6a4ce2", (0, (5, 1.5)), 1.8, "model, density after the velocity")):
        t, p = zip(*h[n])
        b.plot(t, [max(v, 1e-3) for v in envelope(t, p, 1.2)], color=c, ls=ls, lw=lw, label=label)
    t, p = zip(*h["L_q55"]); b.plot(t[-1], max(p[-25:]), "x", color="#257de0", ms=11, mew=2.5); b.annotate("stopped", (t[-1], max(p[-25:])), (8, 2), textcoords="offset points", color=MUTED)
    b.set(title="Largest pressure in the jet, limiter alone, 55 mL/s", xlabel="time, ms", ylabel="kPa", yscale="log", ylim=(0.0015, 40), xlim=(32, 70)); b.grid(color="#e8e8e8"); b.legend(frameon=False, fontsize=9, loc="lower right")
    fig.savefig(HERE / "failure.png", dpi=100, metadata={"Software": None})


if __name__ == "__main__":
    collect(Path(sys.argv[2])) if sys.argv[1:2] == ["--collect"] else draw()
