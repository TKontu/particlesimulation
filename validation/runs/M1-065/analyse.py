#!/usr/bin/env python3
"""Analysis of M1-065 by RULES.md: analyse.py RAW M1_062_RAW M1_056_RAW -> summary.json, contact.png, splash.png. LLM-built.
The measures are the functions of validation/runs/M1-062/analyse.py (commit d4d2b07), read from git."""
import json, math, pathlib, re, subprocess, sys
import numpy as np
from scipy.spatial import cKDTree

new, old, older = (pathlib.Path(a) for a in sys.argv[1:4])
here = pathlib.Path(__file__).resolve().parent
code = subprocess.run(["git", "show", "d4d2b07:validation/runs/M1-062/analyse.py"], cwd=here, check=True, capture_output=True, text=True).stdout
m = {"__file__": str(here / "x.py")}
keep, sys.argv = sys.argv, ["x", str(old), str(older)]
exec(code.split("\nruns, recs = {}, {}")[0], m)                                      # definitions only
sys.argv = keep
num, load, state, filled, regions, spread, deepest, pressures, C, RAD, WID, DEEP = (m[k] for k in "num load state filled regions spread deepest pressures C RAD WID DEEP".split())
FORMULA = 0.277                                                                     # N m, validation/runs/M1-062/estimate.json
formula = lambda t: FORMULA * np.minimum(np.asarray(t) / 0.1, 1) ** 1.5
SIZES, NAMES = ("4mm", "2mm"), ("base", "tensile_off", "both_off")


def get(where, key):
    m["raw"] = where
    return m["run"](*key.rsplit("_", 1)) if where == old or (where / key / "record.json").exists() else None


def new_run(key):
    """M1-062 takes its 2 mm base from the M1-056 files; a new 2 mm base is read like every other run."""
    if key != "base_2mm" or not (new / key / "record.json").exists():
        return get(new, key)
    real = m["load"]
    m["raw"], m["old"] = new, None
    src = code.split("def run(name, size):")[1].split("\nruns, recs")[0].replace('if name == "base" and size == "2mm":', "if False:")
    exec("def run_plain(name, size):" + src, m)
    m["load"], m["old"] = real, older / "splash"
    return m["run_plain"]("base", "2mm")


def files(where, key):
    return [f for f in sorted((where / key).glob("state_*.bin")) if f.stem != "state_999"]


def head(f):
    with f.open("rb") as h:
        return float(np.frombuffer(h.read(16), "<f8")[1])


def near_state(where, key, t):
    got = [(abs(head(f) - t), f) for f in files(where, key)]
    return state(min(got)[1]) if got and min(got)[0] < 2e-4 else None


def over_formula(rec, t, span=0.01):
    q = np.array([[a[0], -a[2]] for a in rec["disk"]])
    w = (q[:, 0] >= t - span) & (q[:, 0] <= t)
    return float(q[w, 1].mean() / formula(q[w, 0]).mean()) if w.any() else None


def scatter(where, key, t0, t1, dp):
    """Spread of the single-particle pressure in the rim layer and in the bath, states from t0 to t1."""
    rim, bath = [], []
    for f in files(where, key):
        if t0 - 1e-6 <= head(f) <= t1 + 1e-6:
            a = state(f)[1]
            s, out, beyond = regions(a, dp)
            wall, tank = np.minimum(a[:, :3], m["HOUSING"] - a[:, :3]).min(1), np.minimum(a[:, :3] - m["TANK"][0], m["TANK"][1] - a[:, :3]).min(1)
            rim.append(a[out & (s < dp) & beyond & (np.abs(a[:, 2] - C[2]) <= WID / 2), 6])
            bath.append(a[(s > 10 * dp) & (wall > 3 * dp) & (tank < -3 * dp) & (a[:, 1] < 0.06), 6])
    return {n: dict(particles=len(q), median=num(np.median(q), 3), std=num(q.std(), 3)) for n, v in (("rim", rim), ("bath", bath)) if v and len(q := np.concatenate(v))}


