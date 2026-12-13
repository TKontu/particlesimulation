"""tables.md and terms.png from summary.json and curves.json (LLM-built)."""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

H = Path(__file__).parent
S, K = json.loads((H / "summary.json").read_text()), json.loads((H / "curves.json").read_text())
L = ["# M1-059: all tables", "", "LLM-built, not expert-reviewed. Written by `report.py` from `summary.json`; rules: [RULES.md](RULES.md).",
     "**run** = the code itself ran; **evaluated** = its formulas in `refterms.py`. S = SPHinXsys, D = DualSPHysics v5.4.0.", ""]


def how(n):
    return "run" if n.startswith("D") or n in ("ours", "ours, limiter", "ours, limiter, v_w", "ours, ghost", "ours, ghost, limiter", "ours, v_w", "ours, v_w, limiter") else "evaluated"


def table(title, head, rows, note=""):
    L.extend([f"## {title}", ""] + ([note, ""] if note else []) + ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)] + ["| " + " | ".join(map(str, r)) + " |" for r in rows] + [""])


n0 = lambda v: f"{v:.0f}".replace("-0", "0") if abs(v) < 0.5 else f"{v:.0f}"
t4 = S["test 4"]
A, B = "acceleration of the lower sheet [m/s2], + = towards the other", "work of the term [W], - = damping"
table("Test 4: which pairs the limiter damps", ["side", "approaching: m/s2", "W", "separating: m/s2", "W"],
      [[n, n0(t4["approaching"][n][A]), f"{t4['approaching'][n][B]:.2f}", n0(t4["separating"][n][A]), f"{t4['separating'][n][B]:.2f}"] for n in t4["approaching"] if not n.startswith("density")],
      f"Force on one sheet, + = towards the other sheet; negative work = damping. Density rate of S against ours: {t4['approaching']['density rate, S against ours']} / {t4['separating']['density rate, S against ours']}.")
for what, name in (("push", "push away from the wall"), ("drag", "drag along the wall's motion")):
    rows = [r for r in S["test 3"] if what == "push" or r["motion"].startswith("sliding")]
    table(f"Test 3: {name} [m/s2], dissipation only", ["wall", "height [spacings]", "motion", "ours, run", "ours with limiter, run", "M1-056 rule, evaluated", "S, evaluated", "S with the other sign, evaluated"],
          [[r["wall"], r["height"], r["motion"]] + [n0(r[what][k]) for k in ("ours", "ours, limiter", "M1-056", "S", "S, other sign")] for r in rows])
table("Everything at once: rms difference over the larger rms", ["term", "ours with limiter against S", "against S with the other sign", "rms ours", "rms S"],
      [[k, f"{100 * v['difference over larger']:.1f} %", f"{100 * v['the same, S with the other sign']:.1f} %", f"{v['rms ours']:.4g}", f"{v['rms S']:.4g}"] for k, v in S["all terms at once"]["ours, limiter"].items()],
      "Disturbed box, both sides evaluated with smoothing length 1.5 spacings (our formulas equal our solver, `check.json`).")
table("Test 2a: density that the sum gives to liquid in the floor, above rest [%]", ["liquid", "depth [spacings]", "h 1.3 (S)", "h 1.5 (ours)"],
      [[r["kind"], r["depth"], f"{100 * r['h 1.3']:.1f}", f"{100 * r['h 1.5']:.1f}"] for r in S["test 2a, sum over rest density minus 1"]], "Evaluated. 1 % is 25 000 Pa.")
table("Test 2a: liquid 0.3 spacings inside the floor, 30 ms", ["liquid", "side", "how", "out", "at [ms]", "height at the end [spacings]", "fastest particle [m/s]", "all liquid in walls at the end"],
      [[*k.split(" | "), how(k.split(" | ")[1]), "yes" if v["pushed out"] else "no", "" if v["out at [ms]"] is None else f"{v['out at [ms]']:.1f}", f"{v['height at the end']:.2f}", f"{v['fastest [m/s]']:.2f}", v["liquid in walls at the end"]]
       for k, v in S["test 2a"].items()])
table("Test 2b: false pressure of the sum at once, lowest layer [Pa]", ["arrangement", "mean", "scatter", "largest"], [[k, n0(v["mean [Pa]"]), n0(v["scatter [Pa]"]), n0(v["largest [Pa]"])] for k, v in S["test 2b, false pressure of the sum at once"].items()],
      "Evaluated. Hydrostatic pressure there is 466 Pa, stagnation pressure of the M1-055 jet 3920 Pa.")
