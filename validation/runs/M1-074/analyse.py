#!/usr/bin/env python3
"""Analysis of M1-074 step 1 by RULES.md: analyse.py RAW -> summary.json, checks.png. LLM-built.
Readings of M1-059 (compare.py) and M1-056 (analyse.py: ring, exact_start_up, differences) are imported or executed, not copied."""
import json
import math
import sys
from pathlib import Path

import numpy as np

import checks

HERE = Path(__file__).resolve().parent
raw = Path(sys.argv[1])
c59 = checks.c59
code = (HERE.parent / "M1-056/analyse.py").read_text()
g = {"__file__": str(HERE / "x.py")}
keep, sys.argv = sys.argv, ["x", str(raw), str(raw)]
exec(code.split("\ndef couette(")[0], g)                                     # definitions only
exec("VOLATILE" + code.split("\nVOLATILE")[1].split("\ndef repeats(")[0], g)
sys.argv = keep
num, load = g["num"], g["load"]
R1, OMEGA, RHO, C = 0.0805, g["OMEGA"], g["RHO"], 100.0
DSPH = json.loads((HERE.parent / "M1-059/summary.json").read_text())

# ---- 1 still water
rec = load(raw / "still_profile.json")
w = rec["wcsph"]
h = np.array(w["max_speed_history_m_s"])
tail = h[h[:, 0] > 1.0, 1]
base = load(HERE.parent / "M1-001/run_record.json")["wcsph"]["acceptance"]
a = w["acceptance"]
still = dict(pressure_errors=[num(p["relative_error"], 3) for p in w["pressure_samples"]], fastest_at_the_end_m_s=num(a["residual_velocity_m_s"], 3), limit_m_s=num(a["residual_velocity_threshold_m_s"], 4),
             without_damping_1_to_1_5_s=dict(samples=len(tail), largest_m_s=num(tail.max(), 3), mean_m_s=num(tail.mean(), 3), share_above_the_limit=num((tail > a["residual_velocity_threshold_m_s"]).mean(), 3)),
             default_settings_m1_001_fastest_at_the_end_m_s=num(base["residual_velocity_m_s"], 3), met=a["pass"], scheme_profile_in_the_record=w["params"].get("scheme_profile"), wall_time_s=num(w["wall_time_s"], 3))

# ---- M1-059 setups
out = json.loads((raw / "setups.out.json").read_text())
weight = c59.RHO * c59.DP**3 * 1000 * 9.81
terms, logs = {}, {}
near = lambda x, y: bool(abs(x - y) <= 0.05)
for name, (s, ids, _, _) in checks.setups().items():
    test, rest = name.split(" ", 1)
    v = logs[name] = c59.solver_log(out[name], s, ids)
    d = DSPH[f"test {test}"][f"{rest} | D"]
    o = {"2a": c59.read2a, "5": c59.read5}[test](v) if test != "2b" else c59.read2b(v, weight)
    row = dict(ours={k: num(x) if isinstance(x, float) else x for k, x in o.items()}, dualsphysics={k: num(x) if isinstance(x, float) else x for k, x in d.items()}, stopped=out[name]["stop"])
    if test == "2a":
        row |= dict(same_outcome=o["pushed out"] == d["pushed out"], equal=near(o["height at the end"], d["height at the end"]), met=o["pushed out"] == d["pushed out"])
    elif test == "5":
        went, ends = [x["depth"] > 0 for x in (o, d)], [x["height at the end"] < 0 for x in (o, d)]
        row |= dict(goes_below_the_surface=dict(ours=went[0], dualsphysics=went[1]), below_at_the_end=dict(ours=ends[0], dualsphysics=ends[1]), same_outcome=went[0] == went[1] and ends[0] == ends[1], equal=near(o["depth"], d["depth"]))
        row["met"] = row["same_outcome"]
    else:
        row["met"] = bool(abs(o["false pressure of the lowest layer [Pa]"]) <= 255 and abs(o["floor force over weight"] - 1) <= 0.05 and o["most liquid in walls"] <= d["most liquid in walls"])
    terms[name] = row


