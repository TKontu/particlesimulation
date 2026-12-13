#!/usr/bin/env python3
"""Analysis of M1-064 by RULES.md: analyse.py RAW M1_065_RAW M1_062_RAW M1_056_RAW WALLS_2MM [JET_OUT M1_052_OUT M1_047_WALLDENS] -> summary.json, contact.png, splash.png. LLM-built.
Measures: the functions of validation/runs/M1-062/analyse.py (commit d4d2b07) and M1-065/analyse.py (commit 8aaed46), read from git and not copied."""
import json, math, pathlib, subprocess, sys
import numpy as np
import forecast as F

new, old, r62, r56 = (pathlib.Path(a) for a in sys.argv[1:5])
walls_2mm = np.fromfile(sys.argv[5], "<f8").reshape(-1, 4)                             # walls/main.rs on the 2 mm case
jet_args = [pathlib.Path(a) for a in sys.argv[6:9]]
here = pathlib.Path(__file__).resolve().parent
source = lambda rev, path: subprocess.run(["git", "show", f"{rev}:{path}"], cwd=here, check=True, capture_output=True, text=True).stdout
code65 = source("8aaed46", "validation/runs/M1-065/analyse.py")
g = {"__file__": str(here / "x.py")}
keep, sys.argv = sys.argv, ["x", str(old), str(r62), str(r56)]
exec(code65.split("\nruns, recs = {}, {}")[0], g)                                     # definitions only
exec("EXIT = " + code65.split("\nEXIT = ")[1].split("\nadded = dict(")[0], g)
sys.argv = keep
m, num, state, filled, files, head, formula = (g[k] for k in "m num state filled files head formula".split())
CENTRE = {"2mm": 0.1384, "4mm": 0.1364}                                             # disk centre of each case; M1-062 took the first for both
LEVEL = {"2mm": 0.078, "4mm": 0.076}
LIMITS = dict(filled=0.5, torque_nm=0.10, window_mL=1.0, leak_spacings=0.5, clumps=0.05, rim_dipped=0.5, false_mean_pa=200.0, false_scatter_pa=881.0, spread=0.02)


def centre(size):
    """g["C"], m["C"] and F.C are read by the borrowed functions."""
    c = np.array([0.134, CENTRE[size], 0.052])
    g["C"] = m["C"] = F.C = c
    return c


def bath(where, key):
    """Pressure about the hydrostatic value and particle count in the fixed bath region, every state."""
    size, dp, rows, n0 = key[-3:], float(key[-3]) / 1e3, [], None
    for f in files(where, key):
        t, a = state(f)
        q = a[F.places(a, dp)["bath"]]
        n0 = n0 or len(q)
        d = q[:, 6] - F.RHO0 * F.G * (LEVEL[size] - q[:, 1])
        rows.append((t, d.mean(), math.sqrt((d**2).mean()), 1 - len(q) / n0))
    return np.array(rows)


def read(where, key):
    """One run by the rules; the old reading of the 4 mm contact beside the right one."""
    size, dp = key[-3:], float(key[-3]) / 1e3
    centre(size)
    m["raw"] = where
    r, rec = m["run"](*key.rsplit("_", 1))
    r.pop("filled_series")
    got = [state(f) for f in files(where, key)]
    late = [(t, a) for t, a in got if t >= 0.1 - 1e-6]
    use = late or got[-1:]
    parts = [g["dipped"](a, dp) for _, a in use]
    b = bath(where, key)
    w = b[b[:, 0] >= 0.1 - 1e-6] if late else b[-1:]
    r["full_speed"] = bool(late)
    r["parts"] = dict(mean={k: num(np.mean([p[k] for p in parts]), 3) for k in parts[0]}, last={k: num(v, 3) for k, v in parts[-1].items()}, states=len(parts))
    r["filled_last"] = {k: num(v, 3) for k, v in filled(got[-1][1][:, :3], dp).items()}
    r["bath"] = dict(false_mean_pa=num(w[:, 1].mean(), 3), false_scatter_pa=num(w[:, 2].mean(), 3), largest_scatter_pa=num(w[:, 2].max(), 3), spread_worst=num(w[:, 3].max(), 3), spread_last=num(w[-1, 3], 3),
                     first_10_to_50_ms=dict(false_mean_pa=num(b[(b[:, 0] > 0.0099) & (b[:, 0] < 0.0501), 1].mean(), 3), false_scatter_pa=num(b[(b[:, 0] > 0.0099) & (b[:, 0] < 0.0501), 2].mean(), 3)))
    if r["stopped"] and late:
        r["to_the_stop"] = dict(filled={k: num(np.mean([filled(a[:, :3], dp)[k] for _, a in late]), 3) for k in ("all", "rim", "sides")}, torque_nm=num(m["torque"](rec["disk"], 0.1, 9), 3))
    r["deepest_by_state"] = [[num(t), num(max(v[1] for v in m["deepest"](a[:, :3], dp).values()), 3), sum(v[0] for v in m["deepest"](a[:, :3], dp).values())] for t, a in got[::4]]
    u = [(t, float(np.linalg.norm(a[:, 3:6], axis=1).max())) for t, a in late]
    r["fastest_by_state_from_0.1_s"] = [[num(t), num(v, 3)] for t, v in u]
    if size == "4mm":
        m["C"] = g["C"] = F.C = np.array([0.134, 0.1384, 0.052])
        wrong, _ = m["run"](*key.rsplit("_", 1))
        r["old_reading_with_the_2mm_centre"] = dict(filled=wrong["filled"], in_walls=wrong["in_walls"], leak=wrong["leak"], rim_dipped=num(np.mean([g["dipped"](a, dp)["rim_dipped"] for _, a in use]), 3))
        centre(size)
    r["ms_per_step"] = num(1e3 * rec["elapsed_s"] / rec["steps_done"], 4)
    return r, rec


