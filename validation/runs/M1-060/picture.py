#!/usr/bin/env python3
"""order.png: pressure in the young jet and how far each run gets, old and new update order. LLM-built (M1-060).
Usage: picture.py --collect RAW   replays -> jet_pressure.csv; picture.py   that file and summary.json -> order.png"""
import csv, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD, NEW, INK, MUTED = "#eb6834", "#2a78d6", "#191919", "#666666"
LABEL = {"old": "old order: density rate from the velocity before the step", "new": "new order: from the velocity after it"}


def collect(raw):
    out = ["order,t_s,largest_pressure_pa"]
    for o in ("old", "new"):
        for r in csv.DictReader(open(raw / f"replay/L_{o}_first_1500_steps/steps.csv")):
            if int(r["emitted_layers"]):
                out.append(f"{o},{float(r['t_s']):.6e},{max(-float(r['above_level_pmin']), float(r['above_level_pmax'])):.4e}")
    (HERE / "jet_pressure.csv").write_text("\n".join(out) + "\n")


def reached():
    """(label, share of the planned time reached with the old and the new order)"""
    s = json.loads((HERE / "summary.json").read_text())
    planned = {"tank_q55": 132000, "tank_flood": 88000}
    name = {"L": "limiter alone", "LDSNF": "limiter and all four others"}
    out = [(f"tank {'55' if f == 'tank_q55' else '160'} mL/s,\n{name[k]}", *(1.0 if x[f"{o}_first_step"] is None else x[f"{o}_first_step"] / planned[f] for o in ("old", "new"))) for q, x in s["cause"].items() for k, f in [q.split("/")]]
    if "dam_break" in s:
        steps = lambda d: [r["steps"] / r["planned_steps"] for r in d]
        out.append(("dam break, limiter and\ndensity diffusion, median of 3", *(sorted(steps(s["dam_break_reached"][o]))[1] for o in ("old", "new"))))
    return out


def draw():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#bbbbbb", "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True})
    fig, (a, b) = plt.subplots(1, 2, figsize=(13, 4.8), layout="constrained")
    rows = list(csv.DictReader(open(HERE / "jet_pressure.csv")))
    for o, c in (("old", OLD), ("new", NEW)):
        t, p = zip(*((1e3 * float(r["t_s"]), float(r["largest_pressure_pa"]) / 1e3) for r in rows if r["order"] == o))
        e = [max(p[max(0, i - 13):i + 14]) for i in range(len(p))]  # largest within 1.2 ms, so that the swing is a line and not a band
        a.plot(t, [max(v, 1e-3) for v in e], color=c, lw=2, label=LABEL[o])
        if o == "old":
            a.plot(t[-1], e[-1], "o", color=c, ms=8, mec="white", mew=2)
            a.annotate(f"stopped, step {round(t[-1] / 1e3 / (6 / 132000))}", (t[-1], e[-1]), (8, -3), textcoords="offset points", color=INK)
    a.set(title="Largest pressure in the falling jet, 55 mL/s, limiter alone", xlabel="time, ms", ylabel="kPa", yscale="log", xlim=(30, 69), ylim=(0.01, 40))
    a.grid(color="#e8e8e8")
    runs = reached()
    for i, (_, old, new) in enumerate(runs):
        for v, c, dy in ((old, OLD, -0.19), (new, NEW, 0.19)):
            b.barh(i + dy, 100 * v, 0.34, color=c)
            b.text(100 * v + 1.2, i + dy, "complete" if v >= 1 else f"stopped at {100 * v:.2g} %", va="center", fontsize=9)
    b.set_yticks(range(len(runs)), [r[0] for r in runs], color=INK)
    b.invert_yaxis()
    b.set(title="How far the runs get", xlabel="% of the planned time", xlim=(0, 122), xticks=range(0, 101, 25))
    b.grid(axis="x", color="#e8e8e8"); b.tick_params(axis="y", length=0)
    fig.legend(*a.get_legend_handles_labels(), loc="outside lower center", ncols=2, frameon=False)
    fig.savefig(HERE / "order.png", dpi=100, metadata={"Software": None})


if __name__ == "__main__":
    collect(Path(sys.argv[2])) if sys.argv[1:2] == ["--collect"] else draw()