def first_fast(where, key, dp):
    """The particle the solver names as the first over the limit, in the state read back at the stop (up to 100 steps later), and the fastest one there."""
    d, text = where / key, load(where / key / "record.json")["stopped"]
    ident, step = map(int, re.search(r"first exceeding particle (\d+) at step (\d+)", text).groups())
    now = int(re.search(r"m/s at step (\d+)", text)[1])
    t, a = state(d / "state_999.bin")
    ids = np.loadtxt(d / "frame_stopped.csv", delimiter=",", skiprows=2, usecols=0).astype(int)  # same order as the state
    u, tree = np.linalg.norm(a[:, 3:6], axis=1), cKDTree(a[:, :3])

    def place(k):
        x = a[k, :3] - C
        r = math.hypot(x[0], x[1])
        side = abs(x[2]) - WID / 2
        radial = np.array([x[0], x[1]]) / r
        return dict(id=int(ids[k]), speed_m_s=num(u[k]), outward_m_s=num(float(a[k, 3:5] @ radial)), pressure_pa=num(a[k, 6], 3), off_the_rim_spacings=num((r - RAD) / dp, 3), beyond_the_side_spacings=num(side / dp, 3),
                    degrees_past_the_lowest_point=num(math.degrees(math.atan2(x[0], -x[1])), 3), nearest_neighbour_spacings=num(tree.query(a[k, :3], 2)[0][1] / dp, 2), neighbours_within_2h=len(tree.query_ball_point(a[k, :3], 3 * dp)) - 1)
    hit = np.flatnonzero(ids == ident)
    return dict(named_by_solver=dict(id=ident, first_over_at_step=step, stop_at_step=now), named_particle=place(int(hit[0])) if len(hit) else "left the oil", fastest=place(int(u.argmax())), over_limit=int((u > 10).sum()),
                rim_leaves_the_level_at_degrees=num(math.degrees(math.acos(DEEP / RAD)), 3))


runs, recs = {}, {}
for order, where in (("old", old), ("new", new)):
    for size in SIZES:
        for name in NAMES:
            key = f"{name}_{size}"
            got = get(old, key) if order == "old" else new_run(key)
            if got:
                r, rec = got
                r.pop("filled_series") if size == "2mm" and order == "old" else None
                runs[f"{order}:{key}"], recs[f"{order}:{key}"] = r, rec

verdict, same_time = {}, {}
b0, b1 = runs["old:base_4mm"], runs.get("new:base_4mm")
if b1:
    f, q = b1["filled"]["all"] / b0["filled"]["all"], b1["torque_nm"] / b0["torque_nm"]
    far = lambda x: x >= 1.25 or x <= 0.8
    verdict["order_alone_4mm"] = dict(filled_over_old=num(f, 3), torque_over_old=num(q, 3), rim_filled=b1["filled"]["rim"], stopped=bool(b1["stopped"]), run_2mm_base=bool(far(f) or far(q) or b1["filled"]["rim"] >= 0.10 or b1["stopped"]))
for key, r in runs.items():
    order, name = key.split(":")
    size = name[-3:]
    dp, end = float(size[0]) / 1e3, r["end_time_s"]
    r["torque_over_formula_last_10_ms"] = num(over_formula(recs[key], recs[key]["end_time_s"]), 3)
    if order == "old":
        continue
    v = verdict[name] = {}
    last = state(files(new, name)[-1])
    base_old = near_state(old, f"base_{size}", last[0])
    base_new = near_state(new, f"base_{size}", last[0]) if (new / f"base_{size}").exists() else None
    share = lambda q: None if q is None else {k: num(x, 3) for k, x in filled(q[1][:, :3], dp).items()}
    v["last_state"] = dict(t_s=num(last[0]), filled=share(last), base_old_order=share(base_old), base_new_order=share(base_new))
    full = r["filled"]["all"] is not None and end > 0.11
    if r["stopped"]:
        ref = [q["rim"] for q in (v["last_state"]["base_new_order"], v["last_state"]["base_old_order"]) if q]
        rim = v["last_state"]["filled"]["rim"]
        holds = r["torque_over_formula_last_10_ms"] >= 0.75 and rim >= 0.5                 # needed whatever the base does
        v["stays_wet_until_the_stop"] = "cannot be told" if end < 0.02 or (holds and not ref) else bool(holds and rim >= 1.5 * ref[0])
        v["enough_oil_stays_at_full_speed"] = "not shown, stopped"
        if recs[key]["end_time_s"] > 0.105:
            late = [filled(state(f)[1][:, :3], dp) for f in files(new, name) if head(f) >= 0.1 - 1e-6]
            v["full_speed_until_the_stop"] = dict(states=len(late), filled={k: num(np.mean([q[k] for q in late]), 3) for k in late[0]}, torque_nm=num(m["torque"](recs[key]["disk"], 0.1, end + 1), 3))
        v["where"] = first_fast(new, name, dp)
        v["m1_035_can_start"] = False
    else:
        enough = bool(r["filled"]["all"] >= 0.5 and v["last_state"]["filled"]["all"] >= 0.5 and r["torque_nm"] >= 0.10)
        v["enough_oil_stays_at_full_speed"] = enough
        v["m1_035_can_start"] = bool(size == "2mm" and enough and r["at_window_mL"] >= 1.0 and not r["leak"] and r["pressure_pa"]["clump_share"] < 0.05)