def judge(r):
    deepest = max(w["deepest_spacings"] for w in r["in_walls"].values())
    v = dict(reaches_the_end=not r["stopped"],
             filled=r["filled"]["all"] >= LIMITS["filled"] and r["filled_last"]["all"] >= LIMITS["filled"],
             torque=r["torque_nm"] >= LIMITS["torque_nm"],
             window=r["at_window_mL"] >= LIMITS["window_mL"],
             no_oil_in_walls=deepest <= LIMITS["leak_spacings"],
             clumps=bool(r["pressure_pa"]) and r["pressure_pa"]["clump_share"] < LIMITS["clumps"],
             dipped_rim=r["parts"]["mean"]["rim_dipped"] >= LIMITS["rim_dipped"] and r["parts"]["last"]["rim_dipped"] >= LIMITS["rim_dipped"],
             false_pressure_mean=abs(r["bath"]["false_mean_pa"]) <= LIMITS["false_mean_pa"],
             false_pressure_scatter=r["bath"]["false_scatter_pa"] <= LIMITS["false_scatter_pa"],
             spread=r["bath"]["spread_worst"] <= LIMITS["spread"])
    v = {k: bool(x) for k, x in v.items()}
    fallback = [k for k in ("reaches_the_end", "filled", "torque", "dipped_rim", "false_pressure_mean", "false_pressure_scatter", "spread") if not v[k]]
    return dict(met=v, all_met=all(v.values()), calls_for_the_fallback=fallback)


KEYS = dict(reset_4mm=(new, "reset_4mm"), reset_2mm=(new, "reset_2mm"), no_reset_4mm=(old, "both_off_4mm"), no_reset_2mm=(old, "both_off_2mm"), both_on_4mm=(old, "base_4mm"))
runs, recs = {}, {}
for name, (where, key) in KEYS.items():
    if (where / key / "record.json").exists():
        runs[name], recs[name] = read(where, key)
verdict = {k: judge(runs[k]) for k in ("reset_4mm", "reset_2mm") if k in runs}
if "reset_2mm" in verdict:
    verdict["m1_035_can_start"] = verdict["reset_2mm"]["all_met"]

# ---- Added after the runs; no role in the verdict: where the 2 mm run stopped, how fast suction is back after a reset, and the oil that is faster than the rim.
def since_reset(where, key, every=13):
    """Single-particle pressure in the layer on the dipped rim, by the number of steps since the last reset (0: the state right after the step that began with it)."""
    size, dp, rows = key[-3:], float(key[-3]) / 1e3, []
    centre(size)
    dt = json.loads((where / key / "record.json").read_text())["dt_s"]
    for f in files(where, key):
        t, a = state(f)
        if t > 0.0999:
            p = a[F.places(a, dp)["rim_dipped"], 6]
            rows.append((int(round(t / dt) - 1) % every, p))
    out = []
    for lo, hi in ((0, 3), (4, 8), (9, 12)):
        q = [p for k, p in rows if lo <= k <= hi]
        if q:
            q = np.concatenate(q)
            out.append(dict(steps_since_reset=[lo, hi], particles=len(q), share_below_0=num((q < 0).mean(), 3), mean_negative_part_pa=num(np.minimum(q, 0).mean(), 3), std_pa=num(q.std(), 3)))
    return out


