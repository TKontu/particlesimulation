#!/usr/bin/env python3
"""Analysis of M1-062 by RULES.md: analyse.py RAW_DIR M1_056_RAW_DIR -> summary.json, contact.png, splash.png. LLM-built. No flow is compared with the measured one."""
import json, math, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree

raw, old, here = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]) / "splash", pathlib.Path(__file__).parent
C, RAD, WID, DEEP, OMEGA = np.array([0.134, 0.1384, 0.052]), 0.0805, 0.025, 0.0604, 104.71975511965977
RIM = 2 * math.acos(DEEP / RAD) * RAD * WID
SIDES = 2 * (RAD**2 * math.acos(DEEP / RAD) - DEEP * math.sqrt(RAD**2 - DEEP**2))
HOUSING, TANK = np.array([0.394, 0.266, 0.104]), (np.array([0.264, 0.0, 0.02]), np.array([0.344, 0.266, 0.084]))
NAMES, SIZES = ("base", "wall_off", "tensile_off", "both_off"), ("4mm", "2mm")
MORE, ENOUGH, ENOUGH_NM, RIM_HOLDS, WANTED_ML, CLUMPS, FULL_SPEED, VAPOUR = 1.5, 0.5, 0.10, 0.25, 1.0, 0.05, 0.1, -101325.0


def num(x, n=4):
    return None if x is None or not np.isfinite(x) else float(f"{x:.{n}g}")


def load(p):
    return json.loads(p.read_text()) if p.exists() else None


def state(p):
    b = p.read_bytes()
    n, t = np.frombuffer(b, "<f8", 2)
    return float(t), np.frombuffer(b, "<f4", offset=16).reshape(int(n), 7).astype(float)


def csv(p):
    a = np.genfromtxt(p, delimiter=",", skip_header=2)
    return float(p.open().readline().split("=")[1]), a[:, 1:4], a[:, 4]


def regions(x, dp):
    """Distance to the disk, outside the disk or not, and whether the nearest point is on the rim (beyond the radius) or on a side."""
    r, z = np.hypot(x[:, 0] - C[0], x[:, 1] - C[1]), np.abs(x[:, 2] - C[2])
    s = np.hypot(np.maximum(r - RAD, 0), np.maximum(z - WID / 2, 0))
    out = (r > RAD) | (z > WID / 2)
    return s, out, r > RAD


def filled(x, dp):
    """Shares of a full first layer. Oil off an edge (beyond radius and side) is in the total only."""
    s, out, beyond = regions(x, dp)
    first, z = out & (s < dp), np.abs(x[:, 2] - C[2])
    v = dp**3
    return dict(all=first.sum() * v / ((RIM + SIDES) * dp), rim=(first & beyond & (z <= WID / 2)).sum() * v / (RIM * dp), sides=(first & ~beyond).sum() * v / (SIDES * dp))


def deepest(x, dp):
    box = lambda lo, hi: np.minimum(x - lo, hi - x).min(1)
    space = np.floor(HOUSING / dp * (1 + 1e-9)) * dp
    disk = np.minimum(RAD - np.hypot(x[:, 0] - C[0], x[:, 1] - C[1]), WID / 2 - np.abs(x[:, 2] - C[2]))
    return {k: (int((v > 0).sum()), num(max(v.max(), 0) / dp, 3)) for k, v in dict(disk=disk, tank=box(*TANK), housing=-box(0 * space, space)).items()}


def spread(p):
    if not len(p):
        return dict(particles=0)
    return dict(particles=len(p), lowest=num(p.min(), 3), five_percent=num(np.percentile(p, 5), 3), median=num(np.median(p), 3), share_below_0=num((p < 0).mean(), 3))


def pressures(states, dp):
    got = dict(rim=[], sides=[], bath=[])
    below, near, total = 0, 0, 0
    for _, a in states:
        x, p = a[:, :3], a[:, 6]
        s, out, beyond = regions(x, dp)
        z = np.abs(x[:, 2] - C[2])
        got["rim"].append(p[out & (s < dp) & beyond & (z <= WID / 2)])
        got["sides"].append(p[out & (s < dp) & ~beyond])
        wall = np.minimum(x, HOUSING - x).min(1)
        tank = np.minimum(x - TANK[0], TANK[1] - x).min(1)
        got["bath"].append(p[(s > 10 * dp) & (wall > 3 * dp) & (tank < -3 * dp) & (x[:, 1] < 0.06)])
        below += int((p < VAPOUR).sum())
        n = out & (s < 2 * dp)
        if n.sum():
            d = cKDTree(x).query(x[n], 2)[0][:, 1]
            near, total = near + int((d < 0.5 * dp).sum()), total + int(n.sum())
    return {k: spread(np.concatenate(v)) for k, v in got.items()} | dict(states=len(states), clump_share=num(near / total, 3) if total else None, particles_below_minus_101_kpa=below)