for size in SIZES:
    dp = float(size[0]) / 1e3
    for name in NAMES:
        key = f"{name}_{size}"
        if f"new:{key}" not in runs:
            continue
        rows = same_time[key] = []
        for t in (0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.1, 0.12, 0.15, 0.2, 0.25, 0.3):
            row = dict(t_s=t)
            for order, where in (("old", old), ("new", new)):
                k = f"{order}:{key}"
                if k in recs and t <= recs[k]["end_time_s"] + 1e-6:
                    q = near_state(where, key, t)
                    row[order] = dict(torque_over_formula=num(over_formula(recs[k], t), 3), **({} if q is None else {x: num(y, 3) for x, y in filled(q[1][:, :3], dp).items()}))
            if len(row) > 1:
                rows.append(row)
noise = {}
for a, b, size, t0, t1 in (("base",) * 2 + ("4mm", 0.02, 0.06), ("both_off",) * 2 + ("4mm", 0.02, 0.055), ("base",) * 2 + ("4mm", 0.1, 0.15), ("both_off",) * 2 + ("2mm", 0.015, 0.03)):
    if (new / f"{a}_{size}" / "record.json").exists():
        noise[f"{a}_{size}, {t0} to {t1} s"] = {o: scatter(w, f"{a}_{size}", t0, t1, float(size[0]) / 1e3) for o, w in (("old", old), ("new", new))}

# ---- Added after the runs; no role in the verdict. The filled share of the rules counts oil carried over the top as if it lay in the part that dips in.
EXIT = math.degrees(math.acos(DEEP / RAD))


def dipped(a, dp):
    """Filled share of the first layer: rim below the level at rest, rim above it, and sides below the level, each over its own full layer."""
    s, out, beyond = regions(a, dp)
    on = out & (s < dp) & beyond & (np.abs(a[:, 2] - C[2]) <= WID / 2)
    low = np.abs(np.degrees(np.arctan2(a[:, 0] - C[0], C[1] - a[:, 1]))) < EXIT
    layer = lambda deg: math.radians(deg) * RAD * WID / dp**2
    side = out & (s < dp) & ~beyond & (a[:, 1] < C[1] - DEEP)
    return dict(rim_dipped=(on & low).sum() / layer(2 * EXIT), rim_above=(on & ~low).sum() / layer(360 - 2 * EXIT), sides_dipped=side.sum() * dp**2 / m["SIDES"])


added = dict(note="Added after the runs, no role in the verdict.", dipped_part={}, oil_over_rim_speed={}, torque_over_formula_per_10_ms={})
for key in recs:
    order, name = key.split(":")
    dp, where = float(name[-3]) / 1e3, new if order == "new" else old
    got = [state(f) for f in files(where, name)]
    if not got:
        continue
    late = [dipped(a, dp) for t, a in got if t >= 0.1 - 1e-6]
    added["dipped_part"][key] = dict(full_speed={k: num(np.mean([q[k] for q in late]), 3) for k in late[0]} if late else None, states=len(late), last={k: num(x, 3) for k, x in dipped(got[-1][1], dp).items()}, last_t_s=num(got[-1][0]))
    added["torque_over_formula_per_10_ms"][key] = {f"{k * 10} ms": num(over_formula(recs[key], k * 0.01), 3) for k in range(1, int(recs[key]["end_time_s"] / 0.01 + 1e-6) + 1)}
    if order == "new":
        rows = []
        for t, a in got:
            if t >= 0.1 - 1e-6:
                u = np.linalg.norm(a[:, 3:6], axis=1)
                k = int(u.argmax())
                rows.append(dict(t_s=num(t), above_9_m_s=int((u > 9).sum()), fastest_m_s=num(u[k], 3), degrees_past_the_lowest_point=num(math.degrees(math.atan2(a[k, 0] - C[0], C[1] - a[k, 1])), 3), off_the_rim_spacings=num((math.hypot(a[k, 0] - C[0], a[k, 1] - C[1]) - RAD) / dp, 2), pressure_pa=num(a[k, 6], 3)))
        added["oil_over_rim_speed"][key] = rows

out = dict(note="LLM-built. Rules: RULES.md. One run per setting. No flow is compared with the measurement.", runs=runs, verdict=verdict, at_the_same_time=same_time, pressure_scatter_pa=noise, added_after_the_runs=added,
           device_time_h=num(sum(load(p)["elapsed_s"] for p in new.glob("*/record.json")) / 3600, 3))
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(verdict, indent=1))
for k, r in runs.items():
    print(k, r["end_time_s"], bool(r["stopped"]), r["filled"], r["torque_nm"], r["torque_over_formula_last_10_ms"], r["at_window_mL"], r["leak"], r["elapsed_s"])

# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED = "#52514e", "#8b8a84"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK,
                     "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
LINES = (("old", "base", MUTED, "--", "both on, old order"), ("new", "base", MUTED, "-", "both on, new order"), ("new", "tensile_off", "#f47230", "-", "tensile floor off, new order"),
         ("old", "both_off", "#12263f", "-", "both off, old order"), ("new", "both_off", "#257de0", "-", "both off, new order"))
fig, ax = plt.subplots(2, 2, figsize=(11, 6.8), constrained_layout=True, sharex="col", sharey="row")
for j, size in enumerate(SIZES):
    dp = float(size[0]) / 1e3
    for order, name, col, ls, label in LINES:
        key = f"{name}_{size}"
        if f"{order}:{key}" not in recs:
            continue
        where, rec = (old if order == "old" else new), recs[f"{order}:{key}"]
        line = [(q[0], filled(q[1][:, :3], dp)["rim"]) for q in map(state, files(where, key))]
        if order == "old" and key == "base_2mm":                                     # every 5 ms to 0.15 s, then the stored frames
            line += [(t, filled(x, dp)["rim"]) for t, x, _ in map(m["csv"], sorted((older / "splash/new_2mm").glob("frame_*.csv"))) if t > 0.151]
        line = np.array(line)
        d = np.array([[q[0], -q[2]] for q in rec["disk"]])
        w = 8 if size == "4mm" else 15
        avg = np.array([np.convolve(d[:, k], np.ones(w) / w, "valid") for k in (0, 1)])
        z = 4 if name == "both_off" else 2
        for a, (x, y) in ((ax[0][j], (line[:, 0], 100 * line[:, 1])), (ax[1][j], avg)):
            a.plot(1e3 * x, y, color=col, ls=ls, lw=2, label=label, zorder=z + (order == "old"))
            if rec["stopped"]:
                a.plot(1e3 * x[-1], y[-1], "x", color=col, ms=10, mew=3, zorder=6)
    q = np.linspace(0, 0.15 if size == "4mm" else 0.3, 400)
    ax[1][j].plot(1e3 * q, formula(q), color=INK, lw=1.2, ls=":", label="formula, wetted disk")
    ax[0][j].set_title(f"{size[0]} mm", fontsize=11)
    ax[1][j].set_xlabel("time [ms] (full speed from 100)")
ax[0][0].set(ylabel="first layer on the rim filled [%]", ylim=(0, 110))
ax[1][0].set(ylabel="torque on the disk [N m]", ylim=(0, None))
ax[0][0].plot([], [], "x", color=INK, ms=8, mew=3, label="run stopped")
ax[0][0].legend(frameon=False, loc="upper left", fontsize=9)
ax[1][1].legend(*[q[-1:] for q in ax[1][0].get_legend_handles_labels()], frameon=False, loc="upper right", bbox_to_anchor=(1, 0.93), fontsize=9)
fig.savefig(here / "contact.png", dpi=100)

if "new:both_off_2mm" in recs:
    last = min(0.15, head(files(new, "both_off_2mm")[-1]))
    fig, ax = plt.subplots(1, 2, figsize=(12, 6), constrained_layout=True, sharey=True)
    for a, (where, name, label) in zip(ax, ((old, "base", "both on, old order"), (new, "both_off", "both off, new order"))):
        t, p = near_state(where, f"{name}_2mm", last)
        x = (p[:, :3] - C) * 1e3
        cut = np.abs(x[:, 2]) < 2                                                    # two particle layers at mid width
        a.add_patch(Circle((0, 0), RAD * 1e3, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = a.scatter(x[cut, 0], x[cut, 1], c=p[cut, 6], s=7, cmap="RdBu", vmin=-2500, vmax=2500, linewidths=0.15, edgecolors=MUTED)
        a.axhline(-DEEP * 1e3, color=MUTED, lw=0.8, ls=":")
        a.set(aspect="equal", xlabel="from the axis [mm]", xlim=(-134, 130), ylim=(-140, 128), title=f"{label}, {t * 1e3:.0f} ms\nrim below the level {100 * dipped(p, 0.002)['rim_dipped']:.0f} % filled")
    ax[0].set_ylabel("above the axis [mm]")
    fig.colorbar(dots, ax=ax, label="pressure [Pa], 0 = air", shrink=0.8, extend="both")
    fig.savefig(here / "splash.png", dpi=90)