def fast(where, key, above=9.0):
    """Oil faster than 9 m/s (rim 8.43) in the states from 0.10 s: where, with how many liquid neighbours, at what pressure."""
    size, dp, got, n = key[-3:], float(key[-3]) / 1e3, [], 0
    c = centre(size)
    for f in files(where, key):
        t, a = state(f)
        if t < 0.0999:
            continue
        n += 1
        tree = g["cKDTree"](a[:, :3])
        for i in np.flatnonzero(np.linalg.norm(a[:, 3:6], axis=1) > above):
            x = a[i, :3] - c
            r = math.hypot(x[0], x[1])
            got.append((math.degrees(math.atan2(x[0], -x[1])), (r - F.RAD) / dp, len(tree.query_ball_point(a[i, :3], 3 * dp)) - 1, a[i, 6], float(a[i, 3:5] @ np.array([-x[1], x[0]])) / r))
    if not got:
        return dict(states=n, particles=0)
    q = np.array(got)
    pct = lambda k: [num(v, 3) for v in np.percentile(q[:, k], (10, 50, 90))]
    return dict(states=n, particles=len(q), degrees_past_the_lowest_point_p10_50_90=pct(0), off_the_rim_spacings_p10_50_90=pct(1), liquid_neighbours_p10_50_90=pct(2), pressure_pa_p10_50_90=pct(3), speed_along_the_rim_m_s_p10_50_90=pct(4),
                above_the_level=num((np.abs(q[:, 0]) > F.EXIT).mean(), 3), share_below_0_pa=num((q[:, 3] < 0).mean(), 3))


def sums(where, key, names):
    """Kernel sum over its value on a full lattice: first layer on the dipped rim, the oil above 9 m/s, and all oil in walls."""
    centre("2mm")
    got = dict(rim_dipped=[], above_9_m_s=[], in_walls=[])
    for n in names:
        t, a = state(where / key / f"{n}.bin")
        rel = F.summed(a[:, :3], F.walls_at(walls_2mm, t), 0.002)[0]
        at = F.places(a, 0.002)
        for k, q in (("rim_dipped", at["rim_dipped"]), ("above_9_m_s", np.linalg.norm(a[:, 3:6], axis=1) > 9), ("in_walls", at["in_walls"])):
            got[k].append(rel[q])
    got = {k: np.concatenate(v) for k, v in got.items()}
    return {k: dict(particles=len(v), p10_50_90=[num(x, 3) for x in np.percentile(v, (10, 50, 90))], share_below={str(x): num((v < x).mean(), 3) for x in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)}) for k, v in got.items() if len(v)}


added = dict(note="Added after the runs, no role in the verdict.", where_it_stopped={}, rim_pressure_since_the_reset={}, oil_above_9_m_s={}, kernel_sum_over_rest={})
for name in ("no_reset_2mm", "reset_2mm"):
    if name in runs:
        where, key = KEYS[name]
        centre("2mm")
        if runs[name]["stopped"]:
            added["where_it_stopped"][name] = g["first_fast"](where, key, 0.002)
            t, q = state(where / key / "state_999.bin")
            ids = np.loadtxt(where / key / "frame_stopped.csv", delimiter=",", skiprows=2, usecols=0).astype(int)
            i = np.flatnonzero(ids == added["where_it_stopped"][name]["named_by_solver"]["id"])
            added["where_it_stopped"][name]["named_particle_kernel_sum_over_rest"] = num(F.summed(q[:, :3], F.walls_at(walls_2mm, t), 0.002)[0][i[0]], 3) if len(i) else None
        added["rim_pressure_since_the_reset"][name] = since_reset(where, key)
        added["oil_above_9_m_s"][name] = fast(where, key)
        added["kernel_sum_over_rest"][name] = sums(where, key, ["state_020", "state_024", "state_028", "state_032", "state_999"])

cost = {}
for p in new.parent.glob("cost*/*/record.json"):
    r = json.loads(p.read_text())
    cost[f"{p.parent.parent.name}/{p.parent.name}"] = num(1e3 * r["elapsed_s"] / r["steps_done"], 4)

jet = None
if jet_args:
    jet = json.loads(subprocess.run([sys.executable, str(here / "jet.py"), *map(str, jet_args)], check=True, capture_output=True, text=True).stdout)