def torque(series, t0, t1):
    q = np.array([[a[0], a[2]] for a in series])
    w = (q[:, 0] >= t0) & (q[:, 0] <= t1)
    return -q[w, 1].mean()


def run(name, size):
    dp, d = float(size[0]) / 1e3, raw / f"{name}_{size}"
    r = load(d / "record.json")
    stored = None
    if name == "base" and size == "2mm":                                           # the stored run gives everything but the pressure
        stored = load(old / "new_2mm.json")
        s = stored["scene"]
        rec = dict(steps_done=s["steps_done"], end_time_s=s["end_time_s"], stopped=s["circulation"]["stopped"], disk=s["body_loads"]["bodies"][0]["series"], umax=[q[:2] for q in s["history"]],
                   drained=s["circulation"]["ledger"]["drained"], closes=s["circulation"]["ledger_closes_every_step"], revision=stored["code_revision"], elapsed_s=s["performance"]["elapsed_s"], dir=old / "new_2mm")
    elif r is None:
        return None
    else:
        rec = dict(r, drained=r["ledger"]["drained"], closes=r["ledger_closes_every_step"], revision=r["code_revision"], dir=d)
    end, stopped = rec["end_time_s"], rec["stopped"]
    frames = [csv(f) for f in sorted(rec["dir"].glob("frame_*.csv"))]
    files = [f for f in sorted(d.glob("state_*.bin")) if f.stem != "state_999"]
    states = [state(f) for f in files]
    series = [dict(t_s=num(t), **{k: num(v, 3) for k, v in filled(a[:, :3], dp).items()}) for t, a in states] if not stored else [dict(t_s=num(t), **{k: num(v, 3) for k, v in filled(x, dp).items()}) for t, x, _ in frames]
    first = 0.11 if size == "4mm" else 0.149
    pick = [(states[-1][0], states[-1][1][:, :3])] if stopped else [(t, x) for t, x, _ in frames if t > first]
    f = [filled(x, dp) for _, x in pick]
    t, x, u = frames[-1]
    s, out, _ = regions(x, dp)
    walls = [deepest(x, dp) for _, x, _ in frames] + [deepest(a[:, :3], dp) for _, a in states]
    worst = {k: dict(most_particles=max(w[k][0] for w in walls), deepest_spacings=max(w[k][1] for w in walls)) for k in walls[0]}
    late = [q for q in states if q[0] >= (FULL_SPEED if end > FULL_SPEED else end - 0.01) - 1e-6]
    return dict(revision=rec["revision"], source="M1-056, stored" if stored else "this item", end_time_s=num(end), stopped=stopped, ledger_closes_every_step=rec["closes"],
                contact_from_s=[num(q[0]) for q in pick], filled={k: num(np.mean([q[k] for q in f]), 3) for k in f[0]},
                torque_nm=num(torque(rec["disk"], end - 0.01, end) if stopped else torque(rec["disk"], FULL_SPEED, end)), torque_from="last 10 ms before the stop" if stopped else "0.10 s to the end",
                above_axis_free_mL=num(((x[:, 1] > C[1]) & (s > 2 * dp)).sum() * dp**3 * 1e6), at_window_mL=num(rec["drained"] * dp**3 * 1e6), fastest_oil_m_s=num(max(q[1] for q in rec["umax"])),
                in_walls=worst, leak=max(w["deepest_spacings"] for w in worst.values()) > 0.5, pressure_pa=pressures(late, dp) if late else None,
                pressure_from_s=[num(late[0][0]), num(late[-1][0])] if late else None, filled_series=series, elapsed_s=num(rec["elapsed_s"])), rec


runs, recs = {}, {}
for size in SIZES:
    for name in NAMES:
        got = run(name, size)
        if got:
            runs[f"{name}_{size}"], recs[f"{name}_{size}"] = got

same = {q.name: q.read_bytes() == (old / "new_4mm" / q.name).read_bytes() for q in sorted((raw / "base_4mm").glob("frame_*.csv"))}
short = raw / "base_2mm"
short_rec = load(short / "record.json")
if short_rec:                                                                       # base repeated to 0.15 s for the pressure; its steps must be those of the stored run
    same |= {f"2 mm, t = {t} s": (short / f"{a}.csv").read_bytes() == (old / "new_2mm" / f"{b}.csv").read_bytes() for t, a, b in ((0.0, "frame_0", "frame_0"), (0.075, "frame_2", "frame_1"), (0.15, "frame_4", "frame_2"))}


