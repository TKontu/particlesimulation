#!/usr/bin/env python3
"""Analysis of M1-073 by RULES.md: analyse.py RAW PREMISE_RAW M1_065_RAW M1_064_RAW M1_062_RAW M1_056_RAW WALLS_2MM [COST_DIR] -> summary.json, contact.png, splash.png. LLM-built.
Measures, limits and judgement are the functions of validation/runs/M1-064/analyse.py (commit 8f98e28), the force split that of M1-068/analyse.py, the ring that of M1-056/analyse.py; run from there and not copied.
A stopped run also needs RAW/<name>/replay.csv (the tool of make_watch.py)."""
import json, pathlib, subprocess, sys
import numpy as np

new, prem, r65, r64, r62, r56 = (pathlib.Path(a) for a in sys.argv[1:7])
cost_dir = pathlib.Path(sys.argv[8]) if len(sys.argv) > 8 else None
here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "M1-068"))
git = lambda rev, path: subprocess.run(["git", "show", f"{rev}:{path}"], cwd=here, check=True, capture_output=True, text=True).stdout
code68 = git("2d893c0", "validation/runs/M1-068/analyse.py")
A = {"__file__": str(here.parent / "M1-068/x.py")}
keep, sys.argv = sys.argv, ["x", str(new), str(r65), str(r64), str(r62), str(r56), sys.argv[7]]
exec(code68.split("\nKEYS = dict(")[0], A)                                              # definitions only
exec("TERMS = (" + code68.split("\nTERMS = (")[1].split("\n\nstops = {}")[0], A)
sys.argv = keep
read, judge, centre, fast, g, F, num, state, files, formula = (A[k] for k in "read judge centre fast g F num state files formula".split())
R = {"__file__": str(here / "x.py"), "sys": sys}
keep, sys.argv = sys.argv, ["x", str(new), str(r56)]
exec(git("7030c94", "validation/runs/M1-056/analyse.py").split("\nVOLATILE = ")[0], R)
sys.argv = keep
FLOOR = -1e5

KEYS = dict(noslip_4mm=(new, "noslip_4mm"), floor_4mm=(new, "floor_4mm"), both_4mm=(new, "both_4mm"), both_2mm=(new, "both_2mm"), without_4mm=(r65, "both_off_4mm"), without_2mm=(r65, "both_off_2mm"))
HOLDS = ("reaches_the_end", "filled", "dipped_rim", "torque")
REST = ("window", "clumps", "spread", "false_pressure_mean", "false_pressure_scatter")
runs, recs = {}, {}
for name, (where, key) in KEYS.items():
    if (where / key / "record.json").exists():
        runs[name], recs[name] = read(where, key)


def same(a, b):
    """Frames and states of two runs that are byte for byte the same."""
    names = sorted(p.name for p in b.glob("*") if p.name.startswith(("frame_", "state_")))
    return dict(files=len(names), identical=sum((a / n).exists() and (a / n).read_bytes() == (b / n).read_bytes() for n in names))


def below(where, key):
    """Oil below the cavitation floor in every stored state (the pressure there is not clipped)."""
    rows = []
    for f in sorted((where / key).glob("state_*.bin")):
        t, a = state(f)
        p, u = a[:, 6], np.linalg.norm(a[:, 3:6], axis=1)
        rows.append((t, int((p < FLOOR).sum()), float(p.min()), float(u[p < FLOOR].max()) if (p < FLOOR).any() else 0.0, len(a)))
    worst = max(rows, key=lambda r: r[1] / r[4])
    return dict(states=len(rows), states_with_any=sum(r[1] > 0 for r in rows), first_at_s=next((num(r[0], 3) for r in rows if r[1]), None), particles_all_states=sum(r[1] for r in rows), most_in_one_state=worst[1], of=worst[4],
                fastest_of_them_m_s=num(max(r[3] for r in rows), 3), lowest_pa=num(min(r[2] for r in rows), 3))


ring = {f"{side}_{s}": R["ring"](p / f"{k}_{s}.json") for side, p, k in (("mirror", r56 / "ring", "new"), ("noslip", new / "ring", "noslip")) for s in ("4mm", "2mm")}
reach = {n: below(*KEYS[n]) for n in runs}
verdict = dict(check_run_repeats_m1_065=same(prem / "both_off_4mm", r65 / "both_off_4mm"))
for name in ("noslip_4mm", "floor_4mm", "both_4mm", "both_2mm"):
    if name not in runs:
        continue
    r, o = runs[name], runs["without" + name[-4:]]
    v = judge(r)["met"]
    stop = not v["reaches_the_end"]
    ratio = {k: num(a / b, 3) for k, a, b in (("filled", r["filled"]["all"], o["filled"]["all"]), ("dipped_rim", r["parts"]["mean"]["rim_dipped"], o["parts"]["mean"]["rim_dipped"]), ("torque", r["torque_nm"], o["torque_nm"]))}
    if name == "both_2mm":                                                              # both stop at different times: means from 0.10 s to the stop
        q, p = (x.get("to_the_stop") or dict(filled=x["filled"], torque_nm=x["torque_nm"]) for x in (r, o))
        ratio |= dict(filled=num(q["filled"]["all"] / p["filled"]["all"], 3), torque=num(q["torque_nm"] / p["torque_nm"], 3))
    verdict[name] = dict(met=v, missed=[k for k, x in v.items() if not x], a_disk_holds_its_oil="not shown, the run stopped" if stop else all(v[k] for k in HOLDS), b_oil_stays_out_of_walls=v["no_oil_in_walls"],
                         over_the_run_without=ratio, differs_by_1_25=[k for k, x in ratio.items() if x >= 1.25 or x <= 0.8], states_as_without=same(new / name, r65 / f"both_off{name[-4:]}"))