out = dict(note="LLM-built. Rules: RULES.md. One run per setting. No flow is compared with the measurement. 4 mm is read with its own disk centre.", limits=LIMITS, runs=runs, verdict=verdict, cost_ms_per_step=dict(sorted(cost.items())), jet=jet, added_after_the_runs=added,
           device_time_h=num(sum(r["elapsed_s"] for k, r in runs.items() if k.startswith("reset")) / 3600, 3))
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(verdict, indent=1), json.dumps(out["cost_ms_per_step"]), json.dumps(jet and jet.get("words")))
for k, r in runs.items():
    print(k, {a: b for a, b in r.items() if a not in ("deepest_by_state", "fastest_by_state_from_0.1_s", "pressure_from_s", "contact_from_s", "revision", "source")})

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED, COL = "#52514e", "#8b8a84", dict(no_reset="#8b8a84", reset="#257de0")
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK,
                     "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(3, 2, figsize=(11, 9), constrained_layout=True, sharex="col", sharey="row")
for j, size in enumerate(("4mm", "2mm")):
    dp = float(size[0]) / 1e3
    for kind, label in (("no_reset", "no reset (M1-065)"), ("reset", "reset every 13 steps")):
        name = f"{kind}_{size}"
        if name not in runs:
            continue
        centre(size)
        where, key = KEYS[name]
        rim = np.array([(t, g["dipped"](a, dp)["rim_dipped"]) for t, a in map(state, files(where, key))])
        b = bath(where, key)
        d = np.array([[q[0], -q[2]] for q in recs[name]["disk"]])
        w = 8 if size == "4mm" else 15
        avg = [np.convolve(d[:, k], np.ones(w) / w, "valid") for k in (0, 1)]
        for a, x, y in ((ax[0][j], rim[:, 0], 100 * rim[:, 1]), (ax[1][j], *avg), (ax[2][j], b[:, 0], b[:, 2])):
            a.plot(1e3 * x, y, color=COL[kind], lw=2, label=label)
            if runs[name]["stopped"]:
                a.plot(1e3 * x[-1], y[-1], "x", color=COL[kind], ms=10, mew=3)
    t = np.linspace(0, 0.15 if size == "4mm" else 0.3, 300)
    ax[1][j].plot(1e3 * t, formula(t), color=INK, lw=1.2, ls=":", label="formula, wetted disk")
    for a, lim in zip(ax[:, j], (50, 0.10, 881)):
        a.axhline(lim, color="#c0392b", lw=1, ls="--", label="limit of the rules")
    ax[0][j].set_title(f"{size[0]} mm", fontsize=11)
    ax[2][j].set_xlabel("time [ms] (full speed from 100)")
ax[0][0].set(ylabel="rim below the level covered [%]", ylim=(0, None))
ax[1][0].set(ylabel="torque on the disk [N m]", ylim=(0, None))
ax[2][0].set(ylabel="false pressure in the bath,\nscatter [Pa]", ylim=(0, None))
ax[1][0].legend(frameon=False, loc="upper left", fontsize=9)
fig.savefig(here / "contact.png", dpi=100)

if "reset_2mm" in runs:
    c = centre("2mm")
    pick = []
    last = head(files(new, "reset_2mm")[-1])
    for kind in ("no_reset", "reset"):
        where, key = KEYS[f"{kind}_2mm"]
        t0 = min(0.15, last)
        pick.append((kind, state(min(files(where, key), key=lambda f: abs(head(f) - t0)))))
    fig, ax = plt.subplots(1, 2, figsize=(12, 6), constrained_layout=True, sharey=True)
    for a, (kind, (t, p)) in zip(ax, pick):
        x = (p[:, :3] - c) * 1e3
        cut = np.abs(x[:, 2]) < 2
        a.add_patch(Circle((0, 0), 80.5, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = a.scatter(x[cut, 0], x[cut, 1], c=p[cut, 6], s=7, cmap="RdBu", vmin=-2500, vmax=2500, linewidths=0.15, edgecolors=MUTED)
        a.axhline(-60.4, color=MUTED, lw=0.8, ls=":")
        a.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 130), ylim=(-140, 128), title=f"{'no reset (M1-065)' if kind == 'no_reset' else 'reset every 13 steps'}, {t * 1e3:.0f} ms\nrim below the level {100 * g['dipped'](p, 0.002)['rim_dipped']:.0f} % covered")
    ax[0].set_ylabel("above the axis [mm]")
    fig.colorbar(dots, ax=ax, label="pressure [Pa], 0 = air", shrink=0.8, extend="both")
    fig.savefig(here / "splash.png", dpi=90)