def at(size, t):
    """The base at time t: filled shares of the nearest state and torque over the 10 ms before t."""
    files = [f for f in sorted((raw / f"base_{size}").glob("state_*.bin")) if f.stem != "state_999"]
    heads = [float(np.frombuffer(f.read_bytes()[8:16], "<f8")[0]) for f in files]
    if not heads or min(abs(h - t) for h in heads) > 2e-4:
        return None
    _, a = state(files[int(np.argmin([abs(h - t) for h in heads]))])
    return filled(a[:, :3], float(size[0]) / 1e3), torque(recs[f"base_{size}"]["disk"], t - 0.01, t)


verdict = {}
for size in SIZES:
    for name in NAMES[1:]:
        r = runs.get(f"{name}_{size}")
        if not r:
            verdict[f"{name}_{size}"] = "not run"
            continue
        b = runs[f"base_{size}"]
        ref = (b["filled"], b["torque_nm"]) if not r["stopped"] else at(size, r["contact_from_s"][0])
        if ref is None:
            verdict[f"{name}_{size}"] = dict(early=True, more_oil_stays="cannot be told")
            continue
        a, q = r["filled"]["all"] / ref[0]["all"], r["torque_nm"] / ref[1]
        more = bool(a >= MORE and q >= MORE)
        verdict[f"{name}_{size}"] = dict(early=bool(r["stopped"]), base_filled={k: num(v, 3) for k, v in ref[0].items()}, base_torque_nm=num(ref[1]), filled_over_base=num(a, 3), torque_over_base=num(q, 3), more_oil_stays=more,
                                         partly=bool((a >= MORE) != (q >= MORE)), enough_oil=bool(more and r["filled"]["all"] >= ENOUGH and r["torque_nm"] >= ENOUGH_NM), rim_holds_oil=bool(r["filled"]["rim"] >= RIM_HOLDS),
                                         fit_for_m1_035=bool(size == "2mm" and not r["stopped"] and more and r["filled"]["all"] >= ENOUGH and r["torque_nm"] >= ENOUGH_NM and r["at_window_mL"] >= WANTED_ML and not r["leak"] and r["pressure_pa"]["clump_share"] < CLUMPS))
for size in SIZES:
    v, r = verdict[f"both_off_{size}"], runs.get(f"both_off_{size}")
    if isinstance(v, dict) and v["more_oil_stays"] != "cannot be told":
        p = r["pressure_pa"]["rim"]
        verdict[f"guess_holds_{size}"] = bool(v["more_oil_stays"] and v["rim_holds_oil"] and p["particles"] and p["median"] < 0)
score = {n: runs[f"{n}_4mm"]["filled"]["all"] * runs[f"{n}_4mm"]["torque_nm"] for n in ("wall_off", "tensile_off")}
hi, lo = sorted(score, key=score.get, reverse=True)
verdict["second_2mm_set"] = "tensile_off" if score[lo] >= 0.9 * score[hi] else hi

out = dict(note="LLM-built. Rules: RULES.md. One run per setting. No flow is compared with the measurement.", frames_equal_the_stored_m1_056_runs=same, runs=runs, verdict=verdict)
if short_rec:
    q = [state(f) for f in sorted(short.glob("state_*.bin"))]
    out["base_2mm_pressure_repeat"] = dict(end_time_s=num(short_rec["end_time_s"]), revision=short_rec["code_revision"], pressure_from_s=[0.1, 0.15], pressure_pa=pressures([z for z in q if z[0] >= FULL_SPEED - 1e-6], 0.002), elapsed_s=num(short_rec["elapsed_s"]))

# ---- Added after the 4 mm runs and the 2 mm run with both off; no role in the verdict.
est = load(here / "estimate.json")["torque_nm"]["total"]
NEED = load(here / "estimate.json")["pressure_pa"]["drop_across_the_layer_at_the_end_of_the_arc"]
EXIT = math.degrees(math.acos(DEEP / RAD))                                          # angle from the lowest point where the rim leaves the level at rest