verdict["ring_drag_right"] = {k: r["right"] for k, r in ring.items() if r.get("D")}
if "both_2mm" in runs:
    v, q = verdict["both_2mm"], reach["both_2mm"]
    rest = [k for k in REST if not v["met"][k]] + ([] if ring["noslip_2mm"].get("right") else ["ring drag at 2 mm"])
    verdict["floor_idle_at_2mm"] = bool(q["most_in_one_state"] < 1e-4 * q["of"] and q["fastest_of_them_m_s"] <= 9)
    verdict["m1_035"] = ("does not start: the stop comes first, next the DualSPHysics-like profile" if not v["met"]["reaches_the_end"] else "does not start: too little oil" if v["a_disk_holds_its_oil"] is not True else f"does not start: {', '.join(rest)} first" if rest
                         else "can start" if v["b_oil_stays_out_of_walls"] else "can start as soon as the leak is closed and one 2 mm run with both meets all limits")

stops = {}
for name in ("noslip_4mm", "floor_4mm", "both_4mm", "both_2mm"):
    if name in runs and runs[name]["stopped"]:
        size = name[-3:]
        centre(size)
        stops[name] = g["first_fast"](new, name, float(size[0]) / 1e3)
        p = new / name / "replay.csv"
        if p.exists():
            A["recs"] = {"thin_" + size: recs[name]}
            stops[name]["forces"] = driven = A["driven"](new, name)
            q = np.genfromtxt(p, delimiter=",", names=True)
            for d in driven["particles"]:
                w = q["p_pa"][q["id"] == d["id"]]
                for k in ("share_of_steps_below", "suction_work_while_above_the_threshold"):   # of the option of M1-068, not on here
                    del d[k]
                d["pressure_pa_median_and_lowest"] = [num(np.median(w), 3), num(w.min(), 3)]
                d["steps_below_the_floor"] = int((w < FLOOR).sum())
# Added after the runs, no role in the verdict: the two 2 mm runs stopped at different times, so the same measures over the time both lived.
common = None
if "both_2mm" in runs:
    centre("2mm")
    end = min(A["A"]["head"](files(*KEYS[n])[-1]) for n in ("without_2mm", "both_2mm"))
    common = dict(note="Added after the runs, no role in the verdict.", from_s=0.1, to_s=num(end, 3))
    for n in ("without_2mm", "both_2mm"):
        got = [state(f)[1] for f in files(*KEYS[n]) if 0.1 - 1e-6 <= A["A"]["head"](f) <= end + 1e-6]
        d = np.array([[q[0], -q[2]] for q in recs[n]["disk"]])
        deep = [max(v[1] for v in g["deepest"](a[:, :3], 0.002).values()) for a in got]
        common[n] = dict(states=len(got), filled=num(np.mean([g["filled"](a[:, :3], 0.002)["all"] for a in got]), 3), dipped_rim=num(np.mean([g["dipped"](a, 0.002)["rim_dipped"] for a in got]), 3),
                         torque_nm=num(d[(d[:, 0] >= 0.1) & (d[:, 0] <= end), 1].mean(), 3), deepest_in_a_wall_spacings=num(max(deep), 3), particles_above_9_m_s_per_state=num(np.mean([(np.linalg.norm(a[:, 3:6], axis=1) > 9).sum() for a in got]), 3),
                         fastest_m_s=num(max(q[1] for q in recs[n]["umax"] if 0.1 <= q[0] <= end), 3))
cost = {}
for p in cost_dir.glob("*/*/record.json") if cost_dir else ():
    r = json.loads(p.read_text())
    cost[f"{p.parent.parent.name}/{p.parent.name}"] = num(1e3 * r["elapsed_s"] / r["steps_done"], 4)