# ---- ring
def states_ours(size):
    f, i, rows = np.fromfile(raw / f"states_{size}.bin", "<f4"), 0, []
    k = load(raw / f"ring_profile_{size}.json")
    dt = 0.028 / {"4mm": 2025, "2mm": 4049}[size]                            # steps printed by the product for these cases
    while i < len(f):
        k, n = int(f[i]), int(f[i + 1])
        q = f[i + 2:i + 2 + 7 * n].reshape(n, 7).astype(float)
        rows.append((k * dt, q[:, :3], q[:, 3:6], C**2 * (q[:, 6] - RHO)))
        i += 2 + 7 * n
    return rows


def states_dsph(size):
    """axis x -> z, centre at 0.2"""
    import csv
    rows = []
    for f in sorted((raw / f"dsph_ring_{size}/csv").glob("p_[0-9]*.csv")):
        r = [q for q in csv.reader(f.open(), delimiter=";") if q]
        head = next(i for i, q in enumerate(r) if q[0].strip().startswith("Pos"))
        names = [c.split(" ")[0].strip() for c in r[head] if c.strip()]
        a = np.array([[float(v) for v in q if v.strip()] for q in r[head + 1:]])
        col = {c: a[:, k] for k, c in enumerate(names)}
        x = np.column_stack([col["Pos.y"] - 0.2, col["Pos.z"] - 0.2, col["Pos.x"]])
        rows.append((float(r[1][0]), x, np.column_stack([col["Vel.y"], col["Vel.z"], col["Vel.x"]]), C**2 * RHO / 7 * ((col["Rhop"] / RHO) ** 7 - 1)))
    return rows


def ring_read(rows, size):
    dp = float(size[0]) / 1e3
    r2, length, m = R1 + 8 * dp, 12 * dp, RHO * dp**3
    out = []
    for t, x, u, p in rows:
        r = np.hypot(x[:, 0], x[:, 1])
        ur, ut = (x[:, 0] * u[:, 0] + x[:, 1] * u[:, 1]) / r, (x[:, 0] * u[:, 1] - x[:, 1] * u[:, 0]) / r
        deep = np.maximum(R1 - r, r - r2) / dp
        out.append([t, deep.max(), (deep > 0).sum() / len(r), np.linalg.norm(u, axis=1).max(), np.sqrt((ur**2).mean()), m * (r * ut).sum() / length, p.mean(), len(r), (R1 - r).max() / dp, (r - r2).max() / dp])
    return np.array(out)


def at_contact(v, size):
    """angular momentum of the oil per length at 14 ms over the exact impulse (M1-056 measures the torque instead); without sign: DualSPHysics turns the other way about this axis"""
    dp = float(size[0]) / 1e3
    t = g["CONTACT_S"]
    return None if v[-1, 0] < t else num(abs(np.interp(t, v[:, 0], v[:, 5])) / g["exact_start_up"](R1, R1 + 8 * dp, t), 3)


ring, curves = {}, {}
for size in ("4mm", "2mm"):
    row = ring[size] = {}
    r = g["ring"](raw / f"ring_profile_{size}.json")
    row["verdict_reading_of_m1_056"] = {k: r[k] for k in ("D", "D_28ms", "right", "fastest_m_s", "oil_inside_gap") if k in r}
    for side, rows in (("ours", states_ours(size)), ("dualsphysics", states_dsph(size))):
        v = curves[size, side] = ring_read(rows, size)
        first = lambda m: num(1e3 * v[np.flatnonzero(m)[0], 0], 3) if m.any() else None
        row[side] = dict(ends_at_ms=num(1e3 * v[-1, 0], 4), particles_at_start_and_end=[int(v[0, 7]), int(v[-1, 7])], drag_from_the_oil_at_14_ms=at_contact(v, size), deepest_in_a_wall_spacings=num(v[:, 1].max(), 3),
                         deepest_in_the_cylinder_and_outer_wall=[num(v[:, 8].max(), 3), num(v[:, 9].max(), 3)], over_half_a_spacing_from_ms=first(v[:, 1] > 0.5), most_oil_in_walls_share=num(v[:, 2].max(), 3),
                         fastest_m_s=num(v[:, 3].max(), 4), over_10_m_s_from_ms=first(v[:, 3] > 10), largest_radial_rms_m_s=num(v[:, 4].max(), 3), mean_pressure_range_kpa=[num(v[:, 6].min() / 1e3, 3), num(v[:, 6].max() / 1e3, 3)])
    d = row["dualsphysics"]
    row["dualsphysics_shows_the_fault"] = bool(d["deepest_in_a_wall_spacings"] > 0.5 or d["fastest_m_s"] > 10)
    row["met"] = bool(r.get("right", False))