def by_arc(states, dp):
    """Median pressure in the rim's first layer, before and after the lowest point, and in the film above the level."""
    q = [[], [], []]
    for _, a in states:
        s, out, beyond = regions(a, dp)
        m = out & (s < dp) & beyond & (np.abs(a[:, 2] - C[2]) <= WID / 2)
        ang = np.degrees(np.arctan2(a[m, 0] - C[0], C[1] - a[m, 1]))
        for k, w in enumerate(((ang < 0) & (ang > -EXIT), (ang >= 0) & (ang <= EXIT), (ang > EXIT) & (ang < 120))):
            q[k].append(a[m, 6][w])
    return {n: spread(np.concatenate(v)) for n, v in zip(("going_down", "coming_up", "above_the_level_behind"), q)}


def clipping(states, dp):
    """Rim layer below the level: how much the mean pressure rises when negative values are set to 0, beside the suction the friction layer needs at that speed."""
    rows = []
    for t, a in states:
        s, out, beyond = regions(a, dp)
        ang = np.degrees(np.arctan2(a[:, 0] - C[0], C[1] - a[:, 1]))
        p = a[out & (s < dp) & beyond & (np.abs(a[:, 2] - C[2]) <= WID / 2) & (np.abs(ang) < EXIT), 6]
        if len(p) >= 20:
            rows.append(dict(t_s=num(t), particles=len(p), mean_pa=num(p.mean(), 3), scatter_pa=num(p.std(), 3), mean_if_clipped_pa=num(np.maximum(p, 0).mean(), 3), added_by_clipping_pa=num(np.maximum(p, 0).mean() - p.mean(), 3), suction_needed_pa=num(NEED * min(t / 0.1, 1) ** 1.5, 3)))
    return rows


def stop_place(d, dp):
    """The fastest oil in the state read back after the stop."""
    t, a = state(d / "state_999.bin")
    u = np.linalg.norm(a[:, 3:6], axis=1)
    k = int(u.argmax())
    x = a[k, :3] - C
    near = cKDTree(a[:, :3]).query(a[k, :3], 2)[0][1]
    return dict(t_s=num(t), speed_m_s=num(u[k]), pressure_pa=num(a[k, 6], 3), off_the_rim_spacings=num((math.hypot(x[0], x[1]) - RAD) / dp, 3), degrees_past_the_lowest_point=num(math.degrees(math.atan2(x[0], -x[1])), 3),
                rim_leaves_the_level_at_degrees=num(EXIT, 3), nearest_neighbour_spacings=num(near / dp, 2), neighbours_within_2h=int((np.linalg.norm(a[:, :3] - a[k, :3], axis=1) < 3 * dp).sum()) - 1)


added = out["added_after_the_first_runs"] = dict(note="No role in the verdict.", torque_against_estimate={}, rim_pressure_by_arc_pa={}, clipping_of_the_rim_pressure={}, where_it_stopped={})
for key in [f"{n}_{s}" for s in SIZES for n in NAMES]:
    if key not in runs:
        continue
    dp, d, end = float(key[-3]) / 1e3, raw / key, runs[key]["end_time_s"]
    added["torque_against_estimate"][key] = [dict(t_s=t, torque_nm=num(torque(recs[key]["disk"], t - 0.005, t), 3), estimate_nm=num(est * min((t - 0.0025) / 0.1, 1) ** 1.5, 3)) for t in (0.01, 0.02, 0.03, 0.04, 0.05, 0.075, 0.1, 0.125, 0.15, 0.2, 0.25, 0.3) if t <= end + 1e-6]
    got = [state(f) for f in sorted(d.glob("state_*.bin")) if f.stem != "state_999"]           # for base_2mm these are the states of the half-length repeat
    if key.endswith("2mm"):
        added["clipping_of_the_rim_pressure"][key] = clipping([q for q in got if 0.002 < q[0] < 0.0755], dp)
        added.setdefault("filled_2mm_to_0_075_s", {})[key] = [dict(t_s=num(t), **{k: num(v, 3) for k, v in filled(a[:, :3], dp).items()}) for t, a in got if t < 0.0755]
    last = min(end, 0.06)
    added["rim_pressure_by_arc_pa"][key] = dict(from_s=num(last - 0.0151, 3), to_s=num(last, 3), **by_arc([q for q in got if last - 0.0151 <= q[0] <= last + 1e-6], dp)) if got else None
    if runs[key]["stopped"]:
        added["where_it_stopped"][key] = stop_place(d, dp)
out["device_time_h"] = num(sum(load(p)["elapsed_s"] for p in raw.glob("*/record.json")) / 3600, 3)
(here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")


# ---- pictures
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

INK, MUTED = "#52514e", "#8b8a84"
COL = dict(base="#8b8a84", wall_off="#1baf7a", tensile_off="#f47230", both_off="#257de0")
LABEL = dict(base="both on (M1-056)", wall_off="wall setting off", tensile_off="tensile floor off", both_off="both off")
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#c3c2b7", "text.color": INK, "axes.labelcolor": INK,
                     "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb"})
