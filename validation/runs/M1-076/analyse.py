#!/usr/bin/env python3
"""Analysis of M1-076 by RULES.md -> summary.json, stops.png. LLM-built.
usage: analyse.py RAW M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW M1_068_RAW M1_072_RAW M1_073_RAW WALLS_2MM
Measures, limits and judgement are those of M1-064 (commit 8f98e28) as validation/runs/M1-068/analyse.py loads them, the way M1-072 does it; run from there and not copied."""
import json, pathlib, re, sys
import numpy as np
from make_cases import RUNS

new, r65, r64, r62, r56, r68, r72, r73, w2 = (pathlib.Path(a).resolve() for a in sys.argv[1:10])
here = pathlib.Path(__file__).resolve().parent
src = here.parent / "M1-068"
sys.path.insert(0, str(src))                                                           # `forecast` is that of M1-068
g68 = {"__file__": str(src / "x.py")}
keep, sys.argv = sys.argv, ["x", str(r68), str(r65), str(r64), str(r62), str(r56), str(w2)]
exec((src / "analyse.py").read_text().split("\nKEYS = dict(")[0], g68)                 # definitions only
sys.argv = keep
A, F, num, read, judge, centre, state, files = (g68[k] for k in "A F num read judge centre state files".split())
tree, DP, END, BUDGET_H = A["g"]["cKDTree"], 0.002, 0.3, 16.0
premises = json.loads((here / "premises.json").read_text())["runs"]

EARLIER = {"M1-064": (r64, "reset_2mm"), "M1-065 (the base)": (r65, "both_off_2mm"), "M1-068": (r68, "thin_2mm"), "M1-072": (r72, "noshift_2mm"), "M1-073": (r73, "both_2mm")}
KEYS = {"base": (r65, "both_off_2mm"), **{n: (new, f"{n}_2mm") for n in RUNS}}
CHANCE, FACTORS = ("base", "cfl0245", "cfl0255"), dict(shifting=("shift0", "shift1", "shift4"), time_step=("cfl0125", "cfl00625"), sound_speed=("c168", "c240"))


def passes(rec, speed=10.0):
    """First time any oil is above `speed`. At the limit itself: the step the solver names; otherwise the first 50-step sample whose maximum is above."""
    if speed == 10.0 and rec["stopped"] and rec["case"]["sound_speed_m_s"] == 100.0:
        return int(re.search(r"at step (\d+): sound", rec["stopped"])[1]) * rec["dt_s"]
    return next((t for t, u in rec["umax"] if u > speed), None)


def oil(where, key):
    """States from 0.10 s: share of all oil with other oil nearer than half a spacing, the same for oil within two spacings of the disk in the last state, and the fast oil."""
    c, rows = centre("2mm"), []
    for f in files(where, key):
        t, a = state(f)
        if t < 0.1 - 1e-6:
            continue
        x, u = a[:, :3] - c, np.linalg.norm(a[:, 3:6], axis=1)
        s = np.hypot(np.maximum(np.hypot(x[:, 0], x[:, 1]) - F.RAD, 0), np.maximum(np.abs(x[:, 2]) - F.WID / 2, 0))
        near, d = (s > 0) & (s < 2 * DP), tree(x).query(x, 2)[0][:, 1] < 0.5 * DP
        rows.append((t, d.mean(), d[near].mean(), (u > 9).sum(), (u > 10).sum()))
    q = np.array(rows)
    return dict(states=len(q), clump_share_all_oil=num(q[:, 1].mean(), 3), worst_state=num(q[:, 1].max(), 3), clump_share_near_the_disk_last_state=num(q[-1, 2], 3), above_9_m_s_per_state=num(q[:, 3].mean(), 3), above_10_m_s_per_state=num(q[:, 4].mean(), 3), states_above_10_m_s=int((q[:, 4] > 0).sum())) if rows else dict(states=0)


load = lambda where, key: json.loads((where / key / "record.json").read_text())
runs, recs = {}, {}
for name, (where, key) in KEYS.items():
    if not (where / key / "record.json").exists():
        continue
    r, recs[name] = read(where, key)
    rec = recs[name]
    more, v = oil(where, key), judge(r)["met"]
    if more.get("states"):
        v["clumps"] = bool(v["clumps"] and more["clump_share_all_oil"] < A["LIMITS"]["clumps"])
    t10 = passes(rec)
    runs[name] = dict(changed=None if name == "base" else dict([RUNS[name]]), dt_s=rec["dt_s"], dt_over_base=premises[name]["dt_over_base"], speed_limit_m_s=num(0.1 * rec["case"]["sound_speed_m_s"], 4), t10_s=num(t10, 4), t9_s=num(passes(rec, 9.0), 4),
                      ends_at_s=num(rec["end_time_s"], 4), stopped=rec["stopped"], fastest_oil_m_s=num(max([u for _, u in rec["umax"]] + [float(x) for x in re.findall(r"max \|u\| = ([\d.]+)", rec["stopped"] or "")]), 4), met=v, missed=[k for k, x in v.items() if not x], fast_and_clumped=more, measures=r)
    assert abs(rec["dt_s"] - premises[name]["dt_s"]) < 1e-18 and rec["ledger_closes_every_step"]