ring["2mm"]["verdict_reading_of_m1_056"] = dict(D=None, right=False, stopped=(raw / "ring_2mm.log").read_text().strip())

off = g["differences"](load(raw / "off_base.json"), load(raw / "off_new.json"))
cost = load(raw / "cost.json")
answer = {"1 still water": still["met"], **{k: v["met"] for k, v in terms.items()}, "ring 4 mm": ring["4mm"]["met"], "ring 2 mm": ring["2mm"]["met"]}
doc = dict(note="LLM-built (M1-074 step 1), not expert-reviewed. Rules: RULES.md. One run per setup; DualSPHysics values of the M1-059 setups are the stored ones, its ring was run here.", met=answer, still_water=still, setups_of_m1_059=terms, ring=ring,
           profile_off=dict(case="ring, 4 mm, opt-in scheme of M1-051", compared="record of the base revision against this code, all fields but times, paths, revision and memory", fields_that_differ=off), cost=cost)
(HERE / "summary.json").write_text(json.dumps(doc, indent=1) + "\n")
print(json.dumps(answer, indent=1), json.dumps(ring, indent=1), off)

# ---- picture
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, GRID, COL = "#52514e", "#c3c2b7", dict(ours="#257de0", dualsphysics="#f47230")
NAME = dict(ours="ours, new profile", dualsphysics="DualSPHysics")
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": GRID, "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
                     "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(1, 3, figsize=(13, 4.2), constrained_layout=True)
keys = [k for k in terms if k.startswith("5 ")]
y = np.arange(len(keys))[::-1]
for side, dy in (("ours", 0.13), ("dualsphysics", -0.13)):
    ax[0].plot([terms[k][side]["depth"] for k in keys], y + dy, "o", ms=8, color=COL[side], label=NAME[side])
ax[0].axvline(0, color=INK, lw=1)
ax[0].text(0.03, len(keys) - 0.45, "in the floor", fontsize=9)
ax[0].set(yticks=y, yticklabels=[k[2:].replace("alone ", "alone, ").replace("liquid ", "liquid, ") + " m/s" for k in keys], xlabel="lowest point below the floor's surface [spacings]", ylim=(-0.6, len(keys) - 0.2))
ax[0].set_title("Particle sent at the floor", fontsize=11, loc="left")
for a, size in zip(ax[1:], ("4mm", "2mm")):
    for side in ("ours", "dualsphysics"):
        v = curves[size, side]
        a.plot(1e3 * v[:, 0], np.maximum(v[:, 1], 0), color=COL[side], lw=2, label=NAME[side])
        if v[-1, 0] < 0.0275:
            a.plot(1e3 * v[-1, 0], max(v[-1, 1], 0), "x", color=COL[side], ms=10, mew=3)
            a.annotate("stopped at the\nspeed limit", (1e3 * v[-1, 0], max(v[-1, 1], 0)), xytext=(7.5, 0.04), textcoords="data", fontsize=9, arrowprops=dict(arrowstyle="-", color=INK, lw=0.8))
    a.axhline(0.5, color=INK, lw=1, ls="--")
    a.set(xlabel="time [ms]", ylabel="deepest oil in a wall [spacings]", xlim=(0, 28.5), ylim=(0, None))
    a.set_title(f"Ring, {size[0]} mm (dashed: leak limit)", fontsize=11, loc="left")
fig.legend(*ax[0].get_legend_handles_labels(), frameon=False, loc="outside upper left", ncols=2, fontsize=10)
fig.savefig(HERE / "checks.png", dpi=100, metadata={"Software": None})