f = lambda v, d=2: "" if v is None else f"{v:.{d}f}"
table("Test 2b: the same liquid during 0.05 to 0.1 s", ["arrangement", "side", "how", "false pressure, lowest layer [Pa]", "floor force over weight", "its swing (std)", "fastest [m/s]"],
      [[*k.split(" | "), how(k.split(" | ")[1]), n0(v["false pressure of the lowest layer [Pa]"]), f(v["floor force over weight"], 3), f(v["its swing (std)"], 3), f(v["fastest after 0.05 s [m/s]"], 3)] for k, v in S["test 2b"].items()])
table("Test 5: one particle moving at a wall", ["place", "speed [m/s]", "side", "how", "lowest height [spacings], below 0 = in the wall", "height at the end", "speed at the end [m/s], + = away"],
      [[k.split(" | ")[0].rsplit(" ", 1)[0], k.split(" | ")[0].rsplit(" ", 1)[1], k.split(" | ")[1], how(k.split(" | ")[1]), f(-v["depth"]), f(v["height at the end"]), f(v["speed at the end [m/s], + = away"])] for k, v in S["test 5"].items()])
(H / "tables.md").write_text("\n".join(L))

# --- plot: colours follow the side in every panel
INK, SOFT = "#191919", "#666666"
COL = {"ours": "#257de0", "S": "#f47230", "reset": "#00b894", "D": "#6a4ce2"}
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT, "axes.edgecolor": "#cccccc", "axes.spines.top": False, "axes.spines.right": False})
fig, ax = plt.subplots(1, 3, figsize=(14.5, 4.6), layout="constrained")
a = ax[0]
for k, (n, c, lab) in enumerate((("ours, limiter, run", COL["ours"], "ours, with limiter (run)"), ("S, evaluated", COL["S"], "SPHinXsys (evaluated)"))):
    v = [-t4[m][n][B] for m in ("approaching", "separating")]
    b = a.bar(np.arange(2) + (k - 0.5) * 0.36, v, 0.33, color=c, label=lab)
    a.bar_label(b, [f"{x:.2f}" if x else "0" for x in v], padding=2, color=INK)
a.set(xticks=[0, 1], xticklabels=["sheets approaching", "sheets separating"], ylabel="energy taken out [W]", ylim=(0, 1.15), title="The two limiters damp opposite pairs")
a.legend(frameon=False, loc="upper center", fontsize=9)
a = ax[1]
for n, c, ls, lab in (("ours, limiter", COL["ours"], "-", "ours, with limiter (run)"), ("ours + reset, limiter", COL["reset"], "-", "the same + reset (evaluated)"), ("S", COL["S"], "-", "SPHinXsys (evaluated)"),
                      ("D", COL["D"], "-", "DualSPHysics (run)")):
    v = np.array(K[f"2a one_between | {n}"])
    a.plot(1e3 * v[:, 0], v[:, 1], color=c, ls=ls, lw=2, label=lab)
a.axhline(0, color=SOFT, lw=1)
a.text(30, 0.015, "wall surface", color=SOFT, ha="right", fontsize=9)
a.set(xlabel="time [ms]", ylabel="height over the wall [spacings]", ylim=(-0.4, 0.95), title="One particle placed inside the floor")
a.legend(frameon=False, loc="upper left", fontsize=9)
a = ax[2]
sp = (0.2, 1.0, 2.0)
for n, c, ls, lab in (("ours, ghost, limiter", COL["ours"], "-", "ours, old rule (run)"), ("ours, v_w, limiter", COL["ours"], "--", "ours, wall's speed (run)"), ("ours, v_w + reset, limiter", COL["reset"], "--", "the same + reset (evaluated)"),
                      ("S", COL["S"], "-", "SPHinXsys (evaluated)"), ("D", COL["D"], "-", "DualSPHysics (run)"), ("D, no-penetration", COL["D"], ":", "+ no-penetration (run)")):
    a.plot(sp, [-S["test 5"][f"in liquid {u} | {n}"]["depth"] for u in sp], color=c, ls=ls, lw=2, marker="o", ms=6, label=lab)
a.axhline(0, color=SOFT, lw=1)
a.text(0.12, -0.06, "wall surface", color=SOFT, fontsize=9)
a.set(xlabel="speed at the wall [m/s]", ylabel="lowest height over the wall [spacings]", ylim=(-0.55, 1.15), xticks=sp, title="A particle of still liquid pushed at the floor")
a.legend(frameon=False, loc="upper right", fontsize=8, ncols=2, handlelength=2.6, columnspacing=1)
for a in ax:
    a.grid(axis="y", color="#eeeeee", lw=0.8)
    a.set_axisbelow(True)
    a.title.set_fontsize(11)
fig.savefig(H / "terms.png", dpi=110, metadata={"Software": None})