earlier = {n: num(passes(load(*k)), 4) for n, k in EARLIER.items()}
low5, high5 = min(earlier.values()), max(earlier.values())

verdict = dict(earlier_stops_s=earlier, range_of_the_earlier_stops_s=[low5, high5])
if all(n in runs for n in CHANCE):
    t = [runs[n]["t10_s"] for n in CHANCE]
    known, open_up = [x for x in t if x is not None], None in t
    lo, hi = min(known), None if open_up else max(known)
    W = num((hi if hi is not None else END) - lo, 4)
    verdict |= dict(chance_range_s=[lo, hi], width_s=W, t10_of_base_cfl0245_cfl0255_s=t)

    def word(x):
        late = x is None or (hi is not None and x > hi + W)
        out = (x is None or x < lo - W or late) if not open_up else (x is not None and x < lo - W)
        wide = x is None or not low5 <= x <= high5
        way = "later" if x is None or x > (hi if hi is not None else END) else "earlier"
        return f"moves the stop, {way}" if out and wide else "undecided" if out or wide else "not more than chance"
    for f, names in FACTORS.items():
        got = {n: dict(t10_s=runs[n]["t10_s"], against_the_base_ms=num(1e3 * (runs[n]["t10_s"] - runs["base"]["t10_s"]), 3) if runs[n]["t10_s"] else None, verdict=word(runs[n]["t10_s"])) for n in names if n in runs}
        words = [g["verdict"] for g in got.values()]
        verdict[f] = dict(runs=got, not_made=[n for n in names if n not in runs], moves_the_stop=any(w.startswith("moves") for w in words), directions=sorted({w.split(", ")[1] for w in words if w.startswith("moves")}))
    moved = [g["verdict"] for g in verdict["sound_speed"]["runs"].values() if g["verdict"].startswith("moves")]
    step = verdict["time_step"]["runs"].get("cfl0125", {}).get("verdict")
    if moved:
        verdict["sound_speed"]["told_apart_from_the_step"] = step is not None and step not in moved
swept = [n for n in RUNS if n in runs]
verdict["reach_0_30_s"] = [n for n in swept if not runs[n]["stopped"]]
verdict["pass_10_m_s_and_live_on"] = [n for n in swept if runs[n]["speed_limit_m_s"] > 10 and runs[n]["t10_s"] is not None]
verdict["candidates"] = [n for n in swept if not runs[n]["missed"] and runs[n]["t10_s"] is None]
verdict["runs_not_made"] = [n for n in RUNS if n not in runs]
# Added after the runs, no role in the verdict: do the two runs with a higher limit run away once oil is past 10 m/s?
added = dict(note="Added after the runs, no role in the verdict. Fastest oil (largest of every 50 steps) and torque, by time.", after_10_m_s={})
for n in [n for n in FACTORS["sound_speed"] if n in runs]:
    u, d = np.array(recs[n]["umax"], float), np.array([[q[0], -q[2]] for q in recs[n]["disk"]])
    got = added["after_10_m_s"][n] = []
    for t0 in (0.10, 0.15, 0.20, 0.25):
        q, w = u[(u[:, 0] >= t0) & (u[:, 0] < t0 + 0.05), 1], (d[:, 0] >= t0) & (d[:, 0] < t0 + 0.05)
        got.append(dict(from_s=t0, to_s=num(t0 + 0.05, 3), median_m_s=num(np.median(q), 3), largest_m_s=num(q.max(), 4), share_above_10=num((q > 10).mean(), 3), torque_nm=num(d[w, 1].mean(), 3)))