out = dict(note="LLM-built. Rules: RULES.md. One run per setting. No flow is compared with the measurement. Each spacing is read with its own disk centre. without: M1-065, both floors off.", limits=A["A"]["LIMITS"], verdict=verdict, ring_drag=ring,
           oil_below_the_floor=reach, runs=runs, where_it_stopped=stops, same_time_at_2mm=common, oil_above_9_m_s={n: fast(*KEYS[n]) for n in ("without_2mm", "both_2mm") if n in runs}, cost_ms_per_step=dict(sorted(cost.items())),
           device_time_h=num((sum(recs[n]["elapsed_s"] for n in runs if not n.startswith("without")) + json.loads((prem / "both_off_4mm/record.json").read_text())["elapsed_s"] + sum(r.get("wall_time_s", 0) for k, r in ring.items() if k.startswith("noslip"))) / 3600, 3))
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(dict(verdict=verdict, ring=ring, reach=reach, stops=stops, common=common, cost=cost, h=out["device_time_h"]), indent=1))
for k, r in runs.items():
    print(k, {a: r[a] for a in ("end_time_s", "stopped", "filled", "filled_last", "parts", "torque_nm", "at_window_mL", "in_walls", "bath", "ms_per_step", "to_the_stop") if a in r}, r["pressure_pa"] and r["pressure_pa"]["clump_share"])

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED = "#52514e", "#8b8a84"
KINDS = dict(without=("#8b8a84", "without (M1-065)", "-"), noslip=("#1baf7a", "no-slip alone", "-"), floor=("#eda100", "floor alone", "--"), both=("#257de0", "both", "--"))
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(3, 2, figsize=(11, 9), constrained_layout=True, sharex="col", sharey="row")
for j, size in enumerate(("4mm", "2mm")):
    for kind, (col, label, ls) in KINDS.items():
        name = f"{kind}_{size}"
        if name not in runs:
            continue
        centre(size)
        where, key = KEYS[name]
        rim = np.array([(t, g["dipped"](a, float(size[0]) / 1e3)["rim_dipped"]) for t, a in map(state, files(where, key))])
        d, u = np.array([[q[0], -q[2]] for q in recs[name]["disk"]]), np.array([q[:2] for q in recs[name]["umax"]])
        w = 8 if size == "4mm" else 15
        avg = [np.convolve(d[:, k], np.ones(w) / w, "valid") for k in (0, 1)]
        for a, x, y in ((ax[0][j], rim[:, 0], 100 * rim[:, 1]), (ax[1][j], *avg), (ax[2][j], u[:, 0], u[:, 1])):
            a.plot(1e3 * x, y, color=col, lw=2, ls=ls if size == "4mm" else "-", label=label)
            if runs[name]["stopped"]:
                a.plot(1e3 * x[-1], y[-1], "x", color=col, ms=10, mew=3)
    t = np.linspace(0, 0.15 if size == "4mm" else 0.3, 300)
    ax[1][j].plot(1e3 * t, formula(t), color=INK, lw=1.2, ls=":", label="formula, wetted disk")
    ax[2][j].plot(1e3 * t, 8.43 * np.minimum(t / 0.1, 1), color=INK, lw=1.2, ls=":", label="rim of the disk")
    for a, lim in zip(ax[:, j], (50, 0.10, 10)):
        a.axhline(lim, color="#c0392b", lw=1, ls="--", label="limit")
    ax[0][j].set_title(f"{size[0]} mm", fontsize=11)
    ax[2][j].set_xlabel("time [ms] (full speed from 100)")
ax[0][0].set(ylabel="rim below the level covered [%]", ylim=(0, None))
ax[1][0].set(ylabel="torque on the disk [N m]", ylim=(0, None))
ax[2][0].set(ylabel="fastest oil [m/s]", ylim=(0, None))
ax[1][0].legend(frameon=False, loc="upper left", fontsize=9)
ax[2][0].legend(*[v[-2:] for v in ax[2][0].get_legend_handles_labels()], frameon=False, loc="lower right", fontsize=9)
fig.savefig(here / "contact.png", dpi=100)

if "both_2mm" in runs:
    c, last = centre("2mm"), A["A"]["head"](files(new, "both_2mm")[-1])
    t0 = min(0.15, last)
    fig, ax = plt.subplots(1, 2, figsize=(12, 6), constrained_layout=True, sharey=True)
    for a, kind in zip(ax, ("without", "both")):
        where, key = KEYS[f"{kind}_2mm"]
        t, p = state(min(files(where, key), key=lambda f: abs(A["A"]["head"](f) - t0)))
        x = (p[:, :3] - c) * 1e3
        cut = np.abs(x[:, 2]) < 2
        a.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = a.scatter(x[cut, 0], x[cut, 1], c=p[cut, 6], s=7, cmap="RdBu", vmin=-2500, vmax=2500, linewidths=0.15, edgecolors=MUTED)
        a.axhline(-60.4, color=MUTED, lw=0.8, ls=":")
        a.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 130), ylim=(-140, 128), title=f"{'without (M1-065)' if kind == 'without' else 'no-slip and cavitation floor'}, {t * 1e3:.0f} ms\nrim below the level {100 * g['dipped'](p, 0.002)['rim_dipped']:.0f} % covered")
    ax[0].set_ylabel("above the axis [mm]")
    fig.colorbar(dots, ax=ax, label="pressure [Pa], 0 = air", shrink=0.8, extend="both")
    fig.savefig(here / "splash.png", dpi=90)