fig, ax = plt.subplots(2, 2, figsize=(11, 6.6), constrained_layout=True, sharex="col", sharey="row")
for j, size in enumerate(SIZES):
    for name in NAMES:
        key = f"{name}_{size}"
        if key not in runs:
            continue
        r = runs[key]
        line = list(r["filled_series"])
        if key == "base_2mm" and short_rec:                                        # every 5 ms from the repeat, then the stored frames
            line = [dict(t_s=q, all=filled(a[:, :3], 0.002)["all"]) for q, a in map(state, sorted(short.glob("state_*.bin")))] + [q for q in line if q["t_s"] > 0.151]
        t = [1e3 * q["t_s"] for q in line]
        ax[0][j].plot(t, [100 * q["all"] for q in line], color=COL[name], lw=2, label=LABEL[name])
        d = np.array([[q[0], -q[2]] for q in recs[key]["disk"]])
        w = 8 if size == "4mm" else 15
        ax[1][j].plot(1e3 * np.convolve(d[:, 0], np.ones(w) / w, "valid"), np.convolve(d[:, 1], np.ones(w) / w, "valid"), color=COL[name], lw=2)
        if r["stopped"]:
            ax[0][j].plot(t[-1], 100 * r["filled_series"][-1]["all"], "x", color=COL[name], ms=10, mew=3)
            ax[1][j].plot(1e3 * d[-w:, 0].mean(), d[-w:, 1].mean(), "x", color=COL[name], ms=10, mew=3)
    q = np.linspace(0, 0.15 if size == "4mm" else 0.3, 400)
    ax[1][j].plot(1e3 * q, est * np.minimum(q / 0.1, 1) ** 1.5, color=INK, lw=1.4, ls="--", label="formula, wetted disk")
    ax[0][j].set_title(f"{size[0]} mm", fontsize=11)
    ax[1][j].set(xlabel="time [ms] (full speed from 100)", ylim=(0, 0.3))
ax[0][0].set(ylabel="first layer filled [%]", ylim=(0, 110))
ax[1][0].set_ylabel("torque on the disk [N m]")
ax[0][0].plot([], [], "x", color=INK, ms=8, mew=3, label="run stopped")
ax[0][0].legend(frameon=False, loc="upper right", fontsize=9)
ax[1][0].legend(frameon=False, loc="upper left", fontsize=9)
fig.savefig(here / "contact.png", dpi=100)

if short_rec:
    pairs = [(n, t) for t, other in ((0.03, "both_off"), (0.07, "tensile_off")) for n in ("base", other)]
    fig, ax = plt.subplots(2, 2, figsize=(10.5, 6.2), constrained_layout=True, sharey=True, sharex=True)
    for a, (name, t0) in zip(ax.flat, pairs):
        files = [f for f in sorted((raw / f"{name}_2mm").glob("state_*.bin")) if f.stem != "state_999"]
        t, p = min((state(f) for f in files), key=lambda q: abs(q[0] - t0))
        x = (p[:, :3] - C) * 1e3
        m = np.abs(x[:, 2]) < 2                                                   # two particle layers at mid width
        a.add_patch(Circle((0, 0), RAD * 1e3, fc="#d9d8d1", ec=INK, lw=1.2, zorder=0))
        dots = a.scatter(x[m, 0], x[m, 1], c=p[m, 6], s=17, cmap="RdBu", vmin=-2500, vmax=2500, linewidths=0.2, edgecolors=MUTED)
        a.axhline(-DEEP * 1e3, color=MUTED, lw=0.8, ls=":")
        a.set(xlim=(-72, 78), ylim=(-100, -42), aspect="equal", title=f"{LABEL[name]}, t = {t * 1e3:.0f} ms: rim {100 * filled(p[:, :3], 0.002)['rim']:.0f} % filled")
    for a in ax[:, 0]:
        a.set_ylabel("above the axis [mm]")
    for a in ax[1]:
        a.set_xlabel("from the axis [mm]")
    fig.colorbar(dots, ax=ax, label="pressure [Pa], 0 = air", shrink=0.7, extend="both")
    fig.savefig(here / "splash.png", dpi=100)
print(json.dumps({k: {q: v for q, v in r.items() if q not in ("filled_series",)} for k, r in runs.items()}))
print(json.dumps(verdict, indent=1), same, out.get("base_2mm_pressure_repeat"), out["device_time_h"])