hours = sum(recs[n]["elapsed_s"] for n in swept) / 3600
out = dict(note="LLM-built. Rules: RULES.md. One run per setting, 2 mm. No flow is compared with the measurement. t10: first time any oil passes 10 m/s. Measures of a stopped run end at its stop.", limits=A["LIMITS"], verdict=verdict, added=added, runs=runs, device_time_h=num(hours, 3), device_time_limit_h=BUDGET_H)
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(dict(verdict=verdict, added=added), indent=1), out["device_time_h"])
for n, r in runs.items():
    q = r["measures"]
    s = q.get("to_the_stop") or q
    print(n, dict(t9=r["t9_s"], t10=r["t10_s"], end=r["ends_at_s"], umax=r["fastest_oil_m_s"], filled=s["filled"]["all"], last=q["filled_last"]["all"], rim=(q["parts"]["mean"]["rim_dipped"], q["parts"]["last"]["rim_dipped"]), torque=s["torque_nm"], window=q["at_window_mL"], deep=max(w["deepest_spacings"] for w in q["in_walls"].values()),
                  clumps=q["pressure_pa"] and q["pressure_pa"]["clump_share"], bath={k: q["bath"][k] for k in ("false_mean_pa", "false_scatter_pa", "spread_worst")}, fast=r["fast_and_clumped"], ms=q["ms_per_step"]), r["missed"])

# ---- picture
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, MUTED, COL = "#52514e", "#8b8a84", ("#257de0", "#1baf7a", "#eda100")
LABEL = dict(base="base (M1-065)", cfl0245="chance: cfl 0.245", cfl0255="chance: cfl 0.255", shift0="shifting 0", shift1="shifting 1", shift4="shifting 4", cfl0125="cfl 0.125 (step 1/2)", cfl00625="cfl 0.0625 (step 1/4)", c168="sound speed 168.6 m/s", c240="sound speed 240 m/s")
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig = plt.figure(figsize=(11, 9), constrained_layout=True)
grid = fig.add_gridspec(2, 4, height_ratios=(1.15, 1))
top = fig.add_subplot(grid[0, :])
rows = [n for n in LABEL if n in runs]
top.axvspan(1e3 * low5, 1e3 * high5, color="#e9e8e2", lw=0, label="five earlier stops")
if "chance_range_s" in verdict:
    lo, hi = verdict["chance_range_s"]
    top.axvspan(1e3 * lo, 1e3 * (hi if hi is not None else END), color="#c9c8bf", lw=0, label="chance: base, cfl 0.245 and 0.255")
for k, n in enumerate(rows):
    r, y = runs[n], len(rows) - 1 - k
    a, b = r["t10_s"], r["ends_at_s"]
    if a is None:
        top.plot(1e3 * b, y, ">", color=COL[0], ms=10)
        top.annotate("never above 10 m/s", (1e3 * b, y), xytext=(-8, 8), textcoords="offset points", ha="right", fontsize=9)
        continue
    if b - a > 1e-3:
        top.plot([1e3 * a, 1e3 * b], [y, y], color=COL[0], lw=2, alpha=0.5)
        top.plot(1e3 * b, y, "x" if r["stopped"] else ">", color=COL[0], ms=8, mew=2)
        top.annotate(f"{'stops' if r['stopped'] else 'ends'} {1e3 * b:.0f}", (1e3 * b, y), xytext=(8, -3), textcoords="offset points", fontsize=9)
    top.plot(1e3 * a, y, "o", color=MUTED if n in CHANCE else COL[0], ms=9, mec="#fcfcfb", mew=1.5)
    top.annotate(f"{1e3 * a:.0f}", (1e3 * a, y), xytext=(-8, -3), textcoords="offset points", ha="right", fontsize=9)
top.set_yticks(range(len(rows)), [LABEL[n] for n in reversed(rows)])
top.set(xlim=(0, 335), ylim=(-0.7, len(rows) - 0.3), xlabel="time [ms]", title="Dot: oil first passes 10 m/s. Where the limit is higher the run goes on, to a cross (stop) or a triangle (0.30 s)")
top.legend(frameon=False, loc="upper left", fontsize=9)
first = None
for j, (title, names) in enumerate((("chance", CHANCE[1:]), ("shifting (base 2)", FACTORS["shifting"]), ("time step", FACTORS["time_step"]), ("sound speed", FACTORS["sound_speed"]))):
    ax = first = fig.add_subplot(grid[1, j], sharey=first)
    for n, col in (("base", MUTED), *zip(names, COL)):
        if n in recs:
            u = np.array(recs[n]["umax"], float)
            ax.plot(1e3 * u[:, 0], u[:, 1], color=col, lw=1.6, label=LABEL[n].replace("chance: ", "").replace("sound speed ", "").split(" (")[0])
    ax.axhline(10, color=INK, lw=1, ls="--")
    ax.set(title=title, xlabel="time [ms]", xlim=(60, 310))
    ax.tick_params(labelleft=j == 0)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    if j == 0:
        ax.set_ylabel("fastest oil [m/s]")
first.set_ylim(4, None)
fig.savefig(here / "stops.png", dpi=100)
